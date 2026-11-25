#!/usr/bin/env bash
# Script to change LM Studio model

set -euo pipefail

MODEL_NAME="${1:?Usage: lmstudio_change_model.sh <model-key>}"
TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

# LMSTUDIO_AUTOSTART=1 starts llmster and the server when they are offline;
# LMSTUDIO_SERVER_CORS=1 adds --cors, which lets any web page call the server.
if [[ -r "$HOME/.local/scripts/lib/personal_env.sh" ]]; then
    # shellcheck source=/dev/null
    . "$HOME/.local/scripts/lib/personal_env.sh" && load_personal_env
fi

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

server_is_ready() {
    curl --fail --silent --max-time 2 "$LMSTUDIO_SERVER_URL/health" >/dev/null 2>&1
}

# Start llmster and the server on demand, then wait up to 20 seconds for health.
if ! server_is_ready && [[ "${LMSTUDIO_AUTOSTART:-0}" != 1 ]]; then
    notify_failure \
        "LM Studio server offline" \
        "Start it with 'lms server start --port $LMSTUDIO_PORT', or set LMSTUDIO_AUTOSTART=1 in personal.env."
    exit 1
fi

if ! server_is_ready; then
    notify-send -u normal "LM Studio" "Server is offline. Starting llmster..."

    DAEMON_START_OUTPUT=""
    if ! DAEMON_START_OUTPUT=$(timeout 30s "$LMS_CMD" daemon up 2>&1); then
        ERROR_SUMMARY=${DAEMON_START_OUTPUT%%$'\n'*}
        ERROR_MESSAGE="Cannot start llmster. Install or repair the LM Studio headless daemon."
        if [ -n "$ERROR_SUMMARY" ]; then
            ERROR_MESSAGE+=$'\n\n'"$ERROR_SUMMARY"
        fi
        notify_failure "LM Studio daemon unavailable" "$ERROR_MESSAGE"
        exit 1
    fi

    notify-send -u normal "LM Studio" "Starting local server..."
    SERVER_START_OUTPUT=""
    server_args=(server start --port "$LMSTUDIO_PORT")
    if [[ "${LMSTUDIO_SERVER_CORS:-0}" == 1 ]]; then
        server_args+=(--cors)
    fi
    if ! SERVER_START_OUTPUT=$(timeout 15s "$LMS_CMD" "${server_args[@]}" 2>&1); then
        ERROR_SUMMARY=${SERVER_START_OUTPUT%%$'\n'*}
        ERROR_MESSAGE="llmster is running, but the local server could not start."
        if [ -n "$ERROR_SUMMARY" ]; then
            ERROR_MESSAGE+=$'\n\n'"$ERROR_SUMMARY"
        fi
        notify_failure "LM Studio server unavailable" "$ERROR_MESSAGE"
        exit 1
    fi

    for _ in {1..40}; do
        server_is_ready && break
        sleep 0.5
    done

    if ! server_is_ready; then
        notify_failure \
            "LM Studio server unavailable" \
            "The backend started but port $LMSTUDIO_PORT did not become healthy within 20 seconds."
        exit 1
    fi
fi

# Avoid unloading and reloading the requested model when it is already active.
CURRENT_MODEL=$("$LMS_CMD" ps 2>/dev/null | awk 'NR > 1 && NF { print $1; exit }' || true)
if [ "$CURRENT_MODEL" = "$MODEL_NAME" ]; then
    notify-send -u normal "LM Studio" "Model already loaded: $MODEL_NAME"
    exit 0
fi

# Unload the current model before loading the requested one.
if [ -n "$CURRENT_MODEL" ]; then
    "$LMS_CMD" unload "$CURRENT_MODEL" 2>/dev/null || true
    sleep 2
fi

# Load new model using LM Studio defaults/app presets
# (do not force --gpu/--context-length here)
notify-send -u normal "LM Studio" "Loading model: $MODEL_NAME"
if "$LMS_CMD" load "$MODEL_NAME" -y; then
    notify-send -u normal "LM Studio" "Model loaded: $MODEL_NAME"
else
    notify_failure "LM Studio" "Failed to load model: $MODEL_NAME"
    exit 1
fi

exit 0

