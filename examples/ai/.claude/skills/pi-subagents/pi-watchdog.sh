#!/usr/bin/env bash
# pi-watchdog.sh - run pi-delegate.sh under a stall watchdog.
#
#   pi-watchdog.sh <out-prefix> <pi-delegate args...>
#
# Runs `pi-delegate.sh <args>` in its own session, writing stdout to <out-prefix>.out and
# stderr to <out-prefix>.err. If the child's run-N.jsonl has not received a single event
# after STALL seconds (default 240), the child is killed and started once more. The
# final line appended to <out-prefix>.out is `exit=<code>`; `exit=stalled` means both
# attempts stalled (exit code 125).
#
# Why: `pi -p` occasionally stalls before its first model turn (empty run log, no session
# file) and would otherwise sit until --timeout. The --id must be given explicitly so the
# watchdog can find the run log.
set -uo pipefail
SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="$1"; shift
STALL="${STALL:-240}"
# shellcheck source=pi-runs.sh
. "$SKILL_DIR/pi-runs.sh"
RUNS="$(pi_delegate_runs)" || exit 2
id=""; prev=""
for a in "$@"; do if [ "$prev" = "--id" ]; then id="$a"; fi; prev="$a"; done
[ -n "$id" ] || { echo "pi-watchdog: pass --id <name> so the run log can be watched" >&2; exit 2; }
attempt=0
while [ $attempt -lt 2 ]; do
  attempt=$((attempt+1))
  n=$(ls "$RUNS/$id"/run-*.jsonl 2>/dev/null | wc -l); n=$((n+1))
  log="$RUNS/$id/run-$n.jsonl"
  setsid "$SKILL_DIR/pi-delegate.sh" "$@" > "$OUT.out" 2> "$OUT.err" &
  pid=$!
  waited=0; stalled=1
  while kill -0 $pid 2>/dev/null; do
    sleep 15; waited=$((waited+15))
    if [ -s "$log" ]; then stalled=0; break; fi
    if [ $waited -ge $STALL ]; then break; fi
  done
  if [ $stalled = 1 ] && kill -0 $pid 2>/dev/null; then
    echo "pi-watchdog: attempt $attempt stalled (no events in ${STALL}s), killing" >> "$OUT.err"
    pkill -TERM -s $pid 2>/dev/null; sleep 3; pkill -KILL -s $pid 2>/dev/null; sleep 5
    if [ $attempt -lt 2 ]; then continue; fi
    echo "exit=stalled" >> "$OUT.out"; exit 125
  fi
  wait $pid; rc=$?
  echo "exit=$rc" >> "$OUT.out"; exit $rc
done
