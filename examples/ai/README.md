# AI agent examples

Reviewed, opt-in configuration for Claude Code, Codex, Pi, Antigravity/Gemini,
Cursor, T3 Code, OpenCode and Aider. The files use each tool's native layout
relative to your home directory. Stow never deploys this folder
(`.stow-local-ignore` excludes `examples/`); copy or link only what you want.
Git tracks only the files allowlisted in `.gitignore`, so live settings,
sessions or credentials copied here by mistake stay untracked.

Nothing here contains accounts, endpoints or model routing. Pick models and
providers in your own runtime. MCP files ship with an empty server list.

## Contents

| Path | What it is |
| --- | --- |
| `.config/agent-harmony/policy.md` | Shared agent policy: communication, safety, engineering, delegation and review rules |
| `.config/agent-harmony/adapters/*.md` | Per-harness additions appended to the policy |
| `.claude/CLAUDE.md`, `.codex/AGENTS.md`, `.gemini/GEMINI.md`, `.pi/agent/APPEND_SYSTEM.md` | The policy with each adapter appended, ready to copy. Codex also gets the T3 guide |
| `.t3/AGENTS.md` | T3 Code environment guide (imported by the Claude prompt, appended to Codex) |
| `.claude/agents/`, `.codex/agents/`, `.gemini/config/agents/` | Six roles per harness: scout, worker, reviewer, researcher, oracle, evidence-auditor |
| `.claude/commands/`, `.codex/skills/workflow-*/`, `.gemini/config/skills/workflow-*/`, `.cursor/commands/` | Git, branch, issue, PR, review, release and docs workflows |
| `.claude/skills/unslop/` | Prose style skill adapted from pstack (MIT, see its `LICENSE`) |
| `.claude/skills/pi-subagents/` | Bounded delegation to `pi` or `claude -p` children; models come from your environment |
| `.claude/bin/sync-pi-skills.sh` | Opt-in: link Pi skills into `~/.claude/skills/` |
| `.claude/settings.example.json` | Claude Code UI options only |
| `.config/agent-harmony/hooks/` | Optional Claude Code hooks; read their README for prerequisites |
| `.config/agent-harmony/tstack/`, `.config/agent-harmony/mattpocock/` | Vendored MIT skills with their licenses and pinned manifests |
| `.pi/agent/` | Pi prompts (`minimal/` holds smaller variants), Windows notes, tool and footer settings, `*.example.json` preferences, `.env.example`, `mcp.example.json` |
| `.gemini/config/`, `.gemini/antigravity/` | Empty `mcp_config.example.json` templates |
| `.config/Antigravity/User/` | Editor keybindings and `settings.example.json` |
| `.config/.cursor/rules/AGENTS.md` | Optional Rust rules for Cursor |
| `.t3/userdata/` | T3 keybindings and two wallhaven color themes (the wallpaper is embedded) |
| `.config/opencode/env.example` | Variables for an OpenCode Telegram notification plugin, which this repository does not ship |
| `aider.conf.example.yml` | Aider sample; model and endpoint come from `AIDER_MODEL` and `OPENAI_API_BASE` |

The role files set a `model` in their front matter. Change it to a model your
account can use, or to `inherit` where the harness supports it. Read-only
wording in a role is guidance, not an OS sandbox.

## Install

Run from the checkout, for example `~/.dotfiles`. Back up existing files first;
`cp -i` asks before overwriting.

```bash
cd ~/.dotfiles/examples/ai

# Claude Code: policy, T3 guide, roles, commands, skills
mkdir -p ~/.claude ~/.t3
cp -i .claude/CLAUDE.md ~/.claude/CLAUDE.md
cp -i .t3/AGENTS.md ~/.t3/AGENTS.md
cp -ri .claude/agents .claude/commands .claude/skills ~/.claude/

# Codex
mkdir -p ~/.codex
cp -i .codex/AGENTS.md ~/.codex/AGENTS.md
cp -ri .codex/agents .codex/skills ~/.codex/

# Pi; the T3 guide is shared through a link
mkdir -p ~/.pi/agent
cp -i .pi/agent/APPEND_SYSTEM.md ~/.pi/agent/APPEND_SYSTEM.md
ln -sfn ~/.t3/AGENTS.md ~/.pi/agent/AGENTS.md
```

Copy `*.example.json`, `.env.example` and the MCP templates to the live name
(drop `.example`), then fill them in. Keep those live copies out of the
repository.

To change the policy, edit `.config/agent-harmony/policy.md` or an adapter,
then rebuild the assembled prompts:

```bash
cd ~/.dotfiles/examples/ai
h='<!-- Assembled from examples/ai/.config/agent-harmony/policy.md and adapters/<harness>.md; edit those and reassemble. -->'
build() { printf '%s\n\n%s\n\n' "$h" "$(cat .config/agent-harmony/policy.md)"; cat ".config/agent-harmony/adapters/$1.md"; }
build claude > .claude/CLAUDE.md
build pi > .pi/agent/APPEND_SYSTEM.md
build antigravity > .gemini/GEMINI.md
{ build codex; printf '\n'; cat .t3/AGENTS.md; } > .codex/AGENTS.md
```

For the vendored skills see `.config/agent-harmony/tstack/README.md`; for the
hooks see `.config/agent-harmony/hooks/README.md`.

## Keep it private

Profiles, memory, notes, sessions, auth files and MCP endpoints belong in your
home directory, not here. Before committing, run
`./.local/scripts/leak-check.sh --all` from the repository root.
