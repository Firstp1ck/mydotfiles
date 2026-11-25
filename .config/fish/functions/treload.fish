# Reloads a tmux configuration in the running server: treload [config]
# Default config: $XDG_CONFIG_HOME/tmux/tmux.conf, then ~/.tmux.conf.
function treload
    set -l config $argv[1]
    if test -z "$config"
        set -l xdg_config (set -q XDG_CONFIG_HOME; and echo $XDG_CONFIG_HOME; or echo $HOME/.config)
        for candidate in $xdg_config/tmux/tmux.conf $HOME/.tmux.conf
            if test -f $candidate
                set config $candidate
                break
            end
        end
    end

    set -l message
    set -l result 0
    if test -z "$config"; or not test -f "$config"
        set message "No tmux config found; pass one as: treload <file>"
        set result 1
    else if not tmux ls >/dev/null 2>&1
        set message "No tmux server running, cannot reload config"
        set result 1
    else if tmux source-file $config
        set message "Tmux configuration reloaded: $config"
    else
        set message "tmux source-file failed for $config"
        set result 1
    end

    if begin
            set -q DISPLAY; or set -q WAYLAND_DISPLAY
        end; and type -q notify-send
        notify-send "$message"
    end
    echo $message
    return $result
end
