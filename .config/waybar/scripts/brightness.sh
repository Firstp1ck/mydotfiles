#!/usr/bin/env bash

# Usage: brightness.sh get | +10 | -10 | 50
# DDC_BUSES (personal.env) lists I2C bus numbers from `ddcutil detect`; when it
# is empty every display ddcutil detects is used, which is slower but needs no setup.

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env

targets=()
if [ -n "${DDC_BUSES:-}" ]; then
    for bus in $DDC_BUSES; do
        targets+=("-b $bus")
    done
else
    display_count=$(ddcutil detect --terse 2>/dev/null | grep -c '^Display')
    for ((display = 1; display <= display_count; display++)); do
        targets+=("-d $display")
    done
fi

for target in "${targets[@]}"; do
    # shellcheck disable=SC2086
    if [ "$1" = "get" ]; then
        ddcutil $target getvcp 10 -t | awk '{print $4}'
        exit 0
    elif [[ "$1" =~ ^[+-] ]]; then
        current=$(ddcutil $target getvcp 10 -t | awk '{print $4}')
        new=$((current + $1))
        new=$((new < 0 ? 0 : new > 100 ? 100 : new))
        ddcutil $target setvcp 10 "$new"
    else
        ddcutil $target setvcp 10 "$1"
    fi
done
