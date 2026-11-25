-- Hyprland Lua entrypoint.
-- Tracked defaults live in sources_lua/. Machine-specific overrides live in
-- sources_specific_lua/, which is untracked; copy a *.lua.example there to
-- *.lua to use it. Each override loads right after the default it refines.

-- Only a missing override is skipped. A present file is loaded with require
-- so its syntax and runtime errors still surface in Hyprland's config errors.
local function require_local(module)
    local name = "sources_specific_lua." .. module
    if package.searchpath(name, package.path) then
        require(name)
    end
end

--- APP VARIABLES ---
---------------------
require("sources_lua.app_variables")
require_local("app_variables")

----------------
--- MONITORS ---
----------------
require("sources_lua.monitors")
require_local("monitors")

-----------------
--- AUTOSTART ---
-----------------
require("sources_lua.autostart")
require_local("autostart")

-----------------------------
--- ENVIRONMENT VARIABLES ---
-----------------------------
require("sources_lua.environment_variables")

---------------------
--- LOOK AND FEEL ---
---------------------
require("sources_lua.look_and_feel")

-------------
--- INPUT ---
-------------
require("sources_lua.input")
require_local("input")

-------------------
--- KEYBINDINGS ---
-------------------
require("sources_lua.keybindings")
require_local("keybindings")

------------------------------
--- WINDOWS AND WORKSPACES ---
------------------------------
require("sources_lua.windows_and_workspaces")
require_local("windows_and_workspaces")

--------------------------------
--- SPECIFIC SCRIPT SETTINGS ---
--------------------------------
require("sources_lua.change_wallpaper")
require_local("change_wallpaper")
