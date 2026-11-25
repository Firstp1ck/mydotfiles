#!/usr/bin/env bash

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env
battlenet_prefix="$(require_personal_var BATTLENET_WINEPREFIX)" || exit 1

# Wechseln Sie zu Workspace 6
hyprctl dispatch workspace 6

# Battle.net starten
STEAM_COMPAT_CLIENT_INSTALL_PATH=$HOME/.steam/root WINEPREFIX="$battlenet_prefix" "$HOME"/.local/share/lutris/runners/proton/ge-proton/files/bin/wine "$battlenet_prefix/drive_c/Program Files (x86)/Battle.net/Battle.net Launcher.exe"

# # Starten Sie Lutris
# lutris &

# # Warten Sie kurz, damit Lutris vollständig gestartet ist
# sleep 1

# # Starten Sie die Anwendungen mit Lutris
# lutris lutris:rungame/battlenet
# lutris lutris:rungame/curseforge
# lutris lutris:rungame/tsmapp