local vars = rawget(_G, "HYPR_VARS") or {}

hl.config({
    input = {
        -- Keyboard layout; set yours in sources_specific_lua/input.lua.
        kb_layout = "us",
        kb_variant = "",
        kb_model = "",
        kb_options = "numpad:pc",
        kb_rules = "",
        numlock_by_default = true,
        follow_mouse = 1,
        -- -1.0 - 1.0, 0 means no modification.
        sensitivity = 0.0,
        accel_profile = "flat",
        force_no_accel = true,
        scroll_factor = 0.5,
        touchpad = {
            natural_scroll = false,
        },
    },
    cursor = {
        no_hardware_cursors = 1,
    },
})

-- Per-device rule only when vars.mouse names a device (`hyprctl devices`).
if vars.mouse and vars.mouse ~= "" then
    hl.device({
        name = vars.mouse,
        sensitivity = 0,
    })
end
