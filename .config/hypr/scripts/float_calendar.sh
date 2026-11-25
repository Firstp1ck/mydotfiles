#!/usr/bin/env bash
set -euo pipefail

exec "${HOME}/.config/waybar/scripts/launch_qt_gui.sh" \
    '^org\.gnome\.Calendar$' \
    80% 80% \
    "GNOME Calendar" \
    -- gnome-calendar
