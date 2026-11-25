-- Wallpaper directory and output order used by scripts/change_wallpaper.sh.
-- An empty dir keeps the randomizer and its startup check off; set one in
-- sources_specific_lua/change_wallpaper.lua. An empty monitor list applies
-- the wallpaper to every output.
_G.HYPR_WALLPAPER = {
    dir = "",
    monitors = {},
}
