#!/usr/bin/env bash

# If not launched by this script inside Kitty, re-exec in Kitty.
# Do not trust TERM here: Hyprland can inherit TERM=kitty while running from tty1.
if [ -z "$INSIDE_KITTY" ]; then
    exec env INSIDE_KITTY=1 kitty --title Notes bash "$0" "$@"
fi

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env

notes_dir="${NOTES_DIR:-$HOME/Documents/Notes}"
mkdir -p "$notes_dir" || exit 1

# Ask if the user wants to create a new file
read -rp "Do you want to create a new file? (Y/n) " choice

if [[ "$choice" =~ ^[Yy]$|^$ ]]; then
    # New File
    read -rp "Name your new note file: " new_file
    base_name="${new_file##*/}"
    if [[ "$base_name" != *.* ]]; then
        new_file="${new_file}.txt"
    fi
    touch "$notes_dir/$new_file"
    nvim "$notes_dir/$new_file"
else
    # List existing notes (filenames only)
    echo "Available notes:"
    mapfile -t files < <(basename -a "$notes_dir"/*)
    select fname in "${files[@]}"; do
        if [[ -n "$fname" ]]; then
            nvim "$notes_dir/$fname"
            break
        else
            echo "Invalid selection."
        fi
    done
fi