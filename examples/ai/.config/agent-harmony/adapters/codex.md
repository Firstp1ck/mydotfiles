## Codex adapter

- Prefer native Codex tools. Global and repository `AGENTS.md` files provide persistent guidance.
- Portable skills are linked into `~/.codex/skills/`. Reusable command templates are available as `workflow-*` skills, with arguments supplied in the invoking user message.
- Native roles live in `~/.codex/agents/`: scout, worker, reviewer, researcher, oracle, and evidence-auditor. Read-only role instructions are behavioral guidance, not an OS sandbox.
- Install or refresh these resources by hand from the dotfiles AI examples (`examples/ai/README.md`). Preserve bundled skills and unrelated configuration.
- Inside T3, follow the shared guide below and the current runtime's routing, waiting, and permission rules. Outside T3, the T3 guide is inactive.
