#!/usr/bin/env bash
set -Eeuo pipefail

readonly SCRIPT_NAME="${0##*/}"
readonly RUN_ID="$(date +%Y%m%d-%H%M%S)-$$"

APPLY=0
ASSUME_YES=0
DOTFILES_DIR=""
LOG_FILE="${HOME}/stow_solve.log"
TEMP_DIR=""
LOCK_FILE=""
LOCK_FD=""

STOW_OUTPUT=""
STOW_STATUS=0
STOW_RUN_COUNT=0
INITIAL_CONFLICT_COUNT=0
INITIAL_ABSOLUTE_SOURCE_COUNT=0
BACKUPS_CREATED=0
BACKUPS_RESTORED=0
SOURCE_LINKS_MOVED=0
SOURCE_LINKS_RESTORED=0

declare -a MOVED_SOURCE_LINKS=()
declare -a CONFLICT_RECORDS=()
declare -a CONFLICT_PATHS=()
declare -a ABSOLUTE_SOURCE_PATHS=()
declare -a PASSED_CHECKS=()
declare -a WARNING_CHECKS=()
declare -a FAILED_CHECKS=()

usage() {
    cat <<EOF
Usage: $SCRIPT_NAME [options]

Safely inspect or apply this dotfiles package with GNU Stow. The default mode
is a simulation and never changes managed files.

Options:
  --apply               Back up conflicts and run Stow for real
  --yes                 Skip the interactive apply prompt
  --dotfiles-dir PATH   Use PATH instead of deriving the repository location
  --log-file PATH       Write the detailed log to PATH
  --dry-run             Explicitly select the default simulation mode
  -h, --help            Show this help

Apply example:
  $SCRIPT_NAME --apply
EOF
}

log() {
    local level="$1"
    shift
    local timestamp
    timestamp="$(date '+%Y-%m-%d %H:%M:%S')"
    printf '[%s] [%s] %s\n' "$timestamp" "$level" "$*" | tee -a "$LOG_FILE"
}

log_detail() {
    local level="$1"
    shift
    printf '[%s] [%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$level" "$*" >> "$LOG_FILE"
}

section() {
    local title="$1"
    {
        printf '\n============================================================\n'
        printf '%s\n' "$title"
        printf '============================================================\n'
    } | tee -a "$LOG_FILE"
}

record_pass() {
    PASSED_CHECKS+=("$*")
    log "PASS" "$*"
}

record_warning() {
    WARNING_CHECKS+=("$*")
    log "WARN" "$*"
}

record_failure() {
    FAILED_CHECKS+=("$*")
    log "FAIL" "$*"
}

print_summary() {
    local exit_code="$1"
    local result mode retained_backups entry

    mode="$([[ "$APPLY" -eq 1 ]] && printf 'apply' || printf 'simulation')"
    retained_backups=$((BACKUPS_CREATED-BACKUPS_RESTORED))
    if [[ "$exit_code" -eq 0 && ${#FAILED_CHECKS[@]} -eq 0 ]]; then
        result="PASS"
    else
        result="FAIL"
    fi

    {
        printf '\n============================================================\n'
        printf 'Run summary\n'
        printf '============================================================\n'
        printf 'Result:                 %s\n' "$result"
        printf 'Mode:                   %s\n' "$mode"
        printf 'Exit code:              %d\n' "$exit_code"
        printf 'Stow commands run:      %d\n' "$STOW_RUN_COUNT"
        printf 'Initial conflicts:      %d\n' "$INITIAL_CONFLICT_COUNT"
        printf 'Absolute source links:  %d\n' "$INITIAL_ABSOLUTE_SOURCE_COUNT"
        printf 'Backups created:        %d\n' "$BACKUPS_CREATED"
        printf 'Backups restored:       %d\n' "$BACKUPS_RESTORED"
        printf 'Backups retained:       %d\n' "$retained_backups"
        printf 'Source links moved:     %d\n' "$SOURCE_LINKS_MOVED"
        printf 'Source links restored:  %d\n' "$SOURCE_LINKS_RESTORED"
        printf 'Checks passed:          %d\n' "${#PASSED_CHECKS[@]}"
        printf 'Warnings:               %d\n' "${#WARNING_CHECKS[@]}"
        printf 'Checks failed:          %d\n' "${#FAILED_CHECKS[@]}"
        printf 'Detailed log:           %s\n' "$LOG_FILE"

        printf '\nCheck results\n'
        if [[ ${#PASSED_CHECKS[@]} -eq 0 && ${#WARNING_CHECKS[@]} -eq 0 && ${#FAILED_CHECKS[@]} -eq 0 ]]; then
            printf '  No checks were recorded.\n'
        fi
        for entry in "${PASSED_CHECKS[@]}"; do
            printf '  [PASS] %s\n' "$entry"
        done
        for entry in "${WARNING_CHECKS[@]}"; do
            printf '  [WARN] %s\n' "$entry"
        done
        for entry in "${FAILED_CHECKS[@]}"; do
            printf '  [FAIL] %s\n' "$entry"
        done
        printf '============================================================\n'
    } | tee -a "$LOG_FILE"
}

fail() {
    record_failure "$*"
    exit 1
}

need_cmd() {
    command -v "$1" >/dev/null 2>&1 || fail "Missing required command: $1"
}

require_option_value() {
    local option="$1"
    local value="${2:-}"
    [[ -n "$value" ]] || {
        printf '%s: %s requires a value\n' "$SCRIPT_NAME" "$option" >&2
        exit 2
    }
}

resolve_dotfiles_dir() {
    local script_path script_dir

    if [[ -n "$DOTFILES_DIR" ]]; then
        realpath -e -- "$DOTFILES_DIR"
        return
    fi

    script_path="$(realpath -e -- "${BASH_SOURCE[0]}")"
    script_dir="$(dirname -- "$script_path")"
    realpath -e -- "$script_dir/../.."
}

append_stow_output_to_log() {
    local label="$1"
    {
        printf '\n===== %s =====\n' "$label"
        cat -- "$STOW_OUTPUT"
        printf '===== end %s, exit %d =====\n\n' "$label" "$STOW_STATUS"
    } >> "$LOG_FILE"
}

run_stow() {
    local label="$1"
    shift

    STOW_OUTPUT="$TEMP_DIR/stow-output-${label//[^[:alnum:]]/_}.txt"
    STOW_RUN_COUNT=$((STOW_RUN_COUNT+1))
    set +e
    # --no-folding keeps ignored descendants out of directory symlinks.
    stow --no-folding "$@" --target="$HOME" . >"$STOW_OUTPUT" 2>&1
    STOW_STATUS=$?
    set -e
    append_stow_output_to_log "$label"
}

parse_stow_output() {
    mapfile -t CONFLICT_PATHS < <(
        sed -nE \
            -e 's/^.*cannot stow .* over existing target (.*) since .*/\1/p' \
            -e 's/^CONFLICT when stowing .*: existing target is not owned by stow:[[:space:]]+(.*)$/\1/p' \
            "$STOW_OUTPUT" |
            LC_ALL=C sort -u
    )
    mapfile -t ABSOLUTE_SOURCE_PATHS < <(
        sed -nE 's/^.*source is an absolute symlink[[:space:]]+(.*)[[:space:]]+=>.*$/\1/p' "$STOW_OUTPUT" |
            LC_ALL=C sort -u
    )
}

validate_stow_result() {
    local phase="$1"
    local conflict_line_count parsed_conflict_line_count

    if [[ "$STOW_STATUS" -eq 0 ]]; then
        return 0
    fi

    if grep -Eq '(^|[[:space:]])(ERROR|BUG)([[:space:]:!]|$)|^stow:[[:space:]]' "$STOW_OUTPUT"; then
        record_failure "Stow reported a fatal error during $phase."
        log_detail "ERROR" "Review the complete output in $LOG_FILE."
        return 1
    fi

    conflict_line_count="$(grep -c '^CONFLICT when stowing' "$STOW_OUTPUT" || true)"
    parsed_conflict_line_count="$(
        sed -nE \
            -e '/^CONFLICT when stowing/ { /cannot stow .* over existing target .* since /p; }' \
            -e '/^CONFLICT when stowing .*: existing target is not owned by stow:[[:space:]]+.+$/p' \
            "$STOW_OUTPUT" |
            wc -l
    )"
    if [[ "$conflict_line_count" -ne "$parsed_conflict_line_count" ]]; then
        record_failure "Stow emitted an unsupported conflict format during $phase."
        log_detail "ERROR" "Review the complete output in $LOG_FILE."
        return 1
    fi

    if [[ ${#CONFLICT_PATHS[@]} -gt 0 || ${#ABSOLUTE_SOURCE_PATHS[@]} -gt 0 ]]; then
        return 0
    fi

    record_failure "Stow failed during $phase with an unrecognized result."
    log_detail "ERROR" "Review the complete output in $LOG_FILE."
    return 1
}

normalize_home_target() {
    local raw_path="$1"
    local relative_path target parent_real home_real dotfiles_real

    raw_path="${raw_path#./}"
    if [[ "$raw_path" == /* ]]; then
        target="$(realpath -m -- "$raw_path")"
        home_real="$(realpath -e -- "$HOME")"
        case "$target" in
            "$home_real"/*) relative_path="${target#"$home_real"/}" ;;
            *) return 1 ;;
        esac
    else
        relative_path="$raw_path"
        target="$HOME/$relative_path"
        home_real="$(realpath -e -- "$HOME")"
    fi

    [[ -n "$relative_path" && "$relative_path" != "." ]] || return 1
    case "/$relative_path/" in
        */../*|*/./*) return 1 ;;
    esac

    parent_real="$(realpath -m -- "$(dirname -- "$target")")"
    case "$parent_real" in
        "$home_real"|"$home_real"/*) ;;
        *) return 1 ;;
    esac

    dotfiles_real="$(realpath -e -- "$DOTFILES_DIR")"
    case "$(realpath -m -- "$target")" in
        "$dotfiles_real"|"$dotfiles_real"/*) return 1 ;;
    esac

    printf '%s\n' "$target"
}

normalize_source_link() {
    local raw_path="$1"
    local package_name candidate parent_real

    raw_path="${raw_path#./}"
    package_name="${DOTFILES_DIR##*/}"
    raw_path="${raw_path#"$package_name"/}"

    [[ -n "$raw_path" && "$raw_path" != "." ]] || return 1
    case "/$raw_path/" in
        */../*|*/./*) return 1 ;;
    esac

    if [[ "$raw_path" == /* ]]; then
        candidate="$raw_path"
    else
        candidate="$DOTFILES_DIR/$raw_path"
    fi

    parent_real="$(realpath -e -- "$(dirname -- "$candidate")")"
    case "$parent_real" in
        "$DOTFILES_DIR"|"$DOTFILES_DIR"/*) ;;
        *) return 1 ;;
    esac
    candidate="$parent_real/$(basename -- "$candidate")"
    [[ -L "$candidate" ]] || return 1

    printf '%s\n' "${candidate#"$DOTFILES_DIR"/}"
}

move_absolute_source_links() {
    local raw_path relative_path source backup record_index

    for raw_path in "${ABSOLUTE_SOURCE_PATHS[@]}"; do
        if ! relative_path="$(normalize_source_link "$raw_path")"; then
            fail "Refusing unrecognized absolute-symlink source path: $raw_path"
        fi

        source="$DOTFILES_DIR/$relative_path"
        backup="$TEMP_DIR/source-links/$relative_path"
        mkdir -p -- "$(dirname -- "$backup")"

        # Register recovery state before the same-filesystem rename. Bash runs a
        # pending signal trap only after this assignment command completes.
        record_index=${#MOVED_SOURCE_LINKS[@]}
        MOVED_SOURCE_LINKS+=("$relative_path")
        if ! mv -- "$source" "$backup"; then
            unset "MOVED_SOURCE_LINKS[$record_index]"
            fail "Failed to move source symlink: $relative_path"
        fi
        SOURCE_LINKS_MOVED=$((SOURCE_LINKS_MOVED+1))
        log "INFO" "Temporarily moved source symlink: $relative_path"
    done
}

restore_source_links() {
    local failed=0
    local observed_moved=0
    local index relative_path source backup

    for ((index=${#MOVED_SOURCE_LINKS[@]}-1; index>=0; index--)); do
        relative_path="${MOVED_SOURCE_LINKS[index]}"
        source="$DOTFILES_DIR/$relative_path"
        backup="$TEMP_DIR/source-links/$relative_path"

        if [[ ! -e "$backup" && ! -L "$backup" ]]; then
            if [[ -e "$source" || -L "$source" ]]; then
                continue
            fi
            record_failure "Both the source symlink and its recovery copy are missing: $relative_path"
            failed=1
            continue
        fi
        observed_moved=$((observed_moved+1))
        if [[ -e "$source" || -L "$source" ]]; then
            record_failure "Cannot restore source symlink because its path is occupied: $source"
            failed=1
            continue
        fi
        mkdir -p -- "$(dirname -- "$source")"
        if mv -- "$backup" "$source"; then
            SOURCE_LINKS_RESTORED=$((SOURCE_LINKS_RESTORED+1))
            log "INFO" "Restored source symlink: $relative_path"
        else
            record_failure "Failed to restore source symlink: $relative_path"
            failed=1
        fi
    done

    if [[ "$observed_moved" -gt "$SOURCE_LINKS_MOVED" ]]; then
        SOURCE_LINKS_MOVED="$observed_moved"
    fi
    return "$failed"
}

move_conflicts_to_backups() {
    local raw_path target backup record_index

    for raw_path in "${CONFLICT_PATHS[@]}"; do
        if ! target="$(normalize_home_target "$raw_path")"; then
            fail "Refusing conflict path outside the safe target area: $raw_path"
        fi

        if [[ ! -e "$target" && ! -L "$target" ]]; then
            fail "Conflict target disappeared before backup: $target"
        fi

        backup="${target}.${RUN_ID}.bak"
        if [[ -e "$backup" || -L "$backup" ]]; then
            fail "Refusing to overwrite an existing backup: $backup"
        fi

        # Store each target/backup pair in one assignment before renaming.
        # Cleanup can then recover safely if a signal arrives after the move.
        record_index=${#CONFLICT_RECORDS[@]}
        CONFLICT_RECORDS+=("$target" "$backup")
        if ! mv -- "$target" "$backup"; then
            unset "CONFLICT_RECORDS[$record_index]"
            unset "CONFLICT_RECORDS[$((record_index+1))]"
            fail "Failed to back up conflict: $target"
        fi
        BACKUPS_CREATED=$((BACKUPS_CREATED+1))
        log_detail "INFO" "Backed up '$target' to '$backup'"
    done
}

restore_conflict_backups() {
    local failed=0
    local observed_backups=0
    local index target backup

    for ((index=${#CONFLICT_RECORDS[@]}-2; index>=0; index-=2)); do
        target="${CONFLICT_RECORDS[index]}"
        backup="${CONFLICT_RECORDS[index+1]}"

        if [[ ! -e "$backup" && ! -L "$backup" ]]; then
            if [[ -e "$target" || -L "$target" ]]; then
                continue
            fi
            record_failure "Both a conflict target and its recovery copy are missing: $target"
            failed=1
            continue
        fi
        observed_backups=$((observed_backups+1))
        if [[ -e "$target" || -L "$target" ]]; then
            record_failure "Rollback left backup in place because the target is occupied: $backup"
            failed=1
            continue
        fi
        if mv -- "$backup" "$target"; then
            BACKUPS_RESTORED=$((BACKUPS_RESTORED+1))
            log_detail "INFO" "Rolled back conflict backup: $target"
        else
            record_failure "Failed to roll back conflict backup: $backup"
            failed=1
        fi
    done

    if [[ "$observed_backups" -gt "$BACKUPS_CREATED" ]]; then
        BACKUPS_CREATED="$observed_backups"
    fi
    return "$failed"
}

cleanup() {
    local exit_code=$?
    local cleanup_failed=0

    trap - EXIT
    trap '' INT TERM HUP
    set +e

    section "Cleanup and recovery"

    if [[ "$exit_code" -ne 0 && ${#CONFLICT_RECORDS[@]} -gt 0 ]]; then
        record_warning "The run failed; restoring conflict backups whose targets are still empty."
        restore_conflict_backups || cleanup_failed=1
    fi

    restore_source_links || cleanup_failed=1

    if [[ "$cleanup_failed" -eq 0 && -n "$TEMP_DIR" && -d "$TEMP_DIR" ]]; then
        if ! rm -rf -- "$TEMP_DIR"; then
            record_failure "Failed to remove temporary recovery directory: $TEMP_DIR"
            cleanup_failed=1
        fi
    elif [[ -n "$TEMP_DIR" && -d "$TEMP_DIR" ]]; then
        record_failure "Recovery data was kept at: $TEMP_DIR"
    fi

    if [[ -n "$LOCK_FD" ]]; then
        flock -u "$LOCK_FD" 2>/dev/null || true
    fi

    if [[ "$cleanup_failed" -eq 0 ]]; then
        record_pass "Cleanup and recovery completed safely."
    fi
    if [[ "$exit_code" -ne 0 && ${#FAILED_CHECKS[@]} -eq 0 ]]; then
        record_failure "The run stopped before completion with exit code $exit_code."
    fi
    if [[ ${#FAILED_CHECKS[@]} -gt 0 && "$exit_code" -eq 0 ]]; then
        exit_code=1
    fi

    print_summary "$exit_code"
    exit "$exit_code"
}

on_signal() {
    local signal_name="$1"
    local exit_code="$2"
    record_warning "Received $signal_name; stopping safely."
    exit "$exit_code"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --apply)
            APPLY=1
            shift
            ;;
        --yes)
            ASSUME_YES=1
            shift
            ;;
        --dotfiles-dir)
            require_option_value "$1" "${2:-}"
            DOTFILES_DIR="$2"
            shift 2
            ;;
        --log-file)
            require_option_value "$1" "${2:-}"
            LOG_FILE="$2"
            shift 2
            ;;
        --dry-run)
            APPLY=0
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            printf '%s: unknown option: %s\n' "$SCRIPT_NAME" "$1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

if [[ "$ASSUME_YES" -eq 1 && "$APPLY" -ne 1 ]]; then
    printf '%s: --yes is valid only with --apply\n' "$SCRIPT_NAME" >&2
    exit 2
fi

mkdir -p -- "$(dirname -- "$LOG_FILE")"
touch -- "$LOG_FILE"
trap cleanup EXIT
trap 'on_signal INT 130' INT
trap 'on_signal TERM 143' TERM
trap 'on_signal HUP 129' HUP

need_cmd flock
need_cmd git
need_cmd grep
need_cmd realpath
need_cmd sed
need_cmd sort
need_cmd stow
need_cmd wc

DOTFILES_DIR="$(resolve_dotfiles_dir)"
[[ -d "$DOTFILES_DIR/.git" ]] || fail "Not a Git worktree root: $DOTFILES_DIR"
[[ -f "$DOTFILES_DIR/.stow-local-ignore" ]] || fail "Missing .stow-local-ignore in $DOTFILES_DIR"
[[ "$DOTFILES_DIR" != "$(realpath -e -- "$HOME")" ]] || fail "The dotfiles package must not be the home directory itself"

LOCK_FILE="${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}/stow-solve-${UID}.lock"
exec {LOCK_FD}>"$LOCK_FILE"
if ! flock -n "$LOCK_FD"; then
    fail "Another stow-solve run appears active: $LOCK_FILE"
fi

# Keep recovery data on the repository filesystem so source-link moves are
# atomic renames. The directory is a sibling, never part of the Stow package.
TEMP_DIR="$(mktemp -d "$(dirname -- "$DOTFILES_DIR")/.stow-solve.${RUN_ID}.XXXXXXXX")"

printf '%s\n' '----------------------------------------' >> "$LOG_FILE"
section "Run context"
log "INFO" "Script: $SCRIPT_NAME"
log "INFO" "Mode: $([[ "$APPLY" -eq 1 ]] && printf 'apply' || printf 'simulation')"
log "INFO" "Dotfiles directory: $DOTFILES_DIR"
log "INFO" "Target directory: $(realpath -e -- "$HOME")"
log "INFO" "GNU Stow version: $(stow --version | head -n 1)"
log "INFO" "Detailed log: $LOG_FILE"

section "Preflight checks"
record_pass "Required commands are available."
record_pass "Repository and target paths passed safety validation."
record_pass "No other stow-solve process holds the run lock."

cd -- "$DOTFILES_DIR"
if [[ -n "$(git status --porcelain=v1 --untracked-files=normal)" ]]; then
    if [[ "$APPLY" -eq 1 ]]; then
        fail "The dotfiles worktree is not clean. Commit, stash, or remove changes before applying."
    fi
    record_warning "The dotfiles worktree is not clean; apply mode would refuse to continue."
else
    record_pass "The dotfiles worktree is clean."
fi

section "Initial Stow simulation"
log "INFO" "Running GNU Stow in simulation mode. No managed files will change."
run_stow "initial simulation" --simulate --verbose=2
parse_stow_output
INITIAL_CONFLICT_COUNT=${#CONFLICT_PATHS[@]}
INITIAL_ABSOLUTE_SOURCE_COUNT=${#ABSOLUTE_SOURCE_PATHS[@]}
validate_stow_result "the initial simulation" || exit 1
record_pass "Initial Stow output matched the supported format."
log "INFO" "Found $INITIAL_CONFLICT_COUNT conflict(s) and $INITIAL_ABSOLUTE_SOURCE_COUNT absolute source symlink(s)."

if [[ "$APPLY" -ne 1 ]]; then
    record_pass "Simulation completed without moving files or creating links."
    log "INFO" "Review the complete Stow plan in $LOG_FILE"
    exit 0
fi

section "Apply confirmation"
if [[ "$ASSUME_YES" -ne 1 ]]; then
    printf '\nApply will move %d conflict(s) to unique in-place .bak files and create Stow links.\n' "$INITIAL_CONFLICT_COUNT"
    printf 'The complete simulation is in %s\n' "$LOG_FILE"
    printf 'Type "APPLY %d" to continue: ' "$INITIAL_CONFLICT_COUNT"
    IFS= read -r answer
    [[ "$answer" == "APPLY $INITIAL_CONFLICT_COUNT" ]] || fail "Apply cancelled; confirmation did not match."
    record_pass "Interactive apply confirmation matched the conflict count."
else
    record_pass "Non-interactive apply confirmation was accepted through --yes."
fi

section "Conflict preparation"
move_absolute_source_links
if [[ ${#MOVED_SOURCE_LINKS[@]} -gt 0 ]]; then
    log "INFO" "Repeating the simulation without unsupported absolute source symlinks."
    run_stow "simulation after source-link move" --simulate --verbose=2
    parse_stow_output
    validate_stow_result "the source-link simulation" || exit 1
    record_pass "Source-link simulation completed successfully."
else
    record_pass "No absolute source symlinks required temporary handling."
fi

move_conflicts_to_backups
if [[ "$BACKUPS_CREATED" -gt 0 ]]; then
    record_pass "Created $BACKUPS_CREATED unique conflict backup(s)."
else
    record_pass "No conflict backups were required."
fi

section "Post-backup verification"
log "INFO" "Verifying the Stow plan again before changing links."
run_stow "post-backup simulation" --simulate --verbose=2
parse_stow_output
if [[ "$STOW_STATUS" -ne 0 ]]; then
    record_failure "Post-backup simulation failed; no real Stow command was run."
    log_detail "ERROR" "Remaining conflicts: ${#CONFLICT_PATHS[@]}; absolute source symlinks: ${#ABSOLUTE_SOURCE_PATHS[@]}"
    exit 1
fi
record_pass "Post-backup simulation completed successfully."

section "Apply Stow links"
log "INFO" "Running the final GNU Stow command."
run_stow "final stow" --verbose=2
if [[ "$STOW_STATUS" -ne 0 ]]; then
    record_failure "Final Stow command failed; review the log and rollback results."
    exit 1
fi
record_pass "GNU Stow completed successfully."
log "INFO" "Conflict backups remain beside their original targets."
exit 0
