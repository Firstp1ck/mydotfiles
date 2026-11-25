#!/usr/bin/env bash

floating=$(hyprctl activewindow -j | jq '.floating')
window=$(hyprctl activewindow -j | jq '.initialClass' | tr -d "\"")

percent_to_pixels() {
  local value=$1
  local total=$2

  if [[ $value == *% ]]; then
    awk -v pct="${value%%%}" -v total="$total" 'BEGIN { printf "%d", total * pct / 100 }'
  else
    printf '%s' "$value"
  fi
}

function toggle() {
  width=$1
  height=$2

  monitor_json=$(hyprctl monitors -j | jq -r '.[] | select(.focused == true)')
  monitor_width=$(jq -r '.width' <<< "$monitor_json")
  monitor_height=$(jq -r '.height' <<< "$monitor_json")
  pixel_width=$(percent_to_pixels "$width" "$monitor_width")
  pixel_height=$(percent_to_pixels "$height" "$monitor_height")

  hyprctl --batch "dispatch hl.dsp.window.float({ action = \"toggle\" }); dispatch hl.dsp.window.resize({ x = $pixel_width, y = $pixel_height }); dispatch hl.dsp.window.center()"
}

function untoggle() {
  hyprctl dispatch 'hl.dsp.window.float({ action = "toggle" })'
}

function handle() {
  width=$1
  height=$2

  if [ "$floating" == "false" ]; then
    toggle "$width" "$height"
  else
    untoggle
  fi
}

case $window in
# alacritty) handle "50%" "55%" ;;
kitty) handle "50%" "55%" ;;
*) handle "70%" "70%" ;;
esac

exit 0