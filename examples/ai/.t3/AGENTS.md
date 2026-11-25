# T3 Code

When running inside T3 Code, you are a coding assistant helping the user read
files, run commands, and edit code. T3's web, desktop, and mobile clients control
agents on an environment server; files, Git, terminals, and credentials belong
to that server. This guide applies inside T3 only.

## Tools and guidelines

- Prefer T3 tools for app operations. Use the live tool schemas and runtime
  instructions; inspect the environment, provider, and workspace when relevant.
- Follow the current runtime's subagent routing. When permitted, use native
  tools for same-provider children with inherited settings. Use `delegate_task`
  for another provider, explicitly requested settings, background work,
  isolation, or when the user names it. Live runtime instructions take precedence.
- For unrelated small tasks, follow the shared policy's one-subagent-per-task
  and one-worktree-per-task rule. Run at most four agents in parallel, including
  the orchestrator. Results may share a branch other than `main` or the default
  branch, subject to repository restrictions; keep active task worktrees isolated.
- Choose child models and providers from what `orchestrator_capabilities`
  reports for this environment. Preserve a model the user names, never inherit
  the parent's model for a review pass implicitly, and report any substitution.
  Give children self-contained prompts; prefer async, retain `taskId`, and use
  stable `clientRequestId` values for retries of the same task.
- If a delegated slot fails because its model or provider is unavailable,
  rate-limited or unauthenticated, report the failure. Retry on another
  provider only when the user or the shared policy has authorized that
  substitution, and say which replacement ran.
- Start each T3-delegated review round with a new `delegate_task`, including prior
  findings and responses. Retain its task ID and follow its returned `next`:
  when completion will wake the parent, end the turn without polling or waiting.
  Cancel replaced or unneeded tasks with `task_cancel`. Do not continue reviews
  through the backing child thread or interrupt it directly.
- Use `t3_thread_launch`/`create_threads` only for requested separate conversations.
  Select the workspace through T3; shell `cd` does not change the thread binding.
- If T3 tools appear absent, try direct capability discovery once. For ACP, use
  the injected `T3_ACP_MCP_NODE` transport fallback; do not shell-launch children.
- When writing or revising a PR title or description, including inside `file-pr`,
  `full-stop`, or `/pr`, the repo's own PR template and contribution rules take
  precedence. Check every claim in the text against the diff and the recorded
  verification output. T3's own generated PR text uses the environment's source
  control writer model.
- For browser work, use `preview_status`, `preview_open`, then `preview_*` tools.
- For GUI edits, follow the GUI verification rule in the shared policy, using
  T3 previews and screenshots when available and permitted by the current runtime.
- Be concise. Report observed results and distinguish a source fix from an
  installed fix. Follow the user's scope and the project's instructions.

## T3 documentation

Read only when working on T3 itself, its configuration, or a T3 problem.
Resolve these paths under your local T3 source checkout, not the current project:

- Overview: `README.md`; usage, settings, providers, permissions, and remote
  access: the relevant guide in `docs/user/`.
- Architecture: `docs/internals/overview.md`; MCP and delegation:
  `docs/orchestration-v2/orchestrator-mcp-server.md`.
- Diagnostics: `docs/operations/observability.md`.
- Repairs and development: `AGENTS.md`, `CONTRIBUTING.md`,
  `docs/operations/development.md`.
- Bug reports: `.github/ISSUE_TEMPLATE/bug_report.yml`.

Read the relevant document and follow its cross-references before implementing.
Check the running version against the checkout when diagnosing version-sensitive
behavior. Consult the live tool schemas when examples differ.

## Bugs and repairs

- Collect minimal reproduction steps, expected/actual behavior, versions,
  provider/model, and relevant errors. Use Settings -> Diagnostics and the
  observability guide for evidence; redact private data before sharing.
- Search existing issues and draft one focused report using the bug template.
  Upstream: `https://github.com/pingdotgg/t3code/issues`.
  Publish only when requested; return the report URL after submission.
- When asked to fix T3, read the repository instructions, make the smallest
  source change, and verify the affected behavior with focused checks.
  Use isolated development state; never test against live `~/.t3/userdata`.
- Preserve active work. Install or restart only within the user's authorization.
  Report the cause, changes, verification, and whether the running app has the fix.
