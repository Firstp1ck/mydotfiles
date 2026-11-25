#!/usr/bin/env bash
# Build Waybar 0.15.0 with the upstream native context-menu fallback.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
BUILD_ROOT="${XDG_CACHE_HOME:-$HOME/.cache}/waybar/tray-fix"
INSTALL_ROOT="$HOME/.local/lib/waybar-tray-fix"
ARCHIVE="$BUILD_ROOT/waybar-0.15.0.tar.gz"
SOURCE_DIR="$BUILD_ROOT/Waybar-0.15.0"

mkdir -p "$BUILD_ROOT"
curl --fail --location --output "$ARCHIVE" \
    https://github.com/Alexays/Waybar/archive/refs/tags/0.15.0.tar.gz
printf '%s  %s\n' \
    21c2bbef88c40473c355003582f9331d2f9b8a01efdcce0935edfc5f6b023a3e \
    "$ARCHIVE" | sha256sum --check
tar -xzf "$ARCHIVE" -C "$BUILD_ROOT"
patch --directory="$SOURCE_DIR" -p1 < "$SCRIPT_DIR/../patches/tray-native-context-menu.patch"
meson setup --reconfigure "$SOURCE_DIR/build" "$SOURCE_DIR" \
    --prefix="$INSTALL_ROOT" -Dman-pages=disabled -Dtests=disabled \
    -Ddbusmenu-gtk=enabled -Dcava=disabled -Dsystemd=disabled
ninja -C "$SOURCE_DIR/build" -j "${WAYBAR_BUILD_JOBS:-6}"
mkdir -p "$INSTALL_ROOT/bin"
install -m 755 "$SOURCE_DIR/build/waybar" "$INSTALL_ROOT/bin/waybar.new"
mv "$INSTALL_ROOT/bin/waybar.new" "$INSTALL_ROOT/bin/waybar"
printf 'Installed %s/bin/waybar. Restart Waybar using waybar_launch.sh.\n' "$INSTALL_ROOT"
