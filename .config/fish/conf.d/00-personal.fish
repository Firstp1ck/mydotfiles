# Load ~/.config/dotfiles/personal.env (KEY=VALUE lines) as exported variables.
# It runs first in conf.d so later snippets and functions can use the values.
# Empty values stay unset so tools fall back to their own defaults.
set -l personal_env $HOME/.config/dotfiles/personal.env
if test -r $personal_env
    while read -l line
        set line (string trim -- "$line")
        if test -z "$line"; or string match -q '#*' -- "$line"
            continue
        end
        if not string match -qr '^[A-Za-z_][A-Za-z0-9_]*=' -- "$line"
            continue
        end
        set -l key (string replace -r '=.*$' '' -- "$line")
        set -l value (string replace -r '^[^=]*=' '' -- "$line")
        if string match -qr '^"(.*)"$' -- "$value"; or string match -qr "^'(.*)'\$" -- "$value"
            set value (string sub -s 2 -e -1 -- "$value")
        end
        if test -n "$value"
            set -gx $key "$value"
        end
    end <$personal_env
end
