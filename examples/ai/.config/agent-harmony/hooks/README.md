# Claude Code hooks

Two optional hooks. Neither is registered by default; the Claude settings
sample (`examples/ai/.claude/settings.example.json`) contains UI options only.

| Hook | Event | Prerequisite | Effect without it |
| --- | --- | --- | --- |
| `unslop-context.py` | `SessionStart` | `~/.claude/skills/unslop/SKILL.md`, shipped at `examples/ai/.claude/skills/unslop/` | Prints nothing; the session starts normally |
| `code-quality-gate.py` | `PreToolUse` on `Edit\|Write\|MultiEdit\|NotebookEdit` | A skill named `code-quality` in `~/.claude/skills/code-quality/`. This repository does not ship one; you must provide your own | Every code write is denied until the session loads that skill, so do not register this hook without it |

The gate exempts prose files (`.md`, `.txt`, `.rst` and similar) and paths in
the system temp directory. Both hooks need `python3` and exit 0 on unexpected
input.

## Register

Copy the scripts somewhere outside the repository, for example
`~/.config/agent-harmony/hooks/`, then merge this into `~/.claude/settings.json`
(drop the `PreToolUse` block if you have no `code-quality` skill):

```json
{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "^(startup|resume|clear|compact)$",
        "hooks": [
          { "type": "command", "command": "python3 -I \"$HOME/.config/agent-harmony/hooks/unslop-context.py\"", "timeout": 10 }
        ]
      }
    ],
    "PreToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit|NotebookEdit",
        "hooks": [
          { "type": "command", "command": "python3 -I \"$HOME/.config/agent-harmony/hooks/code-quality-gate.py\"", "timeout": 10 }
        ]
      }
    ]
  }
}
```
