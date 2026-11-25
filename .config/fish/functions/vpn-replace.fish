function vpn-replace --description "Delete and re-import a WireGuard connection"
    # Parse arguments
    argparse -n vpn-replace 'c/connection=' 'f/file=' -- $argv
    or return

    # The Waybar VPN toggle reads the same key, so both use one profile name.
    set -l iface $_flag_connection
    test -n "$iface"; or set iface $WAYBAR_VPN_IFACE
    if test -z "$iface"
        echo "WAYBAR_VPN_IFACE is not set; add it to ~/.config/dotfiles/personal.env" >&2
        return 1
    end
    # The name becomes a root-owned /etc path; toggle_vpn.sh owns the rule.
    $HOME/.config/waybar/scripts/toggle_vpn.sh check-iface "$iface"
    or return 1
    set -l target /etc/wireguard/$iface.conf

    # Find and move *-FREE-*.conf files (retry loop)
    while true
        set -l free_files (find ~/Downloads -maxdepth 1 -name "*-FREE-*.conf" -type f 2>/dev/null)

        if test (count $free_files) -gt 0
            set -l selected_file

            if test (count $free_files) -eq 1
                # Only one file found, use it automatically
                set selected_file $free_files[1]
                echo "Found one FREE config file: $selected_file"
            else
                # Multiple files found, let user choose
                echo "Multiple FREE config files found:"
                for i in (seq (count $free_files))
                    echo "  [$i] $free_files[$i]"
                end

                read -P "Select file number (1-"(count $free_files)"): " choice
                set -l choice_num (string trim $choice)

                if test -z "$choice_num"; or not string match -qr '^[0-9]+$' "$choice_num"
                    echo "Invalid selection. Aborting."
                    return 1
                end

                if test $choice_num -lt 1 -o $choice_num -gt (count $free_files)
                    echo "Selection out of range. Aborting."
                    return 1
                end

                set selected_file $free_files[$choice_num]
            end

            echo "Moving $selected_file to $target"
            sudo mv "$selected_file" "$target"
            or begin
                echo "Failed to move file. Aborting."
                return 1
            end
            break
        else
            echo "No *-FREE-*.conf files found in ~/Downloads."
            read -P "Have you created and downloaded the config file from https://account.proton.me/vpn (Downloads > WireGuard configuration)? (y/n): " response
            set -l response_lower (string lower (string trim $response))
            if not string match -q "y*" "$response_lower"
                echo "Please download the config file from https://account.proton.me/vpn (Downloads > WireGuard configuration) and try again."
                return 1
            end
            echo "Retrying..."
        end
    end

    set -q _flag_file; or set _flag_file $target

    # Delete existing connection (suppress errors if it doesn't exist)
    nmcli connection delete "$iface" 2>/dev/null

    # Import new connection
    sudo nmcli connection import type wireguard file "$_flag_file"
end
