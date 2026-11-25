#!/usr/bin/env bash

# Script to sync Hue lights with the color at the top middle of one output.
# Usage: hue_sync_monitor.sh [LIGHT ...]
# HUE_MONITOR (personal.env) names the output from `hyprctl monitors`.
# Lights come from the arguments, otherwise from HUE_LIGHTS, a comma-separated
# list of openhue light names (names may contain spaces).
# Uses grim to capture a region and ImageMagick to extract the color
# Then uses openhue CLI to set the light colors

set -uo pipefail

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env
MONITOR="$(require_personal_var HUE_MONITOR)" || exit 1

# grim captures the output in its native pixels, so the crop uses the live
# mode size of that output rather than a fixed resolution.
if ! monitor_size="$(hyprctl monitors -j | jq -er --arg name "$MONITOR" '.[] | select(.name == $name) | "\(.width) \(.height)"')"; then
    echo "Error: output $MONITOR not found in hyprctl monitors" >&2
    exit 1
fi
read -r MONITOR_WIDTH MONITOR_HEIGHT <<<"$monitor_size"
CAPTURE_WIDTH=50
CAPTURE_HEIGHT=50
CAPTURE_X=$((MONITOR_WIDTH / 2 - CAPTURE_WIDTH / 2))  # Middle of screen horizontally
CAPTURE_Y=$((MONITOR_HEIGHT / 100))  # Upper-middle area (1% from top) to avoid UI elements
CHECK_INTERVAL=5  # Check color every 5 seconds
PID_FILE="/tmp/hue_sync_monitor.pid"
RUNNING=true
OWNS_PID_FILE=false

# Temporary file for screenshot
TEMP_SCREENSHOT=$(mktemp /tmp/hue_sync_XXXXXX.png)
# Cleanup must not replace the exit status: a configuration error stays a
# failure. INT and TERM are the normal way to stop the loop, so they exit 0.
trap 'cleanup' EXIT
trap 'echo "Stopping hue sync monitor..." >&2; exit 0' INT TERM

# Remove the screenshot, and the PID file only when this process wrote it, so
# a refused second start leaves the running instance's marker in place.
cleanup() {
    RUNNING=false
    rm -f "$TEMP_SCREENSHOT"
    if [ "$OWNS_PID_FILE" = true ]; then
        rm -f "$PID_FILE"
    fi
}

# Function to get color from monitor position
get_color_from_monitor() {
    local monitor=$1
    local x=$2
    local y=$3
    local width=$4
    local height=$5

    # Capture the region using grim
    # grim -g "${x},${y} ${width}x${height}" "$TEMP_SCREENSHOT" -o "$monitor" 2>/dev/null || {
    #     # Fallback: capture full screen and crop
    #     grim -o "$monitor" "$TEMP_SCREENSHOT" 2>/dev/null
    #     convert "$TEMP_SCREENSHOT" -crop "${width}x${height}+${x}+${y}" +repage "$TEMP_SCREENSHOT"
    # }

    # Capture the specific region - grim doesn't support -o with -g, so we need to capture full screen first
    if ! grim -o "$monitor" "$TEMP_SCREENSHOT" 2>/dev/null; then
        echo "Error: Failed to capture screenshot from monitor $monitor" >&2
        return 1
    fi

    # Crop to the specific region
    if ! convert "$TEMP_SCREENSHOT" -crop "${width}x${height}+${x}+${y}" +repage "$TEMP_SCREENSHOT" 2>/dev/null; then
        echo "Error: Failed to process screenshot with ImageMagick" >&2
        return 1
    fi

    # Get the average color in hex format
    convert "$TEMP_SCREENSHOT" -scale 1x1 -format "%[hex:p{0,0}]" info: | tr '[:lower:]' '[:upper:]'
}

# Default lights to control
DEFAULT_LIGHTS=()
if [ -n "${HUE_LIGHTS:-}" ]; then
    IFS=',' read -ra DEFAULT_LIGHTS <<<"$HUE_LIGHTS"
fi

