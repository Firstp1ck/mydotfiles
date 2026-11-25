#!/usr/bin/env bash

# shellcheck source=/dev/null
. "$HOME/.local/scripts/lib/personal_env.sh" || exit 1
load_personal_env

replay_dir="${REPLAY_DIR:-$HOME/Videos/Replays}"

# Create replay directory if it doesn't exist
mkdir -p "$replay_dir"

# Store gpu-screen-recorder command with original formatting
GSR_CMD="gpu-screen-recorder \
    -w ${REPLAY_OUTPUT:-screen} \
    -f 60 \
    -c mkv \
    -r 300 \
    -a ${REPLAY_AUDIO:-default_output} \
    -restart-replay-on-save yes \
    -o \"$replay_dir\""

if ! pgrep -fa gpu-screen-recorder | grep -q "$replay_dir"; then
    notify-send "GPU Screen Recorder" "Starting replay buffer..."
    eval "$GSR_CMD &> /tmp/gpu-screen-recorder.log &"
    
    sleep 2
    if ! pgrep -fa gpu-screen-recorder | grep -q "$replay_dir"; then
        # Try starting again
        eval "$GSR_CMD &> /tmp/gpu-screen-recorder.log &"
        
        sleep 2
        if ! pgrep -fa gpu-screen-recorder | grep -q "$replay_dir"; then
            notify-send "GPU Screen Recorder" "Failed to start replay buffer"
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
        notify-send "GPU Screen Recorder" "Failed to save replay buffer - recorder not responding"
        exit 1
    fi
fi

touch /tmp/save-replay
notify-send "GPU Screen Recorder" "Saving replay buffer..."