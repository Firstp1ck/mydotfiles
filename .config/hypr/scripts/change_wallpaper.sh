#!/usr/bin/env bash

# Change wallpaper script for hyprpaper
# This script randomly selects a wallpaper from a configured directory and applies it to all monitors.
# It handles hyprpaper's hanging IPC commands by running them in background and cleaning up afterwards.
# Compatible with hyprpaper 0.8.0+ (uses new IPC format: 'monitor, path, fit_mode')

# shellcheck disable=SC1090

# Wallpaper settings come from the Hyprland Lua config: the tracked default,
# then the untracked machine override when it exists.
LUA_DEFAULT_FILE="${HOME}/.config/hypr/sources_lua/change_wallpaper.lua"
LUA_LOCAL_FILE="${HOME}/.config/hypr/sources_specific_lua/change_wallpaper.lua"
if ! command -v lua >/dev/null 2>&1; then
  echo "Error: lua is required to read $LUA_DEFAULT_FILE" >&2
  exit 1
fi
if [ ! -f "$LUA_DEFAULT_FILE" ]; then
  echo "Config file not found: $LUA_DEFAULT_FILE" >&2
  exit 1
fi
MONITORS=()
WALLPAPER_DIR=""
eval "$(lua -e '
for i = 0, #arg do
  local f = io.open(arg[i], "r")
  if f then f:close(); dofile(arg[i]) end
end
local cfg = rawget(_G, "HYPR_WALLPAPER") or {}
local function shell_quote(value)
  value = tostring(value or "")
  return "'"'"'" .. value:gsub("'"'"'", "'"'"'\\'"'"''"'"'") .. "'"'"'"
end

print("WALLPAPER_DIR=" .. shell_quote(cfg.dir))
for _, monitor in ipairs(cfg.monitors or {}) do
  print("MONITORS+=(" .. shell_quote(monitor) .. ")")
end
' "$LUA_DEFAULT_FILE" "$LUA_LOCAL_FILE")"

# Ensure hyprpaper is running and IPC is working
# In hyprpaper 0.8.0, we need to test IPC connectivity, not just process existence
ensure_hyprland_env() {
  local uid runtime_dir hypr_dir sig wayland_sock

  uid="$(id -u)"
  runtime_dir="${XDG_RUNTIME_DIR:-/run/user/${uid}}"
  export XDG_RUNTIME_DIR="$runtime_dir"

  if [ -z "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]; then
    for hypr_dir in "$runtime_dir"/hypr/*; do
      if [ -d "$hypr_dir" ]; then
        sig="${hypr_dir##*/}"
        if [ -S "$hypr_dir/.socket2.sock" ] || [ -S "$hypr_dir/.socket.sock" ]; then
          export HYPRLAND_INSTANCE_SIGNATURE="$sig"
          break
        fi
      fi
    done
  fi

  if [ -z "${WAYLAND_DISPLAY:-}" ]; then
    for wayland_sock in "$runtime_dir"/wayland-*; do
      if [ -S "$wayland_sock" ]; then
        export WAYLAND_DISPLAY="${wayland_sock##*/}"
        break
      fi
    done
  fi
}

start_hyprpaper_in_session() {
  # Start hyprpaper *inside* the active Hyprland session.
  # This avoids launching wlroots clients without the right logind/seat context.
  # A Lua config accepts only Lua dispatch expressions.
  hyprctl dispatch 'hl.dsp.exec_cmd("hyprpaper")' >/dev/null 2>&1
}

start_hyprpaper() {
  if pgrep -x hyprpaper >/dev/null 2>&1; then
    return 0
  fi

  echo "hyprpaper is not running; starting hyprpaper..." >&2
  start_hyprpaper_in_session
  sleep 0.5

  if pgrep -x hyprpaper >/dev/null 2>&1; then
    return 0
  fi

  # Fallback for manual script runs where Hyprland dispatch did not spawn it.
  nohup hyprpaper >/tmp/hyprpaper-change-wallpaper.log 2>&1 &
  sleep 0.5
  pgrep -x hyprpaper >/dev/null 2>&1
}

