#!/usr/bin/env bash
# Complete X11 focus for Wine's native menu (WM_HINTS input=False).
set -euo pipefail

pid="${1:-}"
[[ "$pid" =~ ^[0-9]+$ ]] || exit 1
command -v xdotool >/dev/null 2>&1 || exit 0

while IFS= read -r window; do
    width=0
    height=0
    while IFS='=' read -r key value; do
        case "$key" in
            WIDTH) width="$value" ;;
            HEIGHT) height="$value" ;;
        esac
    done < <(xdotool getwindowgeometry --shell "$window" 2>/dev/null)
    [[ "$width" =~ ^[0-9]+$ && "$height" =~ ^[0-9]+$ ]] || continue
    if (( width > 1 && width <= 500 && height > 1 && height <= 600 )); then
        xdotool windowfocus "$window"
        exit 0
    fi
done < <(xdotool search --all --onlyvisible --pid "$pid" --name '^Battle\.net$' 2>/dev/null)
