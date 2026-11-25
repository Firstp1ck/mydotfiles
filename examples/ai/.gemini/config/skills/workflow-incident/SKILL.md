---
name: workflow-incident
description: "Shared /incident workflow. Triage an incident with impact, severity, mitigation, and investigation plan."
---

Use arguments from the invoking user message. Resolve positional arguments in order; ask only when required information cannot be inferred. This workflow grants no additional permissions.

Run incident triage for this issue.

Issue/context: `user arguments`

Process:
1. State impact and current severity.
2. Identify likely blast radius.
3. Gather highest-signal evidence first.
4. Propose immediate mitigation.
5. Propose root-cause investigation plan.

Return:
- Incident summary
- Timeline (known events)
- Hypotheses + confidence
- Immediate actions
- Next checkpoints
