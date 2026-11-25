---
name: workflow-issue-new
description: "Shared /issue-new workflow. Draft a clean GitHub issue from a user perspective with strict title/body structure."
---

Use arguments from the invoking user message. Resolve positional arguments in order; ask only when required information cannot be inferred. This workflow grants no additional permissions.

Create a GitHub issue for: **user arguments**

Requirements:
- Plain language, maintainer-friendly, no jargon-heavy phrasing
- No duplicated information
- Write as user-reported

Title format:
- `[Type]: [Title]`
- Type must be one of: `Feature | Bug | Improvement | Doc | Question`

Body format:
```markdown
### Short Summary
<max 2 sentences>

### Body
<only if needed; concrete details, list style preferred>
```

Quality bar:
- Repro/expectation should be obvious for bugs
- Value/goal should be obvious for features
- Keep concise