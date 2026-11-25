#!/usr/bin/env bash
# Launch wlogout with the shipped stylesheet (solid background).

set -u

readonly WLOGOUT_STYLE="$HOME/.config/wlogout/style.css"
readonly TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

if ! command -v wlogout >/dev/null 2>&1; then
    if [[ ! -x "$TROUBLESHOOT_WITH_PI" ]] ||
        ! "$TROUBLESHOOT_WITH_PI" \
            --source "${BASH_SOURCE[0]}" \
            --title "Power screen" \
            --body "wlogout is not installed." \
            --urgency critical; then
        command -v notify-send >/dev/null 2>&1 && \
            notify-send --urgency=critical "Power screen" "wlogout is not installed." || true
    fi
    exit 1
fi

exec wlogout --protocol layer-shell --css "$WLOGOUT_STYLE"
