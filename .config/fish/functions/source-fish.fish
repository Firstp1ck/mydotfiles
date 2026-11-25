# Reloads Fish environment snippets, system/user config, and user functions/completions.
function source-fish --description 'Reload all Fish configuration in the current shell'
    set -l config_dir $__fish_config_dir
    set -l vendor_dirs $__fish_vendor_confdirs
    set -l snippet_names
    set -l snippet_files

    # Also support shells started with --no-config, where vendor paths are unset.
    if not set -q __fish_vendor_confdirs
        set -l data_dirs /usr/local/share /usr/share
        if test -n "$XDG_DATA_DIRS"
            set data_dirs (string split : -- "$XDG_DATA_DIRS")
        end
        set vendor_dirs $__fish_user_data_dir/vendor_conf.d $data_dirs/fish/vendor_conf.d
    end

    # The first occurrence of a snippet name wins: user, system, then vendor.
    for dir in "$config_dir/conf.d" "$__fish_sysconf_dir/conf.d" $vendor_dirs
        for file in "$dir"/*.fish
            set -l name (string replace -r '^.*/' '' -- "$file")
            if not contains -- "$name" $snippet_names
                set -a snippet_names "$name"
                set -a snippet_files "$file"
            end
        end
    end

    # Sort by filename across all directories, using Fish's natural ordering.
    if set -q snippet_names[1]
        for name in (printf '%s\0' $snippet_names | command sort -zV | string split0)
            set -l index (contains --index -- "$name" $snippet_names)
            set -l file $snippet_files[$index]
            if test -f "$file"
                source "$file"; or return 1
            end
        end
    end

    if test -f "$__fish_sysconf_dir/config.fish"
        source "$__fish_sysconf_dir/config.fish"; or return 1
    end

    # Reload user definitions before config.fish initializes prompts and tools.
    for dir in "$config_dir/functions" "$config_dir/completions" "$config_dir"
        for file in "$dir"/*.fish
            if test "$file" != "$config_dir/config.fish"; and test -f "$file"
                source "$file"; or return 1
            end
        end
    end
    if test -f "$config_dir/config.fish"
        source "$config_dir/config.fish"; or return 1
    end

    if begin
            set -q DISPLAY; or set -q WAYLAND_DISPLAY
        end; and type -q notify-send
        notify-send "All Fish config files reloaded!"; or echo "All Fish config files reloaded!"
    else
        echo "All Fish config files reloaded!"
    end
end
