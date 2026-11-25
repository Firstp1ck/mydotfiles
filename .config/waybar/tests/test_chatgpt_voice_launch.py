#!/usr/bin/env python3
"""Unit tests for chatgpt_voice_launch.py; no real browser, network or API calls."""

from __future__ import annotations

import base64
import contextlib
import importlib.util
import inspect
import io
import json
import logging
import os
from pathlib import Path
import signal
import sqlite3
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "chatgpt_voice_launch.py"
_spec = importlib.util.spec_from_file_location("chatgpt_voice_launch", SCRIPT)
launch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(launch)
# Expected warnings from failure-path tests would otherwise hit logging's stderr fallback.
launch.log.addHandler(logging.NullHandler())
launch.log.propagate = False


class TempDirCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="chatgpt-voice-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rt = self.root / "rt"
        self.rt.mkdir(mode=0o700)
        for name in ("notify", "refresh_waybar", "hypr_dispatch"):
            patcher = mock.patch.object(launch, name)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)


class FakeHandler:
    def __init__(self, activate_result=None, raises=None):
        self.activations = 0
        self.stops = 0
        self.activate_result = activate_result
        self.raises = raises

    def activate(self):
        self.activations += 1
        if self.raises:
            raise self.raises
        return self.activate_result

    def stop(self):
        self.stops += 1

    def end_voice(self):
        self.ends = getattr(self, "ends", 0) + 1
        return None


class BackendResolutionTests(TempDirCase):
    def test_flag_wins_over_backend_file(self):
        (self.rt / "backend").write_text("api\n")
        self.assertEqual(launch.resolve_backend("web", self.rt), "web")

    def test_backend_file_used_without_flag(self):
        (self.rt / "backend").write_text("api\n")
        self.assertEqual(launch.resolve_backend(None, self.rt), "api")

    def test_missing_or_invalid_file_means_web(self):
        self.assertEqual(launch.resolve_backend(None, self.rt), "web")
        (self.rt / "backend").write_text("telepathy")
        self.assertEqual(launch.resolve_backend(None, self.rt), "web")

    def _factories(self, choice, key=None, key_error=None):
        side_effect = key_error if key_error else (lambda *a, **k: key)
        with mock.patch.object(launch, "load_api_key", side_effect=side_effect):
            factories = launch.make_backend(choice, threading.Event(), False)
        return [type(factory()).__name__ for factory in factories]

    def test_auto_falls_back_to_api_only_with_key(self):
        self.assertEqual(self._factories("auto", key="sk-test"), ["WebBackend", "ApiBackend"])
        self.assertEqual(self._factories("auto", key=None), ["WebBackend"])

    def test_auto_with_unsafe_key_file_still_tries_web(self):
        names = self._factories("auto", key_error=launch.KeyFileError("too open"))
        self.assertEqual(names, ["WebBackend"])

    def test_api_requires_key(self):
        with self.assertRaises(LookupError):
            self._factories("api", key=None)
        with self.assertRaises(launch.KeyFileError):
            self._factories("api", key_error=launch.KeyFileError("too open"))
        self.assertEqual(self._factories("web"), ["WebBackend"])


class ApiKeyTests(TempDirCase):
    SECRET = "sk-test-secret-value"

    def _key_file(self, mode):
        path = self.root / "openai_api_key"
        path.write_text(self.SECRET + "\n")
        os.chmod(path, mode)
        return path

    def test_env_wins(self):
        path = self._key_file(0o644)
        self.assertEqual(launch.load_api_key({"OPENAI_API_KEY": "sk-env"}, path), "sk-env")

    def test_private_file_is_read(self):
        self.assertEqual(launch.load_api_key({}, self._key_file(0o600)), self.SECRET)

    def test_group_or_other_readable_file_is_refused(self):
        for mode in (0o640, 0o604, 0o660):
            with self.subTest(mode=oct(mode)):
                with self.assertRaises(launch.KeyFileError) as ctx:
                    launch.load_api_key({}, self._key_file(mode))
                self.assertNotIn(self.SECRET, str(ctx.exception))

    def test_symlink_is_refused(self):
        link = self.root / "link"
        link.symlink_to(self._key_file(0o600))
        with self.assertRaises(launch.KeyFileError):
            launch.load_api_key({}, link)

    def test_missing_file_means_no_key(self):
        self.assertIsNone(launch.load_api_key({}, self.root / "absent"))

    def test_redact(self):
        self.assertEqual(launch.redact(f"bad key {self.SECRET}", self.SECRET), "bad key ***")


class ControlServerTests(TempDirCase):
    def _server(self, handler):
        server = launch.ControlServer(self.rt, handler)
        server.start()
        self.addCleanup(server.close)
        return server

    def test_activate_and_stop_commands(self):
        handler = FakeHandler()
        server = self._server(handler)
        self.assertEqual(launch.send_command(server.sock_path, "activate"), "ok")
        self.assertEqual(launch.send_command(server.sock_path, "stop"), "ok")
        self.assertEqual((handler.activations, handler.stops), (1, 1))

    def test_errors_are_reported_and_server_keeps_serving(self):
        server = self._server(FakeHandler(raises=RuntimeError("boom")))
        self.assertEqual(launch.send_command(server.sock_path, "activate"), "err boom")
        self.assertTrue(launch.send_command(server.sock_path, "dance").startswith("err unknown command"))
        server.handler = FakeHandler(activate_result="session starting")
        self.assertEqual(launch.send_command(server.sock_path, "activate"), "err session starting")

    def test_files_exist_while_live_and_are_removed_on_close(self):
        server = self._server(FakeHandler())
        self.assertTrue(server.sock_path.exists())
        self.assertEqual(server.pid_path.read_text().strip(), str(os.getpid()))
        self.assertEqual(server.sock_path.stat().st_mode & 0o077, 0)
        server.close()
        self.assertFalse(server.sock_path.exists())
        self.assertFalse(server.pid_path.exists())
        self.assertIsNone(launch.send_command(server.sock_path, "activate"))

    def test_close_leaves_files_owned_by_another_session(self):
        server = self._server(FakeHandler())
        server.pid_path.write_text("999999\n")
        server.close()
        self.assertTrue(server.pid_path.exists())

    def test_stale_socket_file_is_replaced(self):
        (self.rt / "session.sock").write_text("stale")
        server = self._server(FakeHandler())
        self.assertEqual(launch.send_command(server.sock_path, "activate"), "ok")

    def test_liveness_probe_without_command_keeps_serving(self):
        server = self._server(FakeHandler())
        with launch.socket.socket(launch.socket.AF_UNIX, launch.socket.SOCK_STREAM) as probe:
            probe.connect(str(server.sock_path))
        self.assertEqual(launch.send_command(server.sock_path, "activate"), "ok")

    def test_delegate_without_backend_is_a_no_op(self):
        delegate = launch._Delegate(threading.Event())
        self.assertIsNone(delegate.activate())


