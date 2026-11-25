local function rule(name, match, effects)
    local r = { name = name, match = match }
    for k, v in pairs(effects) do
        r[k] = v
    end
    hl.window_rule(r)
end

-- Pyprland scratchpads window rules
-- These explicit window rules are needed for pyprland scratchpads to work correctly.
-- Windows must be set to float for pyprland to control positioning and animation.
-- rule("pypr-term-top-float", { class = "alacritty.term-top" }, { float = true })
rule("pypr-term-top-float", { class = "kitty.term-top" }, { float = true })
rule("pypr-pavucontrol-float", { class = "org.pulseaudio.pavucontrol" }, { float = true })
rule("chatgpt-wake-log-float", { class = "chatgpt-wake-log" }, { float = true })

-- Workspace assignments
rule("workspace-browser", { class = "zen" }, { workspace = "2 silent" })
rule("workspace-discord", { class = "discord" }, { workspace = "4 silent" })
rule("workspace-telegram", { class = "org.telegram.desktop" }, { workspace = "4 silent" })
rule("workspace-whatsapp", { class = "wasistlos" }, { workspace = "4 silent" })
rule("workspace-t3-code", { class = "^com\\.t3tools\\.T3Code$" }, { workspace = "5 silent" })
rule("workspace-wow-1", { class = "^(steam_app_default)$", title = "^(World of Warcraft)$" }, { workspace = "5" })
rule("workspace-wow-2", { class = "steam_proton", title = "^(World of Warcraft)$" }, { workspace = "5" })
rule("workspace-wow-3", { class = "steam_proton", title = "^(WORLD OF WARCRAFT)$" }, { workspace = "5" })
-- Newer Wine/Proton builds name the X11 class after the executable.
rule("workspace-wow-exe", { class = "^(wow\\.exe)$" }, { workspace = "5" })
rule("workspace-lmstudio", { class = "LM Studio" }, { workspace = "5" })
rule("workspace-lutris", { class = "net.lutris.Lutris" }, { workspace = "6" })
rule("workspace-tsm", { class = "^(TradeSkillMaster|tsmapplication\\.exe)$" }, { workspace = "6" })
rule("workspace-curseforge", { class = "CurseForge" }, { workspace = "6" })
-- Wine's fixed-size tray menus share the launcher's class/title and already float.
rule("workspace-bnet", { class = "^(steam_app_default|battle\\.net\\.exe)$", title = "^(Battle\\.net)$", float = false }, { workspace = "6 silent" })
rule("workspace-tor", { class = "Tor Browser" }, { workspace = "7" })
rule("workspace-steam", { class = "steam" }, { workspace = "6 silent" })
rule("workspace-no-mans-sky", { class = "steam_app_275850" }, { workspace = "5" })
-- Pre-warmed ChatGPT voice window (chatgpt_voice_launch.py); its app-mode class is fixed by Chromium.
-- The name must match SPECIAL_WORKSPACE in the launcher. The manual login window is a normal
-- Chromium window and stays visible.
rule("chatgpt-voice-hidden", { class = "^chrome-chatgpt\\.com__-Default$" }, { workspace = "special:chatgpt silent" })

-- Fix some dragging issues with XWayland
rule(
    "fix-xwayland-drags",
    { class = "^$", title = "^$", xwayland = true, float = true, fullscreen = false, pin = false },
    { no_focus = true }
)

-- XWayland video bridge window rules
rule("xwaylandvideobridge-opacity", { class = "xwaylandvideobridge" }, { opacity = "0.0 override" })
rule("xwaylandvideobridge-no-anim", { class = "xwaylandvideobridge" }, { no_anim = true })
rule("xwaylandvideobridge-no-focus-1", { class = "xwaylandvideobridge" }, { no_focus = true })
rule("xwaylandvideobridge-max-size", { class = "xwaylandvideobridge" }, { max_size = "1 1" })
rule("xwaylandvideobridge-no-blur", { class = "xwaylandvideobridge" }, { no_blur = true })
rule("xwaylandvideobridge-no-focus-2", { class = "xwaylandvideobridge" }, { no_focus = true })

-- Change to default tiling
rule("tsm-float", { class = "^(TradeSkillMaster|tsmapplication\\.exe)$" }, { float = true })
rule("tsm-center", { class = "^(TradeSkillMaster|tsmapplication\\.exe)$" }, { center = true })
rule("steam-default-tile", { class = "^(steam_app_default)$", float = false }, { tile = true })

-- Shared by autostart and keybindings. Keep Battle.net after the generic Steam tiling rule.
local launcher_size = { "monitor_w*0.7", "monitor_h*0.7" }
rule("steam-launcher-placement", { class = "^steam$", title = "^Steam$" }, {
    float = true,
    size = launcher_size,
    move = { "monitor_w-window_w-3", 44 },
})
rule("steam-friends-list", { class = "^steam$", title = "^(Friends List|Freundesliste)$" }, {
    float = true,
    size = { 405, 1010 },
})
rule("bnet-launcher-placement", { class = "^(steam_app_default|battle\\.net\\.exe)$", title = "^Battle\\.net$", float = false }, {
    float = true,
    size = launcher_size,
    move = { 3, "monitor_h-window_h-3" },
})

