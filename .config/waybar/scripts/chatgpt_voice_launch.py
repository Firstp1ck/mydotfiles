#!/usr/bin/env python3
"""ChatGPT voice session launcher for the "Hey Jarvis" Waybar wake word.

Run with the hyprwhspr venv interpreter:
    ~/.local/share/hyprwhspr/venv/bin/python chatgpt_voice_launch.py \
        [--backend web|api|auto] [--source wake|click] [--debug]
    ~/.local/share/hyprwhspr/venv/bin/python chatgpt_voice_launch.py --login

--login opens the dedicated profile in a plain Chromium window without CDP so
the user can complete verification and sign in; voice sessions reuse that profile.

Backends:
    web  ChatGPT web voice mode in a dedicated Chromium app window, driven over
         CDP (--remote-debugging-pipe). Uses the user's ChatGPT subscription.
    api  OpenAI Realtime API session (billed per use). Needs OPENAI_API_KEY or
         ~/.config/chatgpt-voice/openai_api_key (mode 0600).
    auto web, falling back to api when Chromium cannot start and a key exists.

While a session is live this process owns $RUNTIME/session.sock (accepts
"ping", "activate", "end-voice" and "stop") and $RUNTIME/session.pid, and
keeps $RUNTIME/voice.active present while a voice conversation runs. With
--prewarm the web window loads hidden and Voice starts only on "activate". Exit status is 0 when a
session ends normally and non-zero when it fails to start.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import fcntl
import functools
import json
import logging
import logging.handlers
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Protocol

# --- Tunables (edit here when chatgpt.com changes its DOM) -------------------

# Ordered most to least specific so the stable test id wins over fuzzy aria-label matches.
VOICE_BUTTON_SELECTORS = [
    'button[data-testid="composer-speech-button"]',
    'button[aria-label="Start voice mode"]',
    'button[aria-label="Start Voice"]',
    'button[aria-label*="voice mode" i]',
    'button[aria-label*="voice" i]',
    # German labels: the ChatGPT account language overrides --lang (seen: "Sprachchat starten").
    'button[aria-label*="Sprachchat" i]',
    'button[aria-label*="Sprachmodus" i]',
    'button[aria-label*="Voice-Modus" i]',
]
# Dictation records speech into the text box instead of starting a voice chat,
# and "end/stop" buttons belong to an already running voice session.
VOICE_BUTTON_EXCLUDE_PATTERN = r"dictat|diktat|transcri|\bend\b|\bstop\b|\bexit\b|\bclose\b|beenden|schlie"
# Present only while a voice conversation is running; clicking Voice again could end it.
VOICE_ACTIVE_SELECTORS = [
    'button[aria-label*="end voice" i]',
    'button[aria-label*="Sprachchat beenden" i]',
    'button[aria-label*="Sprachmodus beenden" i]',
    'button[data-testid="voice-mode-end-button"]',
]
LOGIN_SELECTORS = [
    '[data-testid="login-button"]',
    '[data-testid="welcome-login-button"]',
    'a[href*="/auth/login"]',
]

CHATGPT_URL = "https://chatgpt.com/"
CHATGPT_ORIGIN = "https://chatgpt.com"
# Chromium 156 honours --class only outside --app mode; app windows report
# "chrome-chatgpt.com__-Default", which the Hyprland window rule matches instead.
APP_CLASS = "chatgpt-voice"
# Must match the window rule in .config/hypr/sources_lua/windows_and_workspaces.lua.
SPECIAL_WORKSPACE = "chatgpt"
# CHATGPT_VOICE_UI_LANGUAGE (personal.env) sets Chromium's own UI language (a
# locale code); unset keeps Chromium's default. chatgpt.com follows the account setting.
UI_LANGUAGE_ENV = "CHATGPT_VOICE_UI_LANGUAGE"
DEFAULT_CHROMIUM = "chromium"
LOGIN_MARKER = "login.active"
PROFILE_DIR = Path.home() / ".local/share/chatgpt-voice/chromium-profile"
API_KEY_FILE = Path.home() / ".config/chatgpt-voice/openai_api_key"

CDP_READY_TIMEOUT_S = 15.0
PAGE_TARGET_TIMEOUT_S = 15.0
PAGE_LOAD_TIMEOUT_S = 30.0
VOICE_BUTTON_TIMEOUT_S = 25.0
VOICE_POLL_INTERVAL_S = 0.1
VOICE_STATE_POLL_S = 1.0
VOICE_FLAG = "voice.active"
WEB_VERIFICATION_FLAG = "web-verification.required"
BROWSER_CLOSE_TIMEOUT_S = 5.0
LOGIN_LOCK_WAIT_S = BROWSER_CLOSE_TIMEOUT_S + 3.0
# Cloudflare's clearance lapses after about a day and the CDP-driven window
# cannot earn a new one, so a challenge opens this plain window by itself.
# Must not match the hidden app window's Hyprland rule.
VERIFY_CLASS = "chatgpt-voice-verify"
AUTO_VERIFY_STAMP = "auto-verify.stamp"
# A second challenge this soon means the plain window did not help; fall back to the manual flow.
AUTO_VERIFY_COOLDOWN_S = 900.0
AUTO_VERIFY_POLL_S = 0.5
# Grace period so Chromium has stored cf_clearance before its graceful shutdown.
AUTO_VERIFY_SETTLE_S = 2.0
CHALLENGE_TITLE = re.compile(r"^(just a moment|nur einen moment)", re.IGNORECASE)
CHROMIUM_EPOCH_OFFSET_S = 11644473600

# Verified against openai 2.53.0 types: "gpt-realtime" is the GA alias.
DEFAULT_REALTIME_MODEL = "gpt-realtime"
DEFAULT_REALTIME_VOICE = "marin"
DEFAULT_IDLE_TIMEOUT_S = 60.0
DEFAULT_MAX_SESSION_S = 600.0
SAMPLE_RATE = 24000
# 100 ms blocks keep the websocket message rate low without delaying server VAD noticeably.
MIC_BLOCK_FRAMES = SAMPLE_RATE // 10
# Room echo outlives the last played sample; reopening the mic at once would let
# server VAD hear the assistant and answer itself.
MIC_UNMUTE_TAIL_S = 0.4
REALTIME_INSTRUCTIONS = (
    "You are ChatGPT in a hands-free voice conversation on the user's desktop. "
    "Keep answers short and conversational unless asked for detail."
)

SOCKET_CLIENT_TIMEOUT_S = 2.0
STARTUP_LOCK_WAIT_S = 5.0
NOTIFY_APP_NAME = "ChatGPT Voice"

log = logging.getLogger("chatgpt-voice")


# --- Paths, logging, notifications ------------------------------------------


def runtime_dir() -> Path:
    """Return the shared runtime dir (created with mode 0700).

    Raises RuntimeError when the /tmp fallback exists but is not a directory
    owned by the current user, since another user could then spoof the socket.
    """
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base and os.path.isdir(base):
        path = Path(base) / "chatgpt-wake"
    else:
        path = Path(f"/tmp/chatgpt-wake-{os.getuid()}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise RuntimeError(f"unsafe runtime dir {path}")
    if st.st_mode & 0o077:
        os.chmod(path, 0o700)
    return path


def state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(base) / "chatgpt-wake"


def setup_logging(debug: bool) -> None:
    """Log to $XDG_STATE_HOME/chatgpt-wake/launcher.log; --debug adds stderr and debug level."""
    directory = state_dir()
    directory.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.handlers.RotatingFileHandler(
        directory / "launcher.log", maxBytes=512 * 1024, backupCount=2, encoding="utf-8"
    )]
    # The wake daemon starts the launcher with stderr on /dev/null, so stderr
    # alone would lose the debug output of wake-triggered sessions.
    if debug:
        handlers.append(logging.StreamHandler(sys.stderr))
    formatter = logging.Formatter("%(asctime)s %(levelname)s [%(threadName)s] %(message)s")
    for handler in handlers:
        handler.setFormatter(formatter)
        log.addHandler(handler)
    log.setLevel(logging.DEBUG if debug else logging.INFO)


def notify(summary: str, body: str = "", urgency: str = "normal") -> None:
    """Show a desktop notification; failures are logged, never raised."""
    cmd = ["notify-send", "-a", NOTIFY_APP_NAME, "-u", urgency, summary]
    if body:
        cmd.append(body)
    try:
        subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("notify-send failed: %s", exc)


def refresh_waybar() -> None:
    try:
        subprocess.run(["pkill", "-x", "-RTMIN+12", "waybar"], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass


def hypr_dispatch(lua_expr: str, classic: list[str]) -> bool:
    """Run one Hyprland dispatch; False when Hyprland rejected both syntaxes."""
    # Hyprland 0.56 with a Lua config only accepts Lua dispatch expressions;
    # hyprlang setups still take the classic dispatcher syntax.
    for cmd in (["hyprctl", "dispatch", lua_expr], ["hyprctl", "dispatch", *classic]):
        try:
            result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True,
                                    text=True, timeout=3, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            log.warning("hyprctl failed: %s", exc)
            return False
        output = (result.stdout + result.stderr).strip()
        # hyprctl exits 0 even when it rejects a dispatch, reporting it only in the text.
        if result.returncode == 0 and not output.lower().startswith(("error", "warning", "invalid")):
            log.debug("dispatch %s: %s", cmd[2], output or "ok")
            return True
    log.warning("hyprctl rejected dispatch %s", lua_expr)
    return False


def toggle_hidden_window() -> bool:
    """Show or hide the special workspace that the Hyprland window rule puts ChatGPT on."""
    return hypr_dispatch(f'hl.dsp.workspace.toggle_special("{SPECIAL_WORKSPACE}")',
                         ["togglespecialworkspace", SPECIAL_WORKSPACE])


# --- Backend selection and API key -------------------------------------------

BACKENDS = ("web", "api", "auto")


def resolve_backend(flag: str | None, rt_dir: Path) -> str:
    """Return the backend: CLI flag, else the runtime `backend` file, else "web"."""
    if flag:
        return flag
    try:
        value = (rt_dir / "backend").read_text(encoding="utf-8").strip().lower()
    except OSError:
        return "web"
    return value if value in BACKENDS else "web"


class KeyFileError(Exception):
    pass


def load_api_key(env: dict[str, str] | None = None, path: Path = API_KEY_FILE) -> str | None:
    """Return the OpenAI API key, or None when none is configured.

    OPENAI_API_KEY wins over the key file. Raises KeyFileError when the file is
    not a regular file owned by the user or is readable by group/other.
    """
    env = os.environ if env is None else env
    key = env.get("OPENAI_API_KEY", "").strip()
    if key:
        return key
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise KeyFileError(f"cannot open {path}: {exc.strerror}") from None
    with os.fdopen(fd, "r", encoding="utf-8") as handle:
        st = os.fstat(handle.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
            raise KeyFileError(f"{path} must be a regular file owned by you")
        if st.st_mode & 0o077:
            raise KeyFileError(f"{path} is accessible by group/other; run: chmod 600 {path}")
        key = handle.read().strip()
    return key or None


def redact(text: str, secret: str | None) -> str:
    return text.replace(secret, "***") if secret else text


# --- Control socket and single instance --------------------------------------


def send_command(sock_path: Path, command: str, timeout: float = SOCKET_CLIENT_TIMEOUT_S) -> str | None:
    """Send one command line to a live session; returns the reply, or None if nobody listens."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(sock_path))
            client.sendall(command.encode() + b"\n")
            reply = client.recv(256)
    except (FileNotFoundError, ConnectionRefusedError):
        return None
    except OSError as exc:
        log.debug("socket %s: %s", sock_path, exc)
        return None
    return reply.decode(errors="replace").strip()


