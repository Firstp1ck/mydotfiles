#!/usr/bin/env bash
# Temporary maximum core-clock cap for an AMD GPU with OverDrive enabled.
# Usage: gpu-clock-cap.sh DEVICE [status|apply MHZ|undo]
#   DEVICE: sysfs PCI device, e.g. /sys/bus/pci/devices/0000:XX:00.0
#           (find it with `ls -l /sys/class/drm/card*/device`).
# The device is an argument because sudo drops personal environment values.
set -euo pipefail
gpu=${1:-}
action=${2:-status}
[[ -n $gpu ]] || { echo "Usage: $0 DEVICE [status|apply MHZ|undo]" >&2; exit 2; }
od=$gpu/pp_od_clk_voltage
mode=$gpu/power_dpm_force_performance_level
state_dir=/run/gpu-clock-cap/$(basename "$gpu")

[[ -r $gpu/vendor && $(cat "$gpu/vendor") == 0x1002 ]] || {
    echo "No AMD GPU found at $gpu." >&2
    exit 1
}
[[ -e $od && -e $mode ]] || {
    echo "$gpu has no OverDrive clock controls (amdgpu.ppfeaturemask must enable OverDrive)." >&2
    exit 1
}
case "$action" in
    status) cat "$od"; cat "$mode"; exit 0 ;;
    apply)
        target=${3:-}
        [[ $target =~ ^[0-9]+$ ]] || { echo "Usage: $0 DEVICE apply MHZ" >&2; exit 2; }
        final_mode=manual ;;
    undo) target=; final_mode= ;;
    *) echo "Usage: $0 DEVICE [status|apply MHZ|undo]" >&2; exit 2 ;;
esac
(( EUID == 0 )) || { echo 'Run apply/undo with sudo.' >&2; exit 1; }
if [[ $action == undo ]]; then
    [[ -f $state_dir/previous ]] || { echo 'No saved clock setting for this boot.' >&2; exit 1; }
    read -r target final_mode < "$state_dir/previous"
    [[ $target =~ ^[0-9]+$ ]] || exit 1
    case "$final_mode" in auto|manual|low|high|profile_standard|profile_min_sclk|profile_min_mclk|profile_peak) ;; *) exit 1 ;; esac
fi

# Restore the previous clock and performance mode if a write or check fails.
previous_max=$(awk '/^OD_SCLK:/{s=1;next} s && /^1:/{gsub(/[^0-9]/,"",$2);print $2;exit}' "$od")
previous_mode=$(cat "$mode")
[[ $previous_max =~ ^[0-9]+$ ]] || { echo 'Cannot read current maximum clock.' >&2; exit 1; }
if [[ $action == apply && ! -f $state_dir/previous ]]; then
    install -d -m 700 "$state_dir"
    (umask 077; printf '%s %s\n' "$previous_max" "$previous_mode" > "$state_dir/previous")
fi
rollback() {
    echo 'Clock change failed; attempting to restore the previous setting.' >&2
    printf 'manual\n' > "$mode" || true
    printf 's 1 %s\n' "$previous_max" > "$od" || true
    printf 'c\n' > "$od" || true
    printf '%s\n' "$previous_mode" > "$mode" || true
}
trap rollback ERR
printf 'manual\n' > "$mode"
printf 's 1 %s\n' "$target" > "$od"
printf 'c\n' > "$od"
printf '%s\n' "$final_mode" > "$mode"
actual_max=$(awk '/^OD_SCLK:/{s=1;next} s && /^1:/{gsub(/[^0-9]/,"",$2);print $2;exit}' "$od")
[[ $actual_max == "$target" ]]
[[ $(cat "$mode") == "$final_mode" ]]
trap - ERR
if [[ $action == undo ]]; then rm -f "$state_dir/previous"; fi
echo "Verified maximum core clock: ${actual_max} MHz; performance mode: ${final_mode}."
echo 'This setting is temporary. Recheck after a reboot, GPU reset, or profile change.'
