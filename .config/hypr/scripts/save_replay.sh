#!/usr/bin/env bash

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env

replay_dir="${REPLAY_DIR:-$HOME/Videos/Replays}"
TROUBLESHOOT_WITH_PI="$HOME/.local/scripts/troubleshoot_with_pi.sh"

notify_failure() {
    local message="$1"
    if [[ ! -x "$TROUBLESHOOT_WITH_PI" ]] ||
        ! "$TROUBLESHOOT_WITH_PI" \
            --source "${BASH_SOURCE[0]}" \
            --title "GPU Screen Recorder" \
            --body "$message" \
            --log /tmp/gpu-screen-recorder.log; then
        notify-send "GPU Screen Recorder" "$message"
    fi
}

# Create replay directory if it doesn't exist
mkdir -p "$replay_dir"

# An array keeps paths with spaces or shell characters intact; the recorder
# picks the resolution of the captured output itself.
gsr_cmd=(
    gpu-screen-recorder
    -w "${REPLAY_OUTPUT:-screen}"
    -f 60
    -c mkv
    -r 300
    -a "${REPLAY_AUDIO:-default_output}"
    -restart-replay-on-save yes
    -o "$replay_dir"
)

start_recorder() {
    "${gsr_cmd[@]}" &>/tmp/gpu-screen-recorder.log &
}

if ! pgrep -fa gpu-screen-recorder | grep -qF -- "$replay_dir"; then
    notify-send "GPU Screen Recorder" "Starting replay buffer..."
    start_recorder

    sleep 2
    if ! pgrep -fa gpu-screen-recorder | grep -qF -- "$replay_dir"; then
        # Try starting again
        start_recorder

        sleep 2
        if ! pgrep -fa gpu-screen-recorder | grep -qF -- "$replay_dir"; then
            notify_failure "Failed to start replay buffer"
            exit 1
        fi
    fi
    exit 0
fi

# Try to save the replay
pkill -f -SIGUSR1 gpu-screen-recorder
sleep 1

if ! pgrep -fa gpu-screen-recorder > /dev/null; then
    # Try one more time
    pkill -f -SIGUSR1 gpu-screen-recorder
    sleep 1
    if ! pgrep -fa gpu-screen-recorder > /dev/null; then
        notify_failure "Failed to save replay buffer - recorder not responding"
        exit 1
    fi
fi

touch /tmp/save-replay
notify-send "GPU Screen Recorder" "Saving replay buffer..."
