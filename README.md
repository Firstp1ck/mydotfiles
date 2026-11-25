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
  - [Hyprland Lua Configuration](#hyprland-lua-configuration)
  - [Waybar Modules](#waybar-modules)
  - [Tools With Their Own Login](#tools-with-their-own-login)
  - [Optional AI Tooling](#optional-ai-tooling)
  - [Monitor Setup](#monitor-setup)
  - [Wallpaper Configuration](#wallpaper-configuration)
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
mkdir -p ~/.config/hypr/sources_specific_lua   # optional Hyprland overrides
```

4. Enable idle locking through hypridle's user unit:
```bash
systemctl --user enable --now hypridle.service
```
At login `autostart.lua` passes the session environment to the user manager
and starts the enabled unit (a no-op when it already runs). Without the
enabled unit it starts one `hypridle` itself, unless one already runs for your
user. Do not start another by hand: a second instance takes over the D-Bus idle
inhibit service, and video playback in the browser no longer prevents locking.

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
sudo pacman -S hyprland hyprpaper hyprlock hypridle waybar wofi swaync jq
sudo pacman -S fcitx5 satty   # keyboard toggle, screenshot editor
sudo pacman -S lua            # wallpaper randomizer reads its Lua settings
# From the AUR or upstream: hyprshot, pyprland, cliamp (music player in the
# workspace 3 kitty session), waybar-module-pacman-updates (the Waybar update
# indicator hides itself without it); optionally mpd and rmpc for the shipped
# MPD client config. Optional Waybar modules list their own tools in
# optional-modules.jsonc.example.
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

`.stow-local-ignore` keeps repository tooling, the `examples/` folder, templates (`*.example`), local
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

### Hyprland Lua Configuration

The Hyprland setup uses the Lua configuration (Hyprland 0.55 or newer).
`~/.config/hypr/hyprland.lua` loads the tracked defaults from
`sources_lua/` and works without any local file. `hyprland.lua.example` is
Hyprland's stock example config, kept for reference; Stow does not deploy it.

Machine-specific settings go into `~/.config/hypr/sources_specific_lua/`,
which is not tracked or stowed. `hyprland.lua` loads each file there right
after the default it refines, and only if it exists; an error in a present
file is still reported by Hyprland. Templates live in the checkout:

| Local file | Template | Use |
| --- | --- | --- |
| `app_variables.lua` | `app_variables.lua.example` | Terminal, browser, editor, the input device for the per-device rule |
| `monitors.lua` | `monitors.lua.example` | Fixed outputs, modes, positions and workspace-to-output rules |
| `input.lua` | `input.lua.example` | Keyboard layout and variant (default `us`) |
| `autostart.lua` | `autostart.lua.example` | Per-machine programs, such as the optional Waybar helpers |
| `keybindings.lua` | `keybindings.lua.example` | Optional binds (replay buffer, OBS, dictation, workspace minimize) |
| `change_wallpaper.lua` | `change_wallpaper.lua.example` | Wallpaper directory (enables the randomizer) and output order |

Copy a template under its local name and edit it:

```bash
mkdir -p ~/.config/hypr/sources_specific_lua
cp ~/.dotfiles/.config/hypr/sources_specific_lua/monitors.lua.example ~/.config/hypr/sources_specific_lua/monitors.lua
```

Scripts started from Hyprland read personal values from `personal.env` (see
[Personal Values](#personal-values)). The desktop keys are:

| Key | Used by |
| --- | --- |
| `PRIMARY_INPUT_METHOD`, `SECONDARY_INPUT_METHOD`, `*_INPUT_LABEL` | Keyboard layout toggle and its Waybar status (fcitx5) |
| `NOTES_DIR`, `REPLAY_DIR`, `REPLAY_OUTPUT`, `REPLAY_AUDIO` | Notes and replay-buffer scripts |
| `BATTLENET_WINEPREFIX` | `start_wow_dependencies.sh` |
| `RADEONTOP_BUS` | `radeontop_logger.sh` |
| `HUE_MONITOR`, `HUE_LIGHTS` | `hue_sync_monitor.sh` |
| `DDC_BUSES` | Waybar brightness |
| `WEATHER_FORECAST_URL`, `WEATHER_LOCATION`, `WEATHER_LOCATION_ID`, `WEATHER_IP_LOCATION` | Waybar weather module and its actions |
| `WAYBAR_UPDATE_SCRIPT` | Waybar update menu |
| `WAYBAR_VPN_IFACE` | Optional Waybar VPN module and the fish `vpn-replace` helper |
| `CHATGPT_WAKE_*`, `CHATGPT_VOICE_UI_LANGUAGE`, `LMSTUDIO_*` | Optional Waybar modules |

`HYPRLAND_PR_16140_IMPACT.md` describes the workspace identity change in
newer Hyprland builds and what to test before upgrading.

### Waybar Modules

`~/.config/waybar/scripts/waybar_launch.sh` (started from `autostart.lua`)
writes the config Waybar runs to `~/.cache/waybar/config.generated.jsonc`.
It starts from the tracked `config.jsonc`, which needs no optional software.

Optional modules (LM Studio, ChatGPT wake word, hyprwhspr dictation,
WireGuard VPN) are listed in `.config/waybar/optional-modules.jsonc.example`.
To enable them, copy it to `~/.config/waybar/config.local.jsonc` (untracked)
and keep what you use. Each top-level key in that file replaces the same key
in `config.jsonc`, so its module lists are complete lists. The LM Studio model
menu is generated only when `custom/lmstudio` is defined.

```bash
cp ~/.dotfiles/.config/waybar/optional-modules.jsonc.example ~/.config/waybar/config.local.jsonc
cp ~/.dotfiles/.config/waybar/style.local.css.example ~/.config/waybar/style.local.css   # hyprwhspr styling
```

When `~/.config/waybar/style.local.css` exists, the launcher passes it to
Waybar instead of `style.css`; the template imports `style.css` and the
hyprwhspr stylesheet. Launch logs are kept in `~/.local/state/waybar/`.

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

### Optional AI Tooling

`examples/ai/` holds reviewed, opt-in files for AI coding agents: a shared
agent policy with per-harness adapters, a T3 Code guide, agent roles,
Git/PR/review workflows, vendored MIT skills, sample settings and empty MCP
templates. Stow never links this folder, so a normal install leaves your agent
setup untouched. See [examples/ai/README.md](examples/ai/README.md) for the
contents and copy commands. The Aider sample moved there as
`aider.conf.example.yml`, and `.aiderignore` was dropped. After updating,
remove dangling `~/.aider.conf.yml` or `~/.aiderignore` links if
`find ~ -maxdepth 1 -xtype l` lists them.

### Monitor Setup
1. Check available monitors:
```bash
hyprctl monitors
```

2. The default `sources_lua/monitors.lua` uses every output at its preferred
   mode. Pin outputs, positions and workspaces in a local
   `sources_specific_lua/monitors.lua` if you need a fixed layout.

3. In a local `sources_specific_lua/change_wallpaper.lua`, list outputs in
   `monitors`, or leave the default empty list to set the wallpaper on all
   outputs.

### Wallpaper Configuration
1. The wallpaper randomizer (`scripts/change_wallpaper.sh`, Super+W) is off
   until you set `HYPR_WALLPAPER.dir`: the tracked
   `sources_lua/change_wallpaper.lua` leaves it empty, so login neither runs
   the randomizer nor checks it. A static image can instead go into
   `hyprpaper.conf`. `hyprlock.conf` blurs a screenshot by default and needs
   no image.

2. To enable it, put images in a directory and point the local override at it:
```bash
mkdir -p ~/Pictures/Wallpapers
cp ~/.dotfiles/.config/hypr/sources_specific_lua/change_wallpaper.lua.example ~/.config/hypr/sources_specific_lua/change_wallpaper.lua
```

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

New keys appear in `.config/dotfiles/personal.env.example`, the
`sources_specific_lua/*.lua.example` templates and
`.config/waybar/optional-modules.jsonc.example`; copy what you need into your
local files.

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.

1. Fork the repository
2. Create your feature branch
3. Commit your changes
4. Push to the branch
5. Open a Pull Request

### Leak Check

This is a public repository; personal values belong in the untracked files
above. A pre-commit hook scans staged changes for Linux and Windows home
paths, mount paths, private IP addresses, email and MAC addresses, tokens, and
your user and host names:

```bash
git config core.hooksPath .githooks
./.local/scripts/leak-check.sh --all   # scan the whole tree
./.local/scripts/leak-check.sh --self-test   # check the scanner itself
```

List further identifiers (account handles, real name, host or network names)
as extended regexes in `~/.config/dotfiles/leak-patterns`; the format is shown
in `.config/dotfiles/leak-patterns.example`. That file stays local, so the
patterns themselves are never published.

## License

This project is licensed under the GNU General Public License v3.0 - see the [LICENSE](LICENSE) file for details.

Third-party files keep the license stored next to them: the tstack and Matt
Pocock skills under `examples/ai/.config/agent-harmony/`, the unslop skill
under `examples/ai/.claude/skills/unslop/`, the Pi-hole icon
(`pihole.svg.LICENSE`) and the Waybar tray patch
(`tray-native-context-menu.patch.LICENSE`).
