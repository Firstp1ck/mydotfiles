# Sourced by pi-delegate.sh and pi-watchdog.sh so both use one run directory.
#
# pi_delegate_runs prints the run directory: $PI_DELEGATE_RUNS, otherwise
# ${XDG_CACHE_HOME:-$HOME/.cache}/pi-delegate/<basename of cwd>-<hash of its
# canonical path>, so two projects with the same folder name never share runs.
# pi-delegate.sh also binds each run to its project. Runs hold task
# text, transcripts and session ids, so a relative path or one inside a Git work
# tree is rejected (return 2) rather than risk committing them.
pi_delegate_runs() {
  local project key runs probe
  project="$(pwd -P)"
  key="$(basename "$project")-$(printf '%s' "$project" | cksum | cut -d' ' -f1)"
  runs="${PI_DELEGATE_RUNS:-${XDG_CACHE_HOME:-$HOME/.cache}/pi-delegate/$key}"
  case "$runs" in
    /*) ;;
    *) echo "pi-delegate: PI_DELEGATE_RUNS must be an absolute path; got '$runs'" >&2; return 2 ;;
  esac
  probe="$runs"
  while [ ! -d "$probe" ]; do probe="$(dirname "$probe")"; done
  if git -C "$probe" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "pi-delegate: run directory $runs is inside a Git work tree; set PI_DELEGATE_RUNS outside it" >&2
    return 2
  fi
  printf '%s\n' "$runs"
}
