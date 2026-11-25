## Pi adapter

- Prefer Pi's native tools. A trusted project `.pi/APPEND_SYSTEM.md` replaces this global append prompt; it does not merge it. Keep shared policy in mind when authoring project overrides.
- Outside T3, when the separately installed Pi `pi-subagents` extension is present, it owns native subagent mechanics and roles; without it, Pi has no native subagents. It is unrelated to the Claude Code skill of the same name. Inside T3, follow the live T3 routing instructions instead.
- The shared T3 guide is loaded through `~/.pi/agent/AGENTS.md`, a link to `~/.t3/AGENTS.md`, and applies only inside T3.
