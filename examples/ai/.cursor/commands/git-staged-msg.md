# git-staged-msg

Create or update commit message files for the staged files only.

Process:
1. Read staged diff only (`git diff --cached`).
2. Determine commit type from:
   - fix
   - feat
   - change
   - perf
   - test
   - chore
   - refactor
   - docs
   - style
   - build
   - ci
   - revert

Create/update exactly these files in repo root:
- `dev/COMMIT/staged-commit-short.txt`
- `dev/COMMIT/staged-commit-long.txt`

File formats:

`staged-commit-short.txt`
```text
<type>: <short summary>
```

`staged-commit-long.txt`
```text
<type>: <short summary>
- <type>: point description, short and clear.
- <type>: point description, short and clear.
```

Rules:
- Imperative mood
- Subject <= 72 chars
- Use only staged changes
- No additional text or explanation in output files
