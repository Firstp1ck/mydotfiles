#!/usr/bin/env bash
# Start Steam exactly once. Steam's bootstrap takes ~30 s before the real
# `steam` binary exists, so a short check-and-retry loop used to spawn three
# clients that then fought over the CEF profile lock ("steamwebhelper
# reagiert nicht"). We launch once and wait for the binary instead.

LOG_FILE="$HOME/.local/share/steam_launch.log"
WAIT_SECONDS=120

log_message() {
    echo "[$(date "+%Y-%m-%d %H:%M:%S")] $1" >> "$LOG_FILE"
}

is_steam_running() {
    pgrep -x steam >/dev/null
}

# /usr/bin/steam execs /usr/lib/steam/steam (bin_steam.sh), which runs
# ~/.local/share/Steam/steam.sh to bootstrap the runtime before the real
# binary exists. While either shell script runs, Steam is "starting".
is_steam_starting() {
    pgrep -f '^(/usr/bin/|/bin/)?(ba)?sh (/usr/lib/steam/(bin_)?steam|.*/Steam/steam\.sh)' >/dev/null
}

touch "$LOG_FILE"

if is_steam_running; then
    log_message "Steam already running"
    exit 0
fi
if is_steam_starting; then
    log_message "Steam bootstrap already in progress, not launching again"
    exit 0
fi

log_message "Launching Steam"
gtk-launch steam.desktop

for ((i = 0; i < WAIT_SECONDS; i++)); do
    if is_steam_running; then
        log_message "Steam running after ${i}s"
        exit 0
    fi
    sleep 1
done

log_message "Steam did not appear within ${WAIT_SECONDS}s"
exit 1
