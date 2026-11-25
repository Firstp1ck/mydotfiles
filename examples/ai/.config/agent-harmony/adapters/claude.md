## Claude Code adapter

- Prefer Claude Code's native tools. Repository `CLAUDE.md` and `CLAUDE.local.md` refine the global policy.
- Skills and commands are copied by hand from the dotfiles AI examples (`examples/ai/README.md`) into `~/.claude/skills/` and `~/.claude/commands/`.
- Native roles live in `~/.claude/agents/`: scout, worker, reviewer, researcher, oracle, and evidence-auditor. Select the role only when delegation is useful or requested.
- Outside T3, the `pi-subagents` skill is an optional bounded adapter for explicitly chosen external Pi/Claude children. It does not require delegation, determine review count, or override governance. Inside T3, use the live T3 routing instead.

## Shared T3 Code Environment Guide

@~/.t3/AGENTS.md
