#!/usr/bin/env bash
# pi-delegate.sh - run a one-shot `pi` or Claude Code child as a subagent.
#
#   pi-delegate.sh <role> [options] [--] "<task text>"
#   pi-delegate.sh <role> [options] --file task.md
#   pi-delegate.sh trace <id>        # re-print the tool trace of a past run
#   pi-delegate.sh list              # list run ids (newest last)
#
# Roles (engine / tools / model setting). Models come from local settings, never from this file:
#   scout         pi      read,grep,find,ls,bash               PI_DELEGATE_SCOUT_MODEL
#   task          pi      + edit,write                         PI_DELEGATE_TASK_MODEL
#   complex       pi      + edit,write                         PI_DELEGATE_COMPLEX_MODEL
#   review        pi      read,grep,find,ls                    PI_DELEGATE_REVIEW_MODEL
#   claude-task   claude  Read,Grep,Glob,Bash,Edit,Write       PI_DELEGATE_CLAUDE_MODEL
#   claude-review claude  Read,Grep,Glob                       PI_DELEGATE_CLAUDE_REVIEW_MODEL
#   review-all    runs review + claude-review in parallel on the same task and prints both
#
# A pi model is `<provider>/<model>` or `latest:<provider>/<family>`, which picks the
# newest <provider>/gpt-<version>-<family> in `pi --list-models` (cached 6 h;
# PI_DELEGATE_REFRESH=1 looks again). A Claude model is any `claude --model` value.
# The thinking level is PI_DELEGATE_THINKING or --thinking; when neither is set the
# child runs at its own default.
#
# Fallback is off unless --fallback or PI_DELEGATE_FALLBACK=1 is given. It pairs the
# `task` and `claude-task` roles: when a run finds its model unavailable (not listed,
# non-zero exit, or a provider error such as auth, usage limit, or unknown model), the
# same turn reruns on the other engine in a fresh session that receives the earlier
# turns of this --id. That sends the task text and earlier reports to the other
# provider, so enable it only when that is acceptable. A timeout is not unavailability.
#
# Options:
#   --id <name>        session id; default <role>-<timestamp>. Reuse an id to send a
#                      follow-up (review findings, corrections) into the same child session.
#   --file <path|->    read the task text from a file (or stdin)
#   --context <path>   append a file (e.g. a scout's final.md) to the task as context
#   --model <m>        override the role's model
#   --thinking <lvl>   override thinking level (off|minimal|low|medium|high|xhigh|max);
#                      Claude roles pass it to `claude --effort` (low|medium|high|xhigh|max)
#   --tools <list>     override tool allowlist
#   --timeout <sec>    default 1800
#   --quiet            do not print the tool trace to stderr
#   --fallback         allow the task/claude-task fallback described above
#   --no-fallback      fail instead of switching engines (the default)
#
# Output: final assistant text on stdout. Tool trace + usage on stderr.
# Artifacts: $PI_DELEGATE_RUNS/<id>/{final.md,run-N.jsonl,task-N.md} (+ claude-session for Claude
#   Code children, engine/pi-session after a fallback, failed-N*.{jsonl,txt} for the failed attempt)
#   default PI_DELEGATE_RUNS = ${XDG_CACHE_HOME:-~/.cache}/pi-delegate/<cwd name>-<path hash>.
#   Each run records its project path; an --id from another project is refused, and
#   a second launch while the same --id is running exits 2.
#   The run directory holds task text, logs and session ids, so it must be an absolute
#   path outside every Git work tree.
# Exit: 0 ok, 2 usage or settings error, 3 child reported BLOCKED:, 4 both fallback
#   engines unavailable, 124 timeout, otherwise pi's (or claude's) exit code.
set -uo pipefail

SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
die() { echo "pi-delegate: $*" >&2; exit 2; }
# shellcheck source=pi-runs.sh
. "$SKILL_DIR/pi-runs.sh"
RUNS="$(pi_delegate_runs)" || exit 2
mkdir -p "$RUNS"

CLAUDE_MODEL="${PI_DELEGATE_CLAUDE_MODEL:-}"
DEFAULT_THINK="${PI_DELEGATE_THINKING:-}"

