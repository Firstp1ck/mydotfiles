## Antigravity adapter

- Prefer Antigravity's native tools and follow project `AGENTS.md`, `GEMINI.md`, and `.agents/` instructions.
- Shared global instructions live in `~/.gemini/GEMINI.md`. Portable skills and adapted workflows live in `~/.gemini/config/skills/`.
- Native roles live in `~/.gemini/config/agents/`. Role instructions are behavioral guidance; preserve the runtime's permissions and model selection.
- Install or refresh these resources by hand from the dotfiles AI examples (`examples/ai/README.md`). Preserve bundled customizations, credentials, sessions, and unrelated settings.
- Keep personal profiles and memory outside Antigravity's configuration and outside every repository.
- When a requested workflow needs an unavailable model, provider, or tool, report that limitation. Substitute another model or provider only when the user authorizes it. Do not invent native support or start external agents outside the active runtime's routing rules.
