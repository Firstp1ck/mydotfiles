# Prevents KDE-Plasma from starting if not commented out
# if [ -z "${DISPLAY}" ] && [ "${XDG_VTNR}" -eq 1 ]; then
#     exec Hyprland
# fi

if [ -f ~/.bashrc ]; then
    . ~/.bashrc
fi

# LM Studio CLI (lms), when installed
if [ -d "$HOME/.lmstudio/bin" ]; then
    export PATH="$PATH:$HOME/.lmstudio/bin"
fi