LATEST_CACHE="${PI_DELEGATE_MODEL_CACHE:-$(dirname "$RUNS")/.latest-models}"
latest() {  # latest <provider>/<family> -> <provider>/gpt-<newest version>-<family>, cached 6 h
  local prov="${1%%/*}" fam="${1#*/}" f m
  case "$1" in */*) ;; *) echo "pi-delegate: latest: needs <provider>/<family>; got '$1'" >&2; return 2 ;; esac
  [[ "$prov" =~ ^[A-Za-z0-9._-]+$ && "$fam" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "pi-delegate: latest: needs a non-empty <provider>/<family>; got '$1'" >&2; return 2; }
  f="$LATEST_CACHE/$prov--$fam"
  mkdir -p "$LATEST_CACHE"
  if [ -z "${PI_DELEGATE_REFRESH:-}" ] && [ -n "$(find "$f" -mmin -360 2>/dev/null)" ]; then cat "$f"; return 0; fi
  # exact gpt-<version>-<family> ids only: skips -pro/:batch variants and mirrors from other providers
  m="$(pi --list-models "$fam" 2>/dev/null | awk -v prov="$prov" -v fam="$fam" '
    $1==prov && $2 ~ ("^gpt-[0-9.]+-" fam "$") { v=$2; sub(/^gpt-/,"",v); sub("-" fam "$","",v); print v, $2 }' | sort -k1,1V | tail -n 1 | cut -d" " -f2)"
  if [ -n "$m" ]; then printf '%s/%s\n' "$prov" "$m" | tee "$f"; return 0; fi
  [ -s "$f" ] && { echo "pi-delegate: model lookup failed, using cached $(cat "$f")" >&2; cat "$f"; return 0; }
  echo "pi-delegate: no $prov model found for family '$fam'" >&2; return 2
}

resolve_pi_model() {  # resolve_pi_model <setting> -> concrete provider/model on stdout
  case "$1" in
    latest:*) latest "${1#latest:}" ;;
    */*) printf '%s\n' "$1" ;;
    *) echo "pi-delegate: pi model must be <provider>/<model> or latest:<provider>/<family>; got '$1'" >&2; return 2 ;;
  esac
}

trace() {  # trace <jsonl>  -> tool calls + usage on stdout
  node -e '
    const fs=require("fs"); const lines=fs.readFileSync(process.argv[1],"utf8").split("\n").filter(Boolean);
    let usage=null, model=""; let n=0;
    for (const l of lines) { let e; try{e=JSON.parse(l)}catch{continue}
      if (e.type==="tool_execution_start") { n++; const a=e.args||{};
        const s=a.command??a.path??a.pattern??JSON.stringify(a); console.log(`  [${n}] ${e.toolName}: ${String(s).slice(0,160).replace(/\n/g," ")}`); }
      if (e.type==="tool_execution_end" && e.result && e.result.isError) console.log(`      !! tool error`);
      if (e.type==="turn_end" && e.message && e.message.usage) { usage=e.message.usage; model=e.message.model; }
      // claude -p --output-format stream-json
      if (e.type==="assistant" && e.message) { model=e.message.model||model;
        for (const c of e.message.content||[]) if (c.type==="tool_use") { n++; const a=c.input||{};
          const s=a.file_path??a.pattern??a.path??JSON.stringify(a); console.log(`  [${n}] ${c.name}: ${String(s).slice(0,160).replace(/\n/g," ")}`); } }
      if (e.type==="user" && e.message) for (const c of e.message.content||[]) if (c.type==="tool_result" && c.is_error) console.log(`      !! tool error`);
      if (e.type==="result" && e.usage) usage={input:e.usage.input_tokens, output:e.usage.output_tokens, cacheRead:e.usage.cache_read_input_tokens, cost:{total:e.total_cost_usd}};
    }
    if (usage) console.log(`  usage: model=${model} in=${usage.input} out=${usage.output} cacheRead=${usage.cacheRead} cost=$${(usage.cost&&usage.cost.total||0).toFixed(4)} (last turn)`);
  ' "$1"
}

