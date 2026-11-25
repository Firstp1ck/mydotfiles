# Interactive AUR package installer: select packages with fzf and install using yay
function yaf
    # A successful TCP connection can still fail during TLS without curl
    # trying the other address family. Discard partial downloads on failure.
    set -l aur_packages
    set -l fetch_status 1 1
    for family in 4 6
        set aur_packages (command curl -$family --fail --silent --location --retry 2 --retry-max-time 30 --connect-timeout 10 --max-time 30 https://aur.archlinux.org/packages.gz 2>/dev/null | command gzip -dc 2>/dev/null)
        set fetch_status $pipestatus
        if test $fetch_status[1] -eq 0; and test $fetch_status[2] -eq 0
            break
        end
    end
    if test $fetch_status[1] -ne 0; or test $fetch_status[2] -ne 0
        printf '%s\n' 'yaf: Failed to download the AUR package list.' >&2
        return 1
    end

    set -l repo_packages (command pacman -Slq)
    or return $status

    # Use Fish for previews and install directly so both use the yay wrapper.
    set -l packages (printf '%s\n' $repo_packages $aur_packages | command sort -u | command fzf --multi --with-shell 'fish -c' --preview 'yay -Sii {}' --preview-window=down:75% --layout=default)
    or return $status
    if test (count $packages) -gt 0
        yay -S $packages
    end
end
