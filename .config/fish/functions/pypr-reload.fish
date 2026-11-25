# Restarts pypr and shows a short status message/notification
function pypr-reload
    if not type -q hyprctl
        echo "hyprctl not found"
        return 1
    end

    pkill -x pypr >/dev/null 2>&1
    hyprctl dispatch 'hl.dsp.exec_cmd("pypr")' >/dev/null 2>&1

    if set -q DISPLAY; or set -q WAYLAND_DISPLAY
        if type -q notify-send
            notify-send "Pypr reloaded"
        end
    else
        echo "Pypr reloaded"
    end
end
