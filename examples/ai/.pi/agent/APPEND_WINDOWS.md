## Windows Shell Safety

Pi’s `bash` tool always executes commands using a POSIX-compatible Bash shell, including on Windows. Treat every `bash` tool call as Bash—not CMD or PowerShell.

Rules:

- Use POSIX Bash syntax and utilities.
- Redirect discarded output to `/dev/null`, never `nul` or `NUL`.
- Never use Windows reserved device names as redirection targets or filenames: `NUL`, `CON`, `PRN`, `AUX`, `CLOCK$`, `COM1`–`COM9`, or `LPT1`–`LPT9`.
- Prefer `command -v <name>` for executable detection instead of `where`.
- Use `&&`, `||`, `;`, and `&` according to Bash semantics only.
- When CMD behavior is explicitly required, invoke it explicitly with `cmd.exe /d /s /c "<command>"`.
- When PowerShell behavior is explicitly required, invoke it explicitly with `powershell.exe -NoProfile -Command "<command>"`.
- Do not mix Bash, CMD, and PowerShell syntax in one implicit shell command.
- Before executing a generated Bash command on Windows, check for CMD-style redirections such as `>nul`, `2>nul`, or `>NUL`. Replace them with `/dev/null` or refuse execution if the intended semantics are uncertain.
