#!/bin/bash
set -euo pipefail
shopt -s nullglob

if [[ $EUID -ne 0 ]]; then
    echo 'Run this installer through sudo.' >&2
    exit 1
fi

source_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
source_config=$source_dir/90-zram.conf
target=/etc/systemd/zram-generator.conf.d/90-zram.conf

check_existing_configuration() {
    for base in /run/systemd /etc/systemd /usr/local/lib/systemd /usr/lib/systemd; do
        if [[ -e $base/zram-generator.conf || -L $base/zram-generator.conf ]]; then
            echo "Existing zram configuration needs inspection: $base/zram-generator.conf" >&2
            exit 1
        fi
        for config in "$base"/zram-generator.conf.d/*.conf; do
            if [[ $config != "$target" ]]; then
                echo "Existing zram configuration needs inspection: $config" >&2
                exit 1
            fi
        done
    done
    if [[ -e $target || -L $target ]]; then
        if [[ -L $target ]] || ! cmp -s "$source_config" "$target"; then
            echo "Refusing to replace an existing configuration: $target" >&2
            exit 1
        fi
    elif [[ -e /sys/block/zram0 ]]; then
        echo 'An existing zram0 device needs inspection; refusing to reconfigure it.' >&2
        exit 1
    fi
}

check_existing_configuration
fstab_before=$(sha256sum /etc/fstab)
if ! pacman -Q zram-generator >/dev/null 2>&1; then
    pacman -S --needed --noconfirm zram-generator
fi
check_existing_configuration
install -D -m 0644 "$source_config" "$target"
systemctl daemon-reload
# Starting an inactive swap unit initializes only the new RAM device.
systemctl start dev-zram0.swap

[[ $(cat /sys/block/zram0/disksize) == 8589934592 ]]
[[ $(cat /sys/block/zram0/backing_dev) == none ]]
[[ $(cat /sys/block/zram0/comp_algorithm) == *'[lz4]'* ]]
systemctl is-active --quiet dev-zram0.swap
[[ $(sha256sum /etc/fstab) == "$fstab_before" ]]
zramctl
swapon --show --bytes
