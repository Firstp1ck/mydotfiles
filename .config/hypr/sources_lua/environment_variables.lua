local vars = rawget(_G, "HYPR_VARS") or {}

-- Hyprcursor Theme
hl.env("HYPRCURSOR_THEME", vars.cursor or "rose-pine-hyprcursor")
hl.env("HYPRCURSOR_SIZE", "24")

-- Xcursor Theme
hl.env("XCURSOR_THEME", vars.cursor or "rose-pine-hyprcursor")
hl.env("XCURSOR_SIZE", "24")

hl.env("QT_QPA_PLATFORMTHEME", "kde")
hl.env("XDG_SESSION_TYPE", "wayland")
hl.env("XDG_SESSION_DESKTOP", "Hyprland")
hl.env("XDG_MENU_PREFIX", "arch-")
hl.env("XDG_CURRENT_DESKTOP", "Hyprland")
hl.env("GDK_BACKEND", "wayland,x11")
hl.env("XDG_DATA_DIRS", "/usr/local/share:/usr/share:$HOME/.local/share")
hl.env("BROWSER", "zen")
hl.env("PYTHONHTTPSVERIFY", "1")

hl.config({
    debug = {
        disable_logs = false,
    },
})
