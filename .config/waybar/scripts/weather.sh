#!/usr/bin/env bash

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env

forecast_url="$(require_personal_var WEATHER_FORECAST_URL)" || {
    notify-send "Weather" "WEATHER_FORECAST_URL is not set; add it to ~/.config/dotfiles/personal.env"
    exit 1
}
xdg-open "$forecast_url"
