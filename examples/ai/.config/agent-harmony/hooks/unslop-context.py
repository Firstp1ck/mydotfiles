#!/usr/bin/env python3
"""Claude Code SessionStart hook: put the unslop rules into every session's context.

Claude Code rarely chooses to load unslop on its own, although it applies to every
reply. Injecting the instructions once per session removes that choice.
Output: SessionStart additionalContext with the skill body; nothing when the skill
file is missing or unreadable. Exit status is always 0.
"""
import json
from pathlib import Path
import re

SKILL_FILE = Path.home() / '.claude/skills/unslop/SKILL.md'


def main():
    try:
        text = SKILL_FILE.read_text()
    except OSError:
        return
    body = re.sub(r'\A---\n.*?\n---\n', '', text, flags=re.S).strip()
    context = ('The unslop skill is already loaded below; do not load it again. Apply it to all '
               'prose you write for people: replies, docs, commit messages, PR descriptions and '
               'comments.\n\n' + body)
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': context}}))


if __name__ == '__main__':
    main()
