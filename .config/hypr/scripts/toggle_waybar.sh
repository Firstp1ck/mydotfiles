#!/usr/bin/env bash

STATE_FILE="/tmp/waybar_toggle_state"

# Define the visible and hidden config paths.
VISIBLE_CONFIG="${XDG_CACHE_HOME:-$HOME/.cache}/waybar/config.generated.jsonc"
LEGACY_VISIBLE_CONFIG="$HOME/.config/waybar/config.jsonc"
HIDDEN_CONFIG="$HOME/.config/waybar/hidden_config.jsonc"
WAYBAR_LAUNCHER="$HOME/.config/waybar/scripts/waybar_launch.sh"

stop_waybar_config() {
    local config="$1"
    pkill -f "waybar -c ${config}" 2>/dev/null || true
}

if [ -f "$STATE_FILE" ]; then
    # Currently hidden, switch to visible
    rm "$STATE_FILE"
    stop_waybar_config "$HIDDEN_CONFIG"
    if [ -x "$WAYBAR_LAUNCHER" ]; then
        "$WAYBAR_LAUNCHER" &
    else
        waybar -c "$HOME/.config/waybar/config.jsonc" &
    fi
else
    # Currently visible, switch to hidden
    touch "$STATE_FILE"
    stop_waybar_config "$VISIBLE_CONFIG"
    stop_waybar_config "$LEGACY_VISIBLE_CONFIG"
    waybar -c "$HIDDEN_CONFIG" &
fi