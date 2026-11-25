#!/usr/bin/python3
"""Small timer and stopwatch windows for the Waybar clock menu."""

from __future__ import annotations

import argparse
import logging
import math
import subprocess
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk


def elapsed_clock() -> float:
    # CLOCK_BOOTTIME includes suspend and is unaffected by wall-clock changes.
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def format_time(seconds: float, *, countdown: bool) -> str:
    units = math.ceil(max(0, seconds)) if countdown else int(max(0, seconds) * 10)
    whole = units if countdown else units // 10
    hours, remainder = divmod(whole, 3600)
    minutes, secs = divmod(remainder, 60)
    text = f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return text if countdown else f"{text}.{units % 10}"


def _play_timer_sound() -> None:
    try:
        subprocess.run(
            ["canberra-gtk-play", "--id=complete", "--description=Timer finished", "--loop=1"],
            check=True, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logging.getLogger(__name__).warning("Timer sound could not be played: %s", exc)


def play_timer_sound() -> None:
    # Audio playback must not block GTK or delay other counters.
    threading.Thread(target=_play_timer_sound, name="waybar-timer-sound", daemon=True).start()


class Counter:
    def __init__(self, *, countdown: bool, duration: float = 0, clock=elapsed_clock):
        self.countdown = countdown
        self.clock = clock
        self.reset(duration)

    @property
    def running(self) -> bool:
        return self.started_at is not None

    def elapsed(self) -> float:
        return self.accumulated + (self.clock() - self.started_at if self.running else 0)

    def seconds(self) -> float:
        elapsed = self.elapsed()
        return max(0, self.duration - elapsed) if self.countdown else elapsed

    def start(self) -> bool:
        if self.running or self.finished or (self.countdown and self.duration <= 0):
            return False
        self.started_at = self.clock()
        return True

    def pause(self) -> None:
        self.accumulated = self.elapsed()
        self.started_at = None

    def reset(self, duration: float = 0) -> None:
        self.duration = max(0, duration)
        self.accumulated = 0.0
        self.started_at = None
        self.finished = False

    def finish_if_due(self) -> bool:
        if self.countdown and self.running and self.seconds() <= 0:
            self.pause()
            self.finished = True
            return True
        return False


CSS = b"""
window.clock-tool, window.clock-tool headerbar {
    background: #11111b;
    color: #cdd6f4;
}
window.clock-tool decoration { margin: 0; padding: 0; box-shadow: none; }
window.clock-tool headerbar { box-shadow: none; border-bottom: none; }
.clock-tool .time-display {
    font-family: "JetBrainsMono Nerd Font", monospace;
    font-size: 32px;
    font-weight: normal;
    color: #96d8ff;
}
.clock-tool .status, .clock-tool .unit { color: #a6adc8; font-size: 12px; }
.clock-tool .counter-card {
    padding: 14px;
    border: 1px solid #313244;
    border-radius: 8px;
}
.clock-tool button, .clock-tool spinbutton {
    background: #1e1e2e;
    color: #cdd6f4;
    border: 1px solid #313244;
    border-radius: 6px;
    box-shadow: none;
    text-shadow: none;
}
.clock-tool button:hover { background: #313244; }
.clock-tool button.suggested-action { color: #96d8ff; border-color: #96d8ff; }
.clock-tool button:disabled, .clock-tool spinbutton:disabled { color: #6c7086; }
"""


class CounterRow(Gtk.Box):
    def __init__(self, window, number: int):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.window = window
        self.number = number
        self.name = f"{window.get_title()} {number}"
        self.counter = Counter(countdown=window.mode == "timer")
        self.tick_source = None
        self.get_style_context().add_class("counter-card")
        self.connect("destroy", self.on_destroy)

        heading = Gtk.Box(spacing=10)
        heading.pack_start(Gtk.Label(label=self.name, xalign=0), True, True, 0)
        self.remove_button = Gtk.Button(label="Remove")
        self.remove_button.set_tooltip_text("Stop and remove this counter")
        self.remove_button.connect("clicked", lambda _button: window.remove_counter(self))
        heading.pack_end(self.remove_button, False, False, 0)
        self.pack_start(heading, False, False, 0)

        content = self
        self.display = Gtk.Label()
        self.display.get_style_context().add_class("time-display")
        content.pack_start(self.display, False, False, 0)

        self.inputs = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER)
        self.spins = []
        if self.counter.countdown:
            for unit, maximum in [("Hours", 99), ("Minutes", 59), ("Seconds", 59)]:
                column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                label = Gtk.Label(label=unit)
                label.get_style_context().add_class("unit")
                spin = Gtk.SpinButton.new_with_range(0, maximum, 1)
                spin.set_numeric(True)
                spin.set_width_chars(2)
                spin.get_accessible().set_name(unit)
                self.spins.append(spin)
                column.pack_start(label, False, False, 0)
                column.pack_start(spin, False, False, 0)
                self.inputs.pack_start(column, False, False, 0)
            content.pack_start(self.inputs, False, False, 0)
            for spin in self.spins:
                spin.connect("value-changed", self.on_duration_changed)
                spin.connect("changed", self.on_duration_edited)

        controls = Gtk.Box(spacing=10, homogeneous=True)
        self.toggle = Gtk.Button(label="Start")
        self.toggle.get_style_context().add_class("suggested-action")
        self.toggle.connect("clicked", self.on_toggle)
        self.reset_button = Gtk.Button(label="Reset")
        self.reset_button.connect("clicked", self.on_reset)
        controls.pack_start(self.toggle, True, True, 0)
        controls.pack_start(self.reset_button, True, True, 0)
        content.pack_start(controls, False, False, 0)

        self.status = Gtk.Label()
        self.status.get_style_context().add_class("status")
        content.pack_start(self.status, False, False, 0)
        self.refresh()

    def duration(self) -> int:
        hours, minutes, seconds = (spin.get_value_as_int() for spin in self.spins)
        return hours * 3600 + minutes * 60 + seconds

    def on_duration_edited(self, _spin) -> None:
        if self.inputs.get_sensitive():
            texts = [spin.get_text() for spin in self.spins]
            self.toggle.set_sensitive(any(text.isdigit() and text.strip("0") for text in texts))

    def on_duration_changed(self, _spin) -> None:
        self.counter.reset(self.duration())
        self.refresh()

    def notify_finished(self) -> None:
        notification = Gio.Notification.new(f"{self.name} finished")
        duration = format_time(self.counter.duration, countdown=True)
        notification.set_body(f"Your {duration} timer is up.")
        notification.set_icon(Gio.ThemedIcon.new("alarm-symbolic"))
        notification.set_priority(Gio.NotificationPriority.HIGH)
        self.window.get_application().send_notification(f"timer-{self.number}", notification)

    def check_finished(self) -> None:
        if self.counter.finish_if_due():
            play_timer_sound()
            self.notify_finished()

    def on_toggle(self, _button) -> None:
        if self.counter.running:
            self.check_finished()
            self.counter.pause()
            self.stop_ticks()
        else:
            if self.counter.finished:
                self.counter.reset(self.counter.duration)
            if self.counter.countdown and self.counter.accumulated == 0:
                # Commit any text still being edited before reading the duration.
                for spin in self.spins:
                    spin.update()
                self.counter.reset(self.duration())
            if self.counter.start():
                self.tick_source = GLib.timeout_add(100, self.on_tick)
        self.refresh()

    def on_tick(self) -> bool:
        self.check_finished()
        self.refresh()
        if not self.counter.running:
            self.tick_source = None
            return GLib.SOURCE_REMOVE
        return GLib.SOURCE_CONTINUE

    def stop_ticks(self) -> None:
        if self.tick_source is not None:
            GLib.source_remove(self.tick_source)
            self.tick_source = None

    def on_reset(self, _button) -> None:
        self.stop_ticks()
        for spin in self.spins:
            spin.set_value(0)
            spin.set_text("0")
        self.counter.reset()
        self.refresh()

    def on_destroy(self, _widget) -> None:
        self.stop_ticks()
        self.counter.pause()

    def refresh(self) -> None:
        counter = self.counter
        self.display.set_text(format_time(counter.seconds(), countdown=counter.countdown))
        paused = not counter.running and counter.accumulated > 0 and not counter.finished
        self.toggle.set_label("Pause" if counter.running else "Resume" if paused else "Start")
        self.inputs.set_sensitive(not counter.running and not paused)
        self.toggle.set_sensitive(not counter.countdown or counter.duration > 0)
        if counter.finished:
            status = "Time's up"
        elif counter.running:
            status = "Running"
        else:
            status = "Paused" if paused else "Ready"
        self.status.set_text(status)


