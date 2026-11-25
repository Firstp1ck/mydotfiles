#!/usr/bin/env python3
"""Claude Code PreToolUse hook: require the code-quality skill before the first code write.

Input: the hook JSON on stdin (tool_name, tool_input, transcript_path).
Output: a PreToolUse "deny" decision when a code file is about to be written and the
session transcript shows no load of the code-quality skill; otherwise nothing.
Exit status is always 0. Any unexpected input allows the write, because a broken gate
must never block all editing.
"""
import json
from pathlib import Path
import sys
import tempfile

SKILL = 'code-quality'
# The skill exempts prose and disposable scratch work.
PROSE_SUFFIXES = {'.md', '.mdx', '.markdown', '.txt', '.rst', '.adoc'}
SCRATCH_ROOTS = (Path(tempfile.gettempdir()), Path('/tmp'))


def needs_gate(file_path):
    path = Path(file_path)
    if path.suffix.lower() in PROSE_SUFFIXES:
        return False
    return not any(path.is_relative_to(root) for root in SCRATCH_ROOTS)


def skill_loaded(transcript):
    with open(transcript, errors='replace') as stream:
        for line in stream:
            if SKILL not in line:
                continue
            try:
                content = json.loads(line).get('message', {}).get('content')
            except (ValueError, AttributeError):
                continue
            for item in content if isinstance(content, list) else []:
                if not isinstance(item, dict) or item.get('type') != 'tool_use':
                    continue
                tool_input = item.get('input') or {}
                if item.get('name') == 'Skill' and str(tool_input.get('skill', '')).split(':')[-1] == SKILL:
                    return True
                # Agents without the Skill tool may read the file directly.
                if item.get('name') == 'Read' and str(tool_input.get('file_path', '')).endswith(f'/{SKILL}/SKILL.md'):
                    return True
    return False


def main():
    try:
        event = json.load(sys.stdin)
        tool_input = event.get('tool_input') or {}
        file_path = tool_input.get('file_path') or tool_input.get('notebook_path') or ''
        transcript = event.get('transcript_path') or ''
        if not file_path or not needs_gate(file_path) or not Path(transcript).is_file():
            return
        if skill_loaded(transcript):
            return
    except (OSError, ValueError):
        return
    # Avoid quoting the SKILL.md path here: this reason is stored in the transcript.
    reason = (f'Load the {SKILL} skill before writing code (Skill tool, name "{SKILL}"). '
              f'If the Skill tool is unavailable, read SKILL.md in ~/.claude/skills/{SKILL}. '
              'Then retry this write and apply the skill to it.')
    print(json.dumps({'hookSpecificOutput': {
        'hookEventName': 'PreToolUse', 'permissionDecision': 'deny', 'permissionDecisionReason': reason}}))


if __name__ == '__main__':
    main()
