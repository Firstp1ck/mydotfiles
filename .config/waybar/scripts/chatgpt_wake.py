#!/usr/bin/env python3
"""Offline wake listener and the voice launcher's process/socket interface."""

from __future__ import annotations

import argparse
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import queue
import re
import signal
import socket
import subprocess
import sys
import threading
import time

SAMPLE_RATE = 16000
BLOCK_SIZE = 480
COOLDOWN = 4.0
PREWARM_MIN_DELAY = 5.0
PREWARM_MAX_DELAY = 600.0
PREWARM_STABLE = 60.0
TRAY_COMMAND = "/usr/lib/hyprwhspr/config/hyprland/hyprwhspr-tray.sh"
LOG = logging.getLogger("chatgpt-wake")
# Separate from LOG so transcripts are recorded regardless of --debug. Off by
# default because it stores everything the microphone hears near the wake word.
TRANSCRIPTS = logging.getLogger("chatgpt-wake.transcripts")


def transcript_logging_enabled():
    return os.environ.get("CHATGPT_WAKE_LOG_TRANSCRIPTS", "0") == "1"


def runtime_dir():
    root = os.environ.get("XDG_RUNTIME_DIR")
    path = Path(root) / "chatgpt-wake" if root else Path(f"/tmp/chatgpt-wake-{os.getuid()}")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or path.stat().st_uid != os.getuid():
        raise RuntimeError(f"Unsafe runtime directory: {path}")
    path.chmod(0o700)
    return path


def backend_for(runtime):
    try:
        value = (runtime / "backend").read_text().strip()
    except OSError:
        value = "web"
    return value if value in ("web", "api") else "web"


