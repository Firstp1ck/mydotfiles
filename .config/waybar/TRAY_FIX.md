# Wine / Battle.net empty tray menu

Waybar 0.15.0 creates a GTK menu for any nonempty StatusNotifierItem `Menu`
path. Wine exports `/NO_DBUSMENU`, which has no `com.canonical.dbusmenu`
layout. Waybar then opens an empty popup instead of calling `ContextMenu`.

`patches/tray-native-context-menu.patch` backports the layout check from
[upstream Waybar](https://github.com/Alexays/Waybar/blob/master/src/modules/sni/item.cpp).
Items with a real layout retain their GTK menus; other items use their native
context menu.

The Hyprland Battle.net rules apply launcher placement only to windows that
are not already floating. Small native tray menus retain their size and move
to the visible workspace when reopened; Wine otherwise reuses their previous
workspace. The popup check uses the observed menu's small size (up to 500 by
600), since Wine gives it the same class and title as the launcher.
After moving the popup, the hook gives it keyboard focus so Escape reaches
the native menu. Hyprland 0.56.2 can report Wine's popup focused
while actual X11 focus stays on the root window. `focus_bnet_tray_menu.sh`
uses `xdotool` to finish X11 focus, matching only a small visible Battle.net
window belonging to the same process. This requires `xdotool`.
The hook suppresses cursor warping only during its focus call, then restores
the existing preference, so opening the menu leaves the pointer in place.
Since the Wine popup does not grab Wayland pointer events, left/right clicks
outside its bounds also request that only the popup close. These mouse bindings
pass the click through to its normal target and leave clicks inside the menu alone.

Run `~/.config/waybar/scripts/build_tray_fix.sh` to rebuild the local binary
after dependency changes. This needs Waybar's build dependencies, Meson,
Ninja, curl, and patch. The launcher selects
`~/.local/lib/waybar-tray-fix/bin/waybar` when available.

### Workspace IPC compatibility

`build_tray_fix.sh` pins Waybar 0.15.0, whose `hyprland/workspaces` module
reads the integer workspace `id` from Hyprland IPC. Since Hyprland PR #16140
(Hyprland 0.57.0), the JSON carries `id` only for numbered workspaces; named
and special workspaces have only `address`, `type` and `name`. Waybar 0.15.0
then reads their id as 0, so with the patched build named workspaces can show
the wrong active state or window count. Numbered workspaces, which this setup
uses, are unaffected. This follows from the upstream sources and was not
tested on a live session; check named workspaces with both the patched and
the distribution build before relying on them.

To undo, remove that binary and restart Waybar. The launcher falls back to the
distribution package. `WAYBAR_BIN=/usr/bin/waybar` also overrides the selection.