def acquire_startup_lock(rt_dir: Path) -> int | None:
    """Take the exclusive session lock; returns its fd or None when another launcher holds it.

    The lock (not the socket) arbitrates startup, so two near-simultaneous
    triggers cannot both bind or unlink each other's socket.
    """
    fd = os.open(rt_dir / "session.lock", os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


class SessionHandler(Protocol):
    """Control-socket commands; both must return promptly.

    The wake daemon waits only about 2 s for a reply, so slow work such as
    focusing, clicking or notify-send belongs on a background thread.
    activate and end_voice return None for success or an error message.
    """

    def activate(self) -> str | None: ...
    def end_voice(self) -> str | None: ...
    def stop(self) -> None: ...


class ControlServer:
    """Serves `ping`/`activate`/`end-voice`/`stop` on session.sock and owns session.sock + session.pid.

    Replies "ok" or "err <msg>". Callers must hold the startup lock, which makes
    any existing socket file stale and safe to replace.
    """

    def __init__(self, rt_dir: Path, handler: SessionHandler):
        self.sock_path = rt_dir / "session.sock"
        self.pid_path = rt_dir / "session.pid"
        self.handler = handler
        self._sock: socket.socket | None = None
        self._sock_ino: int | None = None
        self._closing = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            self.sock_path.unlink()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old_umask = os.umask(0o177)
        try:
            sock.bind(str(self.sock_path))
        finally:
            os.umask(old_umask)
        sock.listen(4)
        sock.settimeout(0.5)
        self._sock = sock
        self._sock_ino = self.sock_path.stat().st_ino
        tmp = self.pid_path.with_suffix(".pid.tmp")
        tmp.write_text(f"{os.getpid()}\n", encoding="utf-8")
        os.replace(tmp, self.pid_path)
        self._thread = threading.Thread(target=self._serve, name="control", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        assert self._sock is not None
        while not self._closing.is_set():
            try:
                conn, _ = self._sock.accept()
            except TimeoutError:
                continue
            except OSError as exc:
                if not self._closing.is_set():
                    log.error("control socket failed: %s", exc)
                return
            with conn:
                conn.settimeout(SOCKET_CLIENT_TIMEOUT_S)
                try:
                    line = conn.recv(64).decode(errors="replace").strip()
                    if not line:  # The wake daemon's liveness probe connects and closes without a command.
                        continue
                    conn.sendall((self.dispatch(line) + "\n").encode())
                except OSError as exc:
                    log.debug("control client: %s", exc)

    def dispatch(self, line: str) -> str:
        try:
            if line == "ping":
                error = None
            elif line == "end-voice":
                error = self.handler.end_voice()
            elif line == "activate":
                error = self.handler.activate()
            elif line == "stop":
                self.handler.stop()
                error = None
            else:
                error = f"unknown command {line[:20]!r}"
        except Exception as exc:  # Keep serving; one bad command must not kill the session.
            log.exception("control command %r failed", line)
            error = str(exc) or type(exc).__name__
        log.info("control: %s -> %s", line, error or "ok")
        return f"err {error}" if error else "ok"

    def close(self) -> None:
        """Stop serving and remove socket/pid files that still belong to this process."""
        self._closing.set()
        if self._sock is not None:
            self._sock.close()
        if self._thread is not None:
            self._thread.join(timeout=2)
        with contextlib.suppress(OSError):
            if self._sock_ino is not None and self.sock_path.stat().st_ino == self._sock_ino:
                self.sock_path.unlink()
        with contextlib.suppress(OSError, ValueError):
            if int(self.pid_path.read_text(encoding="utf-8").strip()) == os.getpid():
                self.pid_path.unlink()


# --- Chrome DevTools Protocol over --remote-debugging-pipe -------------------


class CdpError(Exception):
    pass


def encode_cdp(message: dict[str, Any]) -> bytes:
    return json.dumps(message, separators=(",", ":")).encode() + b"\0"


class CdpDecoder:
    """Splits the NUL-delimited CDP byte stream into JSON messages."""

    def __init__(self) -> None:
        self._buffer = bytearray()

    def feed(self, data: bytes) -> list[dict[str, Any]]:
        self._buffer.extend(data)
        messages = []
        while True:
            end = self._buffer.find(b"\0")
            if end < 0:
                return messages
            frame = bytes(self._buffer[:end])
            del self._buffer[: end + 1]
            if not frame:
                continue
            try:
                messages.append(json.loads(frame))
            except ValueError:
                log.warning("dropping malformed CDP frame (%d bytes)", len(frame))


class CdpPipe:
    """Thread-safe request/response CDP client over a pair of pipe fds."""

    def __init__(self, write_fd: int, read_fd: int):
        self._write_fd = write_fd
        self._read_fd = read_fd
        self._write_lock = threading.Lock()
        self._cond = threading.Condition()
        self._results: dict[int, dict[str, Any]] = {}
        self._next_id = 0
        self._closed = False
        self._reader = threading.Thread(target=self._read_loop, name="cdp-reader", daemon=True)
        self._reader.start()

    def _read_loop(self) -> None:
        decoder = CdpDecoder()
        try:
            while True:
                data = os.read(self._read_fd, 65536)
                if not data:
                    break
                for message in decoder.feed(data):
                    if "id" in message:
                        with self._cond:
                            self._results[message["id"]] = message
                            self._cond.notify_all()
        except OSError:
            pass
        with self._cond:
            self._closed = True
            self._cond.notify_all()

    def call(self, method: str, params: dict[str, Any] | None = None,
             session_id: str | None = None, timeout: float = 10.0) -> dict[str, Any]:
        """Send a command and wait for its result; raises CdpError on error, timeout or EOF."""
        with self._cond:
            if self._closed:
                raise CdpError("CDP pipe closed")
            self._next_id += 1
            msg_id = self._next_id
        message: dict[str, Any] = {"id": msg_id, "method": method, "params": params or {}}
        if session_id:
            message["sessionId"] = session_id
        data = encode_cdp(message)
        try:
            with self._write_lock:
                view = memoryview(data)
                while view:
                    view = view[os.write(self._write_fd, view):]
        except OSError as exc:
            raise CdpError(f"{method}: write failed: {exc}") from None
        deadline = time.monotonic() + timeout
        with self._cond:
            while msg_id not in self._results:
                remaining = deadline - time.monotonic()
                if self._closed:
                    raise CdpError(f"{method}: CDP pipe closed")
                if remaining <= 0:
                    raise CdpError(f"{method}: timed out after {timeout:.0f}s")
                self._cond.wait(remaining)
            reply = self._results.pop(msg_id)
        if "error" in reply:
            raise CdpError(f"{method}: {reply['error'].get('message', reply['error'])}")
        return reply.get("result", {})

    def close(self) -> None:
        for fd in (self._write_fd, self._read_fd):
            with contextlib.suppress(OSError):
                os.close(fd)


def _make_inherited_fds_cloexec() -> None:
    # The wake daemon may have handed us non-CLOEXEC fds (e.g. its flock fd).
    # Chromium is spawned with close_fds=False, so those would otherwise leak
    # into a browser that can outlive both processes.
    with contextlib.suppress(OSError):
        for name in os.listdir("/proc/self/fd"):
            fd = int(name)
            if fd > 2:
                with contextlib.suppress(OSError):
                    os.set_inheritable(fd, False)


def ui_language_args(env: dict[str, str] | None = None) -> list[str]:
    """Chromium --lang argument from CHATGPT_VOICE_UI_LANGUAGE, or none when unset."""
    value = (os.environ if env is None else env).get(UI_LANGUAGE_ENV, "").strip()
    return [f"--lang={value}"] if value else []


def login_command(binary: str, profile: Path, extra: tuple[str, ...] = ()) -> list[str]:
    """Chromium argv for the one-time manual sign-in into the dedicated profile."""
    # Google sign-in rejects any browser under DevTools control ("this browser may
    # not be secure"), so this window must not use --remote-debugging-pipe. A normal
    # window instead of --app keeps OAuth popups and the address bar usable.
    return [
        binary,
        f"--user-data-dir={profile}",
        *ui_language_args(),
        "--no-first-run",
        "--no-default-browser-check",
        *extra,
        CHATGPT_URL,
    ]


def run_login(rt_dir: Path, binary: str = DEFAULT_CHROMIUM, profile: Path = PROFILE_DIR) -> int:
    """Open the login window and wait for it to close; 1 if a session keeps the profile.

    A running (hidden) session is asked to stop first.

    Holds the session startup lock meanwhile so a wake trigger cannot open a
    second, CDP-driven Chromium on the same profile.
    """
    lock_fd = acquire_startup_lock(rt_dir)
    if lock_fd is None and send_command(rt_dir / "session.sock", "stop") is not None:
        # The hidden pre-warmed window holds the profile; close it so the user can log in.
        deadline = time.monotonic() + LOGIN_LOCK_WAIT_S
        while lock_fd is None and time.monotonic() < deadline:
            time.sleep(0.2)
            lock_fd = acquire_startup_lock(rt_dir)
    if lock_fd is None:
        notify("ChatGPT voice", "Close the running ChatGPT voice window first, then run login again.")
        return 1
    marker = rt_dir / LOGIN_MARKER
    try:
        path = shutil.which(binary)
        if not path:
            notify("ChatGPT voice failed", f"{binary} not found", "critical")
            return 1
        profile.mkdir(mode=0o700, parents=True, exist_ok=True)
        marker.touch()
        log.info("opening login window for %s", profile)
        return subprocess.run(login_command(path, profile), stdin=subprocess.DEVNULL, check=False).returncode
    finally:
        marker.unlink(missing_ok=True)
        os.close(lock_fd)


def auto_verify_allowed(rt_dir: Path) -> bool:
    """True unless disabled by CHATGPT_VOICE_AUTO_VERIFY=0 or tried within the cooldown."""
    if os.environ.get("CHATGPT_VOICE_AUTO_VERIFY", "1") == "0":
        return False
    try:
        age = time.time() - (rt_dir / AUTO_VERIFY_STAMP).stat().st_mtime
    except FileNotFoundError:
        return True
    return age > AUTO_VERIFY_COOLDOWN_S


def verify_window_title() -> str | None:
    """Title of the verification window as Hyprland reports it; None when unknown."""
    try:
        reply = subprocess.run(["hyprctl", "clients", "-j"], stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, timeout=2, check=False)
        clients = json.loads(reply.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    for client in clients if isinstance(clients, list) else []:
        if isinstance(client, dict) and VERIFY_CLASS in (client.get("class"), client.get("initialClass")):
            return str(client.get("title", ""))
    return None


def challenge_passed(title: str | None) -> bool:
    return bool(title) and "ChatGPT" in title and not CHALLENGE_TITLE.match(title)


def clearance_refreshed(profile: Path, since: float) -> bool:
    """True once the profile stores a chatgpt.com cf_clearance created after `since` (Unix time).

    Chromium writes cookies to disk up to 30 s late, so this lags the page.
    """
    threshold = int((since + CHROMIUM_EPOCH_OFFSET_S) * 1_000_000)
    database = (profile / "Default" / "Cookies").absolute()
    try:
        with contextlib.closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=0.5)) as conn:
            row = conn.execute("SELECT 1 FROM cookies WHERE host_key = '.chatgpt.com' AND name = 'cf_clearance'"
                               " AND creation_utc > ? LIMIT 1", (threshold,)).fetchone()
    except sqlite3.Error:
        return False
    return row is not None


class _VerifySession:
    """Socket-command target while the verification window is open."""

    def __init__(self, stop_event: threading.Event):
        self.stop_event = stop_event

    def activate(self) -> str | None:
        return "verification in progress"

    def end_voice(self) -> str | None:
        return "verification in progress"

    def stop(self) -> None:
        self.stop_event.set()


def run_auto_verify(rt_dir: Path, stop_event: threading.Event, binary: str = DEFAULT_CHROMIUM,
                    profile: Path = PROFILE_DIR) -> bool:
    """Open the plain login window and close it once the Cloudflare challenge has passed.

    The caller holds the startup lock. If the challenge needs a click, the window
    waits for the user like the manual login window. Returns True when the page
    got past the challenge; False when the user closed the window first, a stop
    was requested, or Chromium is missing.
    """
    path = shutil.which(binary)
    if not path:
        notify("ChatGPT voice failed", f"{binary} not found", "critical")
        return False
    (rt_dir / AUTO_VERIFY_STAMP).touch()
    marker = rt_dir / LOGIN_MARKER
    marker.touch()
    refresh_waybar()
    started = time.time()
    passed = False
    proc = None
    try:
        log.info("Cloudflare verification required; opening the verification window")
        notify("ChatGPT voice: verifying",
               "Cloudflare wants a fresh check. The window closes itself once it passes; "
               "click the checkbox if it shows one.")
        proc = subprocess.Popen(login_command(path, profile, (f"--class={VERIFY_CLASS}",)),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        while proc.poll() is None and not stop_event.is_set():
            if challenge_passed(verify_window_title()) or clearance_refreshed(profile, started):
                passed = True
                stop_event.wait(AUTO_VERIFY_SETTLE_S)
                break
            stop_event.wait(AUTO_VERIFY_POLL_S)
    except OSError as exc:
        log.error("cannot open the verification window: %s", exc)
    finally:
        if proc is not None and proc.poll() is None:
            # SIGTERM makes Chromium shut down cleanly, which flushes the new cookie to disk.
            for escalate in (proc.terminate, proc.kill):
                escalate()
                try:
                    proc.wait(timeout=BROWSER_CLOSE_TIMEOUT_S)
                    break
                except subprocess.TimeoutExpired:
                    continue
        marker.unlink(missing_ok=True)
        refresh_waybar()
    log.info("verification window closed (passed %s, cf_clearance refreshed %s)",
             passed, clearance_refreshed(profile, started))
    return passed


def spawn_chromium(binary: str, profile: Path, debug: bool) -> tuple[subprocess.Popen[bytes], CdpPipe]:
    """Start Chromium with CDP on fds 3 (commands in) and 4 (replies out)."""
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    args = [
        binary,
        f"--user-data-dir={profile}",
        f"--app={CHATGPT_URL}",
        f"--class={APP_CLASS}",
        *ui_language_args(),
        "--remote-debugging-pipe",
        "--no-first-run",
        "--no-default-browser-check",
        "--autoplay-policy=no-user-gesture-required",
        # The window lives on a hidden Hyprland special workspace; without these
        # Chromium throttles or freezes the page and voice chat stalls.
        "--disable-backgrounding-occluded-windows",
        "--disable-renderer-backgrounding",
        "--disable-background-timer-throttling",
    ]
    to_child_r, to_child_w = os.pipe()
    from_child_r, from_child_w = os.pipe()
    # Park the child ends above 4 so the dup2 onto 3/4 below cannot clobber one with the other.
    child_in = fcntl.fcntl(to_child_r, fcntl.F_DUPFD_CLOEXEC, 10)
    child_out = fcntl.fcntl(from_child_w, fcntl.F_DUPFD_CLOEXEC, 10)
    os.close(to_child_r)
    os.close(from_child_w)

    def map_fds() -> None:
        os.dup2(child_in, 3)
        os.dup2(child_out, 4)

    _make_inherited_fds_cloexec()
    try:
        # close_fds=True would close 3/4 after preexec_fn; every other fd is
        # CLOEXEC (PEP 446 plus the sweep above), so only 3/4 reach Chromium.
        proc = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=None if debug else subprocess.DEVNULL,
            close_fds=False, preexec_fn=map_fds,
        )
    except OSError:
        for fd in (to_child_w, from_child_r):
            os.close(fd)
        raise
    finally:
        os.close(child_in)
        os.close(child_out)
    return proc, CdpPipe(to_child_w, from_child_r)


# Retained voice controls can stay in the DOM after a conversation ends.
VISIBLE_ELEMENT_SCRIPT = """const visible = el =>
    !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length) &&
    getComputedStyle(el).visibility === "visible";"""


def voice_end_script() -> str:
    """Click the visible end control, ignoring hidden or disabled duplicates."""
    return """(() => {
  %s
  for (const s of %s) {
    for (const el of document.querySelectorAll(s)) {
      if (!visible(el) || el.disabled) continue;
      el.click();
      return true;
    }
  }
  return false;
})()""" % (VISIBLE_ELEMENT_SCRIPT, json.dumps(VOICE_ACTIVE_SELECTORS))


def voice_click_script(click: bool = True) -> str:
    """JS that reports page state and, if `click`, clicks the Voice button when it is safe to.

    With click=False the state for a clickable button is "ready" instead of "clicked".
    """
    return """(() => {
  const VOICE = %s, ACTIVE = %s, LOGIN = %s, CLICK = %s;
  const EXCLUDE = new RegExp(%s, "i");
  const host = location.hostname;
  if (host.endsWith("openai.com")) return {state: "login", where: host};
  // Not gated on readyState: chatgpt.com keeps loading resources long after the composer renders.
  if (host !== "chatgpt.com" || !document.body) return {state: "loading"};
  %s
  const label = el => [el.getAttribute("aria-label"), el.getAttribute("data-testid"),
                       el.title, el.textContent].join(" ");
  for (const s of ACTIVE) {
    if ([...document.querySelectorAll(s)].some(visible)) return {state: "active", selector: s};
  }
  for (const s of LOGIN) if (document.querySelector(s)) return {state: "login", selector: s};
  for (const s of VOICE) {
    for (const el of document.querySelectorAll(s)) {
      if (!visible(el) || el.disabled || EXCLUDE.test(label(el))) continue;
      if (!CLICK) return {state: "ready", selector: s};
      el.click();
      return {state: "clicked", selector: s};
    }
  }
  // A challenge is not a missing Voice button. Its iframe is cross-origin;
  // only identify it here and leave verification to the user's normal browser.
  const challenge = '#challenge-running, #challenge-stage, #challenge-form, .cf-turnstile, iframe[src*="challenges.cloudflare.com"]';
  if (/^(just a moment|nur einen moment)/i.test(document.title) ||
      [...document.querySelectorAll(challenge)].some(visible)) return {state: "challenge"};
  return {state: "missing"};
})()""" % (
        json.dumps(VOICE_BUTTON_SELECTORS),
        json.dumps(VOICE_ACTIVE_SELECTORS),
        json.dumps(LOGIN_SELECTORS),
        json.dumps(click),
        json.dumps(VOICE_BUTTON_EXCLUDE_PATTERN),
        VISIBLE_ELEMENT_SCRIPT,
    )


class WebStartError(Exception):
    pass


class WebBackend:
    """ChatGPT web voice mode in a Chromium app window, supervised until it closes."""

    name = "web"

    def __init__(self, stop_event: threading.Event, debug: bool = False,
                 binary: str | None = None, profile: Path = PROFILE_DIR,
                 spawn: Callable[..., tuple[Any, Any]] = spawn_chromium,
                 prewarm: bool = False, voice_flag: Path | None = None, auto_verify: bool = False):
        self.stop_event = stop_event
        self.prewarm = prewarm
        self.auto_verify = auto_verify
        # Set when this session ended itself so the supervisor opens the verification window.
        self.verification_handoff = False
        self.voice_flag = voice_flag
        self._voice_requested = not prewarm
        self._voice_active: bool | None = None
        self._mic_granted = False
        self._verification_required = False
        self.debug = debug
        self.binary = binary or os.environ.get("CHATGPT_VOICE_CHROMIUM", DEFAULT_CHROMIUM)
        self.profile = profile
        self._spawn = spawn
        self.proc: Any = None
        self.cdp: Any = None
        self._session_id: str | None = None
        self._click_lock = threading.Lock()

    def start(self) -> None:
        """Launch Chromium and attach to the page; raises WebStartError when that fails."""
        path = shutil.which(self.binary)
        if not path:
            raise WebStartError(f"{self.binary} not found")
        try:
            self.proc, self.cdp = self._spawn(path, self.profile, self.debug)
        except OSError as exc:
            raise WebStartError(f"cannot start {self.binary}: {exc}") from None
        try:
            version = self.cdp.call("Browser.getVersion", timeout=CDP_READY_TIMEOUT_S)
            log.info("chromium %s ready", version.get("product", "?"))
            self._attach_page()
        except CdpError as exc:
            # An exit right away usually means the profile is already open in
            # another Chromium process, which took over our --app request.
            exited = self.proc.poll()
            self.shutdown_browser()
            hint = f" (chromium exited with {exited}; is the profile already open?)" if exited is not None else ""
            raise WebStartError(f"{exc}{hint}") from None

    def _attach_page(self) -> None:
        cdp = self.cdp
        if cdp is None:
            raise CdpError("browser is shut down")
        deadline = time.monotonic() + PAGE_TARGET_TIMEOUT_S
        while True:
            targets = cdp.call("Target.getTargets").get("targetInfos", [])
            pages = [t for t in targets if t.get("type") == "page"]
            if pages:
                chosen = next((t for t in pages if "chatgpt.com" in t.get("url", "")), pages[0])
                result = cdp.call("Target.attachToTarget",
                                  {"targetId": chosen["targetId"], "flatten": True})
                self._session_id = result["sessionId"]
                return
            if time.monotonic() > deadline or self.stop_event.is_set():
                raise CdpError("no page target appeared")
            time.sleep(0.25)

    def _attached(self) -> bool:
        return self.cdp is not None and self._session_id is not None

    def _browser_alive(self) -> bool:
        return self.cdp is not None and self.proc is not None and self.proc.poll() is None

    def _grant_mic(self) -> None:
        """Allow the mic for chatgpt.com only; the hidden idle window must not hold it."""
        if self._mic_granted or self.cdp is None:
            return
        self.cdp.call("Browser.grantPermissions",
                      {"origin": CHATGPT_ORIGIN, "permissions": ["audioCapture"]})
        self._mic_granted = True

    def _revoke_mic(self) -> None:
        if not self._mic_granted or self.cdp is None:
            return
        try:
            self.cdp.call("Browser.resetPermissions")
            self._mic_granted = False
        except CdpError as exc:
            log.warning("could not revoke mic permission: %s", exc)

    def _evaluate_click(self, click: bool = True) -> dict[str, Any]:
        """Run the click script once; raises CdpError when the page cannot be reached."""
        cdp = self.cdp
        if cdp is None or self._session_id is None:
            raise CdpError("page session not attached")
        try:
            reply = cdp.call("Runtime.evaluate", {
                "expression": voice_click_script(click),
                "returnByValue": True,
                # Voice mode starts mic capture and audio playback, which need user activation;
                # status polls must not hand the page a fresh activation every second.
                "userGesture": click,
            }, session_id=self._session_id)
        except CdpError as exc:
            if "session" not in str(exc).lower():
                raise
            self._attach_page()
            return {"state": "loading"}
        if "exceptionDetails" in reply:
            log.debug("click script raised: %s", reply["exceptionDetails"].get("text"))
            return {"state": "loading"}
        value = reply.get("result", {}).get("value")
        return value if isinstance(value, dict) else {"state": "loading"}

    def _set_verification_required(self, required: bool) -> None:
        """Expose a blocked page to Waybar and notify once per challenge."""
        if required == self._verification_required:
            return
        self._verification_required = required
        if self.voice_flag is not None:
            marker = self.voice_flag.with_name(WEB_VERIFICATION_FLAG)
            if required:
                marker.touch()
            else:
                marker.unlink(missing_ok=True)
        refresh_waybar()
        if required and self.auto_verify:
            self._revoke_mic()
            self.verification_handoff = True
            self.stop_event.set()
            return
        if required:
            self._revoke_mic()
            log.info("Cloudflare verification required; use the normal login window")
            notify("ChatGPT voice: verification needed",
                   "Right-click the Waybar module → Verify / sign in to ChatGPT "
                   "(or run chatgpt_wake.sh login). Complete verification in that normal "
                   "Chromium window, then close it to resume voice.")

    def click_voice(self, click: bool = True) -> str:
        """Poll for the Voice button and click it; returns the final page state.

        With click=False it only waits until the page is usable ("ready",
        "active" or "login"), so a pre-warmed window can report a needed login.

        CDP errors are retried within the same deadlines, because navigation
        briefly destroys the page's execution context. Notifies the user when
        they need to log in or click manually; returns "error" when the last
        attempt failed. Concurrent calls are dropped so `activate` spam cannot
        stack click loops.
        """
        if not self._click_lock.acquire(blocking=False):
            return "busy"
        try:
            load_deadline = time.monotonic() + PAGE_LOAD_TIMEOUT_S
            button_deadline: float | None = None
            state = "loading"
            failed = False
            while not self.stop_event.is_set() and self._browser_alive():
                try:
                    # activate() during a prewarm readiness check is dropped as "busy",
                    # so the running loop must pick the request up itself.
                    click = click or self._voice_requested
                    if click:
                        self._grant_mic()
                    result = self._evaluate_click(click)
                    failed = False
                except CdpError as exc:
                    log.debug("voice click attempt failed: %s", exc)
                    result = {"state": state}
                    failed = True
                state = str(result.get("state"))
                now = time.monotonic()
                if state == "challenge":
                    self._set_verification_required(True)
                    return state
                if state in ("clicked", "active", "ready"):
                    self._set_verification_required(False)
                    log.info("voice mode %s via %s", state, result.get("selector"))
                    return state
                if state == "login":
                    log.info("login required (%s)", result.get("where") or result.get("selector"))
                    notify("ChatGPT voice: log in", "Google blocks sign-in in this automated window. Close it, run "
                           "\"chatgpt_wake.sh login\" once, then say \"Hey Jarvis\" again.")
                    return state
                if state != "loading" and button_deadline is None:
                    button_deadline = now + VOICE_BUTTON_TIMEOUT_S
                if (button_deadline and now > button_deadline) or (button_deadline is None and now > load_deadline):
                    break
                self.stop_event.wait(VOICE_POLL_INTERVAL_S)
            # A closed window or a stop request is a normal end, not something to report.
            if self.stop_event.is_set() or not self._browser_alive():
                return state
            if failed:
                log.warning("voice click automation failed (last state %s)", state)
                notify("ChatGPT voice", "Voice automation failed. Click Voice manually.")
                return "error"
            log.info("voice button not found (last state %s)", state)
            notify("ChatGPT voice", "Voice button not found. Click Voice manually.")
            return state
        finally:
            self._click_lock.release()

    def _click_in_background(self) -> None:
        threading.Thread(target=self.click_voice, name="voice-click", daemon=True).start()

    def activate(self) -> str | None:
        # The window stays on its hidden special workspace, so this only starts
        # Voice. During startup run() clicks once attached; remembering the request
        # keeps a wake word that hits a still-loading pre-warmed window from being lost.
        self._voice_requested = True
        self._voice_active = None
        if not self._attached():
            log.debug("activate queued: page session not attached yet")
            return None
        self._click_in_background()
        return None

    def end_voice(self) -> str | None:
        """Click the end-voice button in the background; the window stays loaded."""
        if not self._attached():
            return "page not ready"
        threading.Thread(target=self._end_voice_now, name="voice-end", daemon=True).start()
        return None

    def _end_voice_now(self) -> None:
        cdp = self.cdp
        if cdp is None:
            return
        try:
            reply = cdp.call("Runtime.evaluate", {"expression": voice_end_script(), "returnByValue": True,
                                                  "userGesture": True}, session_id=self._session_id)
        except CdpError as exc:
            log.warning("end voice failed: %s", exc)
            return
        if reply.get("result", {}).get("value") is not True:
            log.info("end voice: voice chat was not running")
            self._poll_voice_state()
            return
        log.info("voice chat ended on request")
        self._poll_voice_state()

    def _poll_voice_state(self) -> None:
        """Mirror whether voice chat is running into `voice_flag` for the wake daemon."""
        if self.voice_flag is None or not self._attached():
            return
        try:
            result = self._evaluate_click(click=False)
            state = result.get("state")
        except CdpError:
            return
        # Challenges can also appear after a pre-warmed page was ready.
        if state == "challenge":
            self._set_verification_required(True)
        elif state in ("ready", "active", "login"):
            self._set_verification_required(False)
        active = state == "active"
        if active == self._voice_active:
            return
        log.info("voice state %s via %s", state, result.get("selector"))
        self._voice_active = active
        if active:
            self.voice_flag.touch()
        else:
            self.voice_flag.unlink(missing_ok=True)
            self._revoke_mic()
        refresh_waybar()

    def stop(self) -> None:
        self.stop_event.set()

    def run(self) -> int:
        """Start (raising WebStartError on failure) and block until Chromium exits or stop."""
        self.start()
        refresh_waybar()
        if self._voice_requested:
            self._click_in_background()
        else:
            threading.Thread(target=self.click_voice, kwargs={"click": False},
                             name="prewarm-check", daemon=True).start()
        try:
            while self.proc.poll() is None and not self.stop_event.is_set():
                with contextlib.suppress(subprocess.TimeoutExpired):
                    self.proc.wait(timeout=VOICE_STATE_POLL_S)
                self._poll_voice_state()
        finally:
            self.shutdown_browser()
            if self.voice_flag is not None:
                self.voice_flag.unlink(missing_ok=True)
        log.info("web session ended")
        return 0

    def shutdown_browser(self) -> None:
        """Close Chromium gracefully, escalating to SIGTERM and SIGKILL."""
        self._set_verification_required(False)
        if self.proc is not None and self.proc.poll() is None:
            if self.cdp is not None:
                with contextlib.suppress(CdpError):
                    self.cdp.call("Browser.close", timeout=2)
            for escalate in (None, self.proc.terminate, self.proc.kill):
                if escalate is not None:
                    escalate()
                try:
                    self.proc.wait(timeout=BROWSER_CLOSE_TIMEOUT_S)
                    break
                except subprocess.TimeoutExpired:
                    continue
        if self.cdp is not None:
            self.cdp.close()
            self.cdp = None


# --- Realtime API backend -----------------------------------------------------


class Playback:
    """Thread-safe PCM16 FIFO for the speaker plus the half-duplex mic gate.

    The mic is muted while a response is in flight, while audio is buffered,
    and for MIC_UNMUTE_TAIL_S after the buffer drains.
    """

    def __init__(self, tail_s: float = MIC_UNMUTE_TAIL_S, clock: Callable[[], float] = time.monotonic):
        self._buf = bytearray()
        self._lock = threading.Lock()
        self._tail_s = tail_s
        self._clock = clock
        self._unmute_at = 0.0
        self.responding = False

    def push(self, pcm: bytes) -> None:
        with self._lock:
            self._buf.extend(pcm)

    def pull(self, nbytes: int) -> bytes:
        with self._lock:
            had_audio = bool(self._buf)
            chunk = bytes(self._buf[:nbytes])
            del self._buf[:nbytes]
            if had_audio and not self._buf:
                self._unmute_at = self._clock() + self._tail_s
        return chunk + b"\0" * (nbytes - len(chunk))

    @property
    def busy(self) -> bool:
        with self._lock:
            return bool(self._buf) or self.responding

    def mic_muted(self) -> bool:
        return self.busy or self._clock() < self._unmute_at


def realtime_session_config(voice: str, instructions: str = REALTIME_INSTRUCTIONS) -> dict[str, Any]:
    audio_format = {"type": "audio/pcm", "rate": SAMPLE_RATE}
    return {
        "type": "realtime",
        "output_modalities": ["audio"],
        "instructions": instructions,
        "audio": {
            "input": {
                "format": audio_format,
                "turn_detection": {"type": "server_vad", "create_response": True},
            },
            "output": {"format": audio_format, "voice": voice},
        },
    }


def _env_float(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name, default))
    except ValueError:
        log.warning("ignoring invalid %s", name)
        return default
    return value if value > 0 else default


