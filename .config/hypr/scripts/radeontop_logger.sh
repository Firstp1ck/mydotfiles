#!/usr/bin/env bash
set -euo pipefail

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env
BUS="$(require_personal_var RADEONTOP_BUS)" || exit 1

INTERVAL_SECONDS="5"
MAX_LINES="5000"
LOG_FILE="${XDG_STATE_HOME:-$HOME/.local/state}/radeontop/radeontop.log"
TRIM_INTERVAL_SECONDS="300"
LOCK_FILE="${XDG_RUNTIME_DIR:-/tmp}/radeontop-logger.lock"

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
    exit 0
fi

mkdir -p "$(dirname "$LOG_FILE")"
touch "$LOG_FILE"

radeontop -b "$BUS" -d "$LOG_FILE" -i "$INTERVAL_SECONDS" &
RADEONTOP_PID=$!

cleanup() {
    kill "$RADEONTOP_PID" 2>/dev/null || true
    wait "$RADEONTOP_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

while kill -0 "$RADEONTOP_PID" 2>/dev/null; do
    sleep "$TRIM_INTERVAL_SECONDS" &
    wait $! || true
    tmp_file="$(mktemp)"
    tail -n "$MAX_LINES" "$LOG_FILE" > "$tmp_file"
    cat "$tmp_file" > "$LOG_FILE"
    rm -f "$tmp_file"
done

wait "$RADEONTOP_PID"
