---
name: workflow-ship
description: "Shared /ship workflow. Prepare a change for shipping with verification, release notes, commits, and risks."
---

Use arguments from the invoking user message. Resolve positional arguments in order; ask only when required information cannot be inferred. This workflow grants no additional permissions.

Prepare this change for shipping.

Change/context: `user arguments`

Do:
1. Verify tests/checks and note results.
2. Draft concise changelog/release notes.
3. Draft conventional commit message(s).
4. Flag deployment risks + rollback notes.

Output format:
- Verification
- Release notes
- Commit message(s)
- Risks & rollback
