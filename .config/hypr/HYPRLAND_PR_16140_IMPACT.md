# Hyprland PR #16140 impact assessment

## Summary

[Hyprland PR #16140](https://github.com/hyprwm/Hyprland/pull/16140), "workspace: refactor workspace handling", merged on September 9, 2026.

The show-desktop script needs an update before using a Hyprland build containing this change. Most of the active Lua configuration appears unaffected. Waybar and Pyprland compatibility depends on their installed versions and remains unverified.

This assessment compares these dotfiles with PR head commit `d736ae717623336a60b6cc5758573c90d5d167cf`. It is a source review, not a live Hyprland test. Later upstream changes may alter these findings.

## Relevant upstream changes

- Workspace JSON objects in `hyprctl` monitor, client, and workspace output replace numeric `id` fields with string `address` and `type` fields.
- Workspace `name` remains available as a display name. Renaming a workspace no longer changes its stable identity.
- Numbered workspace `1` and named workspace `name:1` are distinct identities.
- The `name:` prefix remains supported, although ordinary named-workspace references no longer require it.
- Lua workspace objects gain `addressable_name`. Their `id` property remains populated for numbered workspaces but is `nil` for named and special workspaces.

Sources at the reviewed commit:

- [IPC output changes](https://github.com/hyprwm/Hyprland/blob/d736ae717623336a60b6cc5758573c90d5d167cf/src/ipc/s1/Commands.cpp)
- [Workspace query parsing](https://github.com/hyprwm/Hyprland/blob/d736ae717623336a60b6cc5758573c90d5d167cf/src/workspace/query/Query.cpp)
- [Workspace target resolution](https://github.com/hyprwm/Hyprland/blob/d736ae717623336a60b6cc5758573c90d5d167cf/src/state/workspace/Resolver.cpp)
- [Identity distinction tests](https://github.com/hyprwm/Hyprland/blob/d736ae717623336a60b6cc5758573c90d5d167cf/tests/workspace/Query.cpp)
- [Lua workspace properties](https://github.com/hyprwm/Hyprland/blob/d736ae717623336a60b6cc5758573c90d5d167cf/src/config/lua/objects/LuaWorkspace.cpp)

## Script incompatibility and its fix

File: `.config/hypr/scripts/minimize_per_workspace.sh`

The script hides the windows of the focused workspace in a special workspace and restores them on the next call. It is not bound by default. The optional bind (Super+S) is in `sources_specific_lua/keybindings.lua.example`.

### Restore targeted the wrong identity

The original restore command built the selector `name:<workspace name>`. On numbered workspace `1` this becomes `name:1`. The new query implementation distinguishes that named workspace from numbered workspace `1`, and upstream tests assert that `name:1` does not match numbered workspace `1`. Restoring hidden windows could therefore target a different workspace.

The script now restores to the bare number when the workspace name is all digits and keeps `name:` for named workspaces. A bare number selects the numbered workspace on releases before and after the PR.

### Display names are still used as identities

The script still:

- Reads `.activeWorkspace.name` from `hyprctl monitors -j`.
- Matches clients by `.workspace.name`.
- Uses that value for its state-file path and the temporary special-workspace name.

These fields still exist, so the reads do not fail. Display names stop being reliable identifiers once a workspace is renamed. A full migration would:

1. Read `.activeWorkspace.address` instead of `.activeWorkspace.name`.
2. Match clients using `.workspace.address`.
3. Use workspace `type` to detect special workspaces instead of the `special:` name prefix.
4. Base saved state on the stable identity.

A named workspace called `1` still needs `name:1` to be distinguished from numbered workspace `1`, so do not remove `name:` from every selector.

## Dependency compatibility risks

These are risks to check, not confirmed failures.

| Component | Configuration | Risk |
| --- | --- | --- |
| Waybar | `hyprland/workspaces` in `.config/waybar/config.jsonc`, format `{id}`, numeric sorting | A version that expects numeric workspace IDs in Hyprland IPC may need an update. Changing `{id}` alone may not fix internal parsing. |
| Pyprland | `.config/pypr/config.toml`, plugins `scratchpads`, `expose` and `shift_monitors` | Workspace-aware plugins may need updates for the new identity and IPC representation. |

Pyprland starts from `.config/hypr/sources_lua/autostart.lua`. Its terminal and volume scratchpads are bound in `.config/hypr/sources_lua/keybindings.lua`.

## Configuration that appears unaffected

No PR-specific migration was identified for:

- F1 to F10 workspace switching and Shift+F1 to F10 window movement in `sources_lua/keybindings.lua`.
- Existing-workspace scrolling with `e+1` and `e-1`.
- Numbered workspace rules, such as `"2 silent"`, in `sources_lua/windows_and_workspaces.lua`.
- Numbered startup workspace assignments in `sources_lua/autostart.lua`.
- Numbered monitor assignments in a local `sources_specific_lua/monitors.lua`, for example:

  ```lua
  hl.workspace_rule({ workspace = "1", monitor = "MONITOR_1", default = true })
  hl.workspace_rule({ workspace = "2", monitor = "MONITOR_2", default = true })
  ```

  These use numbered identities and keep working. Named rules such as `"name:music"` also keep working.
- `scripts/toggle_floating.sh`, which reads floating state and monitor geometry rather than workspace IDs.
- `scripts/change_wallpaper.sh`, which does not parse workspace identities.

Searches found no custom scripts reading the removed workspace `.id` fields. This does not cover internals of externally installed applications.

## Expected release version and timing

**Expected first stable release: v0.57.0, not v0.56.3.** This is a prediction based on release practice, not an announced target for this PR.

At the release-history check for this assessment, the latest published release and tag was v0.56.2. Neither v0.56.3 nor v0.57.0 was published. Recheck these facts before upgrading.

### Release workflow

- New development merges into `main`. PR #16140 merged there on September 9, 2026, as commit `e9e2f64ccfd53c5e0729f8266608c937bffebf7c`.
- Patch releases selectively backport changes instead of shipping everything on `main`. The [v0.56.1 release notes](https://github.com/hyprwm/Hyprland/releases/tag/v0.56.1) explicitly describe fixes backported onto v0.56.0. Recent patch-release targets include `v0.56.1-b` and `v0.56.2-b`.
- This large workspace refactor changes IPC compatibility, making the next feature release a more likely destination than a 0.56.x patch. An explicit backport could change that expectation.
- The [release artifact workflow](https://github.com/hyprwm/Hyprland/blob/main/.github/workflows/release.yaml) runs when a release is published or when manually triggered. It packages artifacts and does not schedule releases.
- The open `0.57` milestone had no due date, and PR #16140 had no assigned milestone at the check.

### Observed cadence

Dates from the [official release history](https://github.com/hyprwm/Hyprland/releases):

| Feature release | Published | Days since preceding listed release |
| --- | --- | --- |
| v0.52.0 | November 7, 2025 | Not listed |
| v0.53.0 | December 29, 2025 | 52 |
| v0.54.0 | February 27, 2026 | 60 |
| v0.55.0 | May 9, 2026 | 71 |
| v0.56.0 | July 20, 2026 | 72 |

These releases were roughly two to two-and-a-half months apart. Extrapolating from July 20 suggests September to early October 2026 for v0.57.0. This is a rough estimate, not a published deadline.

Patch releases arrive between feature releases. For example, v0.56.1 shipped on July 27 and v0.56.2 on August 5, respectively 7 and 16 days after v0.56.0. That does not establish a fixed patch schedule or guarantee a v0.56.3 release.

### Upgrade implications

| Build or version | Expected exposure to this PR |
| --- | --- |
| Stable v0.56.2 | Does not include the PR. |
| Future v0.56.3 | Unlikely to include it unless explicitly backported. Check final release notes. |
| v0.57.0 | Likely first stable release containing it, subject to final release contents. |
| `hyprland-git` or a build from `main` | A build containing the merged change is already affected, without waiting for a stable release. |

Plan the script migration and Waybar/Pyprland compatibility checks around v0.57.0 for stable packages. For development builds, check the actual commit rather than relying only on the version number. Distribution package availability may lag upstream releases.

## Before upgrading

- [ ] Test hide and restore with `minimize_per_workspace.sh` on a numbered and a named workspace, on each connected display.
- [ ] Confirm the installed Waybar version supports the new Hyprland workspace IPC.
- [ ] Confirm Pyprland compatibility, including scratchpads, expose and monitor shifting.
- [ ] Test F-key switching, window movement, workspace scrolling and application placement.
- [ ] Test Waybar workspace display and activation, plus both Pyprland scratchpads.

This is a source review. No runtime tests were run.
