# Claude Code hooks

One optional hook. It is not registered by default; the Claude settings
sample (`examples/ai/.claude/settings.example.json`) contains UI options only.

| Hook | Event | Prerequisite | Effect without it |
| --- | --- | --- | --- |
| `unslop-context.py` | `SessionStart` | `~/.claude/skills/unslop/SKILL.md`, shipped at `examples/ai/.claude/skills/unslop/` | Prints nothing; the session starts normally |

The hook needs `python3` and exits 0 on unexpected input.

## Register

Copy the script somewhere outside the repository, for example
`~/.config/agent-harmony/hooks/`, then merge this into `~/.claude/settings.json`:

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
    ]
  }
}
```