class FakeBackend:
    name = "fake"

    def __init__(self, run_impl):
        self.run_impl = run_impl
        self.activations = 0
        self.stopped = threading.Event()

    def activate(self):
        self.activations += 1
        return None

    def stop(self):
        self.stopped.set()

    def run(self):
        return self.run_impl(self)


class RunSessionTests(TempDirCase):
    def setUp(self):
        super().setUp()
        saved = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
        self.addCleanup(lambda: [signal.signal(sig, h) for sig, h in saved.items()])
        self.sock = self.rt / "session.sock"
        self.pid = self.rt / "session.pid"

    def _run(self, *backends, choice="web"):
        factories = [lambda b=b: b for b in backends]
        return launch.run_session(choice, self.rt, False, lambda *_: factories)

    def _assert_cleaned(self):
        self.assertFalse(self.sock.exists())
        self.assertFalse(self.pid.exists())

    def test_live_session_gets_activate_and_no_new_backend(self):
        handler = FakeHandler()
        server = launch.ControlServer(self.rt, handler)
        server.start()
        self.addCleanup(server.close)
        factory = mock.Mock()
        self.assertEqual(launch.run_session("web", self.rt, False, factory), 0)
        self.assertEqual(handler.activations, 1)
        factory.assert_not_called()

    def test_socket_and_pid_live_during_run_and_removed_after(self):
        seen = {}

        def run(backend):
            seen["sock"] = self.sock.exists()
            seen["pid"] = self.pid.read_text().strip()
            seen["reply"] = launch.send_command(self.sock, "activate")
            return 0

        backend = FakeBackend(run)
        self.assertEqual(self._run(backend), 0)
        self.assertEqual(seen, {"sock": True, "pid": str(os.getpid()), "reply": "ok"})
        self.assertEqual(backend.activations, 1)
        self._assert_cleaned()

    def test_stop_command_reaches_backend(self):
        def run(backend):
            self.assertEqual(launch.send_command(self.sock, "stop"), "ok")
            self.assertTrue(backend.stopped.wait(2))
            return 0

        self.assertEqual(self._run(FakeBackend(run)), 0)
        self._assert_cleaned()

    def test_sigterm_stops_backend_and_cleans_up(self):
        def run(backend):
            os.kill(os.getpid(), signal.SIGTERM)
            self.assertTrue(backend.stopped.wait(2))
            return 0

        self.assertEqual(self._run(FakeBackend(run)), 0)
        self._assert_cleaned()

    def test_crash_still_cleans_up(self):
        def run(backend):
            raise RuntimeError("crash")

        with self.assertRaises(RuntimeError):
            self._run(FakeBackend(run))
        self._assert_cleaned()

    def test_auto_falls_back_when_web_cannot_start(self):
        def fail(backend):
            raise launch.WebStartError("chromium not found")

        api = FakeBackend(lambda b: 0)
        self.assertEqual(self._run(FakeBackend(fail), api, choice="auto"), 0)
        self.assertTrue(any("Using the API" in str(c) for c in self.notify.call_args_list))
        self._assert_cleaned()

    def test_web_start_failure_without_fallback_exits_nonzero(self):
        def fail(backend):
            raise launch.WebStartError("chromium not found")

        self.assertEqual(self._run(FakeBackend(fail)), 1)
        self._assert_cleaned()

    def test_missing_key_exits_nonzero_without_socket(self):
        def factories(*_):
            raise LookupError("no API key")

        self.assertEqual(launch.run_session("api", self.rt, False, factories), 2)
        self._assert_cleaned()

    def test_concurrent_launcher_forwards_to_lock_holder(self):
        lock_fd = launch.acquire_startup_lock(self.rt)
        self.addCleanup(os.close, lock_fd)
        self.assertIsNone(launch.acquire_startup_lock(self.rt))
        handler = FakeHandler()
        server = launch.ControlServer(self.rt, handler)
        threading.Timer(0.3, server.start).start()
        self.addCleanup(server.close)
        self.assertEqual(launch.run_session("web", self.rt, False, mock.Mock()), 0)
        self.assertEqual(handler.activations, 1)


class CdpFramingTests(unittest.TestCase):
    def test_encode_is_nul_terminated_json(self):
        data = launch.encode_cdp({"id": 1, "method": "Browser.getVersion", "params": {}})
        self.assertTrue(data.endswith(b"\0"))
        self.assertEqual(json.loads(data[:-1]), {"id": 1, "method": "Browser.getVersion", "params": {}})

    def test_decoder_handles_split_batched_empty_and_bad_frames(self):
        decoder = launch.CdpDecoder()
        stream = launch.encode_cdp({"id": 1}) + b"\0" + b"{not json\0" + launch.encode_cdp({"id": 2})
        messages = []
        for i in range(0, len(stream), 3):
            messages.extend(decoder.feed(stream[i:i + 3]))
        self.assertEqual(messages, [{"id": 1}, {"id": 2}])
        self.assertEqual(decoder.feed(b'{"id": 3'), [])
        self.assertEqual(decoder.feed(b"}\0"), [{"id": 3}])


class CdpPipeTests(unittest.TestCase):
    """Drives CdpPipe against an in-process fake browser on real pipes."""

    def setUp(self):
        cmd_r, cmd_w = os.pipe()
        reply_r, self.reply_w = os.pipe()
        self.cmd_r = cmd_r
        self.cdp = launch.CdpPipe(cmd_w, reply_r)
        self.addCleanup(self.cdp.close)
        self.addCleanup(lambda: [os.close(fd) for fd in (cmd_r, self.reply_w) if _fd_open(fd)])

    def _serve(self, respond):
        def loop():
            decoder = launch.CdpDecoder()
            while True:
                data = os.read(self.cmd_r, 65536)
                if not data:
                    return
                for msg in decoder.feed(data):
                    reply = respond(msg)
                    if reply is None:
                        os.close(self.reply_w)
                        return
                    os.write(self.reply_w, launch.encode_cdp(reply))
        threading.Thread(target=loop, daemon=True).start()

    def test_result_error_and_session_id(self):
        seen = []

        def respond(msg):
            seen.append(msg)
            if msg["method"] == "Bad.method":
                return {"id": msg["id"], "error": {"message": "nope"}}
            return {"id": msg["id"], "result": {"echo": msg["method"]}}

        self._serve(respond)
        self.assertEqual(self.cdp.call("Browser.getVersion"), {"echo": "Browser.getVersion"})
        self.cdp.call("Runtime.evaluate", {"expression": "1"}, session_id="S1")
        with self.assertRaisesRegex(launch.CdpError, "nope"):
            self.cdp.call("Bad.method")
        self.assertEqual(seen[1]["sessionId"], "S1")
        self.assertNotIn("sessionId", seen[0])

    def test_timeout_and_eof(self):
        self._serve(lambda msg: {"id": -1} if msg["method"] == "Slow" else None)
        with self.assertRaisesRegex(launch.CdpError, "timed out"):
            self.cdp.call("Slow", timeout=0.2)
        with self.assertRaisesRegex(launch.CdpError, "closed"):
            self.cdp.call("Close.me", timeout=2)


