#!/usr/bin/env bash
# prune_branches.sh - find "GitHub"/"Github" directories, fetch origin for every
# git repo inside, list local branches that do not exist on origin, then ask
# which ones to delete.
#
# A branch counts as local-only when origin has no branch of the same name and
# its configured upstream (if any) is not an existing origin branch. That covers
# branches that were never pushed and branches whose remote was deleted
# ("upstream gone"). main, origin's default branch and branches checked out in
# any worktree are never deleted.
#
# Discovery is shared with pull_all.sh in lib/github_repos.sh.

set -uo pipefail

MAX_DEPTH="${PULL_ALL_MAX_DEPTH:-5}"
JOBS="${PULL_ALL_JOBS:-4}"
FETCH=1
DRY_RUN=0
EXTRA_ROOTS=()

if [[ -t 1 ]]; then
  C_BOLD=$'\e[1m' C_DIM=$'\e[2m' C_RED=$'\e[31m' C_GREEN=$'\e[32m'
  C_YELLOW=$'\e[33m' C_CYAN=$'\e[36m' C_RESET=$'\e[0m'
else
  C_BOLD='' C_DIM='' C_RED='' C_GREEN='' C_YELLOW='' C_CYAN='' C_RESET=''
fi

usage() {
  cat <<EOF
Usage: ${0##*/} [options]

Find GitHub/Github directories, list local branches that do not exist on
origin (main excluded), then ask which ones to delete.

Options:
  -n, --dry-run      Show what would be deleted, delete nothing
      --no-fetch     Use the remote refs already on disk instead of fetching
  -d, --depth N      How deep to search for GitHub dirs (default: $MAX_DEPTH)
  -j, --jobs N       How many repos to fetch at once (default: $JOBS)
  -r, --root DIR     Search an additional root (repeatable)
  -h, --help         Show this help

Environment:
  PULL_ALL_MAX_DEPTH  Default for --depth
  PULL_ALL_JOBS       Default for --jobs
EOF
}

die() {
  printf '%s%s%s\n' "$C_RED" "prune_branches: $1" "$C_RESET" >&2
  exit 1
}

while (($#)); do
  case "$1" in
    -n | --dry-run) DRY_RUN=1 ;;
    --no-fetch) FETCH=0 ;;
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

declare -a REPOS=() NO_ORIGIN=()
declare -A SEEN=()
while IFS= read -r gh_dir; do
  while IFS= read -r repo; do
    # Keyed by the shared git dir so linked worktrees of one repo, which share
    # all branches, are listed once.
    key=$(git -C "$repo" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) ||
      key=$(realpath "$repo" 2>/dev/null || printf '%s' "$repo")
    [[ -n "${SEEN[$key]:-}" ]] && continue
    SEEN[$key]=1
    if git -C "$repo" remote get-url origin >/dev/null 2>&1; then
      REPOS+=("$repo")
    else
      NO_ORIGIN+=("$repo")
    fi
  done < <(find_repos "$gh_dir")
done < <(find_github_dirs)

((${#REPOS[@]} + ${#NO_ORIGIN[@]})) || die "no git repos found in any GitHub/Github directory"

printf '%sFound %d git repositories with an origin remote.%s\n' \
  "$C_BOLD" "${#REPOS[@]}" "$C_RESET"
if ((${#NO_ORIGIN[@]})); then
  printf '%sSkipping %d without origin:%s\n' "$C_DIM" "${#NO_ORIGIN[@]}" "$C_RESET"
  for repo in "${NO_ORIGIN[@]}"; do printf '%s  %s%s\n' "$C_DIM" "$(short_path "$repo")" "$C_RESET"; done
fi
((${#REPOS[@]})) || exit 0

# ---------------------------------------------------------------------------
# Fetch origin with --prune so remote refs for deleted branches disappear
# ---------------------------------------------------------------------------

STATE_DIR=$(mktemp -d "${TMPDIR:-/tmp}/prune_branches.XXXXXX") || die "cannot create a temp dir"
cleanup() {
  local -a pids
  mapfile -t pids < <(jobs -p)
  ((${#pids[@]})) && kill "${pids[@]}" 2>/dev/null
  rm -rf "$STATE_DIR"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

progress() {
  [[ -t 1 ]] && printf '\r\e[2KFetching origin %d/%d' "$1" "${#REPOS[@]}"
}

declare -a FETCH_FAILED=()
if ((FETCH)); then
  running=0 done_count=0
  progress 0
  for i in "${!REPOS[@]}"; do
    # GIT_TERMINAL_PROMPT=0 keeps one repo with missing credentials from
    # blocking the run on a password prompt nobody can see.
    (
      GIT_TERMINAL_PROMPT=0 git -C "${REPOS[i]}" fetch --prune --quiet origin \
        </dev/null >"$STATE_DIR/$i.log" 2>&1 || touch "$STATE_DIR/$i.failed"
    ) &
    ((++running))
    if ((running >= JOBS)); then
      wait -n
      ((running--, ++done_count))
      progress "$done_count"
    fi
  done
  while ((running > 0)); do
    wait -n
    ((running--, ++done_count))
    progress "$done_count"
  done
  [[ -t 1 ]] && printf '\r\e[2K'
  for i in "${!REPOS[@]}"; do
    [[ -e "$STATE_DIR/$i.failed" ]] && FETCH_FAILED+=("$i")
  done
fi

if ((${#FETCH_FAILED[@]})); then
  printf '%sFetch failed in %d repo(s); their origin refs may be stale:%s\n' \
    "$C_YELLOW" "${#FETCH_FAILED[@]}" "$C_RESET"
  for i in "${FETCH_FAILED[@]}"; do
    err=$(grep -m1 -E '^(fatal|error): ' "$STATE_DIR/$i.log" | sed -E 's/^(fatal|error): //')
    printf '%s  %s: %s%s\n' "$C_YELLOW" "$(short_path "${REPOS[i]}")" "${err:-unknown error}" "$C_RESET"
  done
fi

# ---------------------------------------------------------------------------
# Collect local-only branches
# ---------------------------------------------------------------------------

# One entry per candidate branch. SAFE=1 means every commit on the branch is
# already on some remote, so deleting it loses nothing.
declare -a C_REPO=() C_BRANCH=() C_SHA=() C_REASON=() C_UNIQUE=() C_AGE=() C_SAFE=() C_LOCKED=()

for i in "${!REPOS[@]}"; do
  repo=${REPOS[i]}
  declare -A protected=([main]=1)
  default=$(git -C "$repo" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null)
  [[ -n "$default" ]] && protected[${default#origin/}]=1

  # git refuses to delete a branch checked out in any worktree.
  declare -A checked_out=()
  while IFS= read -r line; do
    [[ "$line" == "branch refs/heads/"* ]] && checked_out[${line#branch refs/heads/}]=1
  done < <(git -C "$repo" worktree list --porcelain 2>/dev/null)

  # Fields are split on \x1f, not tab: tab is IFS whitespace, so read would
  # merge the empty upstream field of a never-pushed branch into its neighbour.
  while IFS=$'\x1f' read -r branch sha upstream age; do
    [[ -n "${protected[$branch]:-}" ]] && continue
    git -C "$repo" show-ref --verify --quiet "refs/remotes/origin/$branch" && continue
    if [[ "$upstream" == refs/remotes/origin/* ]] &&
      git -C "$repo" show-ref --verify --quiet "$upstream"; then
      continue
    fi

    if [[ -n "$upstream" ]]; then reason="upstream gone"; else reason="never pushed"; fi
    unique=$(git -C "$repo" rev-list --count "refs/heads/$branch" --not --remotes 2>/dev/null) || unique='?'
    C_REPO+=("$i") C_BRANCH+=("$branch") C_SHA+=("$sha") C_REASON+=("$reason")
    C_UNIQUE+=("$unique") C_AGE+=("$age")
    if [[ "$unique" == 0 ]]; then C_SAFE+=(1); else C_SAFE+=(0); fi
    if [[ -n "${checked_out[$branch]:-}" ]]; then C_LOCKED+=(1); else C_LOCKED+=(0); fi
  done < <(git -C "$repo" for-each-ref \
    --format='%(refname:short)%1f%(objectname:short)%1f%(upstream)%1f%(committerdate:relative)' \
    refs/heads/)
  unset protected checked_out
done

echo
if ((${#C_BRANCH[@]} == 0)); then
  printf '%sNo local-only branches found.%s\n' "$C_GREEN" "$C_RESET"
  exit 0
fi

# ---------------------------------------------------------------------------
# Show candidates grouped by repo
# ---------------------------------------------------------------------------

branch_w=0
for b in "${C_BRANCH[@]}"; do ((${#b} > branch_w)) && branch_w=${#b}; done
((branch_w > 40)) && branch_w=40

declare -a DELETABLE=() SAFE_IDX=()
prev_repo=-1
for c in "${!C_BRANCH[@]}"; do
  if ((C_REPO[c] != prev_repo)); then
    printf '%s%s%s\n' "$C_BOLD" "$(short_path "${REPOS[C_REPO[c]]}")" "$C_RESET"
    prev_repo=${C_REPO[c]}
  fi
  if ((C_LOCKED[c])); then
    num="   -"
    state="${C_DIM}checked out, cannot delete"
  else
    printf -v num '%4d' "$((c + 1))"
    DELETABLE+=("$c")
    if ((C_SAFE[c])); then
      state="${C_GREEN}all commits on a remote"
      SAFE_IDX+=("$c")
    else
      state="${C_RED}${C_UNIQUE[c]} commit(s) only here"
    fi
  fi
  printf '%s%s)%s %s%-*s%s  %-13s  %s%s  %s%s%s\n' "$C_DIM" "$num" "$C_RESET" \
    "$C_CYAN" "$branch_w" "${C_BRANCH[c]:0:branch_w}" "$C_RESET" \
    "${C_REASON[c]}" "$state" "$C_RESET" "$C_DIM" "${C_AGE[c]}" "$C_RESET"
done
echo

if ((${#DELETABLE[@]} == 0)); then
  echo "Every local-only branch is checked out somewhere; nothing to prune."
  exit 0
fi

# ---------------------------------------------------------------------------
# Choose and delete
# ---------------------------------------------------------------------------

{ : </dev/tty; } 2>/dev/null || die "no terminal to prompt on"

declare -a SELECTED=()
choice=$(ask "Prune local-only branches? [s]afe (${#SAFE_IDX[@]}) / [a]ll (${#DELETABLE[@]}) / [e]ach / [n]umbers / [Q]uit: ")
case "${choice,,}" in
  s | safe) SELECTED=("${SAFE_IDX[@]}") ;;
  a | all) SELECTED=("${DELETABLE[@]}") ;;
  e | each)
    for c in "${DELETABLE[@]}"; do
      if ((C_SAFE[c])); then note="all commits on a remote"; else note="${C_UNIQUE[c]} commit(s) only here"; fi
      answer=$(ask "  Delete $(short_path "${REPOS[C_REPO[c]]}") ${C_BRANCH[c]} (${note})? [y/N] ")
      [[ "${answer,,}" == y* ]] && SELECTED+=("$c")
    done
    ;;
  n | numbers)
    for num in $(ask "  Numbers (e.g. 1 3 5): "); do
      if [[ "$num" =~ ^[0-9]+$ ]] && c=$((10#$num - 1)) &&
        ((c >= 0 && c < ${#C_BRANCH[@]})) && ((!C_LOCKED[c])); then
        SELECTED+=("$c")
      else
        printf '  %signoring invalid number: %s%s\n' "$C_YELLOW" "$num" "$C_RESET"
      fi
    done
    ;;
  *)
    echo "Nothing deleted."
    exit 0
    ;;
esac

if ((${#SELECTED[@]} == 0)); then
  echo "Nothing selected."
  exit 0
fi

unsafe=0
for c in "${SELECTED[@]}"; do ((C_SAFE[c])) || ((++unsafe)); done
if ((unsafe && !DRY_RUN)); then
  answer=$(ask "${C_RED}${unsafe} selected branch(es) have commits that exist nowhere else.${C_RESET} Delete anyway? [y/N] ")
  if [[ "${answer,,}" != y* ]]; then
    echo "Nothing deleted."
    exit 0
  fi
fi

echo
failed=0
for c in "${SELECTED[@]}"; do
  repo=${REPOS[C_REPO[c]]}
  label="$(short_path "$repo") ${C_BRANCH[c]}"
  if ((DRY_RUN)); then
    printf '  %swould delete%s %s (%s)\n' "$C_YELLOW" "$C_RESET" "$label" "${C_SHA[c]}"
  # -D because a local-only branch has no upstream to be merged into, so -d
  # would refuse even branches whose commits are all on a remote.
  elif out=$(git -C "$repo" branch -D -- "${C_BRANCH[c]}" 2>&1); then
    printf '  %sdeleted%s %s (was %s)\n' "$C_GREEN" "$C_RESET" "$label" "${C_SHA[c]}"
  else
    printf '  %sfailed%s  %s: %s\n' "$C_RED" "$C_RESET" "$label" "$out"
    ((++failed))
  fi
done

if ((!DRY_RUN)); then
  printf '\n%sRestore a branch with: git -C <repo> branch <name> <sha>%s\n' "$C_DIM" "$C_RESET"
fi
((failed == 0))