class ClockWindow(Gtk.ApplicationWindow):
    def __init__(self, app, mode: str):
        title = "Timer" if mode == "timer" else "Timestop"
        super().__init__(application=app, title=title, resizable=False)
        self.mode = mode
        self.rows = []
        self.next_number = 1
        self.set_default_size(420, -1)
        self.get_style_context().add_class("clock-tool")
        self.connect("delete-event", self.on_close)
        self.connect("destroy", self.on_destroy)

        header = Gtk.HeaderBar(title=title)
        self.add_button = Gtk.Button(label="+ Add")
        self.add_button.set_tooltip_text(f"Add another {title.lower()}")
        self.add_button.connect("clicked", lambda _button: self.add_counter())
        header.pack_start(self.add_button)
        close = Gtk.Button(label="×")
        close.set_tooltip_text("Hide window; counters keep running")
        close.get_accessible().set_name("Hide window")
        close.connect("clicked", lambda _button: self.close())
        header.pack_end(close)
        self.set_titlebar(header)

        scroller = Gtk.ScrolledWindow()
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_propagate_natural_height(True)
        scroller.set_max_content_height(520)
        self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, margin=12)
        scroller.add(self.content)
        self.add(scroller)
        self.add_counter()

    def add_counter(self):
        row = CounterRow(self, self.next_number)
        self.next_number += 1
        self.rows.append(row)
        self.content.pack_start(row, False, False, 0)
        row.show_all()
        return row

    def remove_counter(self, row) -> None:
        self.rows.remove(row)
        row.destroy()
        if not self.rows:
            self.destroy()

    def on_close(self, _window, _event) -> bool:
        # Hidden GtkApplication windows still hold the application alive, including
        # after the last timer finishes. Destroying them would discard that state.
        self.hide()
        return True

    def on_destroy(self, _window) -> None:
        for row in self.rows:
            row.destroy()
        self.rows.clear()

    def show_counters(self) -> None:
        for row in self.rows:
            row.check_finished()
            row.refresh()
        self.show_all()
        self.present()


class ClockApplication(Gtk.Application):
    def __init__(self, mode: str):
        self.mode = mode
        app_id = "org.waybar.Timer" if mode == "timer" else "org.waybar.Timestop"
        super().__init__(application_id=app_id, flags=Gio.ApplicationFlags.FLAGS_NONE)

    def do_activate(self) -> None:
        windows = self.get_windows()
        window = windows[0] if windows else None
        if window is None:
            provider = Gtk.CssProvider()
            provider.load_from_data(CSS)
            Gtk.StyleContext.add_provider_for_screen(
                Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            window = ClockWindow(self, self.mode)
        window.show_counters()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("timer", "stopwatch"))
    args = parser.parse_args()
    app = ClockApplication(args.mode)
    # GTK 3 uses the program name as its Wayland app_id, not the GApplication ID.
    GLib.set_prgname(app.get_application_id())
    GLib.set_application_name("Timer" if args.mode == "timer" else "Timestop")
    return app.run([])


if __name__ == "__main__":
    raise SystemExit(main())