def _fd_open(fd):
    try:
        os.fstat(fd)
    except OSError:
        return False
    return True


FAKE_BROWSER = """#!{python}
import json, os, sys
open(os.environ["ARGS_OUT"], "w").write(json.dumps(sys.argv[1:]))
buf = b""
while True:
    data = os.read(3, 65536)
    if not data:
        break
    buf += data
    while b"\\0" in buf:
        frame, buf = buf.split(b"\\0", 1)
        msg = json.loads(frame)
        os.write(4, json.dumps({{"id": msg["id"], "result": {{"product": "Fake/1"}}}}).encode() + b"\\0")
        if msg["method"] == "Browser.close":
            sys.exit(0)
"""


class UiLanguageTests(unittest.TestCase):
    def test_unset_or_blank_language_passes_no_lang_flag(self):
        self.assertEqual(launch.ui_language_args({}), [])
        self.assertEqual(launch.ui_language_args({launch.UI_LANGUAGE_ENV: "  "}), [])

    def test_configured_language_becomes_lang_flag(self):
        self.assertEqual(launch.ui_language_args({launch.UI_LANGUAGE_ENV: "xx-YY"}), ["--lang=xx-YY"])


class SpawnChromiumTests(TempDirCase):
    def test_cdp_runs_over_fds_3_and_4(self):
        fake = self.root / "fake-chromium"
        fake.write_text(FAKE_BROWSER.format(python=sys.executable))
        fake.chmod(0o700)
        args_out = self.root / "args.json"
        profile = self.root / "profile"
        with mock.patch.dict(os.environ, {"ARGS_OUT": str(args_out)}):
            proc, cdp = launch.spawn_chromium(str(fake), profile, debug=False)
        try:
            self.assertEqual(cdp.call("Browser.getVersion", timeout=10), {"product": "Fake/1"})
            cdp.call("Browser.close", timeout=10)
            self.assertEqual(proc.wait(timeout=10), 0)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            cdp.close()
        args = json.loads(args_out.read_text())
        self.assertIn("--remote-debugging-pipe", args)
        self.assertIn(f"--class={launch.APP_CLASS}", args)
        self.assertIn(f"--user-data-dir={profile}", args)
        self.assertIn(f"--app={launch.CHATGPT_URL}", args)
        self.assertEqual([a for a in args if a.startswith("--lang=")], launch.ui_language_args())
        self.assertFalse(any("fake-ui" in a or "remote-debugging-port" in a for a in args))
        self.assertEqual(profile.stat().st_mode & 0o777, 0o700)


class FakeCdp:
    def __init__(self, states=(), evaluate_errors=0):
        self.calls = []
        self.states = list(states)
        self.evaluate_errors = evaluate_errors

    def call(self, method, params=None, session_id=None, timeout=10.0):
        self.calls.append((method, params, session_id))
        if method == "Runtime.evaluate" and self.evaluate_errors:
            self.evaluate_errors -= 1
            raise launch.CdpError("Runtime.evaluate: Cannot find default execution context")
        if method == "Browser.getVersion":
            return {"product": "Chrome/156"}
        if method == "Target.getTargets":
            return {"targetInfos": [{"type": "browser", "targetId": "B"},
                                    {"type": "page", "targetId": "P", "url": "https://chatgpt.com/"}]}
        if method == "Target.attachToTarget":
            return {"sessionId": "SESSION"}
        if method == "Runtime.evaluate":
            state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
            return {"result": {"type": "object", "value": state}}
        return {}

    def close(self):
        pass


class SlowCdp(FakeCdp):
    def call(self, method, params=None, session_id=None, timeout=10.0):
        if method == "Runtime.evaluate":
            time.sleep(1.5)
        return super().call(method, params, session_id, timeout)


class FakeProc:
    pid = 4242

    def __init__(self):
        self.returncode = None

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.returncode = 0
        return 0

    terminate = kill = lambda self: None


@unittest.skipUnless(shutil.which("node"), "Node is needed to execute the page script")
class VoicePageScriptTests(unittest.TestCase):
    def evaluate(self, script, buttons):
        fixture = """
const buttons = %s;
const clicked = [];
const elements = buttons.map(button => ({
  offsetWidth: button.hidden ? 0 : 10, offsetHeight: 0,
  getClientRects: () => button.hidden ? [] : [{}],
  disabled: !!button.disabled, title: '', textContent: '',
  getAttribute: () => null, visibility: button.visibility || 'visible',
  selector: button.selector, click: () => clicked.push(button.id),
}));
globalThis.location = {hostname: 'chatgpt.com'};
globalThis.getComputedStyle = el => ({visibility: el.visibility});
globalThis.document = {
  body: {}, title: 'ChatGPT',
  querySelector: selector => elements.find(el => el.selector === selector) || null,
  querySelectorAll: selector => elements.filter(el => el.selector === selector),
};
const result = eval(%s);
process.stdout.write(JSON.stringify({result, clicked}));
""" % (json.dumps(buttons), json.dumps(script))
        result = subprocess.run(["node", "-e", fixture], capture_output=True,
                                text=True, check=True, timeout=5)
        return json.loads(result.stdout)

    def test_ending_voice_ignores_retained_hidden_end_controls(self):
        for visibility in ({"hidden": True}, {"visibility": "hidden"}):
            with self.subTest(visibility=visibility):
                buttons = [
                    {"id": "ended", "selector": launch.VOICE_ACTIVE_SELECTORS[0], **visibility},
                    {"id": "start", "selector": launch.VOICE_BUTTON_SELECTORS[0]},
                ]
                result = self.evaluate(launch.voice_click_script(click=False), buttons)
                self.assertEqual(result["result"]["state"], "ready")
                self.assertEqual(result["clicked"], [])

    def test_visible_end_control_after_hidden_duplicate_still_means_active(self):
        selector = launch.VOICE_ACTIVE_SELECTORS[0]
        result = self.evaluate(launch.voice_click_script(click=False), [
            {"id": "hidden", "selector": selector, "hidden": True},
            {"id": "live", "selector": selector},
        ])
        self.assertEqual(result["result"]["state"], "active")
        self.assertEqual(result["clicked"], [])

    def test_end_action_skips_hidden_and_disabled_duplicates(self):
        selector = launch.VOICE_ACTIVE_SELECTORS[0]
        buttons = [
            {"id": "hidden", "selector": selector, "hidden": True},
            {"id": "invisible", "selector": selector, "visibility": "hidden"},
            {"id": "disabled", "selector": selector, "disabled": True},
        ]
        self.assertEqual(self.evaluate(launch.voice_end_script(), buttons),
                         {"result": False, "clicked": []})
        buttons.append({"id": "live", "selector": selector})
        self.assertEqual(self.evaluate(launch.voice_end_script(), buttons),
                         {"result": True, "clicked": ["live"]})


