# Zram swap on Arch Linux

`zram-generator` creates an 8 GiB logical swap device in RAM, using LZ4
compression and swap priority 100. Physical RAM is allocated as pages enter
swap; 8 GiB is not reserved at startup. There is no disk backing device.

`install.sh` installs the official Arch `zram-generator` package if missing,
copies `90-zram.conf` to
`/etc/systemd/zram-generator.conf.d/90-zram.conf`, reloads systemd,
and starts `dev-zram0.swap`. The generator recreates the swap unit at boot.
The installer refuses conflicting configuration or an unmanaged existing
zram0 device. It does not edit fstab, partition tables, disk filesystems,
swappiness or existing swap devices.

Inspect with `zramctl`, `swapon --show`, and
`systemctl status dev-zram0.swap systemd-zram-setup@zram0.service`.

To disable it, first close heavy workloads and confirm enough available RAM
to absorb the used swap. Stop `dev-zram0.swap` through systemd, then remove
only the installed `90-zram.conf` and reload systemd. If memory
is tight, schedule removal for a reboot rather than forcing swapoff.
Never reset an active zram device: it may contain live application memory.

Install with `sudo ~/.config/zram-setup/install.sh`.

This is a buffer for memory pressure, not a guarantee against desktop freezes.