final_text() {  # final_text <jsonl> -> last assistant text
  node -e '
    const fs=require("fs"); const lines=fs.readFileSync(process.argv[1],"utf8").split("\n").filter(Boolean);
    let txt="";
    for (const l of lines) { let e; try{e=JSON.parse(l)}catch{continue}
      if (e.type==="turn_end" && e.message && e.message.role==="assistant") {
        const t=(e.message.content||[]).filter(c=>c.type==="text").map(c=>c.text).join("\n"); if (t.trim()) txt=t; }
      if (e.type==="result" && typeof e.result==="string" && e.result.trim()) txt=e.result; }
    process.stdout.write(txt);
  ' "$1"
}

unavailable() {  # unavailable <rc> <jsonl> -> prints why the model never ran or stopped on a provider error
  # A timeout is a stall or a slow task, which the watchdog retries; switching models would not help.
  [ "$1" -eq 124 ] && return 1
  node -e '
    const fs=require("fs"); let why="";
    for (const l of fs.readFileSync(process.argv[1],"utf8").split("\n")) { let e; try{e=JSON.parse(l)}catch{continue}
      if (e.type==="turn_end" && e.message) why = e.message.stopReason==="error" ? (e.message.errorMessage||"provider error") : "";
      if (e.type==="result") why = e.is_error ? String(e.result||e.terminal_reason||"claude error") : ""; }
    if (!why && process.argv[2]!=="0") why="exit "+process.argv[2];
    if (!why) process.exit(1);
    process.stdout.write(why.replace(/\s+/g," ").slice(0,300));
  ' "$2" "$1"
}

map_tools() {  # map_tools <list> pi|claude -> the same tool set under the target harness's names
  local t out=() IFS=,
  for t in $1; do
    case "$2:$t" in
      claude:read) out+=(Read) ;; claude:grep) out+=(Grep) ;; claude:find|claude:ls) out+=(Glob) ;;
      claude:bash) out+=(Bash) ;; claude:edit) out+=(Edit) ;; claude:write) out+=(Write) ;;
      pi:Read) out+=(read) ;; pi:Grep) out+=(grep) ;; pi:Glob) out+=(find ls) ;;
      pi:Bash) out+=(bash) ;; pi:Edit) out+=(edit) ;; pi:Write) out+=(write) ;;
      *) out+=("$t") ;;
    esac
  done
  printf '%s\n' "${out[*]}" | tr , '\n' | awk '!seen[$0]++' | paste -sd, -
}

to_engine() {  # to_engine pi|claude -> moves MODEL, TOOLS and THINK to that harness; fails if no model is set
  local m
  if [ "$1" = claude ]; then
    [ -n "$CLAUDE_MODEL" ] || { echo "pi-delegate: PI_DELEGATE_CLAUDE_MODEL is not set" >&2; return 2; }
    m="$CLAUDE_MODEL"; TOOLS="$(map_tools "$TOOLS" claude)"
    case "$THINK" in off|minimal) THINK=low ;; esac
  else
    [ -n "${PI_DELEGATE_TASK_MODEL:-}" ] || { echo "pi-delegate: PI_DELEGATE_TASK_MODEL is not set" >&2; return 2; }
    m="$(resolve_pi_model "$PI_DELEGATE_TASK_MODEL")" || return 2; TOOLS="$(map_tools "$TOOLS" pi)"
  fi
  ENGINE="$1"; MODEL="$m"
}

switch_engine() {  # switch_engine <reason> [ran] -> reruns this turn on the paired engine in a fresh session
  local from="${MODEL:-the task model}" k hist="" note="" target
  if [ "$ENGINE" = pi ]; then target=claude; else target=pi; fi
  to_engine "$target" || { echo "pi-delegate: $from is unavailable and the $target fallback is not usable; ask the user" >&2; exit 4; }
  if [ "$target" = claude ]; then rm -f "$DIR/claude-session"; else printf '%s\n' "$ID-fb$N" > "$DIR/pi-session"; fi
  echo "pi-delegate: FALLBACK $from unavailable ($1); running on $MODEL" >&2
  FELL_BACK="$from -> $MODEL ($1)"
  # The new session has none of the earlier turns, so replay their messages and the last report.
  for ((k=1; k<N; k++)); do hist+=$'\n\n--- turn '"$k"$' message ---\n'"$(cat "$DIR/task-$k.md")"; done
  [ $N -gt 1 ] && [ -s "$DIR/final.md" ] && hist+=$'\n\n--- your last report ---\n'"$(cat "$DIR/final.md")"
  [ "${2:-}" = ran ] && note="An attempt at this message on $from used tools before it stopped with a provider error, so it may have edited files. Check git status and git diff before you start.

"
  TASK_RUN="$note$TASK"
  [ -n "$hist" ] && TASK_RUN="${note}Earlier turns of this session ran on $from, which is now unavailable, so you start without their context. They follow, then the current message.$hist

--- current message (turn $N) ---
$TASK"
}

