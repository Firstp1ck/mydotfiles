#!/usr/bin/env bash
set -euo pipefail
umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
# personal.env may set CHATGPT_WAKE_PYTHON, CHATGPT_WAKE_MODEL and
# CHATGPT_WAKE_LOG_TRANSCRIPTS; chatgpt_wake.py inherits them from here.
if [[ -r "$HOME/.local/scripts/lib/personal_env.sh" ]]; then
    # shellcheck source=/dev/null
    . "$HOME/.local/scripts/lib/personal_env.sh" && load_personal_env
fi
WAKE_PYTHON="${CHATGPT_WAKE_PYTHON:-$HOME/.local/share/hyprwhspr/venv/bin/python}"
export CHATGPT_WAKE_PYTHON="$WAKE_PYTHON"
if [[ -n "${XDG_RUNTIME_DIR:-}" ]]; then
    RUNTIME_DIR="$XDG_RUNTIME_DIR/chatgpt-wake"
else
    RUNTIME_DIR="/tmp/chatgpt-wake-$UID"
fi
if [[ -L "$RUNTIME_DIR" || ( -e "$RUNTIME_DIR" && ! -O "$RUNTIME_DIR" ) ]]; then
    echo "Unsafe runtime directory: $RUNTIME_DIR" >&2
    exit 1
fi
mkdir -p "$RUNTIME_DIR"
chmod 700 "$RUNTIME_DIR"

refresh() {
    pkill -x -RTMIN+12 waybar 2>/dev/null || true
}

daemon_running() {
    local pid command
    [[ -r "$RUNTIME_DIR/daemon.pid" ]] || return 1
    read -r pid < "$RUNTIME_DIR/daemon.pid" || return 1
    [[ "$pid" =~ ^[0-9]+$ && "$pid" -gt 1 ]] || return 1
    kill -0 "$pid" 2>/dev/null || return 1
    [[ -r "/proc/$pid/cmdline" ]] || return 1
    command="$(tr '\0' ' ' < "/proc/$pid/cmdline")"
    [[ "$command" == *"chatgpt_wake.py daemon"* ]]
}

write_error() {
    local temporary
    temporary="$(mktemp "$RUNTIME_DIR/.state.XXXXXX")"
    jq -cn --arg detail "$1" '{state:"error", detail:$detail, backend:"web", last_trigger:null, pid:0}' > "$temporary"
    mv -f "$temporary" "$RUNTIME_DIR/state.json"
    refresh
}

require_python() {
    if [[ ! -x "$WAKE_PYTHON" ]]; then
        write_error "Missing hyprwhspr Python: $WAKE_PYTHON"
        echo "Missing hyprwhspr Python: $WAKE_PYTHON" >&2
        return 1
    fi
}

status() {
    local state="stopped" detail="Wake daemon is not running" backend="web" last_trigger="" stored
    if [[ -r "$RUNTIME_DIR/backend" ]]; then
        read -r backend < "$RUNTIME_DIR/backend" || true
        [[ "$backend" == "api" ]] || backend="web"
    fi
    if stored="$(jq -ce 'select(type == "object" and (.detail | type == "string"))' "$RUNTIME_DIR/state.json" 2>/dev/null)"; then
        if daemon_running || [[ "$(jq -r '.state' <<< "$stored")" == "error" ]]; then
            state="$(jq -r '.state' <<< "$stored")"
            detail="$(jq -r '.detail' <<< "$stored")"
            last_trigger="$(jq -r '.last_trigger // empty' <<< "$stored")"
        fi
    fi
    if [[ -e "$RUNTIME_DIR/paused" ]] && daemon_running && [[ "$state" != "session" && "$state" != "error" ]]; then
        state="paused"
        detail="Wake listening paused"
    fi
    if [[ "$backend" == "web" && "$state" != "session" ]] && daemon_running; then
        if [[ -e "$RUNTIME_DIR/login.active" ]]; then
            state="loading"
            detail="Complete verification / sign-in in Chromium, then close that window to resume voice"
        elif [[ -e "$RUNTIME_DIR/web-verification.required" ]]; then
            state="error"
            detail="ChatGPT verification needed · Right-click → Verify / sign in to ChatGPT"
        fi
    fi
    local label icon="󰚩"
    case "$state" in
        loading) label="Loading" ;;
        listening) label="Wake" ;;
        paused) label="Paused"; icon="󰍭" ;;
        session) label="Voice" ;;
        error) label="Error"; icon="󰀦" ;;
        *) state="stopped"; label="Off" ;;
    esac
    jq -cn --arg text "$icon $label" --arg class "$state" \
        --arg detail "$detail" --arg backend "$backend" --arg last "$last_trigger" \
        '{text:$text, class:$class, tooltip:("Hey Jarvis → ChatGPT · " + $backend + "\n" + $detail +
        (if $last == "" then "" else "\nLast trigger: " + $last end) +
        "\nLeft: show/hide ChatGPT · Middle: start/end voice · Right: menu" )}'
}

