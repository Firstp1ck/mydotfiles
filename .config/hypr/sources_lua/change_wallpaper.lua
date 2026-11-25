-- Wallpaper directory and output order used by scripts/change_wallpaper.sh.
-- An empty monitor list applies the wallpaper to every output. Override in
-- sources_specific_lua/change_wallpaper.lua.
_G.HYPR_WALLPAPER = {
    dir = (os.getenv("HOME") or "") .. "/Pictures/Wallpapers",
    monitors = {},
}
