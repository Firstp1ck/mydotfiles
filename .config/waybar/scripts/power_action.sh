#!/usr/bin/env bash

action="$1"
TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

notify_failure() {
  local title="$1"
  local body="$2"
  if [[ ! -x "$TROUBLESHOOT_WITH_PI" ]] ||
    ! "$TROUBLESHOOT_WITH_PI" \
      --source "${BASH_SOURCE[0]}" \
      --title "$title" \
      --body "$body" \
      --urgency critical; then
    notify-send "$title" "$body" --urgency=critical
  fi
}

case "$action" in
  shutdown)
    notify-send "Shutdown" "System will power off in 3 seconds..."
    sleep 3
    if ! systemctl poweroff; then
      notify_failure "Shutdown" "Failed to shutdown"
    fi
    ;;
  reboot)
    notify-send "Reboot" "System will reboot in 3 seconds..."
    sleep 3
    if ! systemctl reboot; then
      notify_failure "Reboot" "Failed to reboot"
    fi
    ;;
  suspend)
    notify-send "Suspend" "Suspending system in 3 seconds..."
    sleep 3
    if ! systemctl suspend; then
      notify_failure "Suspend" "Failed to suspend"
    fi
    ;;
  hibernate)
    notify-send "Hibernate" "Hibernating system in 3 seconds..."
    sleep 3
    if ! systemctl hibernate; then
      notify_failure "Hibernate" "Failed to hibernate"
    fi
    ;;
  logout)
    notify-send "Logout" "Logging out in 3 seconds..."
    sleep 3
    if ! hyprctl dispatch 'hl.dsp.exit()'; then
      notify_failure "Logout" "Hyprland exit failed, trying loginctl..."
      if [[ -n "${XDG_SESSION_ID:-}" ]]; then
        loginctl terminate-session "$XDG_SESSION_ID"
      else
        loginctl terminate-user "$USER"
      fi
    fi
    ;;
  lock)
    notify-send "Lock Screen" "Locking screen in 3 seconds..."
    sleep 3
    if ! hyprlock; then
      notify_failure "Lock Screen" "Failed to lock screen"
    fi
    ;;
  *)
    notify_failure "Power Menu" "Unknown action: $action"
    ;;
esac
