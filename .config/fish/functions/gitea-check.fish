# Compares GitHub and Gitea repositories and writes a CSV report using an external script.
# The script ships with the separate Linux setup scripts. Pass its options,
# e.g.: gitea-check --github-user <user> --gitea-user <user> --gitea-url <url>
#       --github-token-file <file> --gitea-token-file <file> [--include-forks]
function gitea-check --description 'Compare GitHub and Gitea repos; writes CSV report'
    set -l script $GITEA_CHECK_SCRIPT
    if test -z "$script"
        set script (command -s Start_check_gitea.sh)
    end
    if test -z "$script"; or not test -f "$script"
        echo "[ERROR] Start_check_gitea.sh not found; put it on PATH or set GITEA_CHECK_SCRIPT in ~/.config/dotfiles/personal.env" >&2
        return 1
    end

    bash $script $argv
end
