local vars = rawget(_G, "HYPR_VARS") or {}
local hyprscripts = vars.hyprscripts or "~/.config/hypr/scripts"

local mainMod = "SUPER"
local mainMod1 = "CTRL"
local mainMod2 = "SHIFT"
local mainMod3 = "ALT"

-- NUMLOCK Enter key
local ENTER = "code:104"
-- Home key
local HOME = "code:110"
-- Less key
local LESS = "code:94"
-- Key left of 1 (grave on US layouts); a keycode works on every layout
local DOUBLES = "code:49"

local function combo(mods, key)
    if mods == nil or mods == "" then
        return key
    end
    return mods .. " + " .. key
end

local function bind_exec(mods, key, cmd, opts)
    hl.bind(combo(mods, key), hl.dsp.exec_cmd(cmd), opts)
end

local function bind_dispatch(mods, key, dispatcher, args, opts)
    local cmd = "hyprctl dispatch " .. dispatcher
    if args ~= nil and args ~= "" then
        cmd = cmd .. " " .. args
    end
    hl.bind(combo(mods, key), function()
        hl.exec_cmd(cmd)
    end, opts)
end

-- Open Programs
bind_exec(
    mainMod,
    "SPACE",
    "pkill wofi || XDG_DATA_DIRS=$HOME/.local/share/flatpak/exports/share:/var/lib/flatpak/exports/share:/usr/local/share:/usr/share:$HOME/.local/share "
        .. (vars.menu or "wofi --show drun"),
    { description = "Open app launcher and tools" }
)
-- bind_exec(mainMod, "SPACE", "pkill wofi || " .. (vars.menu or "wofi --show drun"), { description = "Open app launcher" })
-- bind_exec(mainMod1, "Y", (vars.terminal or "alacritty") .. " --command " .. (vars.multiplex or "zellij"))
bind_exec(mainMod1, "Y", (vars.terminal or "kitty") .. " -e " .. (vars.multiplex or "zellij"))
bind_exec(mainMod, "E", vars.fileManager or "dolphin")
bind_exec(mainMod, "F", vars.browser or "zen-browser")
bind_exec(mainMod, "C", vars.editor or "cursor")
bind_exec(mainMod, "T", "Telegram")
bind_exec(mainMod, "A", vars.whatsapp or "WEBKIT_DISABLE_COMPOSITING_MODE=1 wasistlos", { description = "Open WhatsApp" })
bind_exec(mainMod, "D", vars.voice or "discord", { description = "Open Discord" })
bind_exec(mainMod, "G", vars.git or "github-desktop")
bind_exec(mainMod, "J", vars.colorPicker or "hyprpicker --autocopy --format hex", { description = "Pick screen color" })
bind_exec(mainMod, "K", vars.calendar or (hyprscripts .. "/float_calendar.sh"))
bind_exec(mainMod, ENTER, vars.calc or "qalculate-gtk")
bind_exec(mainMod .. " + " .. mainMod1, "W", "waypaper")
bind_exec(mainMod, LESS, "sleep 0.1 && swaync-client -t -sw", { description = "Toggle notification center" })

-- SwayNC's full-screen surface respects Waybar's reserved area. Close it on
-- clicks in that uncovered strip too, without consuming Waybar's own clicks.
hl.bind("mouse:272", function()
    local cursor = hl.get_cursor_pos()
    if not cursor then return end

    for _, layer in ipairs(hl.get_layers()) do
        if layer.namespace == "swaync-control-center" and layer.mapped
            and layer.keyboard_interactivity == 1 then
            if cursor.x < layer.x or cursor.x >= layer.x + layer.w
                or cursor.y < layer.y or cursor.y >= layer.y + layer.h then
                hl.exec_cmd("swaync-client --close-panel --skip-wait")
            end
            return
        end
    end
end, { non_consuming = true, release = true, description = "Close notification center outside its surface" })

bind_exec(
    mainMod .. " + " .. mainMod2,
    "W",
    (vars.browser or "zen-browser") .. " /usr/share/doc/arch-wiki/html/en/Table_of_contents.html",
    { description = "Open local ArchWiki" }
)

-- Window Behavior
hl.bind(combo(mainMod, "X"), hl.dsp.window.close())
hl.bind(combo(mainMod, "Q"), hl.dsp.window.fullscreen_state({ internal = 3, client = 0, action = "toggle" }))
hl.bind(combo(mainMod, "B"), hl.dsp.window.pseudo())
hl.bind(combo(mainMod, "N"), hl.dsp.layout("togglesplit"))
hl.bind(combo(mainMod .. " + " .. mainMod1, "G"), hl.dsp.group.toggle())
hl.bind(combo(mainMod3, "tab"), hl.dsp.group.next())

-- Pyprland scratchpads
bind_exec(mainMod .. " + " .. mainMod1, "X", "pypr toggle term")
bind_exec(mainMod .. " + " .. mainMod1, "V", "pypr toggle volume")

-- Keyboard Layout
bind_exec(mainMod .. " + " .. mainMod1, LESS, hyprscripts .. "/toggle_keyboardlayouts.sh")
bind_exec(mainMod .. " + " .. mainMod1, DOUBLES, hyprscripts .. "/toggle_keyboardlayouts.sh")

-- Screenshots
bind_exec(mainMod, "Y", (vars.screenshot or "hyprshot --mode") .. " window --raw | satty --filename -", { description = "Screenshot active window" })
bind_exec(mainMod, HOME, (vars.screenshot or "hyprshot --mode") .. " output --raw | satty --filename -", { description = "Screenshot current monitor" })
bind_exec("", HOME, (vars.screenshot or "hyprshot --mode") .. " region --raw | satty --filename -", { description = "Screenshot selected region" })