-- Wine reuses its small tray-menu window, retaining its previous workspace.
-- Put each reopened menu on the visible workspace without moving the launcher.
local bnet_tray_menu
hl.on("window.open", function(w)
    if not w.xwayland or w.title ~= "Battle.net" then return end
    if w.class ~= "steam_app_default" and w.class ~= "battle.net.exe" then return end
    if not w.floating or w.size.x > 500 or w.size.y > 600 then return end
    local monitor = hl.get_monitor_at_cursor()
    local workspace = monitor and hl.get_active_workspace(monitor)
    if workspace then
        bnet_tray_menu = w
        hl.dispatch(hl.dsp.window.move({ window = w, workspace = workspace, follow = false }))
        -- Wait for the tray click's focus handling to finish before focusing
        -- the native menu, so Escape reaches it.
        hl.timer(function()
            if not w.mapped then return end
            -- The focus dispatcher normally warps the pointer into the window.
            -- Suppress that only for this focus operation, restoring the preference.
            local no_warps = hl.get_config("cursor.no_warps")
            hl.config({ cursor = { no_warps = true } })
            local focused, focus_error = pcall(hl.dispatch, hl.dsp.focus({ window = w }))
            hl.config({ cursor = { no_warps = no_warps } })
            if not focused then error(focus_error) end
            -- Hyprland 0.56.2 can leave actual X11 focus on the root window for
            -- Wine's input=False / WM_TAKE_FOCUS windows. Complete that focus.
            hl.exec_cmd(string.format("%q %d",
                os.getenv("HOME") .. "/.config/hypr/scripts/focus_bnet_tray_menu.sh", w.pid))
        end, { timeout = 100, type = "oneshot" })
    end
end)

hl.on("window.close", function(w)
    if bnet_tray_menu and bnet_tray_menu.address == w.address then bnet_tray_menu = nil end
end)

-- The Wine popup does not grab Wayland pointer events. Dismiss it on an outside
-- click while letting that click reach its normal target.
local function dismiss_bnet_menu_outside()
    local w = bnet_tray_menu
    local p = hl.get_cursor_pos()
    if not w or not w.mapped or not p then return end
    if p.x >= w.at.x and p.x < w.at.x + w.size.x
        and p.y >= w.at.y and p.y < w.at.y + w.size.y then return end
    bnet_tray_menu = nil
    hl.dispatch(hl.dsp.window.close({ window = w }))
end
for _, button in ipairs({ "mouse:272", "mouse:273" }) do
    hl.bind(button, dismiss_bnet_menu_outside, {
        non_consuming = true,
        description = "Dismiss Battle.net tray menu on outside click",
    })
end

rule("blueman-manager-float", { class = "blueman-manager" }, { float = true })
rule("blueman-manager-center", { class = "blueman-manager" }, { center = true })
rule("nm-editor-float", { class = "nm-connection-editor" }, { float = true })
rule("nm-editor-center", { class = "nm-connection-editor" }, { center = true })
rule("qbittorrent-float", { class = "org.qbittorrent.qBittorrent" }, { float = true })
rule("qbittorrent-center", { class = "org.qbittorrent.qBittorrent" }, { center = true })
rule("input-remapper-float", { class = "input-remapper-gtk" }, { float = true })
rule("input-remapper-center", { class = "input-remapper-gtk" }, { center = true })
rule("waypaper-float", { class = "waypaper" }, { float = true })
rule("waypaper-center", { class = "waypaper" }, { center = true })
rule("filelight-float", { class = "org.kde.filelight" }, { float = true })
rule("filelight-center", { class = "org.kde.filelight" }, { center = true })
rule("gparted-float", { class = "GParted" }, { float = true })
rule("polychromatic-float", { class = "polychromatic" }, { float = true })
rule("polychromatic-center", { class = "polychromatic" }, { center = true })
rule("tk-float", { class = "Tk" }, { float = true })
rule("tk-center", { class = "Tk" }, { center = true })
rule("tor-float", { class = "Tor Browser" }, { float = true })
rule("tor-launcher-settings-float", { class = "python3", title = "^Tor Browser Launcher (Settings|Einstellungen)$" }, { float = true })
rule("filezilla-float", { class = "filezilla" }, { float = true })
rule("filezilla-center", { class = "filezilla" }, { center = true })
rule("filezilla-size", { class = "filezilla" }, { size = "1330 800" })
rule("qalculate-float", { class = "qalculate-gtk" }, { float = true })
-- rule("notes-float", { class = "alacritty", title = "Notes" }, { float = true })
rule("notes-float", { class = "kitty", title = "Notes" }, { float = true })
-- rule("notes-center", { class = "alacritty", title = "Notes" }, { center = true })
rule("notes-center", { class = "kitty", title = "Notes" }, { center = true })
rule("clipgrab-float", { class = "org.clipgrab.clipgrab" }, { float = true })
rule("clipgrab-center", { class = "org.clipgrab.clipgrab" }, { center = true })
rule("libreoffice-calc-tile", { class = "libreoffice-calc" }, { tile = true })
rule("libreoffice-writer-tile", { class = "libreoffice-writer" }, { tile = true })
rule("wshowkeys-float", { class = "wshowkeys" }, { float = true })
-- rule("calcurse-float", { class = "alacritty", title = "calcurse" }, { float = true })
rule("calcurse-float", { class = "kitty", title = "calcurse" }, { float = true })
rule("psensor-float", { class = "psensor" }, { float = true })
rule("psensor-center", { class = "psensor" }, { center = true })
rule("showmethekey-float", { class = "showmethekey-gtk" }, { float = true })
rule("showmethekey-move", { class = "showmethekey-gtk" }, { move = "100 100" })
rule("conky-float", { class = "^(conky)$" }, { float = true })
rule("conky-no-focus", { class = "^(conky)$" }, { no_focus = true })
rule("conky-pin", { class = "^(conky)$" }, { pin = true })
rule("conky-move", { class = "^(conky)$" }, { move = "20 40" })
rule("github-desktop-float", { class = "GitHub Desktop" }, { float = true })

-- Wofi layer rule
hl.layer_rule({
    name = "wofi-dim-around",
    match = { namespace = "wofi" },
    dim_around = true,
})
