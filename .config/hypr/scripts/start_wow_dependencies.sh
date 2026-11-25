#!/usr/bin/env bash

set -euo pipefail

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env
WINEPREFIX="$(require_personal_var BATTLENET_WINEPREFIX)" || exit 1
BATTLE_NET_EXE="$WINEPREFIX/drive_c/Program Files (x86)/Battle.net/Battle.net Launcher.exe"
LOG_FILE="${XDG_STATE_HOME:-$HOME/.local/state}/start_wow_dependencies.log"
TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

mkdir -p "$(dirname "$LOG_FILE")"

log() {
    printf '[%s] %s\n' "$(date '+%F %T')" "$1" >> "$LOG_FILE"
}

notify_error() {
    local message="$1"
    if [[ ! -x "$TROUBLESHOOT_WITH_PI" ]] ||
        ! "$TROUBLESHOOT_WITH_PI" \
            --source "${BASH_SOURCE[0]}" \
            --title "WoW dependencies" \
            --body "$message" \
            --log "$LOG_FILE" \
            --urgency critical; then
        notify-send -u critical "WoW dependencies" "$message" || true
    fi
    log "ERROR: $message"
}

resolve_wine_binary() {
    local candidates=(
        "$HOME/.local/share/lutris/runners/wine/ge-proton/files/bin/wine"
        "$HOME/.local/share/lutris/runners/proton/ge-proton/files/bin/wine"
    )
    local candidate

    for candidate in "${candidates[@]}"; do
        if [[ -x "$candidate" ]]; then
            printf '%s' "$candidate"
            return 0
        fi
    done

    local lutris_wine_bin=""
    local candidate_path
    shopt -s nullglob
    for candidate_path in \
        "$HOME/.local/share/lutris/runners/wine/"*/files/bin/wine \
        "$HOME/.local/share/lutris/runners/proton/"*/files/bin/wine; do
        if [[ -x "$candidate_path" && ( -z "$lutris_wine_bin" || "$candidate_path" -nt "$lutris_wine_bin" ) ]]; then
            lutris_wine_bin="$candidate_path"
        fi
    done
    shopt -u nullglob

    if [[ -n "$lutris_wine_bin" ]]; then
        printf '%s' "$lutris_wine_bin"
        return 0
    fi

    return 1
}

if ! WINE_BIN="$(resolve_wine_binary)"; then
    notify_error "No Lutris Wine binary found."
    exit 1
fi

if [[ ! -f "$BATTLE_NET_EXE" ]]; then
    notify_error "Battle.net launcher not found: $BATTLE_NET_EXE"
    exit 1
fi

if command -v hyprctl >/dev/null 2>&1; then
    hyprctl dispatch 'hl.dsp.focus({ workspace = 6 })' || log "WARN: Failed to switch to workspace 6."
fi

log "Starting Battle.net with $WINE_BIN"
STEAM_COMPAT_CLIENT_INSTALL_PATH="$HOME/.steam/root" \
WINEPREFIX="$WINEPREFIX" \
"$WINE_BIN" "$BATTLE_NET_EXE" &

# # Starten Sie Lutris
# lutris &

# # Warten Sie kurz, damit Lutris vollständig gestartet ist
# sleep 1

# # Starten Sie die Anwendungen mit Lutris
# lutris lutris:rungame/battlenet
# lutris lutris:rungame/curseforge
# lutris lutris:rungame/tsmapp