def refresh_waybar():
    try:
        subprocess.run(["pkill", "-x", "-RTMIN+12", "waybar"], timeout=1,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass


def atomic_json(path, data):
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(json.dumps(data) + "\n")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class State:
    def __init__(self, runtime):
        self.runtime = runtime
        self.last_trigger = None
        self.previous = None

    def write(self, state, detail):
        data = {"state": state, "detail": detail, "backend": backend_for(self.runtime),
                "last_trigger": self.last_trigger, "pid": os.getpid()}
        if data != self.previous:
            atomic_json(self.runtime / "state.json", data)
            self.previous = data
            refresh_waybar()


# "he" and the name variants are observed Whisper renderings of "Hey Jarvis"
# (see transcripts.log); the name is required right after the greeting, so the
# loose greeting stays safe. Real names like "travis" trade a rare false trigger
# for recognising the accent they come from.
WAKE_GREETINGS = ("hey", "hay", "hi", "he")
WAKE_NAMES = ("jarvis", "jervis", "javis", "jaravis", "yavis",
              "travis", "chavis", "chavez", "chaves", "charis", "charvis", "jarves", "javez")


def matches_wake_phrase(text):
    """Match "Hey Jarvis": a greeting within the first four tokens directly followed by the name."""
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    for index, token in enumerate(tokens[:4]):
        if token in WAKE_GREETINGS and tokens[index + 1:index + 2] and tokens[index + 1] in WAKE_NAMES:
            return True
    return False


def session_live(runtime):
    if not (runtime / "session.sock").exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(0.2)
            connection.connect(str(runtime / "session.sock"))
        return True
    except OSError:
        return False


def dispatch_trigger(runtime, source="wake", debug=False):
    """Activate a live session or return a newly detached launcher process."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(2.0)
        try:
            connection.connect(str(runtime / "session.sock"))
        except OSError:
            pass
        else:
            connection.sendall(b"activate\n")
            response = connection.recv(1024)
            if response.strip() != b"ok":
                raise RuntimeError(f"Voice activation failed: {response.decode(errors='replace').strip()}")
            return None
    return spawn_launcher(["--backend", backend_for(runtime), "--source", source], debug)


def spawn_launcher(launcher_args, debug=False):
    """Start chatgpt_voice_launch.py detached with the hyprwhspr venv Python."""
    python = Path(os.environ.get("CHATGPT_WAKE_PYTHON")
                  or Path.home() / ".local/share/hyprwhspr/venv/bin/python")
    launcher = Path(__file__).with_name("chatgpt_voice_launch.py")
    if not python.is_file():
        raise RuntimeError(f"Missing hyprwhspr Python: {python}")
    if not launcher.is_file():
        raise RuntimeError(f"Missing voice launcher: {launcher}")
    command = [str(python), str(launcher), *launcher_args]
    if debug:
        command.append("--debug")
    return subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def spawn_prewarm(runtime, debug=False):
    """Load ChatGPT in the hidden window ahead of a wake word; None when prewarm does not apply."""
    if os.environ.get("CHATGPT_WAKE_PREWARM", "1") == "0" or backend_for(runtime) != "web":
        return None
    return spawn_launcher(["--backend", "web", "--source", "prewarm", "--prewarm"], debug)


def send_session_command(runtime, command):
    """Send one command to a live session; False when no session answers."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(2.0)
            connection.connect(str(runtime / "session.sock"))
            connection.sendall(command.encode() + b"\n")
            return connection.recv(1024).strip() == b"ok"
    except OSError:
        return False


def dictation_active():
    """Fail closed when the tray cannot answer within 0.6 seconds."""
    try:
        result = subprocess.run([TRAY_COMMAND, "status"], capture_output=True,
                                text=True, timeout=0.6, check=True)
        value = json.loads(result.stdout)["class"]
        if not isinstance(value, (str, list)):
            return True
        return value == "recording" or (isinstance(value, list) and "recording" in value)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        LOG.warning("Dictation status unavailable; skipping speech segment")
        return True


class EnergyVAD:
    """Emit the first 2.5 seconds once per utterance, after at least 0.3 seconds of speech."""
    def __init__(self):
        self.noise_floor = 0.001
        self.ambient = self.noise_floor
        self.reset()

    def reset(self):
        self.preroll = deque(maxlen=4)
        self.chunks = []
        self.samples = 0
        self.voiced = 0
        self.duration = 0
        self.silence = 0
        self.active = False
        self.reported = False

    def feed(self, audio):
        import numpy as np

        rms = float(np.sqrt(np.mean(audio * audio)))
        speech = rms > max(0.008, self.noise_floor * 3.0)
        self.ambient = self.ambient * 0.95 + rms * 0.05
        # Slow adaptation during speech preserves short utterances above the ambient level.
        weight = 0.001 if self.active or speech else 0.1
        self.noise_floor += weight * (rms - self.noise_floor)
        if not self.active:
            if not speech:
                self.preroll.append(audio)
                return None
            self.active = True
            self.chunks = list(self.preroll)
            self.samples = sum(len(chunk) for chunk in self.chunks)
        self.duration += len(audio)
        self.voiced += len(audio) if speech else 0
        self.silence = 0 if speech else self.silence + len(audio)
        if not self.reported:
            self.chunks.append(audio)
            self.samples += len(audio)
        ended = self.silence >= int(0.3 * SAMPLE_RATE)
        segment = None
        if not self.reported and (ended or self.samples >= int(2.5 * SAMPLE_RATE)):
            if self.voiced >= int(0.3 * SAMPLE_RATE):
                segment = np.concatenate(self.chunks)[:int(2.5 * SAMPLE_RATE)].astype(np.float32)
            self.reported = True
            self.chunks.clear()
        if self.duration >= 5 * SAMPLE_RATE:
            # A bounded segment lets steady startup noise become the new ambient level.
            self.noise_floor = self.ambient
            self.reset()
        elif ended:
            self.reset()
        return segment


@contextmanager
def quiet_native_output():
    # whisper.cpp writes directly to file descriptors, bypassing Python redirects.
    saved = [os.dup(1), os.dup(2)]
    try:
        with open(os.devnull, "w") as silent:
            os.dup2(silent.fileno(), 1)
            os.dup2(silent.fileno(), 2)
            yield
    finally:
        for descriptor, original in zip((1, 2), saved):
            os.dup2(original, descriptor)
            os.close(original)


def setup_logging(debug):
    state_home = Path(os.environ.get("XDG_STATE_HOME", str(Path.home() / ".local/state")))
    directory = state_home / "chatgpt-wake"
    directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(directory / "wake.log", maxBytes=1048576, backupCount=2)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.DEBUG if debug else logging.INFO)
    logging.getLogger("pywhispercpp").setLevel(logging.WARNING)
    TRANSCRIPTS.propagate = False
    if not transcript_logging_enabled():
        TRANSCRIPTS.disabled = True
        return
    transcripts = RotatingFileHandler(directory / "transcripts.log", maxBytes=10 * 1048576,
                                      backupCount=5, encoding="utf-8")
    transcripts.setFormatter(logging.Formatter("%(asctime)s\t%(message)s"))
    TRANSCRIPTS.addHandler(transcripts)
    TRANSCRIPTS.setLevel(logging.INFO)


