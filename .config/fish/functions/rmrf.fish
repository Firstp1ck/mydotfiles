
function rmrf -d "rm -rf with pv progress (safe filenames, sudo option)"
    argparse 's/sudo' 'n/dry-run' -- $argv
    or return 1

    set -l paths $argv
    if test (count $paths) -eq 0
        echo "Usage: rmpv [--sudo] [--dry-run] <path> ..." >&2
        return 1
    end

    # Build commands as argv lists (no eval).
    set -l find_cmd find
    set -l rm_cmd rm -rf --

    if set -q _flag_sudo[1]
        set find_cmd sudo find
        set rm_cmd sudo rm -rf --
    end

    # Count NUL-terminated records (entries) for pv --size in --null mode.
    set -l total ( $find_cmd $paths -depth -print0 2>/dev/null | tr -cd '\000' | wc -c )

    if test -z "$total" -o "$total" -eq 0
        echo "Nothing to delete (or no permissions to scan)." >&2
        return 0
    end

    if set -q _flag_dry_run[1]
        $find_cmd $paths -depth -print0 2>/dev/null \
        | pv --force --null --size $total \
        | xargs -0 -r echo $rm_cmd
    else
        $find_cmd $paths -depth -print0 2>/dev/null \
        | pv --force --null --size $total \
        | xargs -0 -r $rm_cmd
    end
end

