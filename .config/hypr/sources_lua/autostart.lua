local vars = rawget(_G, "HYPR_VARS") or {}
local hyprscripts = vars.hyprscripts or "~/.config/hypr/scripts"
local wayscripts = vars.wayscripts or "~/.config/waybar/scripts"

-- Optional per-machine starts (game launchers, recorder, voice helpers and
-- similar) belong in sources_specific_lua/autostart.lua; see the example there.
hl.on("hyprland.start", function()
    -- Use KDE's working Polkit agent; running both agents conflicts.
    -- hl.exec_cmd("systemctl --user start hyprpolkitagent")
    hl.exec_cmd([[hyprctl keyword input:kb_numlock true && date "+%Y-%m-%d %H:%M:%S" > /tmp/numlock-set]])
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
    hl.exec_cmd(hyprscripts .. "/change_wallpaper.sh")
    -- Start Pyprland for Scratchpad-Terminal
    hl.exec_cmd("pypr")
    -- Persistent Clipboard
    hl.exec_cmd("wl-clip-persist --clipboard regular")
    hl.exec_cmd("wl-clipboard-history -t")
    -- hypridle is started by its systemd user unit (hypridle.service).
    -- A second instance here steals org.freedesktop.ScreenSaver, so the unit's
    -- instance never sees browser D-Bus idle inhibits and locks during video.
    hl.exec_cmd("systemctl --user start app-org.kde.xwaylandvideobridge@autostart.service")
    -- Mouse with additional buttons: set vars.mouse locally
    -- (name from `libinput list-devices`) to autoload its input-remapper preset.
    if vars.mouse and vars.mouse ~= "" then
        hl.exec_cmd("input-remapper-control --command autoload --device " .. string.format("%q", vars.mouse))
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
    hl.exec_cmd([[sleep 1; ]] .. hyprscripts .. "/Startup_check.sh")
end)