class ApiBackend:
    """OpenAI Realtime voice session with idle and hard-maximum cost caps."""

    name = "api"

    def __init__(self, api_key: str, stop_event: threading.Event,
                 openai_module: Any = None, sd_module: Any = None):
        self.api_key = api_key
        self.stop_event = stop_event
        self.model = os.environ.get("CHATGPT_VOICE_MODEL", DEFAULT_REALTIME_MODEL)
        self.voice = os.environ.get("CHATGPT_VOICE_VOICE", DEFAULT_REALTIME_VOICE)
        self.idle_timeout = _env_float("CHATGPT_VOICE_IDLE_TIMEOUT", DEFAULT_IDLE_TIMEOUT_S)
        self.max_session = _env_float("CHATGPT_VOICE_MAX_SESSION", DEFAULT_MAX_SESSION_S)
        self._openai = openai_module
        self._sd = sd_module
        self.playback = Playback()
        self._mic_queue: queue.Queue[bytes] = queue.Queue(maxsize=50)
        self._last_activity = time.monotonic()
        self._end_reason = "ended"
        self._ready = False
        self._speaking = False
        self._fatal: str | None = None

    def activate(self) -> str | None:
        threading.Thread(target=notify, args=("ChatGPT voice (API)", "Session already running. Just speak."),
                         name="notify", daemon=True).start()
        return None

    def stop(self) -> None:
        self.stop_event.set()

    def _touch(self) -> None:
        self._last_activity = time.monotonic()

    def handle_event(self, event: Any) -> None:
        kind = getattr(event, "type", "")
        if kind == "response.output_audio.delta":
            self.playback.push(base64.b64decode(event.delta))
            self._touch()
        elif kind == "response.created":
            self.playback.responding = True
            self._touch()
        elif kind == "response.done":
            self.playback.responding = False
            self._touch()
        elif kind == "input_audio_buffer.speech_started":
            self._speaking = True
            self._touch()
        elif kind == "input_audio_buffer.speech_stopped":
            self._speaking = False
            self._touch()
        elif kind == "session.updated" and not self._ready:
            self._ready = True
            self._touch()
            log.info("realtime session ready (model %s)", self.model)
            notify("ChatGPT voice (API)", "Listening. Speak now.")
        elif kind == "error":
            error = getattr(event, "error", None)
            message = redact(str(getattr(error, "message", error)), self.api_key)
            log.warning("realtime error: %s", message)
            if not self._ready:
                self._fatal = message

    def end_reason(self, now: float, started: float) -> str | None:
        """Return why the session must end now, or None to keep going."""
        if self.stop_event.is_set():
            return "stopped"
        if self._fatal:
            return "error"
        if now - started > self.max_session:
            return "max duration reached"
        # No events arrive while the user talks, so a long utterance must not count as idle.
        if not self.playback.busy and not self._speaking and now - self._last_activity > self.idle_timeout:
            return "idle"
        return None

    def _watchdog(self, conn: Any, started: float, done: threading.Event) -> None:
        while not done.is_set():
            reason = self.end_reason(time.monotonic(), started)
            if reason:
                self._end_reason = reason
                log.info("ending realtime session: %s", reason)
                with contextlib.suppress(Exception):
                    conn.close()
                return
            done.wait(0.25)

    def _sender(self, conn: Any, done: threading.Event) -> None:
        while not done.is_set():
            try:
                pcm = self._mic_queue.get(timeout=0.25)
            except queue.Empty:
                continue
            try:
                conn.input_audio_buffer.append(audio=base64.b64encode(pcm).decode("ascii"))
            except Exception as exc:
                # Without a sender the session would stay open, billed and deaf;
                # _fatal makes the watchdog close it on its next tick.
                message = redact(f"audio send failed: {type(exc).__name__}: {exc}", self.api_key)
                log.warning("%s", message)
                self._fatal = self._fatal or message
                return

    def _mic_callback(self, indata: Any, frames: int, time_info: Any, status: Any) -> None:
        if self.playback.mic_muted():
            return
        with contextlib.suppress(queue.Full):
            self._mic_queue.put_nowait(bytes(indata))

    def _speaker_callback(self, outdata: Any, frames: int, time_info: Any, status: Any) -> None:
        outdata[:] = self.playback.pull(len(outdata))

    def run(self) -> int:
        """Run one session; returns 0 after a normal end and 1 when it never became ready."""
        openai_module = self._openai or __import__("openai")
        sd = self._sd or __import__("sounddevice")
        client = openai_module.OpenAI(api_key=self.api_key)
        done = threading.Event()
        started = time.monotonic()
        try:
            # max_retries=0: a silent reconnect would extend a billed session past our caps.
            with client.realtime.connect(model=self.model, max_retries=0) as conn:
                conn.session.update(session=realtime_session_config(self.voice))
                with sd.RawInputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                       blocksize=MIC_BLOCK_FRAMES, callback=self._mic_callback), \
                     sd.RawOutputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                        callback=self._speaker_callback):
                    threading.Thread(target=self._sender, args=(conn, done), name="mic-send", daemon=True).start()
                    threading.Thread(target=self._watchdog, args=(conn, started, done), name="watchdog", daemon=True).start()
                    for event in conn:
                        self.handle_event(event)
                        if self._fatal:
                            break
        except Exception as exc:
            if not self.stop_event.is_set():
                log.error("realtime session failed: %s: %s", type(exc).__name__, redact(str(exc), self.api_key))
                self._fatal = self._fatal or type(exc).__name__
        finally:
            done.set()
        if not self._ready:
            notify("ChatGPT voice (API) failed", self._fatal or "Session did not start.", "critical")
            return 1
        notify("ChatGPT voice (API)", f"Session ended ({self._end_reason}).")
        return 0


