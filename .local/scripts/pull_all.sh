#!/usr/bin/env bash
# pull_all.sh - find "GitHub"/"Github" directories, fetch every git repo inside
# in parallel, show how each one compares with its upstream, then ask which
# ones to `git pull`. Fetch and pull both show a live per-repo progress table.
#
# Discovery is shared with prune_branches.sh in lib/github_repos.sh.

set -uo pipefail

MAX_DEPTH="${PULL_ALL_MAX_DEPTH:-5}"
JOBS="${PULL_ALL_JOBS:-4}"
ASSUME_YES=0
EXTRA_ROOTS=()

LIVE=0
[[ -t 1 ]] && LIVE=1
if ((LIVE)); then
  C_BOLD=$'\e[1m' C_DIM=$'\e[2m' C_RED=$'\e[31m' C_GREEN=$'\e[32m'
  C_YELLOW=$'\e[33m' C_CYAN=$'\e[36m' C_RESET=$'\e[0m'
else
  C_BOLD='' C_DIM='' C_RED='' C_GREEN='' C_YELLOW='' C_CYAN='' C_RESET=''
fi

usage() {
  cat <<EOF
Usage: ${0##*/} [options]

Find GitHub/Github directories, fetch every git repo inside, show how each one
compares with its upstream, then ask which ones to 'git pull'.

Options:
  -y, --yes          Pull every repo that is behind, without asking
  -d, --depth N      How deep to search for GitHub dirs (default: $MAX_DEPTH)
  -j, --jobs N       How many repos to fetch/pull at once (default: $JOBS)
  -r, --root DIR     Search an additional root (repeatable)
  -h, --help         Show this help

Environment:
  PULL_ALL_MAX_DEPTH  Default for --depth
  PULL_ALL_JOBS       Default for --jobs
EOF
}

die() {
  printf '%s%s%s\n' "$C_RED" "pull_all: $1" "$C_RESET" >&2
  exit 1
}

while (($#)); do
  case "$1" in
    -y | --yes) ASSUME_YES=1 ;;
    -d | --depth)
      [[ "${2:-}" =~ ^[0-9]+$ ]] || die "--depth needs a number"
      MAX_DEPTH="$2"
      shift
      ;;
    -j | --jobs)
      [[ "${2:-}" =~ ^[1-9][0-9]*$ ]] || die "--jobs needs a number >= 1"
      JOBS="$2"
      shift
      ;;
    -r | --root)
      [[ -d "${2:-}" ]] || die "--root needs an existing directory"
      EXTRA_ROOTS+=("$2")
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown option: $1 (see --help)" ;;
  esac
  shift
done

command -v git >/dev/null 2>&1 || die "git is not installed"

# shellcheck source=lib/github_repos.sh
source "$(dirname "$(realpath "${BASH_SOURCE[0]}")")/lib/github_repos.sh" ||
  die "cannot load lib/github_repos.sh"

# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------

active_branch() {
  local repo="$1" branch
  if branch=$(git -C "$repo" symbolic-ref --quiet --short HEAD 2>/dev/null); then
    printf '%s' "$branch"
  else
    printf 'detached@%s' "$(git -C "$repo" rev-parse --short HEAD 2>/dev/null || printf '?')"
  fi
}

# Per-repo state, indexed like REPOS. KIND is one of:
#   tracking    has an upstream branch, can be fetched and pulled
#   detached    detached HEAD, never pulled
#   noupstream  current branch has no upstream, never pulled
declare -a REPOS=() NAMES=() BRANCHES=() KIND=() BEHIND=() AHEAD=() DIRTY=() FETCH_ERR=()
declare -A SEEN=()
gh_count=0

