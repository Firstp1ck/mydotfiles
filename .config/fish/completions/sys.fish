# fish completion for the 'sys' helper

complete -c sys -f -a 'update backup grub' -d 'System management action'
complete -c sys -n '__fish_seen_subcommand_from backup' -o dir -l dir -r -F -d 'Backup destination directory'
complete -c sys -n '__fish_seen_subcommand_from backup' -l dry-run -d 'Simulate backup without making changes'