-- Custom Hyprscript Keybindings
bind_exec(mainMod, "H", hyprscripts .. "/toggle_waybar.sh")
bind_exec(mainMod, "V", hyprscripts .. "/toggle_floating.sh")
bind_exec(mainMod, "W", hyprscripts .. "/change_wallpaper.sh")
bind_exec(mainMod .. " + " .. mainMod1, "S", hyprscripts .. "/hyprsunset.sh")
hl.bind(
    combo(mainMod .. " + " .. mainMod1, "M"),
    hl.dsp.exec_cmd("kitty --start-as maximized -e " .. hyprscripts .. "/play_music.sh", { workspace = "7 silent" })
)
bind_exec(
    mainMod,
    DOUBLES,
    hyprscripts .. "/notes.sh"
)
bind_exec(mainMod .. " + " .. mainMod1, "C", hyprscripts .. "/launch_steam_fix.sh")
bind_exec(mainMod .. " + " .. mainMod2, "B", hyprscripts .. "/toggle_bluetooth.sh")

-- System Interactions
bind_exec(mainMod, "L", (vars.wayscripts or "~/.config/waybar/scripts") .. "/power_action.sh lock", { description = "Lock screen" })
bind_exec(mainMod, "M", (vars.wayscripts or "~/.config/waybar/scripts") .. "/power_action.sh logout", { description = "Logout" })
bind_exec(mainMod, "O", (vars.wayscripts or "~/.config/waybar/scripts") .. "/power_action.sh reboot", { description = "Reboot" })
bind_exec(mainMod, "P", (vars.wayscripts or "~/.config/waybar/scripts") .. "/power_action.sh shutdown", { description = "Shutdown" })

-- Focus Interactions
hl.bind(mainMod .. " + left", hl.dsp.focus({ direction = "left" }))
hl.bind(mainMod .. " + right", hl.dsp.focus({ direction = "right" }))
hl.bind(mainMod .. " + up", hl.dsp.focus({ direction = "up" }))
hl.bind(mainMod .. " + down", hl.dsp.focus({ direction = "down" }))

-- Temporarily disable global shortcuts
local cleanSubmapToggle = mainMod .. " + " .. mainMod1 .. " + L"
local cleanSubmapDebounce = false

hl.define_submap("clean", function()
    -- Non-empty registration bind. Avoid catchall: it consumes normal typing.
    hl.bind("F13", hl.dsp.no_op())
end)

hl.bind(cleanSubmapToggle, function()
    if cleanSubmapDebounce then
        return
    end

    cleanSubmapDebounce = true
    if hl.get_current_submap() == "clean" then
        hl.dispatch(hl.dsp.submap("reset"))
    else
        hl.dispatch(hl.dsp.submap("clean"))
    end

    hl.timer(function()
        cleanSubmapDebounce = false
    end, { timeout = 500, type = "oneshot" })
end, { submap_universal = true })

-- Switch workspaces F[1-10] and move active window with SHIFT + F[1-10]
for i = 1, 10 do
    hl.bind("F" .. i, hl.dsp.focus({ workspace = i }))
    hl.bind(mainMod2 .. " + F" .. i, hl.dsp.window.move({ workspace = i }))
end

-- Scroll through existing workspaces with mainMod + scroll
hl.bind(mainMod .. " + mouse_down", hl.dsp.focus({ workspace = "e+1" }))
hl.bind(mainMod .. " + mouse_up", hl.dsp.focus({ workspace = "e-1" }))

-- Move/resize windows with mainMod + LMB/RMB
hl.bind(mainMod .. " + mouse:272", hl.dsp.window.drag(), { mouse = true })
hl.bind(mainMod .. " + mouse:273", hl.dsp.window.resize(), { mouse = true })

-- Laptop multimedia interactions and LCD brightness
bind_exec("", "XF86AudioLowerVolume", "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%-", { locked = true, repeating = true })
bind_exec("", "XF86AudioRaiseVolume", "wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+", { locked = true, repeating = true })
bind_exec("", "XF86AudioMute", "wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle", { locked = true, repeating = true })
bind_exec("", "XF86AudioMicMute", "wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle", { locked = true, repeating = true })
bind_exec("", "XF86MonBrightnessUp", "brightnessctl s 10%+", { locked = true, repeating = true })
bind_exec("", "XF86MonBrightnessDown", "brightnessctl s 10%-", { locked = true, repeating = true })

-- Requires playerctl
bind_exec("", "XF86AudioNext", "playerctl next", { locked = true })
bind_exec("", "XF86AudioPrev", "playerctl previous", { locked = true })
bind_exec("", "XF86AudioPause", "playerctl play-pause", { locked = true, description = "Toggle media playback" })
bind_exec("", "XF86AudioPlay", "playerctl play-pause", { locked = true, description = "Toggle media playback" })
bind_exec("", "XF86AudioPause", "echo stop > /tmp/nightfall_control", { locked = true, description = "Stop Nightfall" })
bind_exec("", "XF86AudioPlay", "echo toggle > /tmp/nightfall_control", { locked = true, description = "Toggle Nightfall" })

-- Optional binds (OBS, replay buffer, dictation, game launchers) belong in
-- sources_specific_lua/keybindings.lua; see keybindings.lua.example there.
