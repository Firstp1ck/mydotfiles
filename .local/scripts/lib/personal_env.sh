#!/usr/bin/env bash
# Shared loader for ~/.config/dotfiles/personal.env, sourced by scripts that
# Hyprland or Waybar start outside an interactive shell and therefore never
# see the variables exported by .bashrc or fish.

PERSONAL_ENV_FILE="${PERSONAL_ENV_FILE:-$HOME/.config/dotfiles/personal.env}"

# load_personal_env: export every non-empty KEY=VALUE from PERSONAL_ENV_FILE.
# Empty values stay unset so tools fall back to their own defaults instead of
# receiving an empty string.
# Returns 0 when the file is missing (all keys are then treated as empty).
load_personal_env() {
    [ -r "$PERSONAL_ENV_FILE" ] || return 0
    local line key value
    while IFS= read -r line || [ -n "$line" ]; do
        line="${line%$'\r'}"
        case "$line" in
            '' | \#*) continue ;;
            *=*) ;;
            *) continue ;;
        esac
        key="${line%%=*}"
        [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
        value="${line#*=}"
        if [[ "$value" =~ ^\"(.*)\"$ || "$value" =~ ^\'(.*)\'$ ]]; then
            value="${BASH_REMATCH[1]}"
        fi
        [ -n "$value" ] || continue
        export "$key=$value"
    done < "$PERSONAL_ENV_FILE"
}

# require_personal_var KEY: print the value of KEY, or report the missing key
# on stderr and return 1 so the caller can exit.
require_personal_var() {
    local key="$1"
    if [ -z "${!key:-}" ]; then
        echo "$key is not set; add it to ~/.config/dotfiles/personal.env" >&2
        return 1
    fi
    printf '%s\n' "${!key}"
}