usage() { awk 'NR > 1 && /^set -uo pipefail$/ { exit } NR > 1' "$0"; exit 2; }
[ $# -ge 1 ] || usage
ROLE="$1"; shift

role_model() {  # role_model <VAR> -> value of that environment setting, or a usage error naming it
  local v
  v="$(printenv "$1" 2>/dev/null)" || v=""
  [ -n "$v" ] || die "$1 is not set; export it or pass --model (see the header of this script)"
  printf '%s\n' "$v"
}

THINK="$DEFAULT_THINK"; MODEL_VAR=""
case "$ROLE" in
  list)  ls -1tr "$RUNS"; exit 0 ;;
  trace) [ -n "${1:-}" ] || die "trace needs an id"; for f in "$RUNS/$1"/run-*.jsonl; do echo "== $f"; trace "$f"; done; exit 0 ;;
  scout)         ENGINE=pi;     MODEL_VAR=PI_DELEGATE_SCOUT_MODEL;         TOOLS=read,grep,find,ls,bash;            PROMPT=scout.md ;;
  task)          ENGINE=pi;     MODEL_VAR=PI_DELEGATE_TASK_MODEL;          TOOLS=read,grep,find,ls,bash,edit,write; PROMPT=worker.md ;;
  complex)       ENGINE=pi;     MODEL_VAR=PI_DELEGATE_COMPLEX_MODEL;       TOOLS=read,grep,find,ls,bash,edit,write; PROMPT=worker.md ;;
  review)        ENGINE=pi;     MODEL_VAR=PI_DELEGATE_REVIEW_MODEL;        TOOLS=read,grep,find,ls;                 PROMPT=reviewer.md ;;
  claude-task)   ENGINE=claude; MODEL_VAR=PI_DELEGATE_CLAUDE_MODEL;        TOOLS=Read,Grep,Glob,Bash,Edit,Write;    PROMPT=worker.md ;;
  claude-review) ENGINE=claude; MODEL_VAR=PI_DELEGATE_CLAUDE_REVIEW_MODEL; TOOLS=Read,Grep,Glob;                   PROMPT=reviewer.md ;;
  review-all)
    # split --id into <id>-pi / <id>-claude so the two children never share a session or log
    BASEID="review-$(date +%Y%m%d-%H%M%S)"; ARGS=()
    while [ $# -gt 0 ]; do case "$1" in --id) BASEID="$2"; shift 2 ;; *) ARGS+=("$1"); shift ;; esac; done
    "$0" review --id "$BASEID-pi" "${ARGS[@]}" > "$RUNS/.review-pi.out" 2> "$RUNS/.review-pi.err" & P1=$!
    "$0" claude-review --id "$BASEID-claude" "${ARGS[@]}" > "$RUNS/.review-claude.out" 2> "$RUNS/.review-claude.err" & P2=$!
    wait $P1; R1=$?; wait $P2; R2=$?
    for who in pi claude; do
      echo "################ review by $who"; cat "$RUNS/.review-$who.err" >&2; cat "$RUNS/.review-$who.out"; done
    [ $R1 -eq 0 ] && [ $R2 -eq 0 ]; exit $? ;;
  *) die "unknown role '$ROLE' (scout|task|complex|review|claude-task|claude-review|review-all|trace|list)" ;;
esac