class WebBackendTests(TempDirCase):
    def _backend(self, cdp):
        stop = threading.Event()
        backend = launch.WebBackend(stop, binary="sh", profile=self.root / "p",
                                    spawn=lambda *a: (FakeProc(), cdp))
        return backend

    def test_mic_granted_only_to_chatgpt_at_click_time_and_attaches_flat(self):
        cdp = FakeCdp([{"state": "clicked"}])
        backend = self._backend(cdp)
        backend.start()
        self.assertNotIn("Browser.grantPermissions", [m for m, _, _ in cdp.calls])
        attach = next(p for m, p, _ in cdp.calls if m == "Target.attachToTarget")
        self.assertEqual(attach, {"targetId": "P", "flatten": True})
        self.assertEqual(backend.click_voice(), "clicked")
        grant = next(p for m, p, _ in cdp.calls if m == "Browser.grantPermissions")
        self.assertEqual(grant, {"origin": "https://chatgpt.com", "permissions": ["audioCapture"]})
        evaluate = [c for c in cdp.calls if c[0] == "Runtime.evaluate"][-1]
        self.assertEqual(evaluate[2], "SESSION")
        self.assertTrue(evaluate[1]["userGesture"])

    def test_missing_binary_is_start_error(self):
        backend = launch.WebBackend(threading.Event(), binary="definitely-not-chromium-xyz")
        with self.assertRaisesRegex(launch.WebStartError, "not found"):
            backend.start()

    def test_login_page_notifies(self):
        backend = self._backend(FakeCdp([{"state": "loading"}, {"state": "login", "where": "auth.openai.com"}]))
        backend.start()
        with mock.patch.object(launch, "VOICE_POLL_INTERVAL_S", 0.01):
            self.assertEqual(backend.click_voice(), "login")
        self.assertIn("chatgpt_wake.sh login", str(self.notify.call_args))

    def test_missing_button_notifies_manual_click(self):
        backend = self._backend(FakeCdp([{"state": "missing"}]))
        backend.start()
        with mock.patch.multiple(launch, VOICE_POLL_INTERVAL_S=0.01, VOICE_BUTTON_TIMEOUT_S=0.05):
            self.assertEqual(backend.click_voice(), "missing")
        self.assertIn("Click Voice manually", str(self.notify.call_args))

    def test_activate_clicks_without_showing_hidden_window(self):
        cdp = FakeCdp([{"state": "active", "selector": "x"}])
        backend = self._backend(cdp)
        backend.start()
        self.assertIsNone(backend.activate())
        self.assertTrue(_wait_until(lambda: any(c[0] == "Runtime.evaluate" for c in cdp.calls)))
        self.hypr_dispatch.assert_not_called()

    def test_transient_cdp_error_is_retried_until_click(self):
        cdp = FakeCdp([{"state": "clicked", "selector": "x"}], evaluate_errors=2)
        backend = self._backend(cdp)
        backend.start()
        with mock.patch.object(launch, "VOICE_POLL_INTERVAL_S", 0.01):
            self.assertEqual(backend.click_voice(), "clicked")
        self.assertEqual(sum(c[0] == "Runtime.evaluate" for c in cdp.calls), 3)
        self.notify.assert_not_called()

    def test_persistent_cdp_error_notifies_manual_click(self):
        backend = self._backend(FakeCdp([{"state": "clicked"}], evaluate_errors=10**6))
        backend.start()
        with mock.patch.multiple(launch, VOICE_POLL_INTERVAL_S=0.01, PAGE_LOAD_TIMEOUT_S=0.05):
            self.assertEqual(backend.click_voice(), "error")
        self.assertIn("Click Voice manually", str(self.notify.call_args))

    def test_activate_before_start_is_a_no_op(self):
        backend = self._backend(FakeCdp([{"state": "clicked"}]))
        self.assertIsNone(backend.activate())
        with self.assertRaisesRegex(launch.CdpError, "not attached"):
            backend._evaluate_click()
        self.assertEqual(backend.click_voice(), "loading")
        self.hypr_dispatch.assert_not_called()
        self.notify.assert_not_called()

    def test_closed_browser_ends_click_loop_without_notification(self):
        backend = self._backend(FakeCdp([{"state": "missing"}]))
        backend.start()
        backend.proc.returncode = 0
        self.assertEqual(backend.click_voice(), "loading")
        self.notify.assert_not_called()

    def test_control_reply_does_not_wait_for_slow_click(self):
        backend = self._backend(SlowCdp([{"state": "active"}]))
        backend.start()
        server = launch.ControlServer(self.rt, backend)
        server.start()
        self.addCleanup(server.close)
        started = time.monotonic()
        self.assertEqual(launch.send_command(server.sock_path, "activate", timeout=1.0), "ok")
        self.assertLess(time.monotonic() - started, 0.5)

    def test_click_script_lists_selectors_and_excludes_dictation(self):
        script = launch.voice_click_script()
        self.assertIn(json.dumps(launch.VOICE_BUTTON_SELECTORS), script)
        exclude = f"(?i){launch.VOICE_BUTTON_EXCLUDE_PATTERN}"
        for label in ("Dictate button", "Diktat starten", "End voice mode", "Sprachmodus beenden"):
            self.assertRegex(label, exclude)
        for label in ("Start voice mode", "Sprachmodus starten", "composer-speech-button"):
            self.assertNotRegex(label, exclude)

    @unittest.skipUnless(shutil.which("node"), "Node is needed to execute the page script")
    def test_page_script_distinguishes_verification_from_a_ready_composer(self):
        fixture = """
const script = %s;
const cases = [
  {title: 'Nur einen Moment…', challenge: false, ready: false},
  {title: 'Just a moment...', challenge: false, ready: false},
  {title: 'ChatGPT', challenge: true, ready: false},
  {title: 'ChatGPT', challenge: true, ready: true},
  {title: 'ChatGPT', challenge: false, ready: false},
];
globalThis.location = {hostname: 'chatgpt.com'};
globalThis.getComputedStyle = () => ({visibility: 'visible'});
const el = {offsetWidth: 10, getAttribute: () => null, textContent: '', title: ''};
const results = cases.map(test => {
  globalThis.document = {
    body: {}, title: test.title,
    querySelector: () => null,
    querySelectorAll: selector => {
      if (selector === 'button[data-testid="composer-speech-button"]' && test.ready) return [el];
      if (selector.includes('#challenge-running') && test.challenge) return [el];
      return [];
    }
  };
  return eval(script).state;
});
process.stdout.write(JSON.stringify(results));
""" % json.dumps(launch.voice_click_script(click=False))
        result = subprocess.run(["node", "-e", fixture], capture_output=True, text=True,
                                check=True, timeout=5)
        self.assertEqual(json.loads(result.stdout),
                         ["challenge", "challenge", "challenge", "ready", "missing"])

    def test_challenge_reports_recovery_once_and_clears_after_page_recovers(self):
        cdp = FakeCdp([{"state": "challenge"}, {"state": "challenge"}, {"state": "ready"}])
        backend = launch.WebBackend(threading.Event(), binary=sys.executable,
                                    spawn=lambda *a: (FakeProc(), cdp), prewarm=True,
                                    voice_flag=self.rt / launch.VOICE_FLAG)
        backend.start()
        marker = self.rt / launch.WEB_VERIFICATION_FLAG
        self.assertEqual(backend.click_voice(click=False), "challenge")
        self.assertTrue(marker.exists())
        backend._poll_voice_state()
        self.notify.assert_called_once()
        self.assertIn("chatgpt_wake.sh login", self.notify.call_args.args[1])
        backend._poll_voice_state()
        self.assertFalse(marker.exists())

    def test_challenge_after_ready_revokes_mic_and_cleans_up_on_shutdown(self):
        cdp = FakeCdp([{"state": "active"}, {"state": "challenge"}])
        backend = launch.WebBackend(threading.Event(), binary=sys.executable,
                                    spawn=lambda *a: (FakeProc(), cdp),
                                    voice_flag=self.rt / launch.VOICE_FLAG)
        backend.start()
        backend._grant_mic()
        backend._poll_voice_state()
        self.assertTrue(backend.voice_flag.exists())
        backend._poll_voice_state()
        self.assertFalse(backend.voice_flag.exists())
        self.assertTrue((self.rt / launch.WEB_VERIFICATION_FLAG).exists())
        self.assertFalse(backend._mic_granted)
        backend.shutdown_browser()
        self.assertFalse((self.rt / launch.WEB_VERIFICATION_FLAG).exists())


