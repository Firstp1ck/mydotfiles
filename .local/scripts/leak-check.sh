#!/usr/bin/env bash
# leak-check.sh: stop personal data from entering this public repository.
#
# Usage: leak-check.sh [--staged | --all | --self-test]
#   --staged     (default, used by .githooks/pre-commit) scan lines and file
#                names added in the staged changes
#   --all        scan every tracked text file and path
#   --self-test  run the scanner against fixtures in a throwaway repository
#
# Built-in checks: absolute home paths (Linux and Windows), /mnt paths,
# private IPv4 ranges, email addresses, MAC addresses and common token
# formats. The current user name and host name are checked automatically.
# Extra extended regexes, one per line ('#' starts a comment), are read from
# ${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/leak-patterns (or
# LEAK_PATTERNS_FILE), which stays local so the owner's own identifiers never
# have to be written into the repository.
#
# Documented placeholders (see "allowed" below) are blanked out of a line
# before the checks run, so they exempt only their own text: a private address
# next to an allowed noreply address is still reported. A line containing
# "leak-check: allow" is skipped entirely; use it only for reviewed public data
# such as upstream attribution.
#
# Exit status: 0 clean, 1 findings, 2 usage, repository or scanner error
# (including an invalid pattern). --self-test: 0 pass, 1 fail.

set -euo pipefail

mode="${1:---staged}"
case "$mode" in
    --staged | --all | --self-test) ;;
    *)
        echo "usage: $0 [--staged | --all | --self-test]" >&2
        exit 2
        ;;
esac

# run_self_test: stage fixtures in a temporary repository and check the exit
# status of this script for each one. An empty LEAK_PATTERNS_FILE keeps the
# caller's local patterns from changing the outcome.
run_self_test() {
    local self work failures=0
    self="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
    work="$(mktemp -d)" || { echo "self-test: cannot create a temporary directory" >&2; return 1; }
    # shellcheck disable=SC2064
    trap "rm -rf '$work'" EXIT
    git -C "$work" init -q || { echo "self-test: git init failed" >&2; return 1; }
    git -C "$work" config core.autocrlf false

    # Fixture values are assembled at run time so this file itself stays clean
    # under --all.
    local private_ip users=Users home=home bs='\'
    printf -v private_ip '%s.%s.%s.%s' 192 168 1 20

    # expect NAME EXPECTED_STATUS CONTENT [PATTERNS_FILE_CONTENT]
    expect() {
        local name="$1" want="$2" content="$3" patterns="${4:-}" got=0
        git -C "$work" rm -q -r --cached --ignore-unmatch . >/dev/null
        printf '%s\n' "$content" > "$work/fixture.txt"
        printf '%s\n' "$patterns" > "$work/patterns"
        git -C "$work" add fixture.txt
        (cd "$work" && LEAK_PATTERNS_FILE="$work/patterns" "$self" --staged >/dev/null 2>&1) || got=$?
        if [ "$got" -eq "$want" ]; then
            echo "self-test: ok   $name (exit $got)"
        else
            echo "self-test: FAIL $name (exit $got, expected $want)" >&2
            failures=$((failures + 1))
        fi
    }

    expect "clean file" 0 "plain configuration value"
    expect "documented placeholders" 0 "x@users.noreply.github.com /home/user/ C:${bs}Users${bs}<name>${bs}"
    expect "private IP alone" 1 "server = $private_ip"
    expect "private IP next to allowed noreply address" 1 "x@users.noreply.github.com $private_ip"
    expect "invalid local pattern" 2 "plain configuration value" "(unclosed"
    expect "Windows home path, backslashes" 1 "C:${bs}${users}${bs}alice${bs}AppData"
    expect "Windows home path, forward slashes" 1 "C:/${users}/alice/AppData"
    expect "Git Bash home path" 1 "/c/${users}/alice/AppData"
    expect "POSIX home path" 1 "/${home}/alice/.config"
    expect "home path extending the placeholder name" 1 "/${home}/user.smith/.config"

    if [ "$failures" -gt 0 ]; then
        echo "self-test: $failures case(s) failed" >&2
        return 1
    fi
    echo "self-test: all cases passed"
}

if [ "$mode" = "--self-test" ]; then
    run_self_test
    exit $?
fi

repo_root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
    echo "leak-check: not inside a git repository" >&2
    exit 2
}
cd "$repo_root"

patterns=()

# add_pattern SOURCE REGEX: reject a regex grep cannot compile, so a typo in a
# pattern stops the commit instead of silently matching nothing.
add_pattern() {
    local source="$1" regex="$2" status=0
    grep -E -e "$regex" /dev/null 2>/dev/null || status=$?
    if [ "$status" -ge 2 ]; then
        echo "leak-check: invalid pattern from $source: $regex" >&2
        exit 2
    fi
    patterns+=("$regex")
}

for builtin_pattern in \
    '/home/[A-Za-z0-9_][A-Za-z0-9_.-]*' \
    '[A-Za-z]:(/|(\\){1,2})Users(/|(\\){1,2})[^/\\[:space:]]+' \
    '(^|[^A-Za-z0-9_.-])/[A-Za-z]/Users/[^/[:space:]]+' \
    '/mnt/[A-Za-z0-9_]' \
    '(^|[^0-9.])10\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}' \
    '172\.(1[6-9]|2[0-9]|3[01])\.[0-9]{1,3}\.[0-9]{1,3}' \
    '192\.168\.[0-9]{1,3}\.[0-9]{1,3}' \
    '[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}' \
    '([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}' \
    'gh[pousr]_[A-Za-z0-9]{20,}' \
    'github_pat_[A-Za-z0-9_]{20,}' \
    'glpat-[A-Za-z0-9_-]{20,}' \
    'sk-[A-Za-z0-9_-]{20,}' \
    'tvly-[A-Za-z0-9-]{16,}' \
    'AKIA[0-9A-Z]{16}' \
    '-----BEGIN [A-Z ]*PRIVATE KEY-----'; do
    add_pattern "the built-in list" "$builtin_pattern"
