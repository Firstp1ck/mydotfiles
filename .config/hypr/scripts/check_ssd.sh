#!/usr/bin/env bash
set -euo pipefail

ALLOW_SUDO_PROMPT=1
if [[ "${1:-}" == "--non-interactive" ]]; then
    ALLOW_SUDO_PROMPT=0
    shift
fi

notify_issues() {
    local title="$1"
    local body="$2"
    local user_uid=""

    # Under sudo the notification must reach the invoking user's session bus.
    if [[ -n "${SUDO_USER:-}" ]]; then
        user_uid="$(id -u "$SUDO_USER")"
        sudo -u "$SUDO_USER"             XDG_RUNTIME_DIR="/run/user/$user_uid"             DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$user_uid/bus"             notify-send -u critical "$title" "$body" && return 0
    fi

    notify-send -u critical "$title" "$body"
}

run_with_optional_sudo() {
    if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
        "$@"
        return
    fi

    if [[ "$ALLOW_SUDO_PROMPT" -eq 1 ]]; then
        sudo "$@"
    else
        sudo -n "$@"
    fi
}

install_package() {
    local package="$1"

    if command -v pacman >/dev/null 2>&1; then
        if [[ "$ALLOW_SUDO_PROMPT" -eq 1 ]]; then
            run_with_optional_sudo pacman -S --needed "$package"
        else
            run_with_optional_sudo pacman -S --needed --noconfirm "$package"
        fi
    elif command -v apt-get >/dev/null 2>&1; then
        if [[ "$ALLOW_SUDO_PROMPT" -eq 1 ]]; then
            run_with_optional_sudo apt-get update
            run_with_optional_sudo apt-get install -y "$package"
        else
            run_with_optional_sudo apt-get update
            DEBIAN_FRONTEND=noninteractive run_with_optional_sudo apt-get install -y "$package"
        fi
    elif command -v dnf >/dev/null 2>&1; then
        run_with_optional_sudo dnf install -y "$package"
    elif command -v zypper >/dev/null 2>&1; then
        run_with_optional_sudo zypper --non-interactive install "$package"
    else
        return 1
    fi
}

package_for_cmd() {
    case "$1" in
        smartctl) echo "smartmontools" ;;
        nvme) echo "nvme-cli" ;;
        notify-send) echo "libnotify" ;;
        *) return 1 ;;
    esac
}

require_cmd() {
    local cmd="$1"
    local package=""

    if command -v "$cmd" >/dev/null 2>&1; then
        return
    fi

    # Installing packages needs an explicit interactive run; the autostart
    # (--non-interactive) path only reports what is missing.
    if [[ "$ALLOW_SUDO_PROMPT" -eq 1 ]] && package="$(package_for_cmd "$cmd")"; then
        echo "Missing required command: $cmd; attempting to install package: $package" >&2
        if install_package "$package" && command -v "$cmd" >/dev/null 2>&1; then
            return
        fi
        echo "Failed to install required command: $cmd (package: $package)" >&2
    else
        echo "Missing required command: $cmd" >&2
    fi

    exit 1
}

run_smartctl() {
    local dev="$1"
    if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
        smartctl -a "$dev"
        return
    fi

    if [[ "$ALLOW_SUDO_PROMPT" -eq 1 ]]; then
        sudo smartctl -a "$dev"
    else
        sudo -n smartctl -a "$dev"
    fi
}

run_nvme_smart_log() {
    local dev="$1"
    if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
        nvme smart-log "$dev"
        return
    fi

    if [[ "$ALLOW_SUDO_PROMPT" -eq 1 ]]; then
        sudo nvme smart-log "$dev"
    else
        sudo -n nvme smart-log "$dev"
    fi
}

check_sata_ssd() {
    local dev="$1"
    local output
    local issues=()
    local failing_attrs=""
    local failed_now_attrs=""

    if ! output="$(run_smartctl "$dev" 2>&1)"; then
        if [[ "$ALLOW_SUDO_PROMPT" -eq 0 ]] && grep -Eqi "password is required|a password is required|sudo: a terminal is required|not allowed to run sudo" <<<"$output"; then
            echo "Skipping SATA SSD check for $dev (non-interactive sudo unavailable)." >&2
            return
        fi
        issues+=("$dev: smartctl failed ($output)")
        printf '%s\n' "${issues[@]}"
        return
    fi

    if ! grep -Eq "SMART overall-health self-assessment test result:[[:space:]]+PASSED|SMART Health Status:[[:space:]]+OK" <<<"$output"; then
        issues+=("$dev: SMART overall health is not PASSED/OK")
    fi

    # Detect real failing attributes from the SMART attributes table.
    # Column 9 is WHEN_FAILED and is meaningful only on attribute lines.
    failing_attrs="$(awk '
        /^[[:space:]]*[0-9]+[[:space:]]+/ {
            when_failed=$9
            attr=$2
            raw=$10
            if (when_failed != "-" && when_failed != "") {
                printf("%s(when_failed=%s,raw=%s)\n", attr, when_failed, raw)
            }
        }
    ' <<<"$output")"

    # Detect explicit FAILING_NOW markers (outside and inside tables).
    failed_now_attrs="$(awk '
        /^[[:space:]]*[0-9]+[[:space:]]+/ && $0 ~ /FAILING_NOW/ {
            attr=$2
            raw=$10
            printf("%s(raw=%s)\n", attr, raw)
        }
    ' <<<"$output")"

    if [[ -n "$failing_attrs" ]]; then
        issues+=("$dev: SMART failing attributes:")
        while IFS= read -r line; do
            [[ -n "$line" ]] && issues+=("  - $line")
        done <<<"$failing_attrs"
    fi

    if [[ -n "$failed_now_attrs" ]]; then
        issues+=("$dev: SMART FAILING_NOW attributes:")
        while IFS= read -r line; do
            [[ -n "$line" ]] && issues+=("  - $line")
        done <<<"$failed_now_attrs"
    fi

    printf '%s\n' "${issues[@]}"
}