class AutoVerifyTests(TempDirCase):
    def _cookie_db(self, created_unix):
        db = self.root / "profile" / "Default" / "Cookies"
        db.parent.mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(db)) as conn:
            conn.execute("CREATE TABLE cookies (host_key TEXT, name TEXT, creation_utc INTEGER)")
            conn.execute("INSERT INTO cookies VALUES ('.chatgpt.com', 'cf_clearance', ?)",
                         (int((created_unix + launch.CHROMIUM_EPOCH_OFFSET_S) * 1_000_000),))
            conn.commit()

    def test_challenge_hands_off_instead_of_asking_for_manual_login(self):
        stop = threading.Event()
        cdp = FakeCdp([{"state": "challenge"}])
        backend = launch.WebBackend(stop, binary=sys.executable, spawn=lambda *a: (FakeProc(), cdp),
                                    prewarm=True, voice_flag=self.rt / launch.VOICE_FLAG, auto_verify=True)
        backend.start()
        self.assertEqual(backend.click_voice(click=False), "challenge")
        self.assertTrue(backend.verification_handoff)
        self.assertTrue(stop.is_set())
        self.notify.assert_not_called()

    def test_handoff_runs_verification_window_while_holding_the_lock(self):
        backend = FakeBackend(lambda b: 0)
        backend.verification_handoff = True
        seen = {}

        def fake_verify(rt_dir, stop_event):
            seen["lock_free"] = launch.acquire_startup_lock(rt_dir) is not None
            return True

        with mock.patch.object(launch, "run_auto_verify", side_effect=fake_verify) as verify:
            self.assertEqual(launch.run_session("web", self.rt, False, lambda *_: [lambda: backend]), 0)
        verify.assert_called_once()
        self.assertEqual(seen, {"lock_free": False})

    def test_window_closes_itself_once_the_challenge_passes(self):
        proc = FakeProc()
        proc.terminate = mock.Mock()
        titles = iter(["Just a moment... - Chromium", "ChatGPT - Chromium"])
        with mock.patch.object(launch.shutil, "which", return_value="/usr/bin/chromium"), \
                mock.patch.object(launch.subprocess, "Popen", return_value=proc) as popen, \
                mock.patch.object(launch, "verify_window_title", side_effect=lambda: next(titles)), \
                mock.patch.object(launch, "AUTO_VERIFY_POLL_S", 0), \
                mock.patch.object(launch, "AUTO_VERIFY_SETTLE_S", 0):
            self.assertTrue(launch.run_auto_verify(self.rt, threading.Event(), profile=self.root / "profile"))
        argv = popen.call_args.args[0]
        self.assertIn(f"--class={launch.VERIFY_CLASS}", argv)
        self.assertNotIn("--remote-debugging-pipe", argv)
        proc.terminate.assert_called_once()
        self.assertFalse((self.rt / launch.LOGIN_MARKER).exists())
        self.assertTrue((self.rt / launch.AUTO_VERIFY_STAMP).exists())

    def test_user_closing_the_window_first_is_not_a_pass(self):
        proc = FakeProc()
        proc.returncode = 0
        with mock.patch.object(launch.shutil, "which", return_value="/usr/bin/chromium"), \
                mock.patch.object(launch.subprocess, "Popen", return_value=proc), \
                mock.patch.object(launch, "verify_window_title", return_value=None):
            self.assertFalse(launch.run_auto_verify(self.rt, threading.Event(), profile=self.root / "profile"))

    def test_challenge_passed_only_for_the_chatgpt_page(self):
        self.assertTrue(launch.challenge_passed("ChatGPT - Chromium"))
        for title in (None, "", "chatgpt.com", "Just a moment... ChatGPT", "Nur einen Moment…"):
            self.assertFalse(launch.challenge_passed(title), title)

    def test_clearance_refreshed_compares_creation_time(self):
        self._cookie_db(1_000.0)
        self.assertTrue(launch.clearance_refreshed(self.root / "profile", 900.0))
        self.assertFalse(launch.clearance_refreshed(self.root / "profile", 1_100.0))
        self.assertFalse(launch.clearance_refreshed(self.root / "missing", 0.0))

    def test_cooldown_and_opt_out(self):
        with mock.patch.dict(os.environ, {"CHATGPT_VOICE_AUTO_VERIFY": "1"}):
            self.assertTrue(launch.auto_verify_allowed(self.rt))
            (self.rt / launch.AUTO_VERIFY_STAMP).touch()
            self.assertFalse(launch.auto_verify_allowed(self.rt))
            old = time.time() - launch.AUTO_VERIFY_COOLDOWN_S - 1
            os.utime(self.rt / launch.AUTO_VERIFY_STAMP, (old, old))
            self.assertTrue(launch.auto_verify_allowed(self.rt))
        with mock.patch.dict(os.environ, {"CHATGPT_VOICE_AUTO_VERIFY": "0"}):
            self.assertFalse(launch.auto_verify_allowed(self.rt))


def _wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


