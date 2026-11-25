#!/usr/bin/env bash
# Report LM Studio model status as one-line Waybar JSON.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lmstudio_cli.sh
source "$SCRIPT_DIR/lmstudio_cli.sh"

emit_status() {
    local text="$1"
    local tooltip="$2"

    jq -cn --arg text "$text" --arg tooltip "$tooltip" '{text: $text, tooltip: $tooltip}'
}

if ! LMS_CMD="$(lmstudio_resolve_cli)"; then
    emit_status "󰚩 N/A" $'LM Studio\nCLI not found\nRight click: choose a model after setup'
    exit 0
fi

if ! curl --fail --silent --max-time 2 "$LMSTUDIO_SERVER_URL/health" >/dev/null 2>&1; then
    emit_status "󰚩 Offline" $'LM Studio\nServer is offline\nRight click: choose a model'
    exit 0
fi

if ! ps_output="$(timeout --kill-after=1s 3s "$LMS_CMD" ps 2>/dev/null)"; then
    emit_status "󰚩 N/A" $'LM Studio\nModel status unavailable\nTry again after the backend is ready'
    exit 0
fi
loaded_model="$(awk 'NF && $1 != "IDENTIFIER" { print $1; exit }' <<<"$ps_output")"

if [[ -z "$loaded_model" ]]; then
    emit_status "󰚩 No Model" $'LM Studio\nNo model loaded\nRight click: choose a model'
else
    short_name="${loaded_model##*/}"
    short_name="${short_name%%-*}"
    short_name="${short_name:0:15}"
    tooltip=$'LM Studio\nModel: '"$loaded_model"$'\nLeft click: eject • Right click: choose model'
    emit_status "󰚩 $short_name" "$tooltip"
fi