start() {
    exec 9> "$RUNTIME_DIR/start.lock"
    flock -w 4 9 || return 1
    if daemon_running; then
        return 0
    fi
    require_python || return 1
    rm -f "$RUNTIME_DIR/state.json"
    nohup "$SCRIPT_DIR/chatgpt_wake.sh" daemon "$@" 9>&- </dev/null >/dev/null 2>&1 &
    local attempt
    for ((attempt = 0; attempt < 30; attempt++)); do
        if daemon_running; then
            return 0
        fi
        if [[ -s "$RUNTIME_DIR/state.json" ]] && [[ "$(jq -r '.state' "$RUNTIME_DIR/state.json")" == error ]]; then
            return 1
        fi
        sleep 0.1
    done
    echo "Wake daemon did not start within 3 seconds" >&2
    return 1
}

stop() {
    local pid attempt
    if daemon_running; then
        read -r pid < "$RUNTIME_DIR/daemon.pid"
        kill -TERM "$pid"
        for ((attempt = 0; attempt < 100; attempt++)); do
            if ! daemon_running; then
                refresh
                return 0
            fi
            sleep 0.1
        done
        echo "Wake daemon has not stopped within 10 seconds (PID $pid)" >&2
        return 1
    fi
    rm -f "$RUNTIME_DIR/daemon.pid" "$RUNTIME_DIR/state.json"
    refresh
}

show_log() {
    local name="${1:-transcripts}" file
    case "$name" in
        transcripts|wake|launcher) ;;
        *) echo "Unknown log: $name (expected transcripts, wake or launcher)" >&2; return 2 ;;
    esac
    if [[ "$name" == transcripts && "${CHATGPT_WAKE_LOG_TRANSCRIPTS:-0}" != 1 ]]; then
        notify-send "ChatGPT wake" "Transcript logging is off. Set CHATGPT_WAKE_LOG_TRANSCRIPTS=1 in personal.env to record it." 2>/dev/null ||
            echo "Transcript logging is off; set CHATGPT_WAKE_LOG_TRANSCRIPTS=1 to enable it." >&2
        return 0
    fi
    file="${XDG_STATE_HOME:-$HOME/.local/state}/chatgpt-wake/$name.log"
    mkdir -p "$(dirname "$file")"
    # less refuses a missing file; an empty one still follows the first lines written.
    touch "$file"
    exec "${CHATGPT_WAKE_TERMINAL:-kitty}" --class chatgpt-wake-log --title "ChatGPT wake · $name.log" \
        less +F -- "$file"
}

command="${1:-status}"
if [[ $# -gt 0 ]]; then shift; fi
case "$command" in
    daemon) require_python; exec "$WAKE_PYTHON" "$SCRIPT_DIR/chatgpt_wake.py" daemon "$@" ;;
    start) start "$@" ;;
    stop) stop ;;
    restart) stop; start "$@" ;;
    status) status ;;
    log) show_log "$@" ;;
    toggle-pause)
        exec 8> "$RUNTIME_DIR/control.lock"
        flock -w 2 8
        if [[ -e "$RUNTIME_DIR/paused" ]]; then rm -f "$RUNTIME_DIR/paused"; else touch "$RUNTIME_DIR/paused"; fi
        refresh ;;
    toggle-backend)
        exec 8> "$RUNTIME_DIR/control.lock"
        flock -w 2 8
        backend="web"
        if [[ -r "$RUNTIME_DIR/backend" ]]; then read -r backend < "$RUNTIME_DIR/backend" || true; fi
        if [[ "$backend" == api ]]; then backend="web"; else backend="api"; fi
        # Free the hidden pre-warmed web window; the daemon pre-warms again once back on web.
        if [[ "$backend" == api && -x "$WAKE_PYTHON" ]]; then
            "$WAKE_PYTHON" "$SCRIPT_DIR/chatgpt_wake.py" stop-session || true
        fi
        temporary="$(mktemp "$RUNTIME_DIR/.backend.XXXXXX")"
        printf '%s\n' "$backend" > "$temporary"
        mv -f "$temporary" "$RUNTIME_DIR/backend"
        refresh ;;
    activate) require_python; exec "$WAKE_PYTHON" "$SCRIPT_DIR/chatgpt_wake.py" activate "$@" ;;
    toggle-voice) require_python; exec "$WAKE_PYTHON" "$SCRIPT_DIR/chatgpt_wake.py" toggle-voice "$@" ;;
    show) require_python; exec "$WAKE_PYTHON" "$SCRIPT_DIR/chatgpt_voice_launch.py" --toggle-window ;;
    login) require_python; exec "$WAKE_PYTHON" "$SCRIPT_DIR/chatgpt_voice_launch.py" --login "$@" ;;
    *) echo "Usage: $0 {daemon|start|stop|restart|status|log|toggle-pause|toggle-backend|activate|toggle-voice|show|login}" >&2; exit 2 ;;
esac
