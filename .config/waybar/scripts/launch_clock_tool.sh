#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
    timer)
        app_id='org.waybar.Timer'
        title='Timer'
        height=380
        ;;
    stopwatch)
        app_id='org.waybar.Timestop'
        title='Timestop'
        height=300
        ;;
    *)
        printf 'Usage: %s {timer|stopwatch}\n' "${0##*/}" >&2
        exit 2
        ;;
esac

exec "${HOME}/.config/waybar/scripts/launch_qt_gui.sh" \
    "^${app_id//./\\.}$" 420 "$height" "$title" \
    -- /usr/bin/python3 "${HOME}/.config/waybar/scripts/clock_tools.py" "$1"
