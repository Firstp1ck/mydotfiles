#!/usr/bin/env bash

# Requires: libnotify (notify-send) and netcat
# sudo pacman -S libnotify gnu-netcat

HOST="aur.archlinux.org"
PORT=22
APP_NAME="port-watch"
TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

notify_down() {
    local body="$HOST:$PORT is not accepting connections"
    if [[ ! -x "$TROUBLESHOOT_WITH_PI" ]] ||
        ! "$TROUBLESHOOT_WITH_PI" \
            --source "${BASH_SOURCE[0]}" \
            --title "AUR SSH is DOWN" \
            --body "$body" \
            --urgency critical \
            --app-name "$APP_NAME" \
            --icon network-error; then
        notify-send -u critical -i network-error -a "$APP_NAME" "AUR SSH is DOWN" "$body"
    fi
}

last_state=""
while true; do
    if nc -z -w3 "$HOST" "$PORT"; then
        current_state="up"
        if [ "$last_state" = "down" ]; then
            notify-send -u normal -i network-server -a "$APP_NAME" "AUR SSH is UP" "$HOST:$PORT is accepting connections"
            echo "$(date) - AUR SSH is UP"
        fi
    else
        current_state="down"
        if [ "$last_state" != "down" ]; then
            notify_down
            echo "$(date) - AUR SSH is DOWN"
        fi
    fi
    last_state="$current_state"
    sleep 60
done