local shell = require("sources_lua.shell")
local vars = rawget(_G, "HYPR_VARS") or {}
local config_home = os.getenv("XDG_CONFIG_HOME") or ((os.getenv("HOME") or "") .. "/.config")
-- Quoted directory prefixes: "'/dir with space'/name.sh" stays one shell word.
local hyprscripts = shell.quote(vars.hyprscripts or (config_home .. "/hypr/scripts"))
local wayscripts = shell.quote(vars.wayscripts or (config_home .. "/waybar/scripts"))

-- Optional per-machine starts (game launchers, recorder, voice helpers and
-- similar) belong in sources_specific_lua/autostart.lua; see the example there.
hl.on("hyprland.start", function()
    -- Use KDE's working Polkit agent; running both agents conflicts.
    -- hl.exec_cmd("systemctl --user start hyprpolkitagent")
    hl.exec_cmd("/usr/lib/polkit-kde-authentication-agent-1")
    -- Start Notifications Daemon
    hl.exec_cmd("swaync")
    -- Used for tray, network in the status bar (waybar)
    hl.exec_cmd("nm-applet --indicator")
    -- Start Waybar early, after tray/notification prerequisites but before heavyweight apps
    hl.exec_cmd(wayscripts .. "/waybar_launch.sh")
    -- Force a full currency-rate download and refresh the file index at every login.
    hl.exec_cmd(hyprscripts .. "/wofi_launcher.py --refresh-data")
    -- Static Wallpaper
    hl.exec_cmd("hyprpaper")
    -- The randomizer stays off until HYPR_WALLPAPER.dir is set in
    -- sources_specific_lua/change_wallpaper.lua; hyprpaper.conf covers the rest.
    -- This callback runs after hyprland.lua has loaded change_wallpaper.lua.
    local wallpaper = rawget(_G, "HYPR_WALLPAPER") or {}
    local wallpaper_enabled = wallpaper.dir ~= nil and wallpaper.dir ~= ""
    if wallpaper_enabled then
        hl.exec_cmd(hyprscripts .. "/change_wallpaper.sh")
    end
    -- Start Pyprland for Scratchpad-Terminal
    hl.exec_cmd("pypr")
    -- Persistent Clipboard
    hl.exec_cmd("wl-clip-persist --clipboard regular")
    hl.exec_cmd("wl-clipboard-history -t")
    -- Idle locking. A second hypridle steals org.freedesktop.ScreenSaver and then
    -- misses browser idle inhibits, so exactly one instance must run. An enabled
    -- unit may not be active yet (graphical-session.target or WAYLAND_DISPLAY
    -- missing in the user manager), so hand it the session environment and start
    -- it explicitly; `start` is a no-op when it already runs. Without the unit,
    -- only a hypridle owned by this user counts as running.
    hl.exec_cmd("if systemctl --user is-enabled --quiet hypridle.service; then "
        .. "systemctl --user import-environment WAYLAND_DISPLAY XDG_CURRENT_DESKTOP HYPRLAND_INSTANCE_SIGNATURE; "
        .. "systemctl --user start hypridle.service; "
        .. "elif ! pgrep -u \"$(id -u)\" -x hypridle >/dev/null; then exec hypridle; fi")
    hl.exec_cmd("systemctl --user start app-org.kde.xwaylandvideobridge@autostart.service")
    -- Mouse with additional buttons: set vars.mouse locally
    -- (name from `libinput list-devices`) to autoload its input-remapper preset.
    if vars.mouse and vars.mouse ~= "" then
        hl.exec_cmd("input-remapper-control --command autoload --device " .. shell.quote(vars.mouse))
    end
    -- Cursor theme
    hl.exec_cmd("hyprctl setcursor " .. (vars.cursor or "rose-pine-hyprcursor") .. " 24")

    -- Start Apps Workspace 1
    hl.exec_cmd("[workspace 1 silent] " .. (vars.editor or "zeditor"))
    -- Start Apps Workspace 2
    hl.exec_cmd("[workspace 2 silent] " .. (vars.browser or "zen-browser"))
    -- Start Apps Workspace 3
    hl.exec_cmd("[workspace 3 silent] kitty --session ~/.config/kitty/my_layout.conf")

    -- Should start in system tray
    hl.exec_cmd("hyprsunset")
    -- Used for tray, Bluetooth in the status bar (waybar)
    hl.exec_cmd("blueman-applet")
    hl.exec_cmd("blueman-tray")
    -- Input method framework, used by the keyboard layout toggle
    hl.exec_cmd("fcitx5")
    hl.exec_cmd("sleep 1; " .. hyprscripts .. "/Startup_check.sh" .. (wallpaper_enabled and " --check-wallpaper" or ""))
end)