# --- Supervisor ------------------------------------------------------------------


class Backend(SessionHandler, Protocol):
    name: str

    def run(self) -> int: ...


def make_backend(choice: str, stop_event: threading.Event, debug: bool, prewarm: bool = False,
                 voice_flag: Path | None = None, auto_verify: bool = False) -> list[Callable[[], Backend]]:
    """Return backend factories in the order to try them.

    For "api", raises KeyFileError for an unsafe key file and LookupError when
    no key is configured. "auto" only drops the API fallback in those cases.
    """
    if choice == "web":
        return [lambda: WebBackend(stop_event, debug, prewarm=prewarm, voice_flag=voice_flag,
                                   auto_verify=auto_verify)]
    if choice == "api":
        key = load_api_key()
        if not key:
            raise LookupError(f"no API key: set OPENAI_API_KEY or create {API_KEY_FILE} (chmod 600)")
        return [lambda: ApiBackend(key, stop_event)]
    factories: list[Callable[[], Backend]] = [lambda: WebBackend(stop_event, debug, voice_flag=voice_flag,
                                                                 auto_verify=auto_verify)]
    try:
        key = load_api_key()
    except KeyFileError as exc:
        # auto must still try the web backend; only the API fallback is lost.
        log.warning("API fallback disabled: %s", exc)
        key = None
    if key:
        factories.append(lambda: ApiBackend(key, stop_event))
    return factories


