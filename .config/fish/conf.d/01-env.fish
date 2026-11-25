# Editor and Terminal Settings
set -gx EDITOR nvim
set -gx VISUAL nvim
set -x TERMINAL kitty
set -x TERM kitty
set -x BROWSER zen
set -gx MANPAGER "nvim +Man!"

# Path Settings
fish_add_path --global --prepend /usr/local/bin $HOME/.local/bin
fish_add_path --global --append $HOME/go/bin $HOME/.cargo/bin

# Script directories. LINUX_SETUP_SCRIPTS and OPEN_LINUX_SETUP_SCRIPTS point at
# optional, separate script checkouts and come from personal.env.
set -l SCRIPTS_DIR_EXE \
    $HOME/.local/scripts \
    $HOME/.local/share/applications \
    $HOME/.config/hypr/scripts \
    $HOME/.config/waybar/scripts
for dir in $LINUX_SETUP_SCRIPTS $OPEN_LINUX_SETUP_SCRIPTS
    if test -n "$dir"; and test -d "$dir"
        set -a SCRIPTS_DIR_EXE $dir
    end
end
fish_add_path --global --append $SCRIPTS_DIR_EXE

# Make scripts executable (interactive shells only; skip if 'find' missing)
if status is-interactive; and type -q find
    for dir in $SCRIPTS_DIR_EXE
        if test -d $dir
            command find $dir -type f '(' -name '*.sh' -o -name '*.desktop' ')' -exec chmod +x '{}' ';'
        end
    end
end

# Python tools use the system CA bundle
set -gx UV_SYSTEM_CERTS true
set -gx SSL_CERT_FILE /etc/ssl/certs/ca-certificates.crt
set -gx REQUESTS_CA_BUNDLE $SSL_CERT_FILE
set -x PYTHONHTTPSVERIFY 1