class ListenerLoop:
    """Advance wake gates, session state, and launcher lifecycle without audio devices."""
    def __init__(self, state, vad, transcribe, *, session_live, dictation_active,
                 dispatch_trigger, paused, clock=time.monotonic,
                 prewarm=None, voice_active=lambda: False):
        self.state = state
        self.prewarm = prewarm
        self.voice_active = voice_active
        self.prewarm_proc = None
        self.prewarm_started = 0.0
        self.prewarm_at = 0.0
        self.prewarm_delay = PREWARM_MIN_DELAY
        self.vad = vad
        self.transcribe = transcribe
        self.session_live = session_live
        self.dictation_active = dictation_active
        self.dispatch_trigger = dispatch_trigger
        self.paused = paused
        self.clock = clock
        self.last_trigger = float("-inf")
        self.pending = None
        self.children = []
        self.pending_since = 0.0
        self.error_until = 0.0
        self.error_detail = ""
        self.audio_error = ""
        self.listening_detail = "Offline wake listener"
        self.live = False
        self.next_probe = 0.0

    def allows(self):
        return (not self.paused() and self.pending is None
                and self.clock() - self.last_trigger >= COOLDOWN)

    def error(self, detail):
        self.error_detail = detail
        self.error_until = self.clock() + 5
        LOG.error(detail)

    def step(self, audio=None, captured_at=None, overflow=False):
        now = self.clock()
        if now >= self.next_probe:
            self.live = self.session_live()
            self.next_probe = now + 0.5
        for child in self.children[:]:
            result = child.poll()
            if result is not None:
                self.children.remove(child)
                if child is self.pending:
                    if result != 0:
                        self.error(f"Voice launcher failed (exit {result})")
                    self.pending = None
        if self.pending is not None:
            if self.live:
                self.pending = None
            elif now - self.pending_since >= 35:
                self.error("Voice launcher startup timed out (35 s)")
                # The detached launcher can still exit later and must be reaped.
                self.pending = None
        self.step_prewarm(now)
        if self.live and self.voice_active():
            self.state.write("session", "ChatGPT voice chat running")
        elif self.paused():
            self.state.write("paused", "Wake listening paused · microphone stopped")
        elif self.audio_error:
            self.state.write("error", self.audio_error)
        elif self.pending is not None:
            self.state.write("loading", "Starting ChatGPT voice session (up to 35 s)")
        elif now < self.error_until:
            self.state.write("error", self.error_detail)
        elif self.live:
            self.state.write("listening", f"{self.listening_detail} · ChatGPT pre-loaded (hidden)")
        else:
            self.state.write("listening", self.listening_detail)
        if not self.allows() or self.audio_error:
            self.vad.reset()
            return
        if audio is None:
            return
        if overflow or now - captured_at > 0.5:
            self.vad.reset()
            return
        segment = self.vad.feed(audio)
        if segment is None or self.dictation_active() or not self.allows():
            return
        transcript = self.transcribe(segment)
        matched = matches_wake_phrase(transcript)
        if transcript.strip() and transcript_logging_enabled():
            TRANSCRIPTS.info("%s\t%s", "wake" if matched else "-", transcript.strip())
        if not matched or not self.allows() or self.dictation_active():
            return
        self.last_trigger = self.clock()
        self.state.last_trigger = datetime.now(timezone.utc).isoformat()
        LOG.info("Matched wake trigger: %s", transcript)
        try:
            self.pending = self.dispatch_trigger()
            self.pending_since = self.clock()
            if self.pending is not None:
                self.children.append(self.pending)
        except (OSError, RuntimeError) as exc:
            self.error(str(exc))
        self.vad.reset()


    def step_prewarm(self, now):
        """Keep a hidden ChatGPT window loaded, backing off when it keeps dying quickly."""
        if self.prewarm is None:
            return
        if self.prewarm_proc is not None:
            result = self.prewarm_proc.poll()
            if result is None:
                return
            self.prewarm_proc = None
            # A launcher that fails quickly (Chromium broken, profile locked) must not respawn
            # in a loop; exit 0 is a clean yield or a closed window and retries at the base delay.
            if result != 0 and now - self.prewarm_started < PREWARM_STABLE:
                self.prewarm_delay = min(self.prewarm_delay * 2, PREWARM_MAX_DELAY)
                LOG.warning("Prewarm launcher exited early (exit %s); retrying in %d s", result, self.prewarm_delay)
            else:
                self.prewarm_delay = PREWARM_MIN_DELAY
            self.prewarm_at = now + self.prewarm_delay
            return
        if self.live or self.pending is not None or now < self.prewarm_at:
            return
        try:
            self.prewarm_proc = self.prewarm()
        except (OSError, RuntimeError) as exc:
            self.prewarm_delay = min(self.prewarm_delay * 2, PREWARM_MAX_DELAY)
            LOG.error("Prewarm failed: %s; retrying in %d s", exc, self.prewarm_delay)
            self.prewarm_proc = None
            self.prewarm_at = now + self.prewarm_delay
            return
        self.prewarm_started = now
        if self.prewarm_proc is None:
            self.prewarm_at = now + PREWARM_MIN_DELAY


