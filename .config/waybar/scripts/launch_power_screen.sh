#!/usr/bin/env bash
# Launch wlogout with the wallpaper currently active in hyprpaper.

set -u

readonly CACHE_DIR="$HOME/.cache/wlogout"
readonly BACKGROUND_LINK="$CACHE_DIR/current-wallpaper"
readonly WLOGOUT_STYLE="$HOME/.config/wlogout/style.css"
readonly TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

if ! command -v wlogout >/dev/null 2>&1; then
    if [[ ! -x "$TROUBLESHOOT_WITH_PI" ]] ||
        ! "$TROUBLESHOOT_WITH_PI" \
            --source "${BASH_SOURCE[0]}" \
            --title "Power screen" \
            --body "wlogout is not installed." \
            --urgency critical; then
        command -v notify-send >/dev/null 2>&1 && \
            notify-send --urgency=critical "Power screen" "wlogout is not installed." || true
    fi
    exit 1
fi

mkdir -p "$CACHE_DIR" || exit 1

current_wallpaper=""
if command -v hyprctl >/dev/null 2>&1; then
    current_wallpaper="$(
        hyprctl hyprpaper listactive 2>/dev/null |
            awk -F ': ' 'NF >= 2 { sub(/^[^:]*: /, ""); print; exit }'
    )"
fi

if [[ -f "$current_wallpaper" ]]; then
    temporary_link="$CACHE_DIR/.current-wallpaper.$$"
    trap 'rm -f -- "${temporary_link:-}"' EXIT
    if ln -s -- "$current_wallpaper" "$temporary_link" && \
        mv -Tf -- "$temporary_link" "$BACKGROUND_LINK"; then
        trap - EXIT
    else
        rm -f -- "$BACKGROUND_LINK"
    fi
else
    rm -f -- "$BACKGROUND_LINK"
fi

exec wlogout --protocol layer-shell --css "$WLOGOUT_STYLE"