check_nvme_ssd() {
    local dev="$1"
    local output
    local issues=()
    local critical_warning=""
    local media_errors=""
    local available_spare=""
    local spare_threshold=""
    local percentage_used=""

    if ! output="$(run_nvme_smart_log "$dev" 2>&1)"; then
        if [[ "$ALLOW_SUDO_PROMPT" -eq 0 ]] && grep -Eqi "password is required|a password is required|sudo: a terminal is required|not allowed to run sudo" <<<"$output"; then
            echo "Skipping NVMe SSD check for $dev (non-interactive sudo unavailable)." >&2
            return
        fi
        issues+=("$dev: nvme smart-log failed ($output)")
        printf '%s\n' "${issues[@]}"
        return
    fi

    critical_warning="$(awk -F: '/critical_warning/ {gsub(/[[:space:]]/, "", $2); print $2}' <<<"$output" | head -n1)"
    media_errors="$(awk -F: '/media_errors/ {gsub(/[[:space:]]/, "", $2); print $2}' <<<"$output" | head -n1)"
    available_spare="$(awk -F: '/available_spare[[:space:]]*:/ {gsub(/[%[:space:]]/, "", $2); print $2}' <<<"$output" | head -n1)"
    spare_threshold="$(awk -F: '/available_spare_threshold/ {gsub(/[%[:space:]]/, "", $2); print $2}' <<<"$output" | head -n1)"
    percentage_used="$(awk -F: '/percentage_used/ {gsub(/[%[:space:]]/, "", $2); print $2}' <<<"$output" | head -n1)"

    if [[ -n "$critical_warning" && "$critical_warning" != "0x0" && "$critical_warning" != "0" ]]; then
        issues+=("$dev: critical_warning=$critical_warning")
    fi

    if [[ -n "$media_errors" && "$media_errors" =~ ^[0-9]+$ && "$media_errors" -gt 0 ]]; then
        issues+=("$dev: media_errors=$media_errors")
    fi

    if [[ -n "$available_spare" && -n "$spare_threshold" ]] &&
       [[ "$available_spare" =~ ^[0-9]+$ && "$spare_threshold" =~ ^[0-9]+$ ]] &&
       (( available_spare < spare_threshold )); then
        issues+=("$dev: available_spare=${available_spare}% (threshold=${spare_threshold}%)")
    fi

    if [[ -n "$percentage_used" && "$percentage_used" =~ ^[0-9]+$ && "$percentage_used" -ge 95 ]]; then
        issues+=("$dev: wear level high (percentage_used=${percentage_used}%)")
    fi

    printf '%s\n' "${issues[@]}"
}

main() {
    require_cmd lsblk
    require_cmd smartctl
    require_cmd nvme
    require_cmd notify-send
    require_cmd awk
    require_cmd grep

    # Marker for Startup_check.sh: indicates this script ran during startup.
    date "+%Y-%m-%d %H:%M:%S" > /tmp/ssd-check-ran

    local -a all_issues=()
    local -a sata_devices=()
    local -a nvme_devices=()

    while read -r name tran rota devtype; do
        [[ "$devtype" != "disk" ]] && continue
        [[ "$rota" != "0" ]] && continue

        case "$tran" in
            sata)
                sata_devices+=("/dev/$name")
                ;;
            nvme)
                nvme_devices+=("/dev/$name")
                ;;
            *)
                if [[ "$name" == nvme* ]]; then
                    nvme_devices+=("/dev/$name")
                fi
                ;;
        esac
    done < <(lsblk -dn -o NAME,TRAN,ROTA,TYPE)

    for dev in "${sata_devices[@]}"; do
        while read -r issue; do
            [[ -n "$issue" ]] && all_issues+=("$issue")
        done < <(check_sata_ssd "$dev")
    done

    for dev in "${nvme_devices[@]}"; do
        while read -r issue; do
            [[ -n "$issue" ]] && all_issues+=("$issue")
        done < <(check_nvme_ssd "$dev")
    done

    if (( ${#all_issues[@]} > 0 )); then
        notify_issues "SSD Health Warning" "$(printf '%s\n' "${all_issues[@]}")"
        echo "Issues found:"
        printf '%s\n' "${all_issues[@]}"
        exit 1
    fi

    echo "No SSD issues detected."
}

main "$@"
