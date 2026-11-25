#!/usr/bin/env bash

THRESHOLD_GIB="${THRESHOLD_GIB:-2}"
STATE="${XDG_RUNTIME_DIR:-/tmp}/btrfs-low-space-${UID}"

notify() {
    notify-send -u critical -i dialog-warning "$1" "$2"
}

# Read Btrfs unallocated space in bytes
BYTES=$(btrfs filesystem usage -b / 2>/dev/null |
    awk '$1=="Device" && $2=="unallocated:" {print $3; exit}')

# Notify on errors
if [[ ! "$BYTES" =~ ^[0-9]+$ ]]; then
    notify "Btrfs Monitor Error" \
           "Failed to read Btrfs allocation for /"
    exit 1
fi

if [[ ! "$THRESHOLD_GIB" =~ ^[0-9]+$ ]]; then
    notify "Btrfs Monitor Error" \
           "Invalid threshold: ${THRESHOLD_GIB}"
    exit 1
fi

THRESHOLD_BYTES=$((THRESHOLD_GIB * 1024**3))
FREE_GIB=$(awk -v b="$BYTES" 'BEGIN {printf "%.2f", b/1073741824}')

# Notify once per low-space episode
if (( BYTES < THRESHOLD_BYTES )); then
    if [[ ! -e "$STATE" ]]; then
        if notify "Btrfs Low Allocation Space" \
                  "Only ${FREE_GIB} GiB unallocated on / (threshold: ${THRESHOLD_GIB} GiB)"; then
            touch "$STATE"
        fi
    fi
else
    rm -f "$STATE"
fi
