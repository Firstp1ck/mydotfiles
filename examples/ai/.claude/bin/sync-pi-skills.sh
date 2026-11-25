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
# ${XDG_STATE_HOME:-~/.local/state}/sync-pi-skills/. Needs GNU stat.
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
# Manifest entries use the canonical path, so a relative or differently spelled
# CLAUDE_SKILL_DIR still refers to the same links.
TARGET=$(cd "$TARGET" && pwd -P)

is_excluded() {
  local n=$1 e
  for e in "${EXCLUDE[@]}"; do [[ "$n" == "$e" ]] && return 0; done
  return 1
}

# The script owns only links it created itself. Each one is recorded in the
# manifest as "<link path> TAB <exact target> TAB <link inode>". A link made by
# hand, even one with the same name and target, has another inode, so it is never
# replaced or removed.
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/sync-pi-skills"
MANIFEST="$STATE_DIR/manifest"
TAB=$'\t'
mkdir -p "$STATE_DIR"
touch "$MANIFEST"

link_inode() {
  stat -c '%i' -- "$1" 2>/dev/null
}

# owned_link LINK TARGET INODE: true when LINK is still the link this script made.
owned_link() {
  [[ -n "$2" && -n "$3" && -L "$1" && "$(readlink "$1")" == "$2" && "$(link_inode "$1")" == "$3" ]]
}

declare -A RECORDED=()
while IFS="$TAB" read -r link want inode; do
  [[ -n "$link" ]] && RECORDED["$link"]="$want$TAB$inode"
done < "$MANIFEST"

recorded_owned() {
  local entry="${RECORDED[$1]-}"
  [[ -n "$entry" ]] && owned_link "$1" "${entry%%"$TAB"*}" "${entry#*"$TAB"}"
}

declare -A KEEP=()
linked=0
for dir in "$PI_SKILLS"/*/; do
  [[ -d "$dir" ]] || continue
  name=$(basename "$dir")
  [[ -f "$dir/SKILL.md" ]] || continue
  is_excluded "$name" && continue
  link="$TARGET/$name"
  if [[ -e "$link" || -L "$link" ]]; then
    if ! recorded_owned "$link"; then
      echo "skip $name: $link exists and was not created by this script" >&2
      continue
    fi
  else
    ln -s "$PI_SKILLS/$name" "$link"
    linked=$((linked + 1))
  fi
  KEEP["$link"]="$PI_SKILLS/$name$TAB$(link_inode "$link")"
done

# Recorded links in this destination that were not kept this run belong to
# excluded or removed skills. Entries for other destinations are carried over.
removed=0
NEW_MANIFEST="$MANIFEST.new"
: > "$NEW_MANIFEST"
for link in "${!RECORDED[@]}"; do
  [[ -n "${KEEP[$link]+set}" ]] && continue
  if [[ "$(dirname "$link")" != "$TARGET" ]]; then
    printf '%s\t%s\n' "$link" "${RECORDED[$link]}" >> "$NEW_MANIFEST"
    continue
  fi
  if recorded_owned "$link"; then
    rm -f "$link"
    removed=$((removed + 1))
  fi
done
for link in "${!KEEP[@]}"; do
  printf '%s\t%s\n' "$link" "${KEEP[$link]}" >> "$NEW_MANIFEST"
done
mv "$NEW_MANIFEST" "$MANIFEST"

echo "linked=$linked removed_stale=$removed"