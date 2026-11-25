-- App and helper variables shared across Lua config modules.
-- Override single entries in sources_specific_lua/app_variables.lua.
-- Command entries are shell-ready strings; hyprscripts and wayscripts are raw
-- directory paths that consumers quote with sources_lua/shell.lua.
local shell = require("sources_lua.shell")
local home = os.getenv("HOME") or ""
local config_home = os.getenv("XDG_CONFIG_HOME") or (home .. "/.config")

local vars = {
    -- terminal = "alacritty",
    terminal = "kitty",
    multiplex = "zellij",
    fileManager = "dolphin",
    menu = shell.quote(config_home .. "/hypr/scripts/wofi_launcher.py"),
    -- browser = "qutebrowser",
    browser = "zen-browser",
    -- editor = "code",
    editor = "zeditor",
    voice = "env XDG_CURRENT_DESKTOP=Unity discord --enable-features=UseOzonePlatform --ozone-platform=wayland",
    whatsapp = "WEBKIT_DISABLE_COMPOSITING_MODE=1 wasistlos",
    screenshot = "hyprshot --mode",
    cursor = "rose-pine-hyprcursor",
    colorPicker = "hyprpicker --autocopy --format hex",
    git = "github-desktop",
    calc = "qalculate-gtk",
    hyprscripts = config_home .. "/hypr/scripts",
    wayscripts = config_home .. "/waybar/scripts",
    -- Input device for the per-device rule and input-remapper autoload
    -- (name from `hyprctl devices`). Empty: no device rule, no autoload.
    mouse = "",
}

vars.calendar = shell.quote(vars.hyprscripts .. "/float_calendar.sh")

_G.HYPR_VARS = vars
