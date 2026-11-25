#!/usr/bin/env bash
# Print the active fcitx5 input method, using the labels that
# hypr/scripts/toggle_keyboardlayouts.sh reads from personal.env.

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env

current_im_name=$(fcitx5-remote -n 2>/dev/null)

if [ -z "$current_im_name" ]; then
    echo "N/A"
elif [ -n "${PRIMARY_INPUT_METHOD:-}" ] && [ "$current_im_name" = "$PRIMARY_INPUT_METHOD" ]; then
    echo "${PRIMARY_INPUT_LABEL:-$current_im_name}"
elif [ -n "${SECONDARY_INPUT_METHOD:-}" ] && [ "$current_im_name" = "$SECONDARY_INPUT_METHOD" ]; then
    echo "${SECONDARY_INPUT_LABEL:-$current_im_name}"
else
    echo "$current_im_name"
fi