class _Delegate:
    """Routes socket commands to whichever backend is currently active."""

    def __init__(self, stop_event: threading.Event):
        self.stop_event = stop_event
        self.backend: Backend | None = None

    def activate(self) -> str | None:
        backend = self.backend
        # The backend about to start clicks Voice itself, so there is nothing to do yet.
        return backend.activate() if backend else None

    def stop(self) -> None:
        self.stop_event.set()
        if self.backend:
            self.backend.stop()

    def end_voice(self) -> str | None:
        backend = self.backend
        if backend is None:
            return "no session"
        # The API backend has no idle window to keep, so ending voice ends the session.
        if not hasattr(backend, "end_voice"):
            backend.stop()
            return None
        return backend.end_voice()


def install_signal_handlers(stop: Callable[[], None]) -> None:
    def handler(signum: int, _frame: Any) -> None:
        log.info("signal %s: stopping", signal.Signals(signum).name)
        stop()

    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, handler)


def wait_for_existing(sock_path: Path, timeout: float = STARTUP_LOCK_WAIT_S) -> bool:
    """Forward `activate` to a launcher that is still starting up."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if send_command(sock_path, "activate") is not None:
            return True
        time.sleep(0.2)
    return False


def run_session(choice: str, rt_dir: Path, debug: bool,
                factories_for: Callable[[str, threading.Event, bool], list[Callable[[], Backend]]] = make_backend,
                prewarm: bool = False) -> int:
    """Single-instance supervisor; returns the process exit status.

    A prewarm launch never starts Voice: it exits 0 when a session already runs
    or another launcher is starting one.
    """
    sock_path = rt_dir / "session.sock"
    if prewarm:
        if send_command(sock_path, "ping") is not None:
            return 0
        lock_fd = acquire_startup_lock(rt_dir)
        if lock_fd is None:
            return 0
    else:
        reply = send_command(sock_path, "activate")
        if reply is not None:
            log.info("forwarded activate to running session: %s", reply)
            return 0
        lock_fd = acquire_startup_lock(rt_dir)
    if lock_fd is None:
        if (rt_dir / LOGIN_MARKER).exists():
            notify("ChatGPT voice", "Finish logging in and close the login window first.")
            return 1
        if wait_for_existing(sock_path):
            return 0
        log.error("another launcher holds the lock but does not answer")
        return 1

    stop_event = threading.Event()
    delegate = _Delegate(stop_event)
    install_signal_handlers(delegate.stop)
    server = ControlServer(rt_dir, delegate)
    try:
        # This process owns the startup lock; discard any previous crash's marker.
        (rt_dir / WEB_VERIFICATION_FLAG).unlink(missing_ok=True)
        try:
            factories = factories_for(choice, stop_event, debug)
        except (KeyFileError, LookupError) as exc:
            log.error("%s", exc)
            notify("ChatGPT voice", str(exc), "critical")
            return 2
        server.start()
        refresh_waybar()
        status = 1
        for index, factory in enumerate(factories):
            backend = factory()
            delegate.backend = backend
            log.info("starting %s backend (choice %s)", backend.name, choice)
            # The web backend mirrors the page's voice state itself; any other
            # backend is a voice conversation for its whole lifetime.
            voice_flag = rt_dir / VOICE_FLAG
            if not isinstance(backend, WebBackend):
                voice_flag.touch()
            try:
                status = backend.run()
                if getattr(backend, "verification_handoff", False):
                    verify_stop = threading.Event()
                    delegate.backend = _VerifySession(verify_stop)
                    run_auto_verify(rt_dir, verify_stop)
                break
            except WebStartError as exc:
                log.error("web backend failed to start: %s", exc)
                if index + 1 < len(factories) and not stop_event.is_set():
                    notify("ChatGPT voice", f"Web voice unavailable ({exc}). Using the API.")
                    continue
                notify("ChatGPT voice failed", str(exc), "critical")
                status = 1
        return status
    finally:
        server.close()
        (rt_dir / VOICE_FLAG).unlink(missing_ok=True)
        (rt_dir / WEB_VERIFICATION_FLAG).unlink(missing_ok=True)
        os.close(lock_fd)
        refresh_waybar()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--backend", choices=BACKENDS, help="override the runtime backend file")
    parser.add_argument("--source", choices=("wake", "click", "prewarm"), default="click",
                        help="what triggered the launch (logged only; use --prewarm for the mode)")
    parser.add_argument("--debug", action="store_true", help="log to stderr at debug level")
    parser.add_argument("--prewarm", action="store_true",
                        help="load ChatGPT in the hidden window without starting Voice")
    parser.add_argument("--toggle-window", action="store_true",
                        help="show or hide the hidden ChatGPT window")
    parser.add_argument("--login", action="store_true",
                        help="open the dedicated profile without automation to sign in once")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    # Logs, pid and state files reveal when the user talks to ChatGPT; keep them private.
    os.umask(0o077)
    args = parse_args(argv)
    setup_logging(args.debug)
    try:
        rt_dir = runtime_dir()
    except (OSError, RuntimeError) as exc:
        log.error("runtime dir: %s", exc)
        notify("ChatGPT voice failed", str(exc), "critical")
        return 1
    if args.login:
        return run_login(rt_dir)
    if args.toggle_window:
        return 0 if toggle_hidden_window() else 1
    choice = resolve_backend(args.backend, rt_dir)
    log.info("launch requested (source %s, backend %s)", args.source, choice)
    try:
        if args.prewarm and choice != "web":
            log.info("prewarm skipped: backend is %s", choice)
            return 0
        factories = functools.partial(make_backend, prewarm=args.prewarm, voice_flag=rt_dir / VOICE_FLAG,
                                      auto_verify=auto_verify_allowed(rt_dir))
        return run_session(choice, rt_dir, args.debug, factories, prewarm=args.prewarm)
    except Exception:
        log.exception("launcher crashed")
        notify("ChatGPT voice failed", "See ~/.local/state/chatgpt-wake/launcher.log", "critical")
        return 1


if __name__ == "__main__":
    sys.exit(main())
