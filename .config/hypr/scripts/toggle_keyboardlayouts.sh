#!/usr/bin/env bash
# Toggle between two fcitx5 input methods.
# PRIMARY_INPUT_METHOD and SECONDARY_INPUT_METHOD (personal.env) hold fcitx5
# input method IDs, e.g. keyboard-us and keyboard-de; `fcitx5-remote -n`
# prints the active one. Optional *_INPUT_LABEL values name them in the
# notification and in the Waybar status.

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env
primary="$(require_personal_var PRIMARY_INPUT_METHOD)" || exit 1
secondary="$(require_personal_var SECONDARY_INPUT_METHOD)" || exit 1

current_im_name=$(fcitx5-remote -n)

if [[ "$current_im_name" == "$primary" ]]; then
    target="$secondary"
    label="${SECONDARY_INPUT_LABEL:-$secondary}"
else
    # Any other method, including an unknown one, returns to the primary.
    target="$primary"
    label="${PRIMARY_INPUT_LABEL:-$primary}"
fi

fcitx5-remote -s "$target"
notify-send "Keyboard Layout: $label"
