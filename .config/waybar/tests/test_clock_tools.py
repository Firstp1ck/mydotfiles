#!/usr/bin/python3
"""Run with /usr/bin/python3 -m unittest discover -s .config/waybar/tests -v."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

WAYBAR_DIR = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("clock_tools", WAYBAR_DIR / "scripts/clock_tools.py")
tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tools)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()

    def counter(self, countdown=True, duration=10):
        return tools.Counter(countdown=countdown, duration=duration, clock=self.clock)

    def test_countdown_pause_resume_reset(self):
        counter = self.counter()
        self.assertEqual(counter.seconds(), 10)
        self.assertTrue(counter.start())
        self.clock.now = 3
        self.assertEqual(counter.seconds(), 7)
        counter.pause()
        self.clock.now = 100
        self.assertEqual(counter.seconds(), 7)
        counter.start()
        self.clock.now = 102
        self.assertEqual(counter.seconds(), 5)
        counter.reset()
        self.assertFalse(counter.running)
        self.assertEqual(counter.seconds(), 0)
        self.assertEqual(counter.duration, 0)
        self.assertFalse(counter.start())

    def test_late_tick_finishes_once(self):
        counter = self.counter()
        counter.start()
        self.clock.now = 3600
        self.assertEqual(counter.seconds(), 0)
        self.assertTrue(counter.finish_if_due())
        self.assertFalse(counter.finish_if_due())
        self.assertTrue(counter.finished)
        self.assertFalse(counter.running)
        self.assertFalse(counter.start())
        counter.reset(10)
        self.assertTrue(counter.start())

    def test_zero_duration_cannot_start(self):
        counter = self.counter(duration=0)
        self.assertFalse(counter.start())
        counter.reset(-1)
        self.assertFalse(counter.start())
        counter.reset(1)
        self.assertTrue(counter.start())

    def test_repeated_start_does_not_move_origin(self):
        counter = self.counter()
        counter.start()
        self.clock.now = 4
        self.assertFalse(counter.start())
        self.assertEqual(counter.seconds(), 6)

    def test_stopwatch_pause_resume_and_long_interval(self):
        counter = self.counter(countdown=False)
        counter.start()
        self.clock.now = 3661.5
        self.assertEqual(counter.seconds(), 3661.5)
        self.assertFalse(counter.finish_if_due())
        counter.pause()
        self.clock.now = 9000
        self.assertEqual(counter.seconds(), 3661.5)
        counter.start()
        self.clock.now += 0.5
        self.assertEqual(counter.seconds(), 3662)
        counter.reset()
        self.assertEqual(counter.seconds(), 0)

    def test_clock_uses_suspend_aware_time(self):
        with patch.object(tools.time, "clock_gettime", return_value=123) as read_clock:
            self.assertEqual(tools.elapsed_clock(), 123)
            read_clock.assert_called_once_with(tools.time.CLOCK_BOOTTIME)

    def test_formatting(self):
        for value, expected in [(0, "00:00:00"), (0.01, "00:00:01"), (61, "00:01:01"), (3661, "01:01:01")]:
            self.assertEqual(tools.format_time(value, countdown=True), expected)
        for value, expected in [(0, "00:00:00.0"), (0.19, "00:00:00.1"), (3661.5, "01:01:01.5"), (360000, "100:00:00.0")]:
            self.assertEqual(tools.format_time(value, countdown=False), expected)


class SoundTests(unittest.TestCase):
    def test_playback_is_one_shot_and_bounded(self):
        with patch.object(tools.subprocess, "run") as run:
            tools._play_timer_sound()
        run.assert_called_once_with(
            ["canberra-gtk-play", "--id=complete", "--description=Timer finished", "--loop=1"],
            check=True, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    def test_playback_failures_are_nonfatal(self):
        errors = [
            FileNotFoundError("canberra-gtk-play not installed"),
            subprocess.CalledProcessError(1, "canberra-gtk-play"),
            subprocess.TimeoutExpired("canberra-gtk-play", 5),
        ]
        for error in errors:
            with self.subTest(error=type(error).__name__):
                with patch.object(tools.subprocess, "run", side_effect=error):
                    with self.assertLogs(tools.__name__, level="WARNING") as logs:
                        tools._play_timer_sound()
                    self.assertIn("Timer sound could not be played", logs.output[0])

    def test_playback_runs_off_the_gtk_thread(self):
        with patch.object(tools.threading, "Thread") as thread:
            tools.play_timer_sound()
        thread.assert_called_once_with(
            target=tools._play_timer_sound, name="waybar-timer-sound", daemon=True,
        )
        thread.return_value.start.assert_called_once_with()


class MenuTests(unittest.TestCase):
    def test_menu_and_actions(self):
        config = json.loads((WAYBAR_DIR / "config.jsonc").read_text())
        clock = config["clock"]
        self.assertEqual(clock["on-click"], "$HOME/.config/hypr/scripts/float_calendar.sh")
        self.assertEqual(clock["menu"], "on-click-right")
        self.assertNotIn("on-click-right", clock)
        self.assertIn("{calendar}", clock["tooltip-format"])
        menu_path = WAYBAR_DIR / "clock_menu.xml"
        self.assertEqual(clock["menu-file"], "$HOME/.config/waybar/clock_menu.xml")
        root = ElementTree.parse(menu_path)
        self.assertIsNotNone(root.find("./object[@class='GtkMenu'][@id='menu']"))
        items = root.findall(".//object[@class='GtkMenuItem']")
        self.assertEqual([item.attrib["id"] for item in items], ["calendar", "timer", "timestop"])
        self.assertEqual([item.find("property").text for item in items], ["Calendar", "Timer", "Timestop"])
        self.assertEqual(clock["menu-actions"], {
            "calendar": clock["on-click"],
            "timer": "$HOME/.config/waybar/scripts/launch_clock_tool.sh timer",
            "timestop": "$HOME/.config/waybar/scripts/launch_clock_tool.sh stopwatch",
        })
        self.assertTrue(os.access(WAYBAR_DIR / "scripts/launch_clock_tool.sh", os.X_OK))


class LauncherTests(unittest.TestCase):
    def test_both_modes_use_matching_window_ids(self):
        with tempfile.TemporaryDirectory() as home:
            scripts = Path(home) / ".config/waybar/scripts"
            scripts.mkdir(parents=True)
            helper = scripts / "launch_qt_gui.sh"
            helper.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            helper.chmod(0o755)
            for mode, title, height in [("timer", "Timer", "380"), ("stopwatch", "Timestop", "300")]:
                result = subprocess.run(
                    [str(WAYBAR_DIR / "scripts/launch_clock_tool.sh"), mode],
                    env={**os.environ, "HOME": home}, capture_output=True, text=True,
                    check=True, timeout=5,
                )
                self.assertEqual(result.stdout.splitlines(), [
                    rf"^org\.waybar\.{title}$", "420", height, title, "--",
                    "/usr/bin/python3", str(scripts / "clock_tools.py"), mode,
                ])
                self.assertEqual(tools.ClockApplication(mode).get_application_id(), f"org.waybar.{title}")

    def test_invalid_mode_fails_before_launch(self):
        result = subprocess.run(
            [str(WAYBAR_DIR / "scripts/launch_clock_tool.sh"), "invalid"],
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stderr)


@unittest.skipUnless(tools.Gtk.init_check()[0], "GTK display not available")
class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = tools.ClockApplication("stopwatch")
        cls.app.set_application_id("org.waybar.ClockToolsTest")
        cls.app.set_flags(tools.Gio.ApplicationFlags.NON_UNIQUE)
        cls.app.register(None)

    def setUp(self):
        self.clock = FakeClock()
        self.windows = []
        sound_patch = patch.object(tools, "play_timer_sound")
        self.sound = sound_patch.start()
        self.addCleanup(sound_patch.stop)

    def tearDown(self):
        for window in self.windows:
            window.destroy()

    def window(self, mode):
        window = tools.ClockWindow(self.app, mode)
        for row in window.rows:
            row.counter.clock = self.clock
        self.windows.append(window)
        return window

    def add_row(self, window):
        window.add_button.clicked()
        row = window.rows[-1]
        row.counter.clock = self.clock
        return row

    def set_duration(self, row, seconds):
        for spin, value in zip(row.spins, [0, 0, seconds]):
            spin.set_value(value)

    def dispatch_ticks(self):
        tools.GLib.usleep(110000)
        while tools.GLib.MainContext.default().pending():
            tools.GLib.MainContext.default().iteration(False)

    def test_timer_controls_completion_restart_and_zero_reset(self):
        row = self.window("timer").rows[0]
        self.set_duration(row, 2)
        self.assertEqual(row.display.get_text(), "00:00:02")
        row.toggle.clicked()
        self.assertEqual(row.toggle.get_label(), "Pause")
        self.assertFalse(row.inputs.get_sensitive())
        source = row.tick_source
        self.clock.now = 0.5
        row.toggle.clicked()
        self.assertEqual(row.toggle.get_label(), "Resume")
        self.assertIsNone(row.tick_source)
        self.assertIsNone(tools.GLib.MainContext.default().find_source_by_id(source))
        self.clock.now = 10
        row.toggle.clicked()
        self.clock.now = 20
        with patch.object(row, "notify_finished") as notification:
            self.dispatch_ticks()
            notification.assert_called_once()
        self.assertEqual(row.display.get_text(), "00:00:00")
        self.assertEqual(row.status.get_text(), "Time's up")
        self.assertIsNone(row.tick_source)
        row.toggle.clicked()
        self.assertTrue(row.counter.running)
        self.assertEqual(row.counter.seconds(), 2)
        row.reset_button.clicked()
        self.assertEqual(row.status.get_text(), "Ready")
        self.assertEqual(row.counter.seconds(), 0)
        self.assertEqual([spin.get_value_as_int() for spin in row.spins], [0, 0, 0])
        self.assertFalse(row.counter.running)
        self.assertIsNone(row.tick_source)
        self.assertFalse(row.toggle.get_sensitive())
        self.assertTrue(row.inputs.get_sensitive())

    def test_zero_duration_disables_start(self):
        row = self.window("timer").rows[0]
        self.assertFalse(row.toggle.get_sensitive())

    def test_edited_duration_committed_on_start(self):
        row = self.window("timer").rows[0]
        row.spins[1].set_text("7")
        self.assertTrue(row.toggle.get_sensitive())
        row.toggle.clicked()
        self.assertEqual(row.counter.duration, 420)

    def test_reset_clears_uncommitted_input(self):
        row = self.window("timer").rows[0]
        row.spins[1].set_text("7")
        row.reset_button.clicked()
        self.assertEqual(row.spins[1].get_text(), "0")
        row.spins[1].update()
        self.assertEqual(row.counter.duration, 0)

    def test_stopwatch_controls_and_destroy_cleanup(self):
        window = self.window("stopwatch")
        row = window.rows[0]
        self.assertEqual(row.display.get_text(), "00:00:00.0")
        row.toggle.clicked()
        self.clock.now = 2.5
        row.toggle.clicked()
        self.assertEqual(row.display.get_text(), "00:00:02.5")
        self.assertEqual(row.toggle.get_label(), "Resume")
        row.reset_button.clicked()
        self.assertEqual(row.display.get_text(), "00:00:00.0")
        row.toggle.clicked()
        source = row.tick_source
        window.destroy()
        self.windows.remove(window)
        self.assertFalse(row.counter.running)
        self.assertIsNone(tools.GLib.MainContext.default().find_source_by_id(source))

    def test_multiple_stopwatches_are_independent(self):
        window = self.window("stopwatch")
        first = window.rows[0]
        second = self.add_row(window)
        first.toggle.clicked()
        self.clock.now = 2
        second.toggle.clicked()
        self.clock.now = 5
        first.toggle.clicked()
        self.clock.now = 8
        self.assertEqual(first.counter.seconds(), 5)
        self.assertEqual(second.counter.seconds(), 6)
        first.reset_button.clicked()
        self.assertEqual(first.counter.seconds(), 0)
        self.assertEqual(second.counter.seconds(), 6)
        self.assertTrue(second.counter.running)

    def test_multiple_timers_notify_separately_and_only_once(self):
        window = self.window("timer")
        first = window.rows[0]
        second = self.add_row(window)
        for row in window.rows:
            self.set_duration(row, 1)
            row.toggle.clicked()
        self.clock.now = 2
        with patch.object(self.app, "send_notification") as notification:
            self.dispatch_ticks()
            self.dispatch_ticks()
            self.assertEqual([call.args[0] for call in notification.call_args_list], ["timer-1", "timer-2"])
        self.assertTrue(first.counter.finished)
        self.assertTrue(second.counter.finished)
        self.assertEqual(self.sound.call_count, 2)

    def test_timer_reset_does_not_change_another_timer(self):
        window = self.window("timer")
        first = window.rows[0]
        second = self.add_row(window)
        self.set_duration(first, 10)
        self.set_duration(second, 20)
        first.toggle.clicked()
        second.toggle.clicked()
        self.clock.now = 3
        first.reset_button.clicked()
        self.assertEqual(first.counter.seconds(), 0)
        self.assertEqual(second.counter.seconds(), 17)
        self.assertTrue(second.counter.running)

    def test_remove_stops_only_selected_counter_and_never_reuses_ids(self):
        window = self.window("stopwatch")
        first = window.rows[0]
        second = self.add_row(window)
        first.toggle.clicked()
        second.toggle.clicked()
        source = first.tick_source
        first.remove_button.clicked()
        self.assertEqual(window.rows, [second])
        self.assertFalse(first.counter.running)
        self.assertIsNone(tools.GLib.MainContext.default().find_source_by_id(source))
        self.assertTrue(second.counter.running)
        third = self.add_row(window)
        self.assertEqual(third.number, 3)
        second.remove_button.clicked()
        third.remove_button.clicked()
        self.assertNotIn(window, self.app.get_windows())
        self.windows.remove(window)

    def test_close_hides_running_counters_until_reopened(self):
        window = self.window("stopwatch")
        first = window.rows[0]
        second = self.add_row(window)
        first.toggle.clicked()
        second.toggle.clicked()
        self.assertTrue(window.emit("delete-event", None))
        self.assertFalse(window.get_visible())
        self.assertIn(window, self.app.get_windows())
        self.clock.now = 25
        self.assertEqual(first.counter.seconds(), 25)
        self.assertEqual(second.counter.seconds(), 25)
        window.show_counters()
        self.assertTrue(window.get_visible())
        self.assertEqual(window.rows, [first, second])
        self.assertEqual(first.display.get_text(), "00:00:25.0")

    def test_hidden_timer_finishes_and_keeps_result_for_reopening(self):
        window = self.window("timer")
        row = window.rows[0]
        self.set_duration(row, 1)
        row.toggle.clicked()
        window.emit("delete-event", None)
        self.clock.now = 2
        with patch.object(self.app, "send_notification") as notification:
            self.dispatch_ticks()
            notification.assert_called_once()
            self.assertFalse(window.get_visible())
            self.assertIn(window, self.app.get_windows())
            window.show_counters()
            notification.assert_called_once()
        self.assertEqual(row.status.get_text(), "Time's up")
        self.assertIsNone(row.tick_source)
        self.sound.assert_called_once_with()

    def test_restarted_timer_plays_once_for_each_completion(self):
        row = self.window("timer").rows[0]
        self.set_duration(row, 1)
        with patch.object(self.app, "send_notification") as notification:
            for finished_at in [2, 4]:
                row.toggle.clicked()
                self.clock.now = finished_at
                self.dispatch_ticks()
                row.check_finished()
            self.assertEqual(notification.call_count, 2)
        self.assertEqual(self.sound.call_count, 2)

    def test_cancelled_timers_and_stopwatches_are_silent(self):
        timer = self.window("timer").rows[0]
        stopwatch = self.window("stopwatch").rows[0]
        self.set_duration(timer, 1)
        timer.toggle.clicked()
        timer.reset_button.clicked()
        stopwatch.toggle.clicked()
        self.clock.now = 2
        self.dispatch_ticks()
        stopwatch.toggle.clicked()
        stopwatch.reset_button.clicked()
        self.sound.assert_not_called()

    def test_audio_failure_does_not_prevent_notification(self):
        row = self.window("timer").rows[0]
        self.set_duration(row, 1)
        row.toggle.clicked()
        self.clock.now = 2
        self.sound.side_effect = tools._play_timer_sound
        with patch.object(tools.subprocess, "run", side_effect=FileNotFoundError("No audio player")):
            with patch.object(self.app, "send_notification") as notification:
                with self.assertLogs(tools.__name__, level="WARNING"):
                    self.dispatch_ticks()
                notification.assert_called_once()
        self.assertTrue(row.counter.finished)
        self.assertEqual(row.status.get_text(), "Time's up")

    def test_application_activation_reuses_hidden_window(self):
        app = self.app
        app.activate()
        window = app.get_windows()[0]
        self.windows.append(window)
        first = window.rows[0]
        first.counter.clock = self.clock
        first.toggle.clicked()
        window.emit("delete-event", None)
        self.clock.now = 3
        app.activate()
        self.assertEqual(app.get_windows(), [window])
        self.assertTrue(window.get_visible())
        self.assertIs(window.rows[0], first)
        self.assertEqual(first.display.get_text(), "00:00:03.0")

    def test_css_and_menu_build(self):
        provider = tools.Gtk.CssProvider()
        provider.load_from_data(tools.CSS)
        builder = tools.Gtk.Builder.new_from_file(str(WAYBAR_DIR / "clock_menu.xml"))
        self.assertEqual(len(builder.get_object("menu").get_children()), 3)


if __name__ == "__main__":
    unittest.main()
