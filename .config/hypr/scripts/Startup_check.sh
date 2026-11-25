#!/usr/bin/env bash
# Usage: Startup_check.sh [--check-wallpaper]
# sources_lua/autostart.lua passes --check-wallpaper only when it started the
# wallpaper randomizer, so an unconfigured randomizer is not a failure.

check_wallpaper=false
if [[ "${1:-}" == "--check-wallpaper" ]]; then
    check_wallpaper=true
fi

sleep 5 # Wait for 5 seconds to allow processes to start

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

notify_failure() {
    local title="$1"
    local body="$2"

    if [[ -x "$TROUBLESHOOT_WITH_PI" ]] &&
        "$TROUBLESHOOT_WITH_PI" \
            --source "${BASH_SOURCE[0]}" \
            --title "$title" \
            --body "$body" \
            --urgency critical; then
        return 0
    fi
    notify-send -u critical "$title" "$body"
}

# Function to check if a process is running
check_process() {
    # Check if process is installed otherwise skip
    if ! command -v "$1" &>/dev/null; then
        return 0
    fi

    # Check if the process is running
    local process_name="$1"
    if ! pgrep -f "$process_name" >/dev/null; then
        notify_failure "Autostart Warning" "Process '$process_name' is not running!"
        return 1
    fi
    return 0
}

check_wallpaper_change() {
    # Wait for the wallpaper script's completion marker instead of assuming
    # it has finished when the other startup checks begin.
    local timeout=30
    local interval=1
    local elapsed=0

    while [ ! -f "/tmp/wallpaper-change-ran" ]; do
        if [ "$elapsed" -ge "$timeout" ]; then
            notify_failure "Autostart Warning" "Wallpaper change script did not finish within ${timeout} seconds!"
            return 1
        fi
        sleep "$interval"
        elapsed=$((elapsed + interval))
    done
    return 0
}

check_xdg_desktop_portal() {
    local checker="$SCRIPT_DIR/check_xdg_desktop_portal.sh"

    if [ ! -x "$checker" ]; then
        notify_failure "Autostart Warning" "XDG desktop portal checker is missing or not executable!"
        return 1
    fi

    if ! "$checker"; then
        notify_failure "Autostart Warning" "Failed to recover xdg-desktop-portal.service!"
        return 1
    fi

    return 0
}

# Processes started by sources_lua/autostart.lua. Optional starts from
# sources_specific_lua/autostart.lua are not checked here.
processes=(
    "polkitd"
    "nm-applet"
    "hyprpaper"
    "pypr"
    "wl-clip-persist"
    "wl-clipboard-history"
    "swaync"
    "hypridle"
    "xwaylandvideobridge"
    "waybar"
    "hyprsunset"
    "kitty"
    "fcitx5"
    "bluetoothd"
)

# Counter for failed processes
failed=0

# Num Lock comes from input.numlock_by_default in sources_lua/input.lua, so
# there is no startup step to check.

if [[ "$check_wallpaper" == true ]] && ! check_wallpaper_change; then
    ((failed++))
fi

# Check and recover xdg-desktop-portal before notifying about a failure
if ! check_xdg_desktop_portal; then
    ((failed++))
fi

# Check each process
for process in "${processes[@]}"; do
    if ! check_process "$process"; then
        ((failed++))
    fi
done

# Final summary notification if any process failed
if [ $failed -gt 0 ]; then
    notify_failure "Autostart Status" "$failed processes failed to start!"
else
    notify-send -u normal "Autostart Status" "Startup checks passed."
fi

# Clearing all temp files
rm -f /tmp/wallpaper-change-ran
