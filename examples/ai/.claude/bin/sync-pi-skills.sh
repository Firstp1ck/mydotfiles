#!/usr/bin/env bash
# Opt-in tool: link every Pi skill into the Claude Code skills directory so both
# agents share one skill set. Nothing in the dotfiles installs or runs it.
#
# Layout: ~/.claude/skills/<name> -> <PI_SKILL_SOURCE>/<name>
#
# Environment:
#   PI_SKILL_SOURCE    directory of reviewed Pi skills (default ~/.pi/agent/skills)
#   CLAUDE_SKILL_DIR   Claude Code skills directory (default ~/.claude/skills)
#   PI_SKILL_EXCLUDE   extra space-separated skill names to skip
#
# Links are absolute and point outside any dotfiles checkout, so the script never
# writes into a repository. Its manifest lives in
# ${XDG_STATE_HOME:-~/.local/state}/sync-pi-skills/.
set -euo pipefail

PI_SKILLS="${PI_SKILL_SOURCE:-$HOME/.pi/agent/skills}"
TARGET="${CLAUDE_SKILL_DIR:-$HOME/.claude/skills}"

if [[ ! -d "$PI_SKILLS" ]]; then
  echo "sync-pi-skills: $PI_SKILLS does not exist; set PI_SKILL_SOURCE" >&2
  exit 1
fi
PI_SKILLS=$(cd "$PI_SKILLS" && pwd -P)

# Skills Claude Code already has natively, or that need Pi-only extension tools.
read -r -a EXTRA_EXCLUDE <<< "${PI_SKILL_EXCLUDE:-}"
EXCLUDE=(unslop skill-creator pi-subagents "${EXTRA_EXCLUDE[@]}")

mkdir -p "$TARGET"

is_excluded() {
  local n=$1 e
  for e in "${EXCLUDE[@]}"; do [[ "$n" == "$e" ]] && return 0; done
  return 1
}

# The script owns only links it created itself. Each one is recorded in a
# manifest as "<link path><TAB><exact target>", so links made by hand, even ones
# that point into the Pi skill source, are never replaced or removed.
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/sync-pi-skills"
MANIFEST="$STATE_DIR/manifest"
mkdir -p "$STATE_DIR"
touch "$MANIFEST"

recorded_target() {
  awk -F '	' -v l="$1" '$1 == l { print $2; exit }' "$MANIFEST"
}

owned_link() {
  local want
  want=$(recorded_target "$1")
  [[ -n "$want" && -L "$1" && "$(readlink "$1")" == "$want" ]]
}

declare -A KEEP=()
linked=0
for dir in "$PI_SKILLS"/*/; do
  [[ -d "$dir" ]] || continue
  name=$(basename "$dir")
  [[ -f "$dir/SKILL.md" ]] || continue
  is_excluded "$name" && continue
  link="$TARGET/$name"
  if [[ -e "$link" || -L "$link" ]] && ! owned_link "$link"; then
    echo "skip $name: $link exists and was not created by this script" >&2
    continue
  fi
  ln -sfn "$PI_SKILLS/$name" "$link"
  KEEP["$link"]="$PI_SKILLS/$name"
  linked=$((linked + 1))
done

removed=0
NEW_MANIFEST="$MANIFEST.new"
: > "$NEW_MANIFEST"
while IFS=$'	' read -r link want; do
  [[ -n "$link" ]] || continue
  if [[ -n "${KEEP[$link]+set}" ]]; then
    continue
  fi
  # Recorded but not linked this run: the skill was excluded or removed.
  if [[ -L "$link" && "$(readlink "$link")" == "$want" ]]; then
    rm -f "$link"
    removed=$((removed + 1))
  fi
done < "$MANIFEST"
for link in "${!KEEP[@]}"; do
  printf '%s	%s
' "$link" "${KEEP[$link]}" >> "$NEW_MANIFEST"
done
mv "$NEW_MANIFEST" "$MANIFEST"

echo "linked=$linked removed_stale=$removed"
