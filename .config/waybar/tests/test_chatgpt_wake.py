#!/usr/bin/env python3
"""Wake detection and isolated Waybar/launcher contract regression tests."""

import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np

WAYBAR_DIR = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("chatgpt_wake", WAYBAR_DIR / "scripts/chatgpt_wake.py")
wake = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wake)


class WakeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="chatgpt-wake-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.scripts = self.home / ".config/waybar/scripts"
        self.scripts.mkdir(parents=True)
        for name in ("chatgpt_wake.py", "chatgpt_wake.sh"):
            shutil.copy2(WAYBAR_DIR / "scripts" / name, self.scripts / name)
        self.runtime = self.root / "runtime/chatgpt-wake"
        self.runtime.mkdir(parents=True)
        self.tools = self.root / "tools"
        self.tools.mkdir()
        self.executable(self.tools / "pkill", "exit 0")
        self.env = {**os.environ, "HOME": str(self.home), "XDG_RUNTIME_DIR": str(self.runtime.parent),
                    "XDG_STATE_HOME": str(self.root / "state"), "XDG_CACHE_HOME": str(self.root / "cache"),
                    "PATH": str(self.tools) + os.pathsep + os.environ["PATH"]}

    @staticmethod
    def executable(path, body):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/bash\nset -euo pipefail\n" + body + "\n")
        path.chmod(0o755)

    def shell(self, *arguments):
        result = subprocess.run(["bash", str(self.scripts / "chatgpt_wake.sh"), *arguments],
                                env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def fake_daemon(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)",
                                    str(self.scripts / "chatgpt_wake.py"), "daemon"])
        self.addCleanup(process.wait)
        self.addCleanup(process.terminate)
        (self.runtime / "daemon.pid").write_text(str(process.pid) + "\n")
        return process.pid

    def install_python(self):
        python = self.home / ".local/share/hyprwhspr/venv/bin/python"
        python.parent.mkdir(parents=True)
        python.symlink_to(sys.executable)

    def test_matcher_accepts_complete_phrase_variants(self):
        for text in ("Hey Jarvis.", "hey jarvis", "Hey, Jarvis!", "HAY JARVIS", "hi jarvis",
                     "Hey Jervis.", "hey javis", "He Jarvis.", "Hey Jaravis!", "Hi Yavis, what's up", "well hey jarvis please", "one two three hey jarvis",
                     "Hey, Travis.", "Hey, Chavez.", "Hey Charis!", "Hey, Chavis.", "hey charvis"):
            with self.subTest(text=text):
                self.assertTrue(wake.matches_wake_phrase(text))

    def test_matcher_rejects_partial_names_and_late_greetings(self):
        for text in ("hey", "jarvis is cool", "hey jeeves", "hey chatgpt", "hey jarvisx",
                     "they jarvis", "hey jar", "he said jarvis", "hiya abis", "one two three four hey jarvis",
                     "hey please jarvis", "hey jarvis123", "travis said hey", "hey chair", ""):
            with self.subTest(text=text):
                self.assertFalse(wake.matches_wake_phrase(text))

    def test_log_opens_named_log_in_terminal(self):
        self.executable(self.tools / "kitty", 'printf "%s\\n" "$@"')
        self.env["CHATGPT_WAKE_LOG_TRANSCRIPTS"] = "1"
        arguments = self.shell("log", "transcripts").splitlines()
        log = self.root / "state/chatgpt-wake/transcripts.log"
        self.assertTrue(log.is_file())
        self.assertEqual(arguments[-4:], ["less", "+F", "--", str(log)])
        result = subprocess.run(["bash", str(self.scripts / "chatgpt_wake.sh"), "log", "../etc"],
                                env=self.env, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 2)

    def test_transcript_log_is_off_by_default(self):
        self.executable(self.tools / "kitty", "touch \"$0.ran\"")
        self.executable(self.tools / "notify-send", "exit 0")
        self.env.pop("CHATGPT_WAKE_LOG_TRANSCRIPTS", None)
        self.shell("log", "transcripts")
        self.assertFalse((self.tools / "kitty.ran").exists())
        self.assertFalse((self.root / "state/chatgpt-wake/transcripts.log").exists())

    def test_menu_items_all_have_actions(self):
        ids = set(re.findall(r'class="GtkMenuItem" id="([^"]+)"',
                             (WAYBAR_DIR / "chatgpt_wake_menu.xml").read_text()))
        config = (WAYBAR_DIR / "optional-modules.jsonc.example").read_text()
        block = config[config.index('"custom/chatgpt-wake": {'):]
        actions = block[block.index('"menu-actions": {'):block.index("}")]
        self.assertEqual(ids, set(re.findall(r'^\s*"([^"]+)":', actions, re.M)) - {"menu-actions"})

    def test_status_reports_every_daemon_state_and_escapes_detail(self):
        pid = self.fake_daemon()
        for state in ("loading", "listening", "paused", "session", "error"):
            with self.subTest(state=state):
                detail = 'Detail "quoted"\nnext line <tag>'
                (self.runtime / "state.json").write_text(json.dumps({
                    "state": state, "detail": detail, "backend": "web", "pid": pid,
                    "last_trigger": "2026-10-26T12:00:00+00:00"}))
                status = json.loads(self.shell("status"))
                self.assertEqual(status["class"], state)
                self.assertIn(detail, status["tooltip"])
                self.assertTrue(status["text"])

    def test_status_without_daemon_missing_or_stale_or_invalid_state(self):
        for content in (None, "bad json", json.dumps({"state": "listening", "detail": "stale"})):
            with self.subTest(content=content):
                if content is not None:
                    (self.runtime / "state.json").write_text(content)
                status = json.loads(self.shell("status"))
                self.assertEqual(status["class"], "stopped")
                self.assertIn("not running", status["tooltip"])

    def test_status_exposes_verification_and_manual_recovery(self):
        self.fake_daemon()
        (self.runtime / "state.json").write_text(json.dumps({
            "state": "listening", "detail": "ChatGPT pre-loaded (hidden)"}))
        (self.runtime / "web-verification.required").touch()
        status = json.loads(self.shell("status"))
        self.assertEqual(status["class"], "error")
        self.assertIn("Verify / sign in", status["tooltip"])
        (self.runtime / "login.active").touch()
        status = json.loads(self.shell("status"))
        self.assertEqual(status["class"], "loading")
        self.assertIn("close that window", status["tooltip"])
        (self.runtime / "backend").write_text("api\n")
        self.assertEqual(json.loads(self.shell("status"))["class"], "listening")

    def test_missing_venv_is_visible_without_running_daemon(self):
        result = subprocess.run(["bash", str(self.scripts / "chatgpt_wake.sh"), "start"],
                                env=self.env, capture_output=True, text=True, timeout=6)
        self.assertEqual(result.returncode, 1)
        status = json.loads(self.shell("status"))
        self.assertEqual(status["class"], "error")
        self.assertIn("Missing hyprwhspr Python", status["tooltip"])

    def test_pause_and_backend_controls(self):
        self.fake_daemon()
        (self.runtime / "state.json").write_text(json.dumps({"state": "listening", "detail": "ready"}))
        self.shell("toggle-pause")
        self.assertEqual(json.loads(self.shell("status"))["class"], "paused")
        self.shell("toggle-pause")
        self.assertFalse((self.runtime / "paused").exists())
        self.shell("toggle-backend")
        self.assertEqual((self.runtime / "backend").read_text(), "api\n")
        self.assertIn("api", json.loads(self.shell("status"))["tooltip"])
        self.shell("toggle-backend")
        self.assertEqual((self.runtime / "backend").read_text(), "web\n")

    def test_dictation_gate_records_and_fails_closed_with_timeout(self):
        for value, expected in (("recording", True), (["recording"], True), ("ready", False), ("stopped", False)):
            with patch.object(wake.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, json.dumps({"class": value}))) as run:
                self.assertEqual(wake.dictation_active(), expected)
                self.assertEqual(run.call_args.kwargs["timeout"], 0.6)
                self.assertEqual(run.call_args.args[0], [wake.TRAY_COMMAND, "status"])
        for result in ("bad json", "{}", '{"class":null}'):
            with patch.object(wake.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, result)):
                self.assertTrue(wake.dictation_active())
        with patch.object(wake.subprocess, "run", side_effect=subprocess.TimeoutExpired("tray", 0.6)):
            self.assertTrue(wake.dictation_active())

    def frames(self, seconds, amplitude):
        for _ in range(round(seconds * wake.SAMPLE_RATE / wake.BLOCK_SIZE)):
            yield np.full(wake.BLOCK_SIZE, amplitude, dtype=np.float32)

    def segments(self, vad, frames):
        return [segment for audio in frames if (segment := vad.feed(audio)) is not None]

    def test_vad_silence_and_short_segments_are_ignored(self):
        vad = wake.EnergyVAD()
        self.assertFalse(self.segments(vad, self.frames(2, 0)))
        self.assertFalse(self.segments(vad, self.frames(0.18, 0.1)))
        self.assertFalse(self.segments(vad, self.frames(0.5, 0)))

    def test_vad_emits_float32_on_end_of_speech(self):
        vad = wake.EnergyVAD()
        self.segments(vad, self.frames(0.3, 0))
        self.assertFalse(self.segments(vad, self.frames(0.6, 0.1)))
        segments = self.segments(vad, self.frames(0.5, 0))
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0].dtype, np.float32)
        self.assertGreater(len(segments[0]), 0.6 * wake.SAMPLE_RATE)

    def test_vad_long_speech_is_capped_and_does_not_retrigger(self):
        vad = wake.EnergyVAD()
        segments = self.segments(vad, self.frames(9, 0.1))
        self.assertEqual(len(segments), 1)
        self.assertEqual(len(segments[0]), int(2.5 * wake.SAMPLE_RATE))
        self.assertFalse(self.segments(vad, self.frames(0.5, 0)))
        self.segments(vad, self.frames(0.5, 0.1))
        self.assertEqual(len(self.segments(vad, self.frames(0.5, 0))), 1)

    def test_vad_adapts_to_background_and_reset_discards_partial_speech(self):
        vad = wake.EnergyVAD()
        self.assertFalse(self.segments(vad, self.frames(6, 0.005)))
        self.assertAlmostEqual(vad.noise_floor, 0.005, places=5)
        self.assertFalse(self.segments(vad, self.frames(0.5, 0.012)))
        self.segments(vad, self.frames(0.6, 0.1))
        vad.reset()
        self.assertFalse(self.segments(vad, self.frames(0.5, 0)))

    def test_vad_recovers_from_both_sustained_noise_reproductions(self):
        for seconds, ambient, burst_seconds, speech in ((6, 0.01, 0.6, 0.1), (60, 0.02, 1, 0.2)):
            with self.subTest(ambient=ambient):
                vad = wake.EnergyVAD()
                self.segments(vad, self.frames(seconds, ambient))
                self.assertFalse(vad.active)
                self.assertAlmostEqual(vad.noise_floor, ambient, places=3)
                segments = self.segments(vad, self.frames(burst_seconds, speech))
                segments += self.segments(vad, self.frames(0.6, ambient))
                self.assertEqual(len(segments), 1)
                self.assertGreater(float(np.max(segments[0])), speech * 0.9)
                self.assertFalse(vad.active)

    def controller(self):
        self.now = 0.0
        controller = wake.ListenerLoop(
            Mock(), Mock(), Mock(return_value="Hey Jarvis"),
            session_live=Mock(return_value=False), dictation_active=Mock(return_value=False),
            dispatch_trigger=Mock(return_value=None),
            paused=lambda: (self.runtime / "paused").exists(), clock=lambda: self.now)
        controller.vad.feed.return_value = np.ones(4800, dtype=np.float32)
        return controller

    def test_loop_live_session_match_sends_activate(self):
        controller = self.controller()
        controller.session_live.return_value = True
        controller.voice_active = lambda: True
        controller.dispatch_trigger = lambda: wake.dispatch_trigger(self.runtime)
        thread, received = self.serve_once()
        with patch.object(wake.subprocess, "Popen") as spawn:
            controller.step(np.zeros(480), self.now)
            spawn.assert_not_called()
        thread.join(2)
        self.assertEqual(received, [b"activate\n"])
        controller.state.write.assert_called_with("session", "ChatGPT voice chat running")
        self.assertEqual(controller.last_trigger, self.now)

    def test_loop_pause_pending_and_cooldown_block_transcription(self):
        controller = self.controller()
        (self.runtime / "paused").touch()
        controller.step(np.zeros(480), self.now)
        controller.transcribe.assert_not_called()
        (self.runtime / "paused").unlink()
        controller.pending = Mock()
        controller.children.append(controller.pending)
        controller.pending.poll.return_value = None
        controller.step(np.zeros(480), self.now)
        controller.transcribe.assert_not_called()
        controller.pending = None
        controller.last_trigger = 0
        self.now = 3.999
        controller.step(np.zeros(480), self.now)
        controller.transcribe.assert_not_called()
        self.now = 4
        controller.step(np.zeros(480), self.now)
        controller.transcribe.assert_called_once()
        controller.dispatch_trigger.assert_called_once()

    def test_loop_dictation_blocks_before_and_after_transcription(self):
        for replies, expected_calls in (([True], 0), ([False, True], 1)):
            with self.subTest(replies=replies):
                controller = self.controller()
                controller.dictation_active.side_effect = replies
                controller.step(np.zeros(480), self.now)
                self.assertEqual(controller.transcribe.call_count, expected_calls)
                controller.dispatch_trigger.assert_not_called()

    def test_loop_rechecks_pause_after_slow_transcription(self):
        controller = self.controller()
        def transcribe(segment):
            (self.runtime / "paused").touch()
            return "Hey Jarvis"
        controller.transcribe.side_effect = transcribe
        controller.step(np.zeros(480), self.now)
        controller.dispatch_trigger.assert_not_called()

    def test_loop_rejects_stale_overflow_and_nonmatching_audio(self):
        controller = self.controller()
        controller.step(np.zeros(480), -1)
        controller.step(np.zeros(480), self.now, overflow=True)
        controller.transcribe.assert_not_called()
        controller.transcribe.return_value = "hey chat"
        controller.step(np.zeros(480), self.now)
        controller.dispatch_trigger.assert_not_called()

    def test_loop_skips_transcripts_by_default(self):
        controller = self.controller()
        controller.transcribe.return_value = "what time is it"
        self.now += wake.COOLDOWN
        with patch.dict(os.environ, {"CHATGPT_WAKE_LOG_TRANSCRIPTS": "0"}), \
                patch.object(wake.TRANSCRIPTS, "info") as info:
            controller.step(np.zeros(480), self.now)
        info.assert_not_called()

    def test_loop_records_every_transcript_when_enabled(self):
        controller = self.controller()
        with patch.dict(os.environ, {"CHATGPT_WAKE_LOG_TRANSCRIPTS": "1"}), \
                self.assertLogs(wake.TRANSCRIPTS, "INFO") as logs:
            for text in ("  what time is it ", "", "Hey Jarvis"):
                controller.transcribe.return_value = text
                self.now += wake.COOLDOWN
                controller.step(np.zeros(480), self.now)
        self.assertEqual([record.getMessage() for record in logs.records],
                         ["-\twhat time is it", "wake\tHey Jarvis"])

    def test_loop_state_precedence(self):
        controller = self.controller()
        controller.error("launcher error")
        controller.pending = Mock()
        controller.pending.poll.return_value = None
        controller.children.append(controller.pending)
        controller.step()
        self.assertEqual(controller.state.write.call_args.args[0], "loading")
        controller.audio_error = "microphone retry"
        controller.step()
        controller.state.write.assert_called_with("error", "microphone retry")
        (self.runtime / "paused").touch()
        controller.step()
        self.assertEqual(controller.state.write.call_args.args[0], "paused")
        controller.session_live.return_value = True
        self.now = 0.5
        controller.step()
        # A pre-warmed window alone is not a voice chat, so pause stays visible.
        self.assertEqual(controller.state.write.call_args.args[0], "paused")
        controller.voice_active = lambda: True
        controller.step()
        self.assertEqual(controller.state.write.call_args.args[0], "session")
        controller.voice_active = lambda: False
        (self.runtime / "paused").unlink()
        controller.session_live.return_value = False
        self.now = 1
        controller.audio_error = ""
        controller.step()
        controller.state.write.assert_called_with("error", "launcher error")
        self.now = 5
        controller.step()
        self.assertEqual(controller.state.write.call_args.args[0], "listening")

    def test_loop_pending_timeout_keeps_handle_until_reaped(self):
        controller = self.controller()
        child = Mock()
        child.poll.return_value = None
        controller.dispatch_trigger.return_value = child
        controller.step(np.zeros(480), self.now)
        self.assertIs(controller.pending, child)
        self.now = 34.999
        controller.step()
        self.assertEqual(controller.state.write.call_args.args[0], "loading")
        self.now = 35
        controller.step()
        self.assertIsNone(controller.pending)
        self.assertIn(child, controller.children)
        self.assertEqual(controller.state.write.call_args.args[0], "error")
        self.assertIn("35 s", controller.state.write.call_args.args[1])
        self.now = 40
        controller.step()
        self.assertEqual(controller.state.write.call_args.args[0], "listening")
        child.poll.return_value = 0
        controller.step()
        self.assertNotIn(child, controller.children)

    def test_loop_live_pending_launcher_is_still_polled_until_exit(self):
        controller = self.controller()
        child = Mock()
        child.poll.return_value = None
        controller.dispatch_trigger.return_value = child
        controller.step(np.zeros(480), self.now)
        controller.session_live.return_value = True
        controller.voice_active = lambda: True
        self.now = 1
        controller.step()
        self.assertIsNone(controller.pending)
        self.assertIn(child, controller.children)
        self.assertEqual(controller.state.write.call_args.args[0], "session")
        child.poll.return_value = 0
        controller.step()
        self.assertNotIn(child, controller.children)

    def test_prewarm_spawns_once_and_waits_while_alive(self):
        controller = self.controller()
        proc = Mock()
        proc.poll.return_value = None
        controller.prewarm = Mock(return_value=proc)
        controller.step()
        controller.step()
        controller.prewarm.assert_called_once()
        controller.state.write.assert_called_with("listening", "Offline wake listener")
        controller.session_live.return_value = True
        self.now = 1
        controller.step()
        controller.state.write.assert_called_with(
            "listening", "Offline wake listener · ChatGPT pre-loaded (hidden)")

    def test_prewarm_skipped_while_session_live_or_launch_pending(self):
        controller = self.controller()
        controller.prewarm = Mock(return_value=None)
        controller.session_live.return_value = True
        controller.step()
        controller.session_live.return_value = False
        controller.pending = Mock()
        controller.pending.poll.return_value = None
        self.now = 0.6
        controller.step()
        controller.prewarm.assert_not_called()

    def test_prewarm_backs_off_on_early_exit_and_resets_when_stable(self):
        controller = self.controller()
        proc = Mock()
        proc.poll.return_value = None
        controller.prewarm = Mock(return_value=proc)
        controller.step()
        proc.poll.return_value = 1
        self.now = 2
        controller.step()
        self.assertEqual(controller.prewarm_delay, wake.PREWARM_MIN_DELAY * 2)
        self.now = 2 + wake.PREWARM_MIN_DELAY * 2 - 0.1
        controller.step()
        self.assertEqual(controller.prewarm.call_count, 1)
        self.now = 2 + wake.PREWARM_MIN_DELAY * 2
        proc.poll.return_value = None
        controller.step()
        self.assertEqual(controller.prewarm.call_count, 2)
        proc.poll.return_value = 0
        self.now += wake.PREWARM_STABLE + 1
        controller.step()
        self.assertEqual(controller.prewarm_delay, wake.PREWARM_MIN_DELAY)

    def test_prewarm_clean_exit_retries_at_base_delay_and_spawn_error_backs_off(self):
        controller = self.controller()
        proc = Mock()
        proc.poll.return_value = None
        controller.prewarm = Mock(return_value=proc)
        controller.step()
        proc.poll.return_value = 0
        self.now = 1
        controller.step()
        self.assertEqual(controller.prewarm_delay, wake.PREWARM_MIN_DELAY)
        controller.prewarm = Mock(side_effect=RuntimeError("Missing voice launcher"))
        self.now = 1 + wake.PREWARM_MIN_DELAY
        controller.step()
        self.assertEqual(controller.prewarm_delay, wake.PREWARM_MIN_DELAY * 2)
        self.assertEqual(controller.prewarm_at, self.now + wake.PREWARM_MIN_DELAY * 2)

    def test_prewarm_disabled_for_api_backend_and_by_env(self):
        (self.runtime / "backend").write_text("api\n")
        with patch.object(wake, "spawn_launcher") as spawn:
            self.assertIsNone(wake.spawn_prewarm(self.runtime))
            (self.runtime / "backend").write_text("web\n")
            with patch.dict(os.environ, {"CHATGPT_WAKE_PREWARM": "0"}):
                self.assertIsNone(wake.spawn_prewarm(self.runtime))
            wake.spawn_prewarm(self.runtime)
        spawn.assert_called_once_with(["--backend", "web", "--source", "prewarm", "--prewarm"], False)

    def test_loop_pending_exit_and_dispatch_failure_transitions(self):
        for result in (0, 1):
            with self.subTest(result=result):
                controller = self.controller()
                child = Mock()
                child.poll.return_value = result
                controller.dispatch_trigger.return_value = child
                controller.step(np.zeros(480), self.now)
                controller.step()
                self.assertIsNone(controller.pending)
                self.assertFalse(controller.children)
                self.assertEqual(controller.state.write.call_args.args[0], "error" if result else "listening")
        controller = self.controller()
        controller.dispatch_trigger.side_effect = RuntimeError("activation failed")
        controller.step(np.zeros(480), self.now)
        controller.step()
        controller.state.write.assert_called_with("error", "activation failed")

    def microphone(self, opener=None):
        self.now = 0.0
        self.portaudio_error = type("PortAudioError", (Exception,), {})
        return wake.Microphone(opener or Mock(return_value=Mock(active=True)),
                               self.portaudio_error, clock=lambda: self.now)

    def test_microphone_pause_stops_and_resume_resets_watchdog(self):
        microphone = self.microphone()
        self.assertTrue(microphone.sync(False))
        stream = microphone.stream
        microphone.received()
        self.now = 1
        self.assertFalse(microphone.sync(True))
        stream.stop.assert_called_once()
        self.assertIsNone(microphone.last_audio)
        self.now = 100
        microphone.check_watchdog()
        self.assertFalse(microphone.sync(True))
        stream.stop.assert_called_once()
        self.assertTrue(microphone.sync(False))
        self.assertEqual(stream.start.call_count, 2)
        self.assertEqual(microphone.last_audio, 100)
        self.now = 102.9
        microphone.check_watchdog()
        self.assertIs(microphone.stream, stream)
        microphone.close()
        stream.close.assert_called_once()

    def test_microphone_startup_backoff_and_success(self):
        microphone = self.microphone()
        stream = Mock(active=True)
        microphone.open_stream.side_effect = [self.portaudio_error("not ready"), stream]
        self.assertFalse(microphone.sync(False))
        self.assertIn("not ready", microphone.error)
        self.assertEqual(microphone.retry_at, 1)
        self.now = 0.9
        self.assertFalse(microphone.sync(False))
        self.assertEqual(microphone.open_stream.call_count, 1)
        self.now = 1
        self.assertTrue(microphone.sync(False))
        microphone.received()
        self.assertEqual(microphone.error, "")
        microphone.close()

    def test_microphone_startup_failures_end_at_bounded_deadline(self):
        microphone = self.microphone()
        microphone.open_stream.side_effect = self.portaudio_error("no device")
        for _ in range(20):
            if self.now >= 60:
                break
            self.assertFalse(microphone.sync(False))
            self.assertLessEqual(microphone.retry_at - self.now, 8)
            self.now = microphone.retry_at
        self.assertEqual(self.now, 60)
        with self.assertRaisesRegex(RuntimeError, "60 s"):
            microphone.sync(False)
        self.assertIsNone(microphone.stream)

    def test_microphone_no_audio_retries_and_bounds_later_restarts(self):
        microphone = self.microphone()
        for attempt in range(4):
            self.assertTrue(microphone.sync(False))
            microphone.received()
            self.now += 3.1
            if attempt == 3:
                with self.assertRaisesRegex(RuntimeError, "restart limit"):
                    microphone.check_watchdog()
            else:
                microphone.check_watchdog()
                self.assertIn("3 s timeout", microphone.error)
                self.assertIsNone(microphone.stream)
                self.now = microphone.retry_at
        self.assertIsNone(microphone.stream)

    def test_microphone_startup_no_audio_is_also_bounded(self):
        microphone = self.microphone()
        with self.assertRaisesRegex(RuntimeError, "60 s"):
            for _ in range(30):
                self.assertTrue(microphone.sync(False))
                self.now += 3.1
                microphone.check_watchdog()
                self.now = microphone.retry_at
        self.assertLess(self.now, 65)
        self.assertIsNone(microphone.stream)

    def test_microphone_long_initial_pause_preserves_retry_budget(self):
        microphone = self.microphone()
        microphone.sync(True)
        self.now = 100
        microphone.sync(True)
        microphone.open_stream.side_effect = self.portaudio_error("not ready")
        self.assertFalse(microphone.sync(False))
        self.assertEqual(microphone.startup_deadline, 160)

    def serve_once(self, response=b"ok\n"):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.runtime / "session.sock"))
        server.listen(3)
        server.settimeout(3)
        received = []

        def serve():
            try:
                with server.accept()[0] as client:
                    received.append(client.recv(1024))
                    if received[-1]:
                        client.sendall(response)
            finally:
                server.close()

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 4)
        return thread, received

    def test_live_socket_is_activated_without_spawning(self):
        thread, received = self.serve_once()
        with patch.object(wake.subprocess, "Popen") as spawn:
            self.assertIsNone(wake.dispatch_trigger(self.runtime))
            spawn.assert_not_called()
        thread.join(2)
        self.assertEqual(received, [b"activate\n"])

    def test_activate_socket_timeout_allows_two_seconds(self):
        with patch.object(wake.socket, "socket") as socket_factory:
            connection = socket_factory.return_value.__enter__.return_value
            connection.recv.return_value = b"ok\n"
            self.assertIsNone(wake.dispatch_trigger(self.runtime))
            connection.settimeout.assert_called_once_with(2.0)

    def test_daemon_liveness_accepts_a_symlink_path_in_cmdline(self):
        alias = self.root / "linked-scripts"
        alias.symlink_to(self.scripts, target_is_directory=True)
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)",
                                    str(alias / "chatgpt_wake.py"), "daemon"])
        self.addCleanup(process.wait)
        self.addCleanup(process.terminate)
        (self.runtime / "daemon.pid").write_text(str(process.pid) + "\n")
        (self.runtime / "state.json").write_text(json.dumps({"state": "listening", "detail": "ready"}))
        self.assertEqual(json.loads(self.shell("status"))["class"], "listening")

    def test_live_socket_errors_do_not_spawn_duplicate_session(self):
        thread, _ = self.serve_once(b"err cannot focus\n")
        with patch.object(wake.subprocess, "Popen") as spawn:
            with self.assertRaisesRegex(RuntimeError, "cannot focus"):
                wake.dispatch_trigger(self.runtime)
            spawn.assert_not_called()
        thread.join(2)

    def test_stale_socket_is_not_live(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(self.runtime / "session.sock"))
        self.assertFalse(wake.session_live(self.runtime))

    def test_session_liveness_probes_without_activation(self):
        thread, received = self.serve_once()
        self.assertTrue(wake.session_live(self.runtime))
        thread.join(2)
        self.assertEqual(received, [b""])

    def test_missing_socket_spawns_stub_launcher_detached_with_contract_arguments(self):
        self.install_python()
        marker = self.root / "launcher.json"
        launcher = self.scripts / "chatgpt_voice_launch.py"
        launcher.write_text("import json, os, sys\nfrom pathlib import Path\n"
                            f"Path({str(marker)!r}).write_text(json.dumps({{'args': sys.argv[1:], 'pid': os.getpid(), 'sid': os.getsid(0)}}))\n")
        (self.runtime / "backend").write_text("api\n")
        with patch.dict(os.environ, self.env), patch.object(wake, "__file__", str(self.scripts / "chatgpt_wake.py")):
            process = wake.dispatch_trigger(self.runtime, source="click", debug=True)
        self.assertEqual(process.wait(timeout=3), 0)
        data = json.loads(marker.read_text())
        self.assertEqual(data["args"], ["--backend", "api", "--source", "click", "--debug"])
        self.assertEqual(data["pid"], data["sid"])
        self.assertEqual(process.args[0], str(self.home / ".local/share/hyprwhspr/venv/bin/python"))

    def test_missing_model_error_and_clean_exit(self):
        self.install_python()
        result = subprocess.run([str(self.home / ".local/share/hyprwhspr/venv/bin/python"),
                                 str(self.scripts / "chatgpt_wake.py"), "daemon", "--model", str(self.root / "missing.bin")],
                                env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 1, result.stderr)
        state = json.loads((self.runtime / "state.json").read_text())
        self.assertEqual(state["state"], "error")
        self.assertIn("Missing Whisper model", state["detail"])
        self.assertFalse((self.runtime / "daemon.pid").exists())

    def test_daemon_lock_prevents_second_instance(self):
        import fcntl

        with (self.runtime / "daemon.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = subprocess.run([sys.executable, str(self.scripts / "chatgpt_wake.py"), "daemon"],
                                    env=self.env, capture_output=True, text=True, timeout=3)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((self.runtime / "daemon.pid").exists())

    def test_atomic_state_schema_and_refresh_only_on_changes(self):
        state = wake.State(self.runtime)
        with patch.object(wake, "refresh_waybar") as refresh:
            state.write("listening", "ready")
            state.write("listening", "ready")
            refresh.assert_called_once()
        data = json.loads((self.runtime / "state.json").read_text())
        self.assertEqual(set(data), {"state", "detail", "backend", "last_trigger", "pid"})
        self.assertFalse(list(self.runtime.glob(".*.tmp")))

    def test_config_regeneration_preserves_wake_module(self):
        for name in ("lmstudio_cli.sh", "lmstudio_generate_menu.sh", "lmstudio_update_config.sh"):
            shutil.copy2(WAYBAR_DIR / "scripts" / name, self.scripts / name)
        self.executable(self.scripts / "temperature_resolve_path.sh", "exit 0")
        self.executable(self.tools / "lms", 'printf "LLM PARAMS SIZE\\nexample/model 7B 4GB\\n"')
        template = self.root / "template.jsonc"
        shutil.copy2(WAYBAR_DIR / "config.jsonc", template)
        output = self.root / "generated.jsonc"
        local = self.root / "config.local.jsonc"
        shutil.copy2(WAYBAR_DIR / "optional-modules.jsonc.example", local)
        env = {**self.env, "WAYBAR_TEMPLATE_CONFIG": str(template), "WAYBAR_GENERATED_CONFIG": str(output),
               "WAYBAR_LOCAL_CONFIG": str(local),
               "LMSTUDIO_MENU_FILE": str(self.root / "menu.xml"),
               "LMSTUDIO_MENU_ACTIONS_FILE": str(self.root / "actions.jsonc")}
        result = subprocess.run(["bash", str(self.scripts / "lmstudio_update_config.sh")], env=env,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        generated = json.loads(output.read_text())
        comment_free = "\n".join(
            line for line in local.read_text().splitlines() if not line.lstrip().startswith("//")
        )
        original = json.loads(comment_free)
        self.assertEqual(generated["custom/chatgpt-wake"], original["custom/chatgpt-wake"])
        modules = generated["modules-right"]
        self.assertEqual(modules.index("custom/chatgpt-wake") + 1, modules.index("custom/hyprwhspr"))


if __name__ == "__main__":
    unittest.main()