ID=""; FILE=""; CONTEXT=""; TIMEOUT=1800; QUIET=0; TASK=""; MODEL=""
case "${PI_DELEGATE_FALLBACK:-0}" in 1) FALLBACK=1 ;; *) FALLBACK=0 ;; esac
while [ $# -gt 0 ]; do
  case "$1" in
    --id) ID="$2"; shift 2 ;;
    --file) FILE="$2"; shift 2 ;;
    --context) CONTEXT="$2"; shift 2 ;;
    --model) MODEL="$2"; shift 2 ;;
    --thinking) THINK="$2"; shift 2 ;;
    --tools) TOOLS="$2"; shift 2 ;;
    --timeout) TIMEOUT="$2"; shift 2 ;;
    --quiet) QUIET=1; shift ;;
    --fallback) FALLBACK=1; shift ;;
    --no-fallback) FALLBACK=0; shift ;;
    --) shift; TASK="$*"; break ;;
    -*) die "unknown option $1" ;;
    *) TASK="$*"; break ;;
  esac
done
[ -n "$ID" ] || ID="$ROLE-$(date +%Y%m%d-%H%M%S)"
[[ "$ID" =~ ^[A-Za-z0-9._-]+$ ]] || die "id must match [A-Za-z0-9._-]+"
DIR="$RUNS/$ID"; mkdir -p "$DIR"
# One pi-delegate at a time per run. mkdir is atomic, so the lock also makes the
# project check below race-free. A lock whose owner has died is taken over.
LOCK="$DIR/.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  owner="$(cat "$LOCK/pid" 2>/dev/null)"
  if [ -n "$owner" ] && kill -0 "$owner" 2>/dev/null; then die "run '$ID' is in use by process $owner"; fi
  rm -rf "$LOCK"
  mkdir "$LOCK" 2>/dev/null || die "run '$ID' is in use by another pi-delegate"
fi
printf '%s\n' "$$" > "$LOCK/pid"
# A run that never started a turn leaves nothing behind, not even its claim.
release_run() {
  rm -rf "$LOCK"
  if ! ls "$DIR"/run-*.jsonl >/dev/null 2>&1; then
    rm -f "$DIR/project" "$DIR"/task-*.md
    rmdir "$DIR" 2>/dev/null
  fi
  return 0
}
trap release_run EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
# A run may only continue in the project that started it, so a reused --id (or a
# shared PI_DELEGATE_RUNS) never replays another project's tasks to a child. This
# runs before model lookup, so a refused run starts no process at all.
PROJECT="$(pwd -P)"
if [ -s "$DIR/project" ]; then
  [ "$(cat "$DIR/project")" = "$PROJECT" ] || die "run '$ID' belongs to $(cat "$DIR/project"); use another --id"
elif ls "$DIR"/run-*.jsonl >/dev/null 2>&1; then
  die "run '$ID' has no recorded project; use another --id"
else
  printf '%s\n' "$PROJECT" > "$DIR/project"
fi
[ -n "$MODEL" ] || MODEL="$(role_model "$MODEL_VAR")" || exit 2
# A --model override on claude-task is also the model a fallback returns to.
[ "$ROLE" = claude-task ] && CLAUDE_MODEL="$MODEL"
# Only task and claude-task back each other up, and only when fallback was enabled.
PAIRED=0
case "$ROLE" in task|claude-task) PAIRED=$FALLBACK ;; esac
LOOKUP_FAILED=""
if [ "$ENGINE" = pi ]; then
  if ! MODEL="$(resolve_pi_model "$MODEL")"; then
    [ "$PAIRED" = 1 ] || exit 2
    MODEL=""; LOOKUP_FAILED=1
  fi
fi

if [ -n "$FILE" ]; then
  if [ "$FILE" = "-" ]; then TASK="$(cat)"; else TASK="$(cat "$FILE")"; fi
fi
[ -n "$TASK" ] || die "empty task"
if [ -n "$CONTEXT" ]; then
  TASK="$TASK

---
Supplied context (from a previous scout/review run):

$(cat "$CONTEXT")"
fi

N=$(ls "$DIR"/run-*.jsonl 2>/dev/null | wc -l); N=$((N+1))
LOG="$DIR/run-$N.jsonl"
printf '%s\n' "$TASK" > "$DIR/task-$N.md"
SYSTEM="$(cat "$SKILL_DIR/prompts/$PROMPT")"

