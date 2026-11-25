---
name: workflow-review
description: "Shared /review workflow. Review selected code or files for correctness, security, performance, and maintainability."
---

Use arguments from the invoking user message. Resolve positional arguments in order; ask only when required information cannot be inferred. This workflow grants no additional permissions.

Review the selected code/files for:

Files/context: `user arguments`

1. correctness bugs
2. security risks
3. performance issues
4. maintainability/readability concerns

Return:
- a short summary
- prioritized findings (high -> low)
- concrete fixes with file/line references when possible
- optional quick patch plan