class HyprDispatchTests(unittest.TestCase):
    def _run(self, *outputs):
        results = [SimpleNamespace(returncode=0, stdout=out, stderr="") for out in outputs]
        with mock.patch.object(launch.subprocess, "run", side_effect=results) as run:
            return launch.toggle_hidden_window(), run.call_count

    def test_invalid_dispatcher_output_counts_as_failure(self):
        results = [SimpleNamespace(returncode=0, stdout="Invalid dispatcher", stderr=""),
                   SimpleNamespace(returncode=0, stdout="ok", stderr="")]
        with mock.patch.object(launch.subprocess, "run", side_effect=results) as run:
            self.assertTrue(launch.toggle_hidden_window())
        self.assertEqual(run.call_count, 2)

    def test_toggle_uses_lua_special_workspace_dispatch(self):
        with mock.patch.object(launch.subprocess, "run",
                               return_value=SimpleNamespace(returncode=0, stdout="ok", stderr="")) as run:
            self.assertTrue(launch.toggle_hidden_window())
        self.assertEqual(run.call_args.args[0],
                         ["hyprctl", "dispatch", 'hl.dsp.workspace.toggle_special("chatgpt")'])

    def test_warning_or_error_output_is_failure_despite_exit_zero(self):
        self.assertEqual(self._run("warning: unknown dispatcher", "error: no such window"), (False, 2))

    def test_falls_back_to_classic_syntax(self):
        self.assertEqual(self._run("warning: invalid lua expression", "ok"), (True, 2))
        self.assertEqual(self._run("ok"), (True, 1))


class LoggingAndUmaskTests(unittest.TestCase):
    def setUp(self):
        saved = (list(launch.log.handlers), launch.log.level)

        def restore():
            for handler in launch.log.handlers:
                if handler not in saved[0]:
                    handler.close()
            launch.log.handlers[:] = saved[0]
            launch.log.setLevel(saved[1])

        self.addCleanup(restore)

    def test_debug_logs_to_file_and_stderr(self):
        stderr = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_STATE_HOME": tmp}), \
             mock.patch.object(sys, "stderr", stderr):
            launch.setup_logging(True)
            launch.log.debug("debug-marker")
            for handler in launch.log.handlers:
                handler.flush()
            self.assertIn("debug-marker", (Path(tmp) / "chatgpt-wake" / "launcher.log").read_text())
        self.assertIn("debug-marker", stderr.getvalue())

    def test_main_sets_private_umask_before_creating_files(self):
        order = mock.Mock()
        order.umask.return_value = 0o022
        order.runtime_dir.side_effect = RuntimeError("stop here")
        with mock.patch.object(launch.os, "umask", order.umask), \
             mock.patch.multiple(launch, setup_logging=order.setup_logging,
                                 runtime_dir=order.runtime_dir, notify=mock.Mock()):
            self.assertEqual(launch.main([]), 1)
        self.assertEqual(order.mock_calls[0], mock.call.umask(0o077))
        self.assertEqual(order.mock_calls[1][0], "setup_logging")


class PlaybackGateTests(unittest.TestCase):
    def test_mic_muted_while_playing_and_for_tail(self):
        now = [100.0]
        playback = launch.Playback(tail_s=0.4, clock=lambda: now[0])
        self.assertFalse(playback.mic_muted())
        playback.push(b"\x01\x00" * 10)
        self.assertTrue(playback.mic_muted())
        self.assertEqual(playback.pull(8), b"\x01\x00" * 4)
        self.assertEqual(playback.pull(40), b"\x01\x00" * 6 + b"\0" * 28)
        self.assertTrue(playback.mic_muted())
        now[0] += 0.5
        self.assertFalse(playback.mic_muted())
        playback.responding = True
        self.assertTrue(playback.mic_muted())


class FakeConn:
    def __init__(self, events, block_after_events=False):
        self.events = events
        self.block_after_events = block_after_events
        self.session = SimpleNamespace(update=mock.Mock())
        self.input_audio_buffer = SimpleNamespace(append=mock.Mock())
        self.closed = threading.Event()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def __iter__(self):
        yield from self.events
        # A live socket keeps yielding nothing until it is closed.
        if self.block_after_events:
            self.closed.wait(5)

    def close(self):
        self.closed.set()


class ApiBackendTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(launch, "notify")
        self.notify = patcher.start()
        self.addCleanup(patcher.stop)

    def _modules(self, events, block_after_events=False):
        conn = FakeConn(events, block_after_events)
        client = mock.Mock()
        client.realtime.connect.return_value = conn
        openai_module = SimpleNamespace(OpenAI=mock.Mock(return_value=client))
        stream = mock.MagicMock()
        sd = SimpleNamespace(RawInputStream=mock.Mock(return_value=stream),
                             RawOutputStream=mock.Mock(return_value=stream))
        return openai_module, sd, client, conn

    def test_session_config_and_events(self):
        events = [SimpleNamespace(type="session.updated"),
                  SimpleNamespace(type="response.created"),
                  SimpleNamespace(type="response.output_audio.delta", delta=base64.b64encode(b"\1\0").decode())]
        openai_module, sd, client, conn = self._modules(events)
        with mock.patch.dict(os.environ, {"CHATGPT_VOICE_MODEL": "gpt-realtime-test"}):
            backend = launch.ApiBackend("sk-test", threading.Event(), openai_module, sd)
        self.assertEqual(backend.run(), 0)
        client.realtime.connect.assert_called_once_with(model="gpt-realtime-test", max_retries=0)
        config = conn.session.update.call_args.kwargs["session"]
        self.assertEqual(config["audio"]["input"]["format"], {"type": "audio/pcm", "rate": 24000})
        self.assertEqual(config["audio"]["input"]["turn_detection"]["type"], "server_vad")
        self.assertEqual(sd.RawInputStream.call_args.kwargs["samplerate"], 24000)
        self.assertTrue(backend.playback.mic_muted())

    def test_error_before_ready_fails_without_leaking_key(self):
        error = SimpleNamespace(type="error", error=SimpleNamespace(message="invalid key sk-test"))
        openai_module, sd, _, _ = self._modules([error])
        backend = launch.ApiBackend("sk-test", threading.Event(), openai_module, sd)
        self.assertEqual(backend.run(), 1)
        self.assertNotIn("sk-test", str(self.notify.call_args_list))

    def test_end_reasons(self):
        stop = threading.Event()
        with mock.patch.dict(os.environ, {"CHATGPT_VOICE_IDLE_TIMEOUT": "60", "CHATGPT_VOICE_MAX_SESSION": "600"}):
            backend = launch.ApiBackend("sk", stop)
        now = time.monotonic()
        self.assertIsNone(backend.end_reason(now, now))
        self.assertEqual(backend.end_reason(now + 61, now), "idle")
        backend.playback.responding = True
        self.assertIsNone(backend.end_reason(now + 61, now))
        self.assertEqual(backend.end_reason(now + 601, now), "max duration reached")
        stop.set()
        self.assertEqual(backend.end_reason(now, now), "stopped")

    def test_long_utterance_is_not_idle(self):
        with mock.patch.dict(os.environ, {"CHATGPT_VOICE_IDLE_TIMEOUT": "60", "CHATGPT_VOICE_MAX_SESSION": "600"}):
            backend = launch.ApiBackend("sk", threading.Event())
        backend.handle_event(SimpleNamespace(type="input_audio_buffer.speech_started"))
        started = backend._last_activity
        self.assertIsNone(backend.end_reason(started + 120, started))
        self.assertEqual(backend.end_reason(started + 601, started), "max duration reached")
        backend.handle_event(SimpleNamespace(type="input_audio_buffer.speech_stopped"))
        stopped = backend._last_activity
        self.assertIsNone(backend.end_reason(stopped + 30, started))
        self.assertEqual(backend.end_reason(stopped + 61, stopped), "idle")

    def test_audio_send_failure_ends_session(self):
        openai_module, sd, _, conn = self._modules([SimpleNamespace(type="session.updated")],
                                                   block_after_events=True)
        conn.input_audio_buffer.append.side_effect = OSError("socket closed")
        backend = launch.ApiBackend("sk-test", threading.Event(), openai_module, sd)
        backend._mic_queue.put(b"\0\0" * 10)
        started = time.monotonic()
        self.assertEqual(backend.run(), 0)
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual(backend._end_reason, "error")
        self.assertIn("Session ended (error)", str(self.notify.call_args))

    def test_activate_does_not_wait_for_notify(self):
        self.notify.side_effect = lambda *a, **k: time.sleep(1.5)
        backend = launch.ApiBackend("sk", threading.Event())
        started = time.monotonic()
        self.assertIsNone(backend.activate())
        self.assertLess(time.monotonic() - started, 0.5)

    @unittest.skipUnless(importlib.util.find_spec("openai"), "openai SDK not installed")
    def test_sdk_connect_accepts_model_and_max_retries(self):
        from openai.resources.realtime.realtime import Realtime
        params = inspect.signature(Realtime.connect).parameters
        self.assertIn("model", params)
        self.assertIn("max_retries", params)

    def test_invalid_env_timeouts_fall_back_to_defaults(self):
        with mock.patch.dict(os.environ, {"CHATGPT_VOICE_IDLE_TIMEOUT": "soon", "CHATGPT_VOICE_MAX_SESSION": "-1"}):
            backend = launch.ApiBackend("sk", threading.Event())
        self.assertEqual(backend.idle_timeout, launch.DEFAULT_IDLE_TIMEOUT_S)
        self.assertEqual(backend.max_session, launch.DEFAULT_MAX_SESSION_S)