class Microphone:
    """Stop capture on pause; retry startup for 60 s and later failures three times."""
    def __init__(self, open_stream, portaudio_error, *, clock=time.monotonic):
        self.open_stream = open_stream
        self.portaudio_error = portaudio_error
        self.clock = clock
        self.stream = None
        self.paused = False
        self.last_audio = None
        self.ever_received = False
        self.startup_deadline = clock() + 60
        self.retry_at = 0.0
        self.failures = 0
        self.restarts = 0
        self.error = ""

    def close(self):
        if self.stream is not None:
            try:
                self.stream.close()
            finally:
                self.stream = None

    def failed(self, reason):
        self.close()
        self.last_audio = None
        self.failures += 1
        if self.ever_received:
            self.restarts += 1
            if self.restarts > 3:
                raise RuntimeError(f"{reason}; microphone restart limit reached")
        elif self.clock() >= self.startup_deadline:
            raise RuntimeError(f"{reason}; microphone startup retry limit reached (60 s)")
        delay = min(2 ** min(self.failures - 1, 3), 8)
        self.retry_at = self.clock() + delay
        if not self.ever_received:
            self.retry_at = min(self.retry_at, self.startup_deadline)
        self.error = f"{reason}; retrying microphone in {delay} s"
        LOG.warning(self.error)

    def sync(self, paused):
        now = self.clock()
        if paused:
            if not self.paused and self.stream is not None:
                try:
                    self.stream.stop()
                except self.portaudio_error:
                    self.close()
                LOG.info("Microphone stream stopped for pause (active=%s)",
                         self.stream.active if self.stream is not None else False)
            self.paused = True
            self.last_audio = None
            # A long user pause must not consume the startup retry budget.
            if not self.ever_received:
                self.startup_deadline = now + 60
            return False
        try:
            if self.paused and self.stream is not None:
                self.stream.start()
                self.last_audio = now
                LOG.info("Microphone stream restarted after pause")
            self.paused = False
            if self.stream is None:
                if now < self.retry_at:
                    return False
                self.stream = self.open_stream()
                self.stream.start()
                self.last_audio = now
                LOG.info("Microphone stream started")
            elif not self.stream.active:
                self.failed("Microphone stream became inactive")
                return False
        except self.portaudio_error as exc:
            self.failed(f"Microphone unavailable: {exc}")
            return False
        return True

    def received(self):
        self.last_audio = self.clock()
        self.ever_received = True
        self.failures = 0
        self.error = ""

    def check_watchdog(self):
        if self.last_audio is not None and self.clock() - self.last_audio > 3:
            self.failed("Microphone stopped producing audio (3 s timeout)")


