#!/usr/bin/env bash
# leak-check.sh: stop personal data from entering this public repository.
#
# Usage: leak-check.sh [--staged | --all]
#   --staged  (default, used by .githooks/pre-commit) scan lines and file
#             names added in the staged changes
#   --all     scan every tracked text file and path
#
# Built-in checks: absolute home and /mnt paths, private IPv4 ranges, email
# addresses, MAC addresses and common token formats. The current user name and
# host name are checked automatically. Extra extended regexes, one per line
# ('#' starts a comment), are read from
# ${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/leak-patterns, which stays local
# so the owner's own identifiers never have to be written into the repository.
#
# A line containing "leak-check: allow" is skipped; use it only for reviewed
# public data such as upstream attribution.
#
# Exit status: 0 clean, 1 findings, 2 usage or repository error.

set -euo pipefail

mode="${1:---staged}"
case "$mode" in
    --staged | --all) ;;
    *)
        echo "usage: $0 [--staged | --all]" >&2
        exit 2
        ;;
esac

repo_root="$(git rev-parse --show-toplevel 2>/dev/null)" || {
    echo "leak-check: not inside a git repository" >&2
    exit 2
}
cd "$repo_root"

patterns=(
    '/home/[A-Za-z0-9_][A-Za-z0-9_.-]*'
    '/mnt/[A-Za-z0-9_]'
    '(^|[^0-9.])10\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}'
    '172\.(1[6-9]|2[0-9]|3[01])\.[0-9]{1,3}\.[0-9]{1,3}'
    '192\.168\.[0-9]{1,3}\.[0-9]{1,3}'
    '[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}'
    '([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}'
    'gh[pousr]_[A-Za-z0-9]{20,}'
    'github_pat_[A-Za-z0-9_]{20,}'
    'glpat-[A-Za-z0-9_-]{20,}'
    'sk-[A-Za-z0-9_-]{20,}'
    'tvly-[A-Za-z0-9-]{16,}'
    'AKIA[0-9A-Z]{16}'
    '-----BEGIN [A-Z ]*PRIVATE KEY-----'
)

# Documented placeholders and public identifiers that the patterns above
# would otherwise report: this repository's own GitHub URL and btop's
# generated disk-filter example.
allowed='leak-check: allow|github\.com/[A-Za-z0-9-]+/mydotfiles([^A-Za-z0-9_-]|$)|/home/user([^A-Za-z0-9_]|$)|[A-Za-z0-9._%+-]+@users\.noreply\.github\.com|noreply@anthropic\.com|@[A-Za-z0-9_.-]+\.(service|socket|timer|target|path|mount)([^A-Za-z0-9]|$)|AA:BB:CC:DD:EE:FF|00:00:00:00:00:00|"/mnt/media:100 /:20 /boot:1"'

add_literal_pattern() {
    local value="$1"
    # Short names such as "pi" would match ordinary words everywhere.
    [ "${#value}" -ge 4 ] || return 0
    patterns+=("$(printf '%s' "$value" | sed 's/[][\.*^$+?(){}|/]/\&/g')")
}
add_literal_pattern "${USER:-$(id -un 2>/dev/null || true)}"
add_literal_pattern "$(hostname 2>/dev/null || cat /etc/hostname 2>/dev/null || true)"

patterns_file="${LEAK_PATTERNS_FILE:-${XDG_CONFIG_HOME:-$HOME/.config}/dotfiles/leak-patterns}"
if [ -r "$patterns_file" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
        line="${line%$'\r'}"
        case "$line" in
            '' | \#*) continue ;;
        esac
        patterns+=("$line")
    done < "$patterns_file"
fi

pattern_args=()
for p in "${patterns[@]}"; do
    pattern_args+=(-e "$p")
done

# Prints "path:line:text" records to scan, one per line.
collect_staged() {
    git diff --cached --name-only --diff-filter=ACMR -z | tr '\0' '\n' | sed 's/^/(path):0:/'
    git diff --cached --no-color --no-ext-diff -U0 --diff-filter=ACMR |
        awk '
            /^\+\+\+ b\// { file = substr($0, 7); next }
            /^@@/ {
                split($3, range, ",")
                line = substr(range[1], 2) - 1
                next
            }
            /^\+/ { line++; print file ":" line ":" substr($0, 2) }
        '
}

collect_all() {
    git ls-files | sed 's/^/(path):0:/'
    git grep -I -n -i -E "${pattern_args[@]}" -- . || true
}

if [ "$mode" = "--staged" ]; then
    records="$(collect_staged)"
else
    records="$(collect_all)"
fi

findings="$(printf '%s\n' "$records" | grep -i -E "${pattern_args[@]}" | grep -v -i -E "$allowed" || true)"

if [ -n "$findings" ]; then
    echo "leak-check: possible personal data found ($mode):" >&2
    printf '%s\n' "$findings" | cut -c1-200 >&2
    echo >&2
    echo "Move the value to ~/.config/dotfiles/personal.env or an untracked local file," >&2
    echo "or mark reviewed public data with 'leak-check: allow' on the same line." >&2
    exit 1
fi
echo "leak-check: clean ($mode)"
