# System management helper: update, backup, or regenerate GRUB config
# update and backup call Start_System_setup.sh from the separate Linux setup
# scripts (not part of these dotfiles); it must be on PATH.
function sys
    switch $argv[1]
        case update backup
            if not type -q Start_System_setup.sh
                echo "sys $argv[1]: Start_System_setup.sh not found on PATH (set LINUX_SETUP_SCRIPTS in personal.env)" >&2
                return 127
            end
    end
    switch $argv[1]
        case update
            Start_System_setup.sh --function update_arch
        case backup
            Start_System_setup.sh --function system_backup $argv[2..]
        case grub
            sudo grub-mkconfig -o /boot/grub/grub.cfg
        case '*'
            echo "Usage: sys [update|backup|grub]"
            echo "  update - update Arch Linux system using Start_System_setup.sh"
            echo "  backup - create system backup using Start_System_setup.sh"
            echo "  grub  - regenerate GRUB configuration file"
    end
end