# Function to get time-based brightness multiplier
# Returns a multiplier (0-100) based on time of day
get_time_brightness_multiplier() {
    local current_hour
    current_hour=$(date +%H)
    local hour=$((10#$current_hour))  # Force decimal interpretation

    # Day time (9:00 - 17:00): 100% brightness
    if [ $hour -ge 9 ] && [ $hour -lt 17 ]; then
        echo 100
    # Morning/Evening (6:00 - 9:00 and 17:00 - 22:00): 70% brightness
    elif { [ $hour -ge 6 ] && [ $hour -lt 9 ]; } || { [ $hour -ge 17 ] && [ $hour -lt 22 ]; }; then
        echo 70
    # Night (22:00 - 6:00): 40% brightness
    else
        echo 40
    fi
}

# Function to calculate brightness from hex color (0-100)
# Uses relative luminance formula: L = 0.2126*R + 0.7152*G + 0.0722*B
# Adjusts brightness based on time of day
calculate_brightness() {
    local hex_color=$1
    # Remove # if present
    hex_color=${hex_color#\#}

    # Extract RGB components (hex color is 6 digits)
    local r_hex=${hex_color:0:2}
    local g_hex=${hex_color:2:2}
    local b_hex=${hex_color:4:2}

    # Convert hex to decimal
    local r=$((0x$r_hex))
    local g=$((0x$g_hex))
    local b=$((0x$b_hex))

    # Calculate relative luminance using formula: L = (0.2126*R + 0.7152*G + 0.0722*B) / 255
    # Using integer arithmetic: (2126*R + 7152*G + 722*B) / 255
    # This gives a value in 0-10000 range (max when R=G=B=255)
    local luminance_scaled=$(( (2126 * r + 7152 * g + 722 * b) / 255 ))

    # Map luminance (0-10000 range) to base brightness (20-100 range)
    # Minimum brightness 20% for visibility, maximum 100%
    # Formula: brightness = 20 + (luminance_scaled * 80 / 10000)
    local base_brightness=$(( 20 + (luminance_scaled * 80 / 10000) ))

    # Get time-based multiplier
    local time_multiplier
    time_multiplier=$(get_time_brightness_multiplier)

    # Apply time-based adjustment: brightness = base_brightness * time_multiplier / 100
    local brightness=$(( base_brightness * time_multiplier / 100 ))

    # Ensure brightness is within valid range (20-100)
    if [ $brightness -lt 20 ]; then
        brightness=20
    elif [ $brightness -gt 100 ]; then
        brightness=100
    fi

    echo "$brightness"
}

# Function to set Hue light color
set_hue_color() {
    local color=$1
    local brightness=$2
    shift 2
    local lights=("$@")

    if [ ${#lights[@]} -eq 0 ]; then
        # Use default lights
        lights=("${DEFAULT_LIGHTS[@]}")
        echo "Using default lights: ${lights[*]}"
    fi

    # Set color and brightness for each light
    for light in "${lights[@]}"; do
        if openhue set light "$light" --on --rgb "#$color" --brightness "$brightness" 2>/dev/null; then
            echo "[$(date +%H:%M:%S)] Updated '$light' to #$color at ${brightness}%"
        else
            echo "[$(date +%H:%M:%S)] Failed to update '$light'" >&2
        fi
    done
}

# Main execution - continuous loop
main() {
    # Check dependencies
    if ! command -v grim &> /dev/null; then
        echo "Error: grim is not installed" >&2
        exit 1
    fi

    if ! command -v convert &> /dev/null; then
        echo "Error: ImageMagick (convert) is not installed" >&2
        exit 1
    fi

    if ! command -v openhue &> /dev/null; then
        echo "Error: openhue CLI is not installed" >&2
        exit 1
    fi

    # Get lights to control
    local lights=("$@")
    if [ ${#lights[@]} -eq 0 ]; then
        lights=("${DEFAULT_LIGHTS[@]}")
    fi
    if [ ${#lights[@]} -eq 0 ]; then
        echo "HUE_LIGHTS is not set; add it to ~/.config/dotfiles/personal.env" >&2
        exit 1
    fi

    # Check if already running
    if [ -f "$PID_FILE" ]; then
        local old_pid
        old_pid=$(cat "$PID_FILE" 2>/dev/null || echo "")
        if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
            echo "Error: hue_sync_monitor is already running (PID: $old_pid)" >&2
            exit 1
        fi
    fi

    # Write PID file
    echo $$ > "$PID_FILE"
    OWNS_PID_FILE=true

    echo "Starting hue sync monitor for lights: ${lights[*]}"
    echo "Monitoring $MONITOR at position ($CAPTURE_X, $CAPTURE_Y)"
    echo "Check interval: ${CHECK_INTERVAL} seconds"
    echo "Press Ctrl+C to stop"
    echo ""

    local last_color=""

    # Main loop
    while [ "$RUNNING" = true ]; do
        # Get color from monitor
        local color
        color=$(get_color_from_monitor "$MONITOR" "$CAPTURE_X" "$CAPTURE_Y" "$CAPTURE_WIDTH" "$CAPTURE_HEIGHT" 2>/dev/null || echo "")

        if [ -z "$color" ]; then
            # If capture failed, wait and try again
            sleep "$CHECK_INTERVAL"
            continue
        fi

        # Only update if color has changed
        if [ "$color" != "$last_color" ]; then
            # Calculate brightness from the color (includes time-based adjustment)
            local brightness
            brightness=$(calculate_brightness "$color")

            # Get time info for logging
            local current_time
            current_time=$(date +%H:%M:%S)
            local time_multiplier
            time_multiplier=$(get_time_brightness_multiplier)

            echo "[$current_time] Color changed: #$last_color -> #$color (brightness: ${brightness}%, multiplier: ${time_multiplier}%)"

            # Update lights
            set_hue_color "$color" "$brightness" "${lights[@]}"

            last_color="$color"
        fi

        # Wait before next check
        sleep "$CHECK_INTERVAL"
    done
}

# Run main function with all arguments
main "$@"