class RuntimeDirTests(unittest.TestCase):
    def test_xdg_runtime_dir_is_used_with_private_mode(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": tmp}):
            path = launch.runtime_dir()
            self.assertEqual(path, Path(tmp) / "chatgpt-wake")
            self.assertEqual(path.stat().st_mode & 0o777, 0o700)


class LoginModeTests(TempDirCase):
    def test_login_window_has_no_automation_flags(self):
        argv = launch.login_command("/usr/bin/chromium", self.root / "profile")
        self.assertNotIn("--remote-debugging-pipe", argv)
        self.assertFalse(any(arg.startswith(("--app", "--remote-debugging")) for arg in argv))
        self.assertIn(f"--user-data-dir={self.root / 'profile'}", argv)
        self.assertEqual(argv[-1], launch.CHATGPT_URL)

    def test_login_holds_lock_and_marker_then_cleans_up(self):
        seen = {}

        def fake_run(argv, **kwargs):
            seen["marker"] = (self.rt / launch.LOGIN_MARKER).exists()
            seen["lock_free"] = launch.acquire_startup_lock(self.rt) is not None
            return SimpleNamespace(returncode=0)

        with mock.patch.object(launch.shutil, "which", return_value="/usr/bin/chromium"), \
                mock.patch.object(launch.subprocess, "run", side_effect=fake_run):
            self.assertEqual(launch.run_login(self.rt, profile=self.root / "profile"), 0)
        self.assertEqual(seen, {"marker": True, "lock_free": False})
        self.assertFalse((self.rt / launch.LOGIN_MARKER).exists())
        fd = launch.acquire_startup_lock(self.rt)
        self.assertIsNotNone(fd)
        os.close(fd)

    def test_login_refused_while_session_holds_lock(self):
        fd = launch.acquire_startup_lock(self.rt)
        self.addCleanup(os.close, fd)
        with mock.patch.object(launch.subprocess, "run") as run:
            self.assertEqual(launch.run_login(self.rt, profile=self.root / "profile"), 1)
        run.assert_not_called()
        launch.notify.assert_called_once()

    def test_wake_trigger_during_login_notifies_instead_of_waiting(self):
        fd = launch.acquire_startup_lock(self.rt)
        self.addCleanup(os.close, fd)
        (self.rt / launch.LOGIN_MARKER).touch()
        with mock.patch.object(launch, "wait_for_existing") as wait:
            self.assertEqual(launch.run_session("web", self.rt, False), 1)
        wait.assert_not_called()
        self.assertIn("logging in", launch.notify.call_args.args[1])


class PrewarmTests(TempDirCase):
    def _backend(self, cdp, **kwargs):
        return launch.WebBackend(threading.Event(), spawn=lambda *a: (FakeProc(), cdp),
                                 binary=sys.executable, profile=self.root / "profile", **kwargs)

    def test_prewarm_waits_for_ready_without_clicking(self):
        cdp = FakeCdp([{"state": "loading"}, {"state": "ready", "selector": "x"}])
        backend = self._backend(cdp, prewarm=True)
        backend.start()
        with mock.patch.object(launch, "VOICE_POLL_INTERVAL_S", 0.01):
            self.assertEqual(backend.click_voice(click=False), "ready")
        scripts = [c[1]["expression"] for c in cdp.calls if c[0] == "Runtime.evaluate"]
        self.assertTrue(scripts and all("CLICK = false" in js for js in scripts))

    def test_activate_during_prewarm_check_switches_loop_to_click(self):
        cdp = FakeCdp([{"state": "loading"}, {"state": "loading"}, {"state": "clicked", "selector": "x"}])
        backend = self._backend(cdp, prewarm=True)
        backend.start()
        original = backend._evaluate_click

        def evaluate(click=True):
            if len([c for c in cdp.calls if c[0] == "Runtime.evaluate"]) == 1:
                backend.activate()  # dropped as busy: the check loop holds the click lock
            return original(click)

        backend._evaluate_click = evaluate
        with mock.patch.object(launch, "VOICE_POLL_INTERVAL_S", 0.01):
            self.assertEqual(backend.click_voice(click=False), "clicked")
        scripts = [c[1]["expression"] for c in cdp.calls if c[0] == "Runtime.evaluate"]
        self.assertIn("CLICK = false", scripts[0])
        self.assertIn("CLICK = true", scripts[-1])

    def test_activate_during_prewarm_startup_is_remembered(self):
        backend = self._backend(FakeCdp([{"state": "clicked"}]), prewarm=True)
        self.assertFalse(backend._voice_requested)
        self.assertIsNone(backend.activate())
        self.assertTrue(backend._voice_requested)

    def test_voice_flag_mirrors_active_state(self):
        flag = self.rt / launch.VOICE_FLAG
        cdp = FakeCdp([{"state": "active"}, {"state": "ready"}])
        backend = self._backend(cdp, prewarm=True, voice_flag=flag)
        backend.start()
        backend._poll_voice_state()
        self.assertTrue(flag.exists())
        backend._poll_voice_state()
        self.assertFalse(flag.exists())
        self.assertEqual(self.refresh_waybar.call_count, 2)

    def test_prewarm_never_activates_a_running_session(self):
        with mock.patch.object(launch, "send_command", return_value="ok") as send:
            self.assertEqual(launch.run_session("web", self.rt, False, prewarm=True), 0)
        send.assert_called_once_with(self.rt / "session.sock", "ping")

    def test_prewarm_yields_to_a_starting_launcher(self):
        fd = launch.acquire_startup_lock(self.rt)
        self.addCleanup(os.close, fd)
        with mock.patch.object(launch, "send_command", return_value=None) as send:
            self.assertEqual(launch.run_session("web", self.rt, False, prewarm=True), 0)
        self.assertEqual([c.args[1] for c in send.call_args_list], ["ping"])

    def test_ping_is_answered_without_touching_the_backend(self):
        handler = FakeHandler()
        server = launch.ControlServer(self.rt, handler)
        self.assertEqual(server.dispatch("ping"), "ok")
        self.assertEqual(handler.activations, 0)

    def test_chromium_gets_background_throttling_disabled(self):
        captured = {}

        def fake_popen(args, **kwargs):
            captured["args"] = args
            raise OSError("stop here")

        with mock.patch.object(launch.subprocess, "Popen", side_effect=fake_popen):
            with self.assertRaises(OSError):
                launch.spawn_chromium("/usr/bin/chromium", self.root / "profile", False)
        for flag in ("--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                     "--disable-background-timer-throttling"):
            self.assertIn(flag, captured["args"])


class EndVoiceTests(TempDirCase):
    def test_end_voice_clicks_active_button_and_keeps_browser(self):
        cdp = FakeCdp([True])
        backend = launch.WebBackend(threading.Event(), spawn=lambda *a: (FakeProc(), cdp),
                                    binary=sys.executable, profile=self.root / "profile")
        backend.start()
        self.assertIsNone(backend.end_voice())
        script = [c[1]["expression"] for c in cdp.calls if c[0] == "Runtime.evaluate"][-1]
        self.assertIn(json.dumps(launch.VOICE_ACTIVE_SELECTORS), script)
        self.assertFalse(backend.stop_event.is_set())

    def test_end_voice_reports_when_not_running(self):
        backend = launch.WebBackend(threading.Event(), spawn=lambda *a: (FakeProc(), FakeCdp([False])),
                                    binary=sys.executable, profile=self.root / "profile")
        self.assertEqual(backend.end_voice(), "page not ready")
        backend.start()
        started = time.monotonic()
        self.assertIsNone(backend.end_voice())
        self.assertLess(time.monotonic() - started, 0.2)

    def test_socket_end_voice_routes_to_handler(self):
        handler = FakeHandler()
        server = launch.ControlServer(self.rt, handler)
        self.assertEqual(server.dispatch("end-voice"), "ok")
        self.assertEqual(handler.ends, 1)

    def test_delegate_end_voice_stops_api_backend(self):
        delegate = launch._Delegate(threading.Event())
        self.assertEqual(delegate.end_voice(), "no session")
        api = mock.Mock(spec=["activate", "stop", "run"])
        delegate.backend = api
        self.assertIsNone(delegate.end_voice())
        api.stop.assert_called_once()


class ReviewRoundTwoTests(TempDirCase):
    def _backend(self, cdp, **kwargs):
        return launch.WebBackend(threading.Event(), spawn=lambda *a: (FakeProc(), cdp),
                                 binary=sys.executable, profile=self.root / "profile", **kwargs)

    def test_mic_revoked_when_voice_stops_and_polls_carry_no_gesture(self):
        cdp = FakeCdp([{"state": "clicked"}, {"state": "active"}, {"state": "ready"}])
        backend = self._backend(cdp, voice_flag=self.rt / launch.VOICE_FLAG)
        backend.start()
        self.assertEqual(backend.click_voice(), "clicked")
        backend._poll_voice_state()
        backend._poll_voice_state()
        methods = [m for m, _, _ in cdp.calls]
        self.assertEqual(methods.count("Browser.resetPermissions"), 1)
        self.assertGreater(methods.index("Browser.resetPermissions"), methods.index("Browser.grantPermissions"))
        polls = [p for m, p, _ in cdp.calls if m == "Runtime.evaluate"][1:]
        self.assertTrue(polls and not any(p["userGesture"] for p in polls))

    def test_prewarm_keeps_its_lock_and_never_sends_activate(self):
        sent = []
        started = threading.Event()

        def factories(choice, stop_event, debug):
            def run():
                # The supervisor must already hold the startup lock here.
                started.set()
                self.assertIsNone(launch.acquire_startup_lock(self.rt))
                return 0
            return [lambda: SimpleNamespace(name="web", run=run, activate=lambda: None, stop=lambda: None)]

        with mock.patch.object(launch, "send_command", side_effect=lambda p, c, **k: sent.append(c)), \
                mock.patch.object(launch, "install_signal_handlers"):
            self.assertEqual(launch.run_session("web", self.rt, False, factories, prewarm=True), 0)
        self.assertTrue(started.is_set())
        self.assertEqual(sent, ["ping"])

    def test_non_web_backend_marks_voice_active_while_running(self):
        flag = self.rt / launch.VOICE_FLAG
        seen = {}

        def factories(choice, stop_event, debug):
            def run():
                seen["during"] = flag.exists()
                return 0
            return [lambda: SimpleNamespace(name="api", run=run, activate=lambda: None, stop=lambda: None)]

        with mock.patch.object(launch, "send_command", return_value=None), \
                mock.patch.object(launch, "install_signal_handlers"):
            self.assertEqual(launch.run_session("api", self.rt, False, factories), 0)
        self.assertEqual(seen, {"during": True})
        self.assertFalse(flag.exists())

    def test_login_stops_hidden_session_then_opens_window(self):
        holder = launch.acquire_startup_lock(self.rt)

        def stop_session(path, command, **kwargs):
            self.assertEqual(command, "stop")
            os.close(holder)
            return "ok"

        with mock.patch.object(launch, "send_command", side_effect=stop_session), \
                mock.patch.object(launch.shutil, "which", return_value="/usr/bin/chromium"), \
                mock.patch.object(launch.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            self.assertEqual(launch.run_login(self.rt, profile=self.root / "profile"), 0)
        run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
