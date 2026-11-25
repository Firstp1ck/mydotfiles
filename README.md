# Dotfiles

My personal dotfiles for a Hyprland-based Linux desktop environment, featuring a modern and minimalist aesthetic.

## Table of Contents
- [Quick Start](#quick-start)
- [Prerequisites](#prerequisites)
  - [Base Requirements](#base-requirements)
  - [KDE Dependencies](#kde-dependencies)
- [Installation](#installation)
  - [Dependencies](#dependencies)
  - [Stow Installation](#stow-installation)
- [Configuration](#configuration)
  - [Monitor Setup](#monitor-setup)
  - [Wallpaper Configuration](#wallpaper-configuration)
  - [Hyprland Configuration](#hyprland-configuration)
  - [Log Locations](#log-locations)
- [Updates](#updates)
- [Contributing](#contributing)
- [License](#license)

## Quick Start

1. Clone this repository:
```bash
git clone https://github.com/Firstp1ck/mydotfiles.git ~/.dotfiles
```

2. Use GNU Stow to create symlinks:
```bash
cd ~/.dotfiles
stow .
# If Conflicts are present:
./.local/scripts/Start_stow_solve.sh
```

## Prerequisites

### Base Requirements
- Arch Linux or compatible distribution
- Wayland-compatible GPU drivers
- Base development tools:
  ```bash
  sudo pacman -S base-devel git curl wget stow
  ```

### KDE Dependencies
```bash
sudo pacman -S sddm plasma kde-applications xorg plasma-desktop plasma-wayland-session
```

## Installation

### Dependencies

Install all required packages:

```bash
# Core System Utilities
sudo pacman -S base-devel git curl wget stow

# Window Management & Desktop Environment
sudo pacman -S hyprland hyprpaper waybar wofi dunst
sudo pacman -S qt5-wayland qt6-wayland xdg-desktop-portal-hyprland
sudo pacman -S sddm plasma kde-applications xorg plasma-desktop plasma-wayland-session

# Development Tools
sudo pacman -S kitty fish neovim github-cli
sudo pacman -S btop bat lsd zellij fd fzf

# System Management
sudo pacman -S dolphin

# Additional Tools
sudo pacman -S grub findmnt
```

### Stow Installation
 
```bash
./.local/scripts/Start_stow_solve.sh # Backup existing configs and uses stow
```

## Configuration

Hyprland reads its settings from `~/.config/hypr/sources/`. That directory is
machine-specific and not tracked; the repository ships defaults in
`~/.config/hypr/sources_example/`. Create your local copy before the first
Hyprland start:

```bash
cp -r ~/.config/hypr/sources_example ~/.config/hypr/sources
```

### Monitor Setup
1. Check available monitors:
```bash
hyprctl monitors
```

2. The default `sources/monitors.conf` uses every output at its preferred mode.
   Pin outputs, positions and workspaces there if you need a fixed layout.

3. In `sources/change_wallpaper.conf`, list outputs in `MONITORS`, or leave it
   empty to set the wallpaper on all outputs.

### Wallpaper Configuration
1. Check wallpaper paths:
- In `sources/app_variables.conf`: set `$wallpaper` (also used by `hyprlock.conf`)
- In `sources/change_wallpaper.conf`: verify `WALLPAPER_DIR`

2. Ensure the wallpaper directory exists and contains images:
```bash
mkdir -p ~/Pictures/Wallpapers
```

### Hyprland Configuration
- Window management settings in `.config/hypr/sources/look_and_feel.conf`
- Keybindings in `.config/hypr/sources/keybindings.conf`
- Autostart applications in `.config/hypr/sources/autostart.conf`

### Log Locations
- Hyprland: `~/.local/share/hyprland/`
- System: `journalctl -xe`

## Updates

To update the dotfiles:

```bash
cd ~/.dotfiles
git pull
stow -R .  # Restow to update symlinks
```

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch
3. Commit your changes
4. Push to the branch
5. Open a Pull Request

## License

This project is licensed under the GNU General Public License v3.0 - see the [LICENSE](LICENSE) file for details.