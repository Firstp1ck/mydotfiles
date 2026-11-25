---
name: workflow-summary
description: "Shared /summary workflow. Summarize latest repository changes with context, impact, and unresolved items."
---

Use arguments from the invoking user message. Resolve positional arguments in order; ask only when required information cannot be inferred. This workflow grants no additional permissions.

Summarize the latest work done in this branch/repo.

Process:
1. Inspect recent commits and changed files.
2. Explain what changed and why it matters.
3. Note risks, follow-ups, or unresolved items.

Output format:
- `## What Changed`
- `## Why It Matters`
- `## Risks / Follow-Ups`

Constraints:
- keep concise
- grounded in actual code changes
- avoid generic statements