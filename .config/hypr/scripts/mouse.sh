#!/usr/bin/env bash

set -euo pipefail

LOGFILE="$HOME/mouse_script.log"
MOUSE_NAME_DIR="$HOME/.local/share/hypr_mouse"
MOUSE_NAME_FILE="$MOUSE_NAME_DIR/mouse_name"
TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

# Error handler function
error_exit() {
    local msg="$1"
    echo "$(date '+%Y-%m-%d %H:%M:%S') $msg" >> "$LOGFILE"
    if [[ ! -x "$TROUBLESHOOT_WITH_PI" ]] ||
        ! "$TROUBLESHOOT_WITH_PI" \
            --source "${BASH_SOURCE[0]}" \
            --title "Mouse Script Error" \
            --body "$msg" \
            --log "$LOGFILE"; then
        if command -v notify-send &>/dev/null; then
            notify-send "Mouse Script Error" "$msg"
        fi
    fi
    exit 1
}

if [[ ! -r /proc/bus/input/devices ]]; then
    error_exit "Error: /proc/bus/input/devices not found or not readable."
fi

for cmd in awk sed head; do
    if ! command -v "$cmd" &>/dev/null; then
        error_exit "Error: Required command '$cmd' not found."
    fi
done

mouse_name=$(awk '
/^N: Name=/ {name=$0}
/^H: Handlers=/ && /mouse/ {print name}
' /proc/bus/input/devices | sed -E 's/N: Name="(.*)"/\1/' | head -n 1)

if [[ -z "$mouse_name" ]]; then
    error_exit "No mouse device found."
fi

# Ensure the persistent directory exists
mkdir -p "$MOUSE_NAME_DIR"

# Read previous mouse name if it exists
prev_mouse_name=""
if [[ -f "$MOUSE_NAME_FILE" ]]; then
    prev_mouse_name=$(<"$MOUSE_NAME_FILE")
fi

# Save current mouse name
echo "$mouse_name" > "$MOUSE_NAME_FILE"

# Check if the mouse name has changed
if [[ -n "$prev_mouse_name" && "$mouse_name" != "$prev_mouse_name" ]]; then
    change_msg="Mouse name changed: '$prev_mouse_name' -> '$mouse_name'"
    echo "$(date '+%Y-%m-%d %H:%M:%S') $change_msg" >> "$LOGFILE"
    if command -v notify-send &>/dev/null; then
        notify-send "Mouse Script" "$change_msg"
    fi
fi

# Notify on success
if command -v notify-send &>/dev/null; then
    notify-send "Mouse Script" "Mouse name found: $mouse_name"
fi

echo "$mouse_name"