#!/usr/bin/env bash
# Run once per machine to show asterisks at sudo password prompts.
set -euo pipefail

config=$(mktemp)
trap 'rm -f -- "$config"' EXIT
printf 'Defaults pwfeedback\n' > "$config"
visudo -cf "$config"

sudo visudo -c
if ! sudo grep -Eq '^[[:space:]]*[@#]includedir[[:space:]]+/etc/sudoers\.d/?([[:space:]]|$)' /etc/sudoers; then
    echo 'Enable @includedir /etc/sudoers.d using sudo visudo first.' >&2
    exit 1
fi

sudo install -D -o root -g root -m 0440 "$config" /etc/sudoers.d/pwfeedback
sudo visudo -c
echo 'Enabled asterisks at sudo password prompts.'