done

# Documented placeholders and public identifiers that the patterns above
# would otherwise report: this repository's own GitHub URL, btop's generated
# disk-filter example, noreply addresses, systemd instance units, sample MACs
# and placeholder home directories.
allowed='github\.com/[A-Za-z0-9-]+/mydotfiles([^A-Za-z0-9_-]|$)|/home/user([^A-Za-z0-9_.-]|$)|([A-Za-z]:|/[A-Za-z])(/|(\\){1,2})Users(/|(\\){1,2})(<[^>]+>|user|username|%USERNAME%|Public|Default)([^A-Za-z0-9_.-]|$)|[A-Za-z0-9._%+-]+@users\.noreply\.github\.com|noreply@anthropic\.com|@[A-Za-z0-9_.-]+\.(service|socket|timer|target|path|mount)([^A-Za-z0-9]|$)|AA:BB:CC:DD:EE:FF|00:00:00:00:00:00|"/mnt/media:100 /:20 /boot:1"'

add_literal_pattern() {
    local value="$1"
    # Short names such as "pi" would match ordinary words everywhere.
    [ "${#value}" -ge 4 ] || return 0
    add_pattern "$2" "$(printf '%s' "$value" | sed 's/[][\.*^$+?(){}|/]/\\&/g')"
}
add_literal_pattern "${USER:-$(id -un 2>/dev/null || true)}" "the current user name"
add_literal_pattern "$(hostname 2>/dev/null || cat /etc/hostname 2>/dev/null || true)" "the host name"

patterns_file="${LEAK_PATTERNS_FILE:-${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/leak-patterns}"
if [ -r "$patterns_file" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
        line="${line%$'\r'}"
        case "$line" in
            '' | \#*) continue ;;
        esac
        add_pattern "$patterns_file" "$line"
    done < "$patterns_file"
fi

pattern_args=()
for p in "${patterns[@]}"; do
    pattern_args+=(-e "$p")
done

# Prints "path:line:text" records to scan, one per line.
collect_staged() {
    git diff --cached --name-only --diff-filter=ACMR -z | tr '\0' '\n' | sed 's/^/(path):0:/' || return 2
    git diff --cached --no-color --no-ext-diff -U0 --diff-filter=ACMR |
        awk '
            /^\+\+\+ b\// { file = substr($0, 7); next }
            /^@@/ {
                split($3, range, ",")
                line = substr(range[1], 2) - 1
                next
            }
            /^\+/ { line++; print file ":" line ":" substr($0, 2) }
        ' || return 2
}

collect_all() {
    local status=0
    git ls-files | sed 's/^/(path):0:/' || return 2
    git grep -I -n -i -E "${pattern_args[@]}" -- . || status=$?
    [ "$status" -le 1 ] || return 2
}

work_dir="$(mktemp -d)" || { echo "leak-check: cannot create a temporary directory" >&2; exit 2; }
trap 'rm -rf "$work_dir"' EXIT

if [ "$mode" = "--staged" ]; then
    collect_staged > "$work_dir/records" || { echo "leak-check: reading the staged changes failed" >&2; exit 2; }
else
    collect_all > "$work_dir/records" || { echo "leak-check: reading the tracked files failed" >&2; exit 2; }
fi

# scanner_step DESCRIPTION COMMAND...: grep status 0 or 1 is a result; a
# higher status is a scanner error and must not pass as "clean".
scanner_step() {
    local description="$1" status=0
    shift
    "$@" || status=$?
    if [ "$status" -ge 2 ]; then
        echo "leak-check: $description failed (exit $status)" >&2
        exit 2
    fi
}

# -E rather than -F: grep 3.0 in Git for Windows aborts on -i -F.
scanner_step "skipping 'leak-check: allow' lines" \
    grep -a -v -i -E 'leak-check: allow' "$work_dir/records" > "$work_dir/candidates"

# Blank out each allowed placeholder instead of skipping its line, so other
# values on the same line are still checked. The sed delimiter is a control
# character because the placeholders contain both "/" and "|".
delim="$(printf '\001')"
sed -E "s${delim}${allowed}${delim} ${delim}gI" "$work_dir/candidates" > "$work_dir/masked" || {
    echo "leak-check: blanking allowed placeholders failed" >&2
    exit 2
}

scanner_step "the pattern scan" \
    grep -a -n -i -E "${pattern_args[@]}" "$work_dir/masked" > "$work_dir/hits"

if [ -s "$work_dir/hits" ]; then
    echo "leak-check: possible personal data found ($mode):" >&2
    cut -d: -f1 "$work_dir/hits" |
        awk 'NR == FNR { want[$1] = 1; next } FNR in want' - "$work_dir/candidates" |
        cut -c1-200 >&2
    echo >&2
    echo "Move the value to ~/.config/dotfiles/personal.env or an untracked local file," >&2
    echo "or mark reviewed public data with 'leak-check: allow' on the same line." >&2
    exit 1
fi
echo "leak-check: clean ($mode)"
