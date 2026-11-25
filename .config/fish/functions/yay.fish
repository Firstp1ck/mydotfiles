function yay --wraps yay --description 'Run yay over whichever AUR address family currently serves HTTPS'
    set -l git_config_count 0
    if set -q GIT_CONFIG_COUNT; and test -n "$GIT_CONFIG_COUNT"
        if not string match -rq '^[0-9]{1,6}$' -- "$GIT_CONFIG_COUNT"
            command yay $argv
            return $status
        end
        set git_config_count (math "$GIT_CONFIG_COUNT + 0")
    end

    # aur.archlinux.org has had outages on one address family at a time, where
    # TCP still connects but the TLS handshake dies, so Happy Eyeballs never
    # falls back. Probe each family's resolved address with a real TLS request
    # and route everything to the first family that works. IPv4 is tried first
    # to match the system's gai.conf preference.
    set -l aur_family
    set -l aur_address
    for family in 4 6
        set -l address (command getent ahostsv$family aur.archlinux.org 2>/dev/null | command awk '$2 == "STREAM" {print $1; exit}')
        if test $family = 4
            if not string match -rq '^([0-9]{1,3}\.){3}[0-9]{1,3}$' -- "$address"
                continue
            end
        else if not string match -rq '^[0-9A-Fa-f:]+$' -- "$address"; or not string match -q '*:*' -- "$address"
            continue
        else
            set address "[$address]"
        end
        if command curl -$family --silent --show-error --max-time 3 --output /dev/null \
                --resolve "aur.archlinux.org:443:$address" https://aur.archlinux.org/ 2>/dev/null
            set aur_family $family
            set aur_address $address
            break
        end
    end

    if test -z "$aur_family"
        printf '%s\n' 'warning: Cannot reach aur.archlinux.org over IPv4 or IPv6; using existing network settings.' >&2
        command yay $argv
        return $status
    end

    # Function scope preserves any inherited Git configuration and restores the
    # shell environment on return. The host-specific Git setting also reaches
    # yay's children, retaining the HTTPS hostname and TLS verification.
    set -fx GIT_CONFIG_COUNT (math "$git_config_count + 1")
    set -fx "GIT_CONFIG_KEY_$git_config_count" 'http.https://aur.archlinux.org/.curloptResolve'
    set -fx "GIT_CONFIG_VALUE_$git_config_count" "aur.archlinux.org:443:$aur_address"

    # yay's own HTTP client (AUR RPC search, info) is Go and ignores the Git
    # setting. Go's pure resolver orders IPv6 first by RFC 6724 regardless of
    # gai.conf, while the cgo resolver follows glibc's gai.conf, which this
    # system sets to prefer IPv4. Pick the resolver whose order leads with the
    # working family.
    set -l netdns go
    if test $aur_family = 4
        set netdns cgo
    end
    if set -q GODEBUG; and test -n "$GODEBUG"
        set -fx GODEBUG "$GODEBUG,netdns=$netdns"
    else
        set -fx GODEBUG "netdns=$netdns"
    end

    command yay $argv
end
