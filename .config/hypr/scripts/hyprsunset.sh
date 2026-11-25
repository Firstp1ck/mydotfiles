#!/usr/bin/env bash
set -euo pipefail

state_file="${XDG_RUNTIME_DIR:-/tmp}/hyprsunset-warm-mode.state"

# Ensure the hyprsunset IPC daemon is running.
if ! pgrep -x hyprsunset >/dev/null; then
    hyprsunset >/dev/null 2>&1 &
    sleep 0.2
fi

if [[ -f "$state_file" ]]; then
    hyprctl hyprsunset identity
    rm -f "$state_file"
    notify-send "Default Color Mode"
else
    hyprctl hyprsunset temperature 4000
    : > "$state_file"
    notify-send "Warm Mode (4000K)"
fi
