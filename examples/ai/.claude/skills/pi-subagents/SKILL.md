---
name: pi-subagents
description: Launch explicitly chosen external Pi implementation, scouting, or review children through the bounded pi-delegate.sh adapter outside T3 Code. Use after delegation is authorized and native harness tools do not meet the chosen cross-provider task. Does not require delegation or extra review passes for ordinary work.
---

# External Pi/Claude delegation adapter

This skill owns launcher mechanics outside T3 Code. Shared agent policy decides
whether to delegate, role fit, writer isolation, retry safety, and finding
disposition. A user's explicit model or review count takes precedence over the
local settings below. Routine work can be performed directly.

Inside T3, follow its live runtime routing and lifecycle instructions. Do not
use this shell adapter to bypass T3 task tracking, settings, or isolation.

## Requirements

- `bash`, `node`, `timeout` and `setsid` (util-linux), plus the `pi` and/or
  `claude` CLIs, each already authenticated.
- `pi-delegate.sh`, `pi-watchdog.sh`, `pi-runs.sh` and `prompts/` stay together
  in one directory.

## Settings

The script ships with no model choices. Export the settings for the roles you
use, for example in your shell profile:

| Role | Engine | Setting | Purpose |
| --- | --- | --- | --- |
| scout | pi | `PI_DELEGATE_SCOUT_MODEL` | Read-only reconnaissance |
| task | pi | `PI_DELEGATE_TASK_MODEL` | Bounded implementation |
| complex | pi | `PI_DELEGATE_COMPLEX_MODEL` | Difficult implementation |
| review | pi | `PI_DELEGATE_REVIEW_MODEL` | Read-only review |
| claude-task | Claude Code | `PI_DELEGATE_CLAUDE_MODEL` | Explicitly selected Claude implementation |
| claude-review | Claude Code | `PI_DELEGATE_CLAUDE_REVIEW_MODEL` | Read-only Claude review |
| review-all | both | review + claude-review | Only when two passes are requested or required |

A pi setting is `<provider>/<model>` or `latest:<provider>/<family>` (newest
`<provider>/gpt-<version>-<family>` that `pi --list-models` lists). A Claude
setting is any value `claude --model` accepts. `PI_DELEGATE_THINKING` or
`--thinking` sets the thinking level; without either, the child uses its own
default. A role whose setting is empty exits
with status 2 and names the missing setting.

## Launch

Resolve this skill's directory from its loaded path; scripts are alongside this
file, not necessarily under the current repository.

```text
pi-delegate.sh <role> [--id NAME] [--model M] [--context FILE] [--file FILE|-] [--timeout SEC] -- "task"
pi-delegate.sh trace <id>
pi-delegate.sh list
pi-watchdog.sh <out-prefix> <role> --id NAME [options] -- "task"
```

Fallback between `task` and `claude-task` is off by default. It runs only with
`--fallback` or `PI_DELEGATE_FALLBACK=1`, and it sends the task text and earlier
turns of the session to the other provider. Without it, an unavailable provider
or model is reported, not replaced. Explicit `--model` preserves a requested
model. Never use a family lookup when the user named an exact model.

## Contracts and lifecycle

- Workers receive self-contained scope, prerequisites, exact write boundaries,
  forbidden paths, deliverables, checks, and stop conditions. Reviewers receive
  the original task, target paths, acceptance criteria, and validation evidence.
- One writer may operate in a shared tree. Separate checkouts must be authorized
  and managed by the active harness; this skill creates none.
- Artifacts land under `${XDG_CACHE_HOME:-~/.cache}/pi-delegate/<cwd name>-<path hash>/<id>/`
  by default, or under `PI_DELEGATE_RUNS`. They hold task text, transcripts and
  session IDs, so both scripts reject a relative path or one inside a Git work
  tree. Keep IDs and inspect `final.md`, traces, exit status, and actual diffs.
- Each run belongs to the project that started it and runs one launch at a time.
  An `--id` from another project, or one that is already running, exits `2`.
- Reuse worker IDs for corrections when safe. Every review or re-check gets a
  fresh ID and context, including previous findings and responses.
- Exit `3` means `BLOCKED:`, `124` timeout, and `4` both fallback engines unavailable, `2` a usage or settings error. Other
  nonzero exits need investigation. Exit `0` alone does not prove success.
- Follow the active harness's lifecycle. Do not leave untracked processes running
  or retry a child that may still be live. Inspect partial writes before writer
  retries. Do not silently escalate models or restart stopped work.
- Children do not spawn children unless explicitly assigned bounded fanout.

## Practical constraints

- Pass large context through named files; large inline diffs can exceed argv limits.
- `--file -` needs available stdin; prefer a real file for managed automation.
- Pi roles take `<provider>/<model>` or `latest:<provider>/<family>` for `--model`. Claude
  roles pass the value to `claude --model` unchanged.
- The driver uses complete role prompts. Children cannot ask interactive
  questions and must report unresolved decisions as `BLOCKED:`.
- Check installed CLI versions and live capabilities; historical timings and
  assumed authentication are not availability evidence.
