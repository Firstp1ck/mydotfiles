#!/usr/bin/env bash
# Hide the windows of the focused workspace in a special workspace, and move
# them back on the next call.
set -uo pipefail

TMP_FILE="${XDG_RUNTIME_DIR:-/tmp}/hyprland-show-desktop"

if ! MONITORS_JSON=$(hyprctl monitors -j); then
  echo "minimize_per_workspace: hyprctl monitors failed" >&2
  exit 1
fi
active_field() {
  jq -r --arg f "$1" '[.[] | select(.focused == true)][0].activeWorkspace[$f] // "" | tostring' <<<"$MONITORS_JSON"
}
WS_ADDRESS=$(active_field address)
WS_ID=$(active_field id)
WS_TYPE=$(active_field type)
WS_NAME=$(active_field name)

if [[ -z "$WS_ADDRESS$WS_ID" || "$WS_TYPE" == special || "$WS_NAME" == special:* || "$WS_ADDRESS" == special:* ]]; then
  exit 0
fi

# Hyprland PR #16140 made workspace identity the `address` (with `type`); the
# display `name` can be renamed, and numbered workspace 1 differs from named
# workspace name:1. Older releases have only `id` and `name`, where named
# workspaces get unique negative ids. Selector and state key follow the stable
# identity on both.
if [[ "$WS_ID" =~ ^[0-9]+$ && "$WS_ID" -gt 0 ]]; then
  RESTORE_TARGET="$WS_ID"
  IDENTITY="numbered:$WS_ID"
elif [[ -n "$WS_ADDRESS" ]]; then
  RESTORE_TARGET="$WS_ADDRESS"
  [[ "$RESTORE_TARGET" == name:* ]] || RESTORE_TARGET="name:$RESTORE_TARGET"
  IDENTITY="named:$WS_ADDRESS"
else
  RESTORE_TARGET="name:$WS_NAME"
  IDENTITY="legacy-id:$WS_ID"
fi
if [[ -n "$WS_ADDRESS" ]]; then
  CLIENT_FILTER='.workspace.address == $addr'
else
  CLIENT_FILTER='(.workspace.id | tostring) == $id'
fi

# Hash the identity so names with "/" or spaces still give one safe file name.
KEY=$(printf '%s' "$IDENTITY" | sha1sum | cut -c1-16)
STATE_FILE="$TMP_FILE-$KEY"
HIDDEN_WORKSPACE="special:desktop-$KEY"

move_cmd() {
  printf 'dispatch hl.dsp.window.move({ workspace = "%s", window = "address:%s", follow = false });' "$1" "$2"
}

if [ -s "$STATE_FILE" ]; then
  readarray -t ADDRESS_ARRAY < <(tr -d ' \t\r' <"$STATE_FILE" | grep -v '^$')
  CMDS=""
  for address in "${ADDRESS_ARRAY[@]}"; do
    CMDS+=$(move_cmd "$RESTORE_TARGET" "$address")
  done

  if [[ -n "$CMDS" ]] && ! hyprctl --batch "$CMDS" >/dev/null; then
    echo "minimize_per_workspace: restore to $RESTORE_TARGET failed; kept $STATE_FILE" >&2
    exit 1
  fi

  # hyprctl reports a rejected dispatch only in its text, so check where the
  # windows are. Closed windows are dropped; ones still hidden stay saved.
  if ! CLIENTS_JSON=$(hyprctl clients -j); then
    echo "minimize_per_workspace: hyprctl clients failed; kept $STATE_FILE" >&2
    exit 1
  fi
  if ! STILL_HIDDEN=$(jq -r --arg hidden "$HIDDEN_WORKSPACE" \
    '.[] | select(.workspace.name == $hidden or .workspace.address == $hidden) | .address | ltrimstr("0x")' <<<"$CLIENTS_JSON"); then
    echo "minimize_per_workspace: could not parse hyprctl clients output; kept $STATE_FILE" >&2
    exit 1
  fi
  REMAINING=""
  for address in "${ADDRESS_ARRAY[@]}"; do
    if grep -qxF -- "${address#0x}" <<<"$STILL_HIDDEN"; then
      REMAINING+="$address"$'\n'
    fi
  done
  if [[ -n "$REMAINING" ]]; then
    printf '%s' "$REMAINING" >"$STATE_FILE"
    echo "minimize_per_workspace: some windows did not return to $RESTORE_TARGET; kept them in $STATE_FILE" >&2
    exit 1
  fi
  rm -f "$STATE_FILE"
else
  if ! CLIENTS_JSON=$(hyprctl clients -j); then
    echo "minimize_per_workspace: hyprctl clients failed" >&2
    exit 1
  fi
  HIDDEN_WINDOWS=$(jq -r --arg addr "$WS_ADDRESS" --arg id "$WS_ID" ".[] | select($CLIENT_FILTER) | .address" <<<"$CLIENTS_JSON")

  if [[ -z "$HIDDEN_WINDOWS" ]]; then
    exit 0
  fi

  CMDS=""
  TMP_ADDRESS=""
  while IFS= read -r address; do
    address=$(tr -d '[:space:]' <<<"$address")
    if [[ -n "$address" ]]; then
      TMP_ADDRESS+="$address"$'\n'
      CMDS+=$(move_cmd "$HIDDEN_WORKSPACE" "$address")
    fi
  done <<<"$HIDDEN_WINDOWS"

  # Save first, so a partly applied hide can still be restored.
  printf '%s' "$TMP_ADDRESS" >"$STATE_FILE"
  if ! hyprctl --batch "$CMDS" >/dev/null; then
    echo "minimize_per_workspace: hide failed; run again to restore from $STATE_FILE" >&2
    exit 1
  fi
fi
