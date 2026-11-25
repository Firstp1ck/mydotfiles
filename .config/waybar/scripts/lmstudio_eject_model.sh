#!/usr/bin/env bash
# Unload the currently active LM Studio model from the Waybar module.

set -euo pipefail

TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

notify_failure() {
    local title="$1"
    local body="$2"
    if [[ ! -x "$TROUBLESHOOT_WITH_PI" ]] ||
        ! "$TROUBLESHOOT_WITH_PI" \
            --source "${BASH_SOURCE[0]}" \
            --title "$title" \
            --body "$body" \
            --urgency critical; then
        notify-send -u critical "$title" "$body"
    fi
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lmstudio_cli.sh
source "$SCRIPT_DIR/lmstudio_cli.sh"

if ! LMS_CMD="$(lmstudio_resolve_cli)"; then
    notify_failure \
        "LM Studio CLI unavailable" \
        "The 'lms' command was not found. Install or repair LM Studio/llmster."
    exit 1
fi

PS_OUTPUT=""
if ! PS_OUTPUT=$("$LMS_CMD" ps 2>/dev/null); then
    notify_failure \
        "LM Studio" \
        "Could not determine the currently loaded model."
    exit 1
fi

CURRENT_MODEL=$(awk 'NF && $1 != "IDENTIFIER" { print $1; exit }' <<< "$PS_OUTPUT")
if [ -z "$CURRENT_MODEL" ]; then
    notify-send -u normal "LM Studio" "No model is currently loaded."
    exit 0
fi

if "$LMS_CMD" unload "$CURRENT_MODEL"; then
    notify-send -u normal "LM Studio" "Model ejected: $CURRENT_MODEL"
else
    notify_failure "LM Studio" "Failed to eject model: $CURRENT_MODEL"
    exit 1
fi
