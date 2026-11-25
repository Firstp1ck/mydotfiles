#!/usr/bin/env bash
# Show the wttr.in forecast for WEATHER_LOCATION (personal.env) in a floating
# terminal, e.g. WEATHER_LOCATION="New York" or an airport code.

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env
location="$(require_personal_var WEATHER_LOCATION)" || {
    notify-send "Weather" "WEATHER_LOCATION is not set; add it to ~/.config/dotfiles/personal.env"
    exit 1
}
encoded="$(jq -rn --arg value "$location" '$value | @uri')" || exit 1

# The location is passed as an argument, never spliced into the command
# string, so arbitrary characters in it cannot run as shell code.
# shellcheck disable=SC2016
kitty -t Weather -e bash -c 'curl -s "https://wttr.in/$1"; echo; read -rp "Press enter to close..."' weather "$encoded" &

# Wait for the window to appear
sleep 0.2

"$HOME/.config/waybar/scripts/float-active-window.sh" activewindow 60% 75%
