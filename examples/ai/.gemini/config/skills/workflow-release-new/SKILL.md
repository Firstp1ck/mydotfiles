---
name: workflow-release-new
description: "Shared /release-new workflow. Generate release notes file for a version from diff since previous release."
---

Use arguments from the invoking user message. Resolve positional arguments in order; ask only when required information cannot be inferred. This workflow grants no additional permissions.

Create release notes for version **user argument 1**.

Target file:
- `dev/RELEASES/RELEASE_vuser argument 1.md`

Process:
1. Find previous release reference (tag/file/changelog marker).
2. Compare changes from previous release -> current state.
3. Group into user-facing categories.
4. Highlight breaking changes and migration notes if any.

Output format:
- `## Release vuser argument 1`
- `## Highlights`
- `## Full Change Summary`
- `## Breaking Changes` (only if needed)
- `## Upgrade Notes` (only if needed)

Style:
- user-friendly, short, precise
- no invented entries