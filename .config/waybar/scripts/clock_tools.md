# Clock tools

Right-click the Waybar clock for Calendar, Timer, or Timestop. Left-click still opens GNOME Calendar.

- Use **+ Add** to create multiple independent counters in the same window. The list scrolls when it outgrows the window. Timer and Timestop can run together.
- Timer has hours, minutes, and seconds inputs. Each countdown sends its own numbered completion notification and plays one short completion chime. Timestop displays elapsed time to tenths of a second.
- Start, pause, and resume each counter separately. **Reset** stops that counter and sets it to zero, including the timer's duration fields. Set a new duration before starting a reset timer.
- **Remove** stops and deletes only that counter. Removing the last counter closes the application.
- Closing the window hides it without stopping its counters. Open it again from Waybar to see the same running, paused, or finished counters. Timer notifications and sounds still work while the window is hidden.
- Counters stay in memory for the desktop session. They do not survive logout, process termination, or reboot.
- Both counters include time spent suspended and ignore wall-clock adjustments. Timer notifications appear after resume if the deadline passed during suspend.

The tools use the existing Hyprland floating-window launcher and system Python with GTK 3/PyGObject. Sound uses the installed `canberra-gtk-play` and the system's `complete` event sound. Playback runs separately from the UI, respects system volume and mute settings, and times out after five seconds. Audio failure does not prevent the desktop notification. No additional packages were needed on this machine.

Run tests from the dotfiles root:

```sh
/usr/bin/python3 -m unittest discover -s .config/waybar/tests -p 'test_clock_tools.py' -v
shellcheck .config/waybar/scripts/launch_clock_tool.sh
```

GUI tests are skipped when no display is available.
