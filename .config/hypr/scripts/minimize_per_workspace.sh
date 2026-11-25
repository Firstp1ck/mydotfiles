#!/usr/bin/env bash

TMP_FILE="$XDG_RUNTIME_DIR/hyprland-show-desktop"

CURRENT_WORKSPACE=$(hyprctl monitors -j | jq -r '.[] | select(.focused == true) | .activeWorkspace | .name' | head -n1)

if [[ -z "$CURRENT_WORKSPACE" || "$CURRENT_WORKSPACE" == "null" || "$CURRENT_WORKSPACE" == special:* ]]; then
  exit 0
fi

# Since Hyprland PR #16140, numbered workspace "1" and named "name:1" are
# distinct, so a bare number is needed to restore to a numbered workspace.
if [[ "$CURRENT_WORKSPACE" =~ ^[0-9]+$ ]]; then
  RESTORE_TARGET="$CURRENT_WORKSPACE"
else
  RESTORE_TARGET="name:$CURRENT_WORKSPACE"
fi

if [ -s "$TMP_FILE-$CURRENT_WORKSPACE" ]; then
  # Restore windows
  CMDS=""
  readarray -t ADDRESS_ARRAY < <(grep -v '^$' "$TMP_FILE-$CURRENT_WORKSPACE")

  for address in "${ADDRESS_ARRAY[@]}"
  do
    address=$(echo "$address" | tr -d '[:space:]')
    if [[ -n "$address" ]]; then
      CMDS+="dispatch hl.dsp.window.move({ workspace = \"$RESTORE_TARGET\", window = \"address:$address\", follow = false });"
    fi
  done

  if [[ -n "$CMDS" ]]; then
    hyprctl --batch "$CMDS"
  fi

  rm "$TMP_FILE-$CURRENT_WORKSPACE"
else
  # Hide windows
  CMDS=""
  TMP_ADDRESS=""
  
  # Get windows from current workspace, excluding special workspaces
  HIDDEN_WINDOWS=$(hyprctl clients -j | jq -r --arg CW "$CURRENT_WORKSPACE" '.[] | select(.workspace.name == $CW and (.workspace.name | startswith("special:") | not)) | .address')

  if [[ -z "$HIDDEN_WINDOWS" ]]; then
    exit 0
  fi

  while IFS= read -r address; do
    address=$(echo "$address" | tr -d '[:space:]')
    if [[ -n "$address" ]]; then
      TMP_ADDRESS+="$address"$'\n'
      CMDS+="dispatch hl.dsp.window.move({ workspace = \"special:desktop-$CURRENT_WORKSPACE\", window = \"address:$address\", follow = false });"
    fi
  done <<< "$HIDDEN_WINDOWS"

  if [[ -n "$CMDS" ]]; then
    hyprctl --batch "$CMDS"
    echo -n "$TMP_ADDRESS" | sed -e '/^$/d' > "$TMP_FILE-$CURRENT_WORKSPACE"
  fi
fi