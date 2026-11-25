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
  - [Personal Values](#personal-values)
  - [Hyprland Sources](#hyprland-sources)
  - [Tools With Their Own Login](#tools-with-their-own-login)
  - [Monitor Setup](#monitor-setup)
  - [Wallpaper Configuration](#wallpaper-configuration)
  - [Hyprland Configuration](#hyprland-configuration)
  - [Log Locations](#log-locations)
- [Updates](#updates)
- [Contributing](#contributing)
  - [Leak Check](#leak-check)
- [License](#license)

## Quick Start

1. Clone this repository:
```bash
git clone https://github.com/Firstp1ck/mydotfiles.git ~/.dotfiles
```

2. Preview, then create the symlinks with GNU Stow:
```bash
cd ~/.dotfiles
stow --no-folding -n -v .   # dry run: lists links and conflicts
stow --no-folding .
```

3. Create your local, untracked settings (see [Configuration](#configuration)):
```bash
mkdir -p ~/.config/dotfiles
cp ~/.dotfiles/.config/dotfiles/personal.env.example ~/.config/dotfiles/personal.env
cp -r ~/.config/hypr/sources_example ~/.config/hypr/sources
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
sudo pacman -S kitty fish neovim github-cli   # the Neovim config needs 0.11 or newer
sudo pacman -S btop bat lsd eza zoxide zellij fd fzf
sudo pacman -S starship   # optional prompt; shells skip it when missing

# System Management
sudo pacman -S dolphin

# Additional Tools
sudo pacman -S grub findmnt
```

### Stow Installation

Always pass `--no-folding`. Without it Stow links whole directories such as
`~/.config` into the checkout, and applications then write their runtime
files (login tokens, history, window state) straight into the repository.
With `--no-folding` only files are linked and every directory stays real.

```bash
cd ~/.dotfiles
stow --no-folding -n -v .   # dry run
stow --no-folding .
```

`.stow-local-ignore` keeps repository tooling, templates (`*.example`), local
settings and runtime state out of your home directory. It repeats Stow's
built-in defaults (`.git`, `README*`, `LICENSE*`, ...) because a local list
replaces them.

If an earlier `stow .` created directory links, remove them first so the
next run can create real directories:

```bash
cd ~/.dotfiles
stow -D .                   # remove the old (folded) links
stow --no-folding .
```

Stow does not remove links to files that were later deleted from the
repository or added to `.stow-local-ignore`. List broken links and delete the
ones that point into the checkout:

```bash
find ~ -maxdepth 4 -xtype l -ls 2>/dev/null
```

If existing files conflict, `./.local/scripts/Start_stow_solve.sh` reports
them; it only simulates by default. `./.local/scripts/Start_stow_solve.sh --apply`
backs the conflicting files up and stows with `--no-folding`.

## Configuration

### Personal Values

Machine-specific and personal values (mirror country, notes and replay
directories, DDC buses, weather location, Ollama paths and similar) live in
`~/.config/dotfiles/personal.env`, which is never tracked or stowed. Each key
is documented in `.config/dotfiles/personal.env.example`.

- Bash loads it from `.bashrc`, fish from `conf.d/00-personal.fish`.
- Scripts started by Hyprland or Waybar load it through
  `~/.local/scripts/lib/personal_env.sh`.
- Empty keys stay unset, so tools use their defaults. A script that needs a
  key stops with `<KEY> is not set; add it to ~/.config/dotfiles/personal.env`.
- Optionally expose the values to the systemd user session (and a Hyprland
  started through it):
  ```bash
  mkdir -p ~/.config/environment.d
  ln -s ../dotfiles/personal.env ~/.config/environment.d/50-personal.conf
  ```
  `environment.d` does not run shell code, so keep plain `KEY=VALUE` lines.

### Hyprland Sources

Hyprland reads its settings from `~/.config/hypr/sources/`. That directory is
machine-specific and not tracked; the repository ships defaults in
`~/.config/hypr/sources_example/`. Create your local copy before the first
Hyprland start:

```bash
cp -r ~/.config/hypr/sources_example ~/.config/hypr/sources
```

### Tools With Their Own Login

gh, glab, yt-tui and LM Studio write tokens and state next to their
settings, so only templates are tracked and Stow skips them. Copy a template
before the first login and edit the copy:

```bash
mkdir -p ~/.config/gh ~/.config/glab-cli ~/.config/yt-tui ~/.lmstudio
cp ~/.dotfiles/.config/gh/config.yml.example ~/.config/gh/config.yml
cp ~/.dotfiles/.config/glab-cli/config.yml.example ~/.config/glab-cli/config.yml
cp ~/.dotfiles/.config/yt-tui/config.jsonc.example ~/.config/yt-tui/config.jsonc
cp ~/.dotfiles/.lmstudio/settings.json.example ~/.lmstudio/settings.json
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
stow --no-folding -R .  # Restow to update symlinks
```

New keys appear in `.config/dotfiles/personal.env.example` and
`.config/hypr/sources_example/`; copy what you need into your local files.

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch
3. Commit your changes
4. Push to the branch
5. Open a Pull Request

### Leak Check

This is a public repository; personal values belong in the untracked files
above. A pre-commit hook scans staged changes for home and mount paths,
private IP addresses, email and MAC addresses, tokens, and your user and host
names:

```bash
git config core.hooksPath .githooks
./.local/scripts/leak-check.sh --all   # scan the whole tree
```

List further identifiers (account handles, real name, host or network names)
as extended regexes in `~/.config/dotfiles/leak-patterns`; the format is shown
in `.config/dotfiles/leak-patterns.example`. That file stays local, so the
patterns themselves are never published.

## License

This project is licensed under the GNU General Public License v3.0 - see the [LICENSE](LICENSE) file for details.