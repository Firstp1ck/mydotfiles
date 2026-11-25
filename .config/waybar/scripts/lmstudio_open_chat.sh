#!/usr/bin/env bash
# Script to open LM Studio GUI

set -euo pipefail

TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

notify_failure() {
    local body="$1"
    if [[ ! -x "$TROUBLESHOOT_WITH_PI" ]] ||
        ! "$TROUBLESHOOT_WITH_PI" \
            --source "${BASH_SOURCE[0]}" \
            --title "LM Studio" \
            --body "$body" \
            --urgency critical; then
        notify-send -u critical "LM Studio" "$body"
    fi
}

# Check if lmstudio GUI is available
LMSTUDIO_CMD=""
if command -v lmstudio &> /dev/null; then
    LMSTUDIO_CMD="lmstudio"
elif [ -f "/usr/sbin/lmstudio" ]; then
    LMSTUDIO_CMD="/usr/sbin/lmstudio"
else
    notify_failure "Error: LM Studio GUI not found"
    exit 1
fi

# Launch LM Studio GUI
"$LMSTUDIO_CMD" &

exit 0

