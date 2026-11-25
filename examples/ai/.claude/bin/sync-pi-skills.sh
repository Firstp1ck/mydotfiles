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
# writes into a repository.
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

# A target entry is owned by this script only when it is a symlink into the
# resolved Pi skill source. Real directories and other links are never touched.
owned_link() {
  [[ -L "$1" ]] && [[ "$(readlink "$1")" == "$PI_SKILLS"/* ]]
}

linked=0
for dir in "$PI_SKILLS"/*/; do
  [[ -d "$dir" ]] || continue
  name=$(basename "$dir")
  [[ -f "$dir/SKILL.md" ]] || continue
  is_excluded "$name" && continue
  if [[ -e "$TARGET/$name" || -L "$TARGET/$name" ]] && ! owned_link "$TARGET/$name"; then
    echo "skip $name: $TARGET/$name exists and is not managed by this script" >&2
    continue
  fi
  ln -sfn "$PI_SKILLS/$name" "$TARGET/$name"
  linked=$((linked + 1))
done

removed=0
# Remove owned links that are now excluded or whose Pi skill disappeared.
for link in "$TARGET"/*; do
  owned_link "$link" || continue
  name=$(basename "$link")
  if is_excluded "$name" || [[ ! -e "$link" ]]; then
    rm -f "$link"
    removed=$((removed + 1))
  fi
done

echo "linked=$linked removed_stale=$removed"