ensure_hyprpaper_ready() {
  local max_attempts=30
  local attempt=0

  ensure_hyprland_env

  # If we can't talk to Hyprland at all, don't try to launch hyprpaper.
  if ! hyprctl monitors >/dev/null 2>&1; then
    echo "Error: hyprctl cannot connect (missing/incorrect Hyprland session environment)" >&2
    return 1
  fi

  # Ensure hyprpaper is running before trying IPC commands.
  if ! start_hyprpaper; then
    echo "Error: failed to start hyprpaper" >&2
    return 1
  fi

  # Test IPC with the actual wallpaper command. A no-arg hyprctl call can return
  # "not enough args" before it has contacted hyprpaper, so it is not a real IPC check.
  while [ $attempt -lt $max_attempts ]; do
    if pgrep -x hyprpaper >/dev/null 2>&1; then
      local ipc_test_out
      ipc_test_out="$(hyprctl hyprpaper wallpaper ", $WALLPAPER, cover" 2>&1 || true)"

      if [ -z "$ipc_test_out" ] || printf '%s' "$ipc_test_out" | grep -qiE "ok|applied|success"; then
        return 0
      elif printf '%s' "$ipc_test_out" | grep -qi "failed to connect"; then
        # IPC not working, restart hyprpaper and wait for IPC.
        pkill -x hyprpaper 2>/dev/null
        sleep 0.3
        start_hyprpaper || return 1
      else
        # Give it more time to initialize.
        sleep 0.2
      fi
    else
      start_hyprpaper || return 1
    fi
    attempt=$((attempt + 1))
  done
  return 1
}

# The randomizer is opt-in: sources_lua/change_wallpaper.lua ships an empty
# directory, and sources_specific_lua/change_wallpaper.lua sets one.
if [ -z "$WALLPAPER_DIR" ]; then
  echo "Wallpaper randomizer is not configured; set dir in ~/.config/hypr/sources_specific_lua/change_wallpaper.lua" >&2
  exit 0
fi

# Get a random wallpaper
WALLPAPER=$(find "$WALLPAPER_DIR" -type f \( -iname "*.jpg" -o -iname "*.png" -o -iname "*.webp" -o -iname "*.jpeg" \) 2>/dev/null | shuf -n 1)

# Check if we found a wallpaper
if [ -z "$WALLPAPER" ]; then
  echo "Error: No wallpaper found in $WALLPAPER_DIR" >&2
  exit 1
fi

if ! ensure_hyprpaper_ready; then
  echo "Error: hyprpaper IPC not ready after 6 seconds" >&2
  exit 1
fi

# Clean up any old hanging processes from previous runs
pkill -f "hyprctl.*hyprpaper" 2>/dev/null
sleep 0.1

# Set fallback wallpaper target first (empty monitor selector).
# This follows current hyprpaper IPC docs and avoids "no target" on
# dynamic outputs until monitor-specific assignments are applied.
hyprctl hyprpaper wallpaper ", $WALLPAPER, cover" >/dev/null 2>&1 || true

# Set wallpaper on each listed monitor with retry logic; an empty list keeps
# the fallback target above, which covers every output.
# New hyprpaper 0.8.0 IPC format: 'monitor, path, fit_mode'
# fit_mode is optional and defaults to 'cover' if omitted
for monitor in "${MONITORS[@]}"; do
  retry_count=0
  max_retries=3
  success=false

  while [ $retry_count -lt $max_retries ] && [ "$success" = false ]; do
    # New format requires spaces: monitor, path, fit_mode
    wallpaper_out="$(hyprctl hyprpaper wallpaper "$monitor, $WALLPAPER, cover" 2>&1 || true)"
    if [ -z "$wallpaper_out" ]; then
      success=true
    elif echo "$wallpaper_out" | grep -qiE "ok|applied|success"; then
      success=true
    else
      retry_count=$((retry_count + 1))
      if [ $retry_count -lt $max_retries ]; then
        sleep 0.1
      fi
    fi
  done

  if [ "$success" = false ]; then
    echo "Error: Failed to set wallpaper on $monitor after $max_retries attempts" >&2
    [ -n "${wallpaper_out:-}" ] && echo "hyprpaper output: $wallpaper_out" >&2
  fi
done

# Note: listactive command was removed in hyprpaper 0.8.0
# We can't retrieve current wallpaper via IPC anymore
CURRENT_WALL="(unavailable - listactive removed in hyprpaper 0.8.0)"

# Create timestamp file for autostart checks
touch /tmp/wallpaper-change-ran

echo "Current wallpaper: $CURRENT_WALL"
echo "New wallpaper: $WALLPAPER"