run_child() {  # runs TASK_RUN on ENGINE/MODEL into $LOG; sets RC
  echo "pi-delegate: role=$ROLE model=$MODEL thinking=${THINK:-default} id=$ID turn=$N cwd=$PWD" >&2
  if [ "$ENGINE" = claude ]; then
    # Claude Code child. Its sessions need a UUID, so map --id to one kept in the run dir.
    # The task goes in on stdin: --tools/--allowedTools are variadic and would eat a positional prompt.
    if [ -s "$DIR/claude-session" ]; then SESS=(--resume "$(cat "$DIR/claude-session")")
    else UUID="$(cat /proc/sys/kernel/random/uuid)"; printf '%s\n' "$UUID" > "$DIR/claude-session"; SESS=(--session-id "$UUID"); fi
    printf '%s\n' "$TASK_RUN" | timeout --foreground "$TIMEOUT" claude -p --output-format stream-json --verbose \
      "${SESS[@]}" --model "$MODEL" ${THINK:+--effort "$THINK"} \
      --tools="$TOOLS" --allowedTools="$TOOLS" --permission-mode dontAsk \
      --strict-mcp-config --disable-slash-commands --no-chrome \
      --system-prompt "$SYSTEM" > "$LOG" 2> "$DIR/stderr-$N.txt"
    RC=$?
    cat "$DIR/stderr-$N.txt" >&2
  else
    timeout --foreground "$TIMEOUT" pi -p --mode json \
      --session-id "$(cat "$DIR/pi-session" 2>/dev/null || echo "$ID")" --session-dir "$RUNS/.sessions" \
      --no-extensions --no-skills \
      --model "$MODEL" ${THINK:+--thinking "$THINK"} --tools "$TOOLS" \
      --system-prompt "$SYSTEM" \
      -- "$TASK_RUN" > "$LOG" 2> "$DIR/stderr-$N.txt"
    RC=$?
    grep -v 'No models match pattern' "$DIR/stderr-$N.txt" >&2 || true
  fi
}

TASK_RUN="$TASK"; FELL_BACK=""
if [ "$PAIRED" = 1 ]; then
  STICKY="$(cat "$DIR/engine" 2>/dev/null)"
  # An earlier fallback moved this --id to the other engine, which holds the session context now.
  if [ -n "$STICKY" ] && [ "$STICKY" != "$ENGINE" ]; then
    to_engine "$STICKY" || { ENGINE=pi; MODEL=""; switch_engine "the $STICKY model is not usable"; }
  elif [ -n "$LOOKUP_FAILED" ]; then
    switch_engine "pi model lookup failed"
  fi
fi

run_child
if [ "$PAIRED" = 1 ] && WHY="$(unavailable "$RC" "$LOG")"; then
  [ -n "$FELL_BACK" ] && { echo "pi-delegate: $MODEL is unavailable too ($WHY) after $FELL_BACK; ask the user" >&2; exit 4; }
  mv "$LOG" "$DIR/failed-$N.jsonl"; mv "$DIR/stderr-$N.txt" "$DIR/failed-$N-stderr.txt"
  RAN=""; grep -qE '"type":"(tool_execution_start|tool_use)"' "$DIR/failed-$N.jsonl" && RAN=ran
  switch_engine "$WHY" $RAN
  run_child
  if WHY="$(unavailable "$RC" "$LOG")"; then
    echo "pi-delegate: $MODEL is unavailable too ($WHY) after $FELL_BACK; ask the user" >&2; exit 4
  fi
fi
[ "$PAIRED" = 1 ] && printf '%s\n' "$ENGINE" > "$DIR/engine"

if [ "$QUIET" = 0 ]; then echo "pi-delegate: tool trace ($LOG)" >&2; trace "$LOG" >&2; fi
final_text "$LOG" | tee "$DIR/final.md"
echo
[ $RC -eq 124 ] && { echo "pi-delegate: TIMEOUT after ${TIMEOUT}s" >&2; exit 124; }
[ $RC -ne 0 ] && { echo "pi-delegate: child exited $RC (see $DIR/stderr-$N.txt)" >&2; exit $RC; }
if head -c 200 "$DIR/final.md" | grep -q '^BLOCKED:'; then echo "pi-delegate: child is BLOCKED - decide and resume with --id $ID" >&2; exit 3; fi
echo "pi-delegate: done id=$ID model=$MODEL${FELL_BACK:+ fallback=\"$FELL_BACK\"} (resume with --id $ID)" >&2
exit 0
