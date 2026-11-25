#!/usr/bin/env bash

# Check/recover the generic xdg-desktop-portal user service for Hyprland.
# Intentionally does not notify: Startup_check.sh owns user-facing failures.

set -u

PORTAL_SERVICE="xdg-desktop-portal.service"
HYPRLAND_PORTAL_SERVICE="xdg-desktop-portal-hyprland.service"
POLL_TIMEOUT_SECONDS="${XDG_PORTAL_CHECK_TIMEOUT_SECONDS:-10}"
POLL_INTERVAL_SECONDS="${XDG_PORTAL_CHECK_INTERVAL_SECONDS:-1}"

is_portal_running() {
    systemctl --user is-active --quiet "$PORTAL_SERVICE"
}

wait_for_portal() {
    local elapsed=0

    while [ "$elapsed" -lt "$POLL_TIMEOUT_SECONDS" ]; do
        if is_portal_running; then
            return 0
        fi

        sleep "$POLL_INTERVAL_SECONDS"
        elapsed=$((elapsed + POLL_INTERVAL_SECONDS))
    done

    is_portal_running
}

# Already healthy: nothing to do and no notification.
if is_portal_running; then
    exit 0
fi

# Recovery path requested for a missing/failed portal.
systemctl --user start "$PORTAL_SERVICE" --ignore-dependencies
systemctl --user restart "$HYPRLAND_PORTAL_SERVICE"

if wait_for_portal; then
    exit 0
fi

exit 1
