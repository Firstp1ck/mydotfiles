#!/usr/bin/env bash

# One loopback endpoint shared by the status module and model switching, so the
# health check always polls the server that lmstudio_change_model.sh starts.
LMSTUDIO_PORT=1234
LMSTUDIO_SERVER_URL="http://127.0.0.1:$LMSTUDIO_PORT"

lmstudio_resolve_cli() {
    local bundled_cli

    # The desktop app and llmster can install incompatible versions into bin/lms.
    # Resolve the daemon's own bundle on each invocation so upgrades stay paired.
    if bundled_cli="$(python3 - "$HOME/.lmstudio/.internal/llmster-install-location.json" <<'PY'
import json
import os
from pathlib import Path
import sys

try:
    data = json.loads(Path(sys.argv[1]).read_text())
    if not isinstance(data, dict) or not isinstance(data.get("path"), str):
        raise ValueError("Invalid daemon location")
    daemon = Path(data["path"])
    cli = daemon.parent / ".bundle" / "lms"
    if (
        daemon.is_absolute()
        and daemon.is_file()
        and os.access(daemon, os.X_OK)
        and cli.is_file()
        and os.access(cli, os.X_OK)
    ):
        print(cli)
except (OSError, UnicodeError, ValueError):
    pass
PY
    )" && [[ -n "$bundled_cli" ]]; then
        printf '%s\n' "$bundled_cli"
        return 0
    fi

    if command -v lms >/dev/null 2>&1; then
        command -v lms
        return 0
    fi
    if [[ -x "$HOME/.lmstudio/bin/lms" ]]; then
        printf '%s\n' "$HOME/.lmstudio/bin/lms"
        return 0
    fi
    return 1
}