while IFS= read -r gh_dir; do
  ((gh_count++))
  while IFS= read -r repo; do
    key=$(realpath "$repo" 2>/dev/null || printf '%s' "$repo")
    [[ -n "${SEEN[$key]:-}" ]] && continue
    SEEN[$key]=1
    branch=$(active_branch "$repo")
    if [[ "$branch" == detached@* ]]; then
      kind=detached
    elif git -C "$repo" rev-parse --abbrev-ref --symbolic-full-name '@{u}' >/dev/null 2>&1; then
      kind=tracking
    else
      kind=noupstream
    fi
    REPOS+=("$repo") NAMES+=("$(short_path "$repo")") BRANCHES+=("$branch") KIND+=("$kind")
    BEHIND+=(0) AHEAD+=(0) DIRTY+=(0) FETCH_ERR+=("")
  done < <(find_repos "$gh_dir")
done < <(find_github_dirs)

((${#REPOS[@]})) || die "no git repos found in any GitHub/Github directory"

# ---------------------------------------------------------------------------
# Parallel runner with a live progress table, shared by fetch and pull
# ---------------------------------------------------------------------------

STATE_DIR=$(mktemp -d "${TMPDIR:-/tmp}/pull_all.XXXXXX") || die "cannot create a temp dir"
declare -a WORKER_PIDS=()

cleanup() {
  local pid
  for pid in "${WORKER_PIDS[@]}"; do
    [[ -n "$pid" ]] || continue
    # Workers run in their own process group (set -m), so killing the group
    # also stops the git processes they started.
    kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null
  done
  ((LIVE)) && printf '\e[?25h'
  rm -rf "$STATE_DIR"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# Runs in the background. Writes git output to $out.log while it runs, then
# atomically publishes one result line to $out.done:
#   fetch: "fetched <behind> <ahead> <dirty>" or "failed <message>"
#   pull:  "ok <message>", "uptodate <message>" or "failed <message>"
# GIT_TERMINAL_PROMPT=0 keeps one repo with missing credentials from blocking
# the run on a password prompt nobody can see.
git_worker() {
  local op="$1" repo="$2" out="$3" before after rc count counts dirty
  if [[ "$op" == fetch ]]; then
    GIT_TERMINAL_PROMPT=0 git -C "$repo" fetch --progress </dev/null >"$out.log" 2>&1
    rc=$?
    if ((rc != 0)); then
      printf 'failed git fetch exited with %d\n' "$rc"
    else
      counts=$(git -C "$repo" rev-list --left-right --count '@{u}...HEAD' 2>/dev/null) || counts="0 0"
      dirty=$(git -C "$repo" status --porcelain --untracked-files=no 2>/dev/null | wc -l)
      printf 'fetched %s %s %d\n' ${counts} "$dirty"
    fi >"$out.tmp"
  else
    before=$(git -C "$repo" rev-parse --quiet --verify HEAD 2>/dev/null)
    GIT_TERMINAL_PROMPT=0 git -C "$repo" pull --progress </dev/null >"$out.log" 2>&1
    rc=$?
    if ((rc != 0)); then
      printf 'failed git pull exited with %d\n' "$rc"
    else
      after=$(git -C "$repo" rev-parse --quiet --verify HEAD 2>/dev/null)
      if [[ "$before" == "$after" ]]; then
        printf 'uptodate already up to date\n'
      else
        count=$(git -C "$repo" rev-list --count "$before..$after" 2>/dev/null) || count='?'
        printf 'ok pulled %s new commit(s)\n' "$count"
      fi
    fi >"$out.tmp"
  fi
  mv "$out.tmp" "$out.done"
}

# Sets REPLY to the latest line git wrote to a log. git redraws progress with
# carriage returns, so the newest state is after the last \r or \n.
last_log_line() {
  local content=""
  [[ -r "$1" ]] && IFS= read -r -d '' content <"$1"
  content=${content//$'\r'/$'\n'}
  while [[ "$content" == *$'\n' ]]; do content=${content%$'\n'}; done
  REPLY=${content##*$'\n'}
  REPLY=${REPLY#remote: }
  REPLY=${REPLY%"${REPLY##*[![:space:]]}"}
}

if [[ "${LC_ALL:-${LC_CTYPE:-${LANG:-}}}" == *[Uu][Tt][Ff]* ]]; then
  SPIN=($'\u280b' $'\u2819' $'\u2839' $'\u2838' $'\u283c' $'\u2834' $'\u2826' $'\u2827' $'\u2807' $'\u280f')
  I_PENDING=$'\u00b7' I_OK=$'\u2713' I_SAME='=' I_SKIP='-' I_FAIL=$'\u2717' I_MORE=$'\u2026'
else
  SPIN=('|' '/' '-' "\\")
  I_PENDING='.' I_OK='+' I_SAME='=' I_SKIP='-' I_FAIL='x' I_MORE='...'
fi

# Plain output is never redrawn, so it does not need to fit the terminal.
if ((LIVE)); then
  TERM_COLS=$(tput cols 2>/dev/null) || TERM_COLS=100
else
  TERM_COLS=1000
fi
TERM_LINES=$(tput lines 2>/dev/null) || TERM_LINES=40

# Column widths for a set of repo indices; sets NAME_W, BRANCH_W, DETAIL_W.
# Rows are truncated to the terminal width because a wrapped line would break
# the cursor arithmetic used for in-place redraws.
set_column_widths() {
  local i max_name
  NAME_W=0 BRANCH_W=0
  for i in "$@"; do
    ((${#NAMES[i]} > NAME_W)) && NAME_W=${#NAMES[i]}
    ((${#BRANCHES[i]} > BRANCH_W)) && BRANCH_W=${#BRANCHES[i]}
  done
  ((BRANCH_W > 24)) && BRANCH_W=24
  max_name=$((TERM_COLS - BRANCH_W - 34))
  ((max_name < 12)) && max_name=12
  ((NAME_W > max_name)) && NAME_W=$max_name
  DETAIL_W=$((TERM_COLS - 1 - NAME_W - BRANCH_W - 7))
  ((DETAIL_W < 10)) && DETAIL_W=10
}

# Sets REPLY to the display name of repo $1, cut from the left to NAME_W
# columns because the end of the path is the part that tells repos apart.
fit_name() {
  local name=${NAMES[$1]}
  if ((${#name} > NAME_W)); then
    name="$I_MORE${name: -$((NAME_W - ${#I_MORE}))}"
  fi
  REPLY=$name
}

# Sets REPLY to "<color> <text>" describing a repo after fetching.
describe_status() {
  local i=$1 text color
  case ${KIND[i]} in
    detached) REPLY="$C_YELLOW detached HEAD, will not pull"; return ;;
    noupstream) REPLY="$C_DIM no upstream branch, will not pull"; return ;;
  esac
  if [[ -n "${FETCH_ERR[i]}" ]]; then
    REPLY="$C_RED fetch failed: ${FETCH_ERR[i]}"
    return
  fi
  if ((BEHIND[i] && AHEAD[i])); then
    text="diverged: ${BEHIND[i]} behind, ${AHEAD[i]} ahead" color=$C_RED
  elif ((BEHIND[i])); then
    text="${BEHIND[i]} behind" color=$C_YELLOW
  elif ((AHEAD[i])); then
    text="${AHEAD[i]} ahead" color=$C_CYAN
  else
    text="up to date" color=$C_GREEN
  fi
  ((DIRTY[i])) && text+=", ${DIRTY[i]} local change(s)"
  REPLY="$color $text"
}

format_row() {
  local r=$1 icon color detail=${ROW_DETAIL[$1]} i=${ROW_IDX[$1]}
  case ${ROW_STATE[r]} in
    pending) icon=$I_PENDING color=$C_DIM detail="waiting" ;;
    running)
      icon=${SPIN[FRAME % ${#SPIN[@]}]} color=$C_CYAN
      last_log_line "$PHASE_DIR/$r.log"
      detail=${REPLY:-starting}
      ;;
    ok | fetched) icon=$I_OK color=$C_GREEN ;;
    uptodate) icon=$I_SAME color=$C_DIM ;;
    skipped) icon=$I_SKIP color=$C_YELLOW ;;
    *) icon=$I_FAIL color=$C_RED ;;
  esac
  fit_name "$i"
  printf -v REPLY ' %s%s%s %-*s  %s%-*s%s  %s%s%s' \
    "$color" "$icon" "$C_RESET" "$NAME_W" "$REPLY" \
    "$C_CYAN" "$BRANCH_W" "${BRANCHES[i]:0:BRANCH_W}" "$C_RESET" \
    "$color" "${detail:0:DETAIL_W}" "$C_RESET"
}

# One frame of the live view. With SHOW_DONE=1 the whole table is redrawn in
# place when it fits on screen; otherwise finished rows scroll above and only
# the running rows stay live, because the cursor cannot move back above the
# top of the terminal. With SHOW_DONE=0 only the header and running rows are
# shown, and erase_live removes them afterwards.
render_live() {
  local r done=0 running=0 waiting=0 lines_out=0 printed line
  local -a live=() committed=()
  for r in "${!ROW_IDX[@]}"; do
    case ${ROW_STATE[r]} in
      pending) ((waiting++)) ;;
      running) ((running++)) ;;
      *) ((done++)) ;;
    esac
    if ((FULL_TABLE)) || [[ ${ROW_STATE[r]} == running ]]; then
      format_row "$r"
      live+=("$REPLY")
    elif ((SHOW_DONE)) && [[ ${ROW_STATE[r]} != pending && ${ROW_SHOWN[r]} == 0 ]]; then
      format_row "$r"
      committed+=("$REPLY")
      ROW_SHOWN[r]=1
    fi
  done
  printf -v line '%s%s %d repos%s  %d done, %d running, %d waiting  %s%ds%s' \
    "$C_BOLD" "$PHASE_TITLE" "${#ROW_IDX[@]}" "$C_RESET" "$done" "$running" "$waiting" \
    "$C_DIM" "$((SECONDS - PHASE_START))" "$C_RESET"
  live=("$line" "${live[@]}")

  ((DRAWN > 0)) && printf '\e[%dA' "$DRAWN"
  for line in "${committed[@]}" "${live[@]}"; do
    printf '\e[2K%s\n' "$line"
    ((lines_out++))
  done
  # Clear lines left over from a taller previous frame, then move back up.
  printed=$lines_out
  while ((lines_out < DRAWN)); do
    printf '\e[2K\n'
    ((lines_out++))
  done
  ((lines_out > printed)) && printf '\e[%dA' "$((lines_out - printed))"
  DRAWN=${#live[@]}
  ((FRAME++))
}

erase_live() {
  local n
  ((DRAWN > 0)) || return 0
  printf '\e[%dA' "$DRAWN"
  for ((n = 0; n < DRAWN; n++)); do printf '\e[2K\n'; done
  printf '\e[%dA' "$DRAWN"
  DRAWN=0
}

# Without a terminal, finished rows are printed once as they complete.
render_plain() {
  local r
  ((SHOW_DONE)) || return 0
  for r in "${!ROW_IDX[@]}"; do
    [[ ${ROW_STATE[r]} == pending || ${ROW_STATE[r]} == running || ${ROW_SHOWN[r]} == 1 ]] && continue
    format_row "$r"
    printf '%s\n' "$REPLY"
    ROW_SHOWN[r]=1
  done
}

# run_phase OP TITLE SHOW_DONE INDEX...
# Runs `git OP` on the given repo indices, at most $JOBS at a time, and leaves
# each row's result in ROW_STATE/ROW_DETAIL (rows map to repos via ROW_IDX).
# Repos that cannot be pulled are recorded as skipped without running git.
run_phase() {
  local op=$1 r i next=0 running=0 result
  PHASE_TITLE=$2 SHOW_DONE=$3
  shift 3
  ROW_IDX=("$@") ROW_STATE=() ROW_DETAIL=() ROW_SHOWN=()
  local -a queue=()
  for r in "${!ROW_IDX[@]}"; do
    i=${ROW_IDX[r]}
    ROW_SHOWN[r]=0 ROW_DETAIL[r]=""
    case ${KIND[i]} in
      detached) ROW_STATE[r]=skipped ROW_DETAIL[r]="skipped: detached HEAD" ;;
      noupstream) ROW_STATE[r]=skipped ROW_DETAIL[r]="skipped: no upstream branch" ;;
      *) ROW_STATE[r]=pending queue+=("$r") ;;
    esac
  done
  PHASE_DIR="$STATE_DIR/$op"
  mkdir -p "$PHASE_DIR"
  set_column_widths "${ROW_IDX[@]}"
  FULL_TABLE=0
  ((SHOW_DONE && ${#ROW_IDX[@]} + 2 < TERM_LINES)) && FULL_TABLE=1
  FRAME=0 DRAWN=0 PHASE_START=$SECONDS

  ((LIVE)) && printf '\e[?25l'
  set -m
  while :; do
    for r in "${!ROW_IDX[@]}"; do
      [[ ${ROW_STATE[r]} == running && -e "$PHASE_DIR/$r.done" ]] || continue
      read -r "ROW_STATE[r]" result <"$PHASE_DIR/$r.done"
      ROW_DETAIL[r]=$result
      wait "${WORKER_PIDS[r]}" 2>/dev/null
      WORKER_PIDS[r]=""
      ((running--))
    done
    while ((running < JOBS && next < ${#queue[@]})); do
      r=${queue[next++]}
      git_worker "$op" "${REPOS[ROW_IDX[r]]}" "$PHASE_DIR/$r" &
      WORKER_PIDS[r]=$!
      ROW_STATE[r]=running
      ((running++))
    done
    if ((LIVE)); then render_live; else render_plain; fi
    ((running == 0 && next >= ${#queue[@]})) && break
    sleep 0.15
  done
  set +m
  WORKER_PIDS=()
  if ((LIVE)); then
    ((SHOW_DONE)) || erase_live
    printf '\e[?25h'
  fi
}

# ---------------------------------------------------------------------------
# Fetch and show status
# ---------------------------------------------------------------------------

printf '%sFound %d git repositories in %d GitHub director%s.%s\n\n' \
  "$C_BOLD" "${#REPOS[@]}" "$gh_count" "$( ((gh_count == 1)) && echo y || echo ies)" "$C_RESET"

declare -a FETCHABLE=()
for i in "${!REPOS[@]}"; do
  [[ ${KIND[i]} == tracking ]] && FETCHABLE+=("$i")
done

if ((${#FETCHABLE[@]})); then
  run_phase fetch Fetching 0 "${FETCHABLE[@]}"
  for r in "${!ROW_IDX[@]}"; do
    i=${ROW_IDX[r]}
    if [[ ${ROW_STATE[r]} == fetched ]]; then
      read -r BEHIND[i] AHEAD[i] DIRTY[i] <<<"${ROW_DETAIL[r]}"
    else
      # git ends failures with generic advice, so the first fatal/error line
      # is the one that names the actual problem.
      FETCH_ERR[i]=$(tr '\r' '\n' <"$PHASE_DIR/$r.log" | grep -m1 -E '^(fatal|error): ' | sed -E 's/^(fatal|error): //')
      [[ -n "${FETCH_ERR[i]}" ]] || FETCH_ERR[i]=${ROW_DETAIL[r]}
    fi
  done
fi

declare -a ALL_ROWS=("${!REPOS[@]}") BEHIND_IDX=()
set_column_widths "${ALL_ROWS[@]}"
fetch_failed=0
for i in "${!REPOS[@]}"; do
  describe_status "$i"
  color=${REPLY%% *} text=${REPLY#* }
  fit_name "$i"
  # The number column makes these rows 4 wider than tracker rows.
  printf '  %s%3d)%s %-*s  %s%-*s%s  %s%s%s\n' "$C_DIM" "$((i + 1))" "$C_RESET" \
    "$NAME_W" "$REPLY" "$C_CYAN" "$BRANCH_W" "${BRANCHES[i]:0:BRANCH_W}" "$C_RESET" \
    "$color" "${text:0:DETAIL_W - 4}" "$C_RESET"
  ((BEHIND[i] > 0)) && BEHIND_IDX+=("$i")
  [[ -n "${FETCH_ERR[i]}" ]] && fetch_failed=1
done
echo

if ((${#BEHIND_IDX[@]} == 0)); then
  printf '%sNothing to pull: no repo is behind its upstream.%s\n' "$C_GREEN" "$C_RESET"
  exit "$fetch_failed"
fi

# ---------------------------------------------------------------------------
# Choose and pull
# ---------------------------------------------------------------------------

declare -a SELECTED=()
if ((ASSUME_YES)); then
  SELECTED=("${BEHIND_IDX[@]}")
else
  { : </dev/tty; } 2>/dev/null || die "no terminal to prompt on; use --yes to pull the repos that are behind"
  choice=$(ask "Run 'git pull'? [B]ehind (${#BEHIND_IDX[@]}) / [a]ll / [s]elect each / [n]umbers / [q]uit: ")
  case "${choice,,}" in
    "" | b | behind) SELECTED=("${BEHIND_IDX[@]}") ;;
    a | all) SELECTED=("${ALL_ROWS[@]}") ;;
    s | select)
      for i in "${!REPOS[@]}"; do
        [[ ${KIND[i]} == tracking ]] || continue
        describe_status "$i"
        answer=$(ask "  Pull ${NAMES[i]} (${BRANCHES[i]}, ${REPLY#* })? [y/N] ")
        [[ "${answer,,}" == y* ]] && SELECTED+=("$i")
      done
      ;;
    n | numbers)
      for num in $(ask "  Numbers (e.g. 1 3 5): "); do
        if [[ "$num" =~ ^[0-9]+$ ]] && ((num >= 1 && num <= ${#REPOS[@]})); then
          SELECTED+=("$((num - 1))")
        else
          printf '  %signoring invalid number: %s%s\n' "$C_YELLOW" "$num" "$C_RESET"
        fi
      done
      ;;
    *)
      echo "Nothing pulled."
      exit 0
      ;;
  esac
fi

if ((${#SELECTED[@]} == 0)); then
  echo "Nothing selected."
  exit 0
fi

echo
run_phase pull Pulling 1 "${SELECTED[@]}"

declare -i n_ok=0 n_same=0 n_skip=0 n_fail=0
for r in "${!ROW_IDX[@]}"; do
  case ${ROW_STATE[r]} in
    ok) n_ok+=1 ;;
    uptodate) n_same+=1 ;;
    skipped) n_skip+=1 ;;
    *) n_fail+=1 ;;
  esac
done

printf '\n%sSummary:%s %s%d updated%s, %d already up to date, %s%d skipped%s, %s%d failed%s\n' \
  "$C_BOLD" "$C_RESET" "$C_GREEN" "$n_ok" "$C_RESET" "$n_same" \
  "$C_YELLOW" "$n_skip" "$C_RESET" "$C_RED" "$n_fail" "$C_RESET"

for r in "${!ROW_IDX[@]}"; do
  [[ ${ROW_STATE[r]} == failed ]] || continue
  printf '\n%s%s failed:%s\n' "$C_RED" "${NAMES[ROW_IDX[r]]}" "$C_RESET"
  tr '\r' '\n' <"$PHASE_DIR/$r.log" | grep -v '^[[:space:]]*$' | tail -n 8 | sed 's/^/    /'
done

((n_fail == 0))