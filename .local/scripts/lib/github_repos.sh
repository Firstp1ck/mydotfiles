# shellcheck shell=bash
# github_repos.sh - shared repo discovery for pull_all.sh and prune_branches.sh.
#
# Source it, then set MAX_DEPTH (number) and EXTRA_ROOTS (array) before
# calling find_github_dirs. Search root: $HOME on Linux, the C: drive on
# Windows (Git Bash/MSYS/Cygwin), plus every EXTRA_ROOTS entry.

search_roots() {
  case "$(uname -s)" in
    MINGW* | MSYS* | CYGWIN*)
      if command -v cygpath >/dev/null 2>&1; then
        cygpath -u 'C:\'
      else
        printf '/c\n'
      fi
      ;;
    *) printf '%s\n' "$HOME" ;;
  esac
  if ((${#EXTRA_ROOTS[@]})); then printf '%s\n' "${EXTRA_ROOTS[@]}"; fi
}

# Prints the resolved path of each GitHub directory once, following symlinks.
# Resolved paths are shown so Windows junctions such as "Documents and
# Settings" collapse onto their real location. Large system/cache trees are
# pruned because scanning a whole drive with -L is otherwise very slow.
find_github_dirs() {
  local root dir
  while IFS= read -r root; do
    find -L "$root" -maxdepth "$MAX_DEPTH" \
      \( -name node_modules -o -name .git -o -name .cache -o -name .local \
      -o -name .cargo -o -name .rustup -o -name .npm -o -name .venv \
      -o -name AppData -o -name Windows -o -name '$Recycle.Bin' \
      -o -name 'Program Files' -o -name 'Program Files (x86)' \
      -o -name ProgramData -o -name 'System Volume Information' \) -prune \
      -o -type d \( -name GitHub -o -name Github \) -print 2>/dev/null
  done < <(search_roots) | while IFS= read -r dir; do
    realpath "$dir" 2>/dev/null || printf '%s\n' "$dir"
  done | sort -u
}

# A repo is a direct child that has .git (a dir, or a file for worktrees).
find_repos() {
  local gh_dir="$1" child
  for child in "$gh_dir"/*/ "$gh_dir"/.[!.]*/; do
    [[ -d "$child" && -e "$child/.git" ]] && printf '%s\n' "${child%/}"
  done
}

short_path() {
  local path="$1"
  [[ "$path" == "$HOME"/* ]] && path="~/${path#"$HOME"/}"
  printf '%s' "$path"
}

ask() {
  local reply
  read -r -p "$1" reply </dev/tty || return 1
  printf '%s' "$reply"
}