def listen(runtime, state, args, stop):
    model_path = Path(args.model).expanduser()
    if not model_path.is_file():
        raise RuntimeError(f"Missing Whisper model: {model_path}")
    import numpy as np
    import sounddevice as sd
    from pywhispercpp.model import Model

    state.write("loading", f"Loading {model_path.name}")
    with quiet_native_output():
        model = Model(str(model_path), redirect_whispercpp_logs_to=None, language="en",
                      n_threads=3, single_segment=True, no_context=True,
                      print_realtime=False, print_progress=False, print_timestamps=False,
                      print_special=False)
    if stop.is_set():
        return
    LOG.info("Loaded %s", model_path)
    audio_queue = queue.Queue(maxsize=100)

    def capture(indata, frames, timing, status):
        try:
            audio_queue.put_nowait((time.monotonic(), indata[:, 0].copy(), bool(status)))
        except queue.Full:
            pass

    def transcribe(segment):
        with quiet_native_output():
            return " ".join(item.text for item in model.transcribe(np.ascontiguousarray(segment)))

    controller = ListenerLoop(
        state, EnergyVAD(), transcribe, session_live=lambda: session_live(runtime),
        dictation_active=dictation_active,
        dispatch_trigger=lambda: dispatch_trigger(runtime, debug=args.debug),
        paused=lambda: stop.is_set() or (runtime / "paused").exists(),
        prewarm=lambda: spawn_prewarm(runtime, args.debug),
        voice_active=lambda: (runtime / "voice.active").exists())
    controller.listening_detail = f"Offline wake listener · {model_path.name}"
    microphone = Microphone(lambda: sd.InputStream(
        samplerate=SAMPLE_RATE, channels=1, dtype="float32",
        blocksize=BLOCK_SIZE, callback=capture), sd.PortAudioError)
    try:
        while not stop.is_set():
            was_paused = microphone.paused
            previous_stream = microphone.stream
            ready = microphone.sync(controller.paused())
            if microphone.paused or was_paused or previous_stream is not microphone.stream:
                controller.vad.reset()
                while True:
                    try:
                        audio_queue.get_nowait()
                    except queue.Empty:
                        break
            controller.audio_error = microphone.error
            controller.step()
            if not ready:
                stop.wait(0.1)
                continue
            try:
                captured_at, audio, overflow = audio_queue.get(timeout=0.1)
            except queue.Empty:
                microphone.check_watchdog()
                continue
            microphone.received()
            controller.audio_error = ""
            controller.step(audio, captured_at, overflow)
    finally:
        microphone.close()
        for child in controller.children:
            child.poll()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("daemon", "activate", "toggle-voice", "stop-session"),
                        nargs="?", default="daemon")
    parser.add_argument("--model", default=os.environ.get("CHATGPT_WAKE_MODEL", str(Path.home() / ".local/share/pywhispercpp/models/ggml-large-v3-turbo.bin")))
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    runtime = runtime_dir()
    setup_logging(args.debug)
    if args.command == "stop-session":
        send_session_command(runtime, "stop")
        return 0
    if args.command == "toggle-voice":
        # Never fall through to activate when voice was running: a slow or stale end
        # would otherwise end the chat and immediately start a new one.
        if (runtime / "voice.active").exists():
            if not send_session_command(runtime, "end-voice"):
                LOG.warning("End voice was not acknowledged")
            refresh_waybar()
            return 0
        args.command = "activate"
    if args.command == "activate":
        try:
            dispatch_trigger(runtime, source="click", debug=args.debug)
            refresh_waybar()
            return 0
        except (OSError, RuntimeError) as exc:
            LOG.error("Manual activation failed: %s", exc)
            print(str(exc), file=sys.stderr)
            return 1
    with (runtime / "daemon.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        state = State(runtime)
        stop = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: stop.set())
        (runtime / "daemon.pid").write_text(str(os.getpid()) + "\n")
        try:
            state.write("loading", "Loading offline wake listener")
            listen(runtime, state, args, stop)
            return 0
        except Exception as exc:
            LOG.exception("Wake listener failed")
            state.write("error", str(exc))
            return 1
        finally:
            (runtime / "daemon.pid").unlink(missing_ok=True)
            if stop.is_set():
                (runtime / "state.json").unlink(missing_ok=True)
                # The hidden pre-warmed window exists only for the wake word; don't orphan it.
                send_session_command(runtime, "stop")
            refresh_waybar()


if __name__ == "__main__":
    raise SystemExit(main())
