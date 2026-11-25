#!/usr/bin/env bash
# Generate LM Studio menu XML and matching Waybar actions from installed models.

set -euo pipefail

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/waybar"
MENU_FILE="${LMSTUDIO_MENU_FILE:-$CACHE_DIR/lmstudio_menu.xml}"
CONFIG_SNIPPET_FILE="${LMSTUDIO_MENU_ACTIONS_FILE:-$CACHE_DIR/lmstudio_menu_actions.jsonc}"
MODEL_CACHE_FILE="$CACHE_DIR/lmstudio_models"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lmstudio_cli.sh
source "$SCRIPT_DIR/lmstudio_cli.sh"

mkdir -p "$CACHE_DIR" "$(dirname "$MENU_FILE")" "$(dirname "$CONFIG_SNIPPET_FILE")"

write_empty_menu() {
    cat >"$MENU_FILE" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<interface>
  <object class="GtkMenu" id="menu">
    <child>
      <object class="GtkMenuItem" id="no-models">
        <property name="label">No models available</property>
        <property name="sensitive">False</property>
      </object>
    </child>
  </object>
</interface>
EOF

    cat >"$CONFIG_SNIPPET_FILE" <<'EOF'
// Auto-generated menu actions for LM Studio models
// This file should be included in waybar config.jsonc menu-actions section
{}
EOF
}

lms_stderr="$(mktemp "$CACHE_DIR/lms-ls.XXXXXX")"
model_cache_tmp=""
cleanup() {
    rm -f "$lms_stderr"
    [[ -z "$model_cache_tmp" ]] || rm -f "$model_cache_tmp"
}
trap cleanup EXIT

lms_output=""
discovery_succeeded=false
failure_summary="LM Studio CLI not found"
if LMS_CMD="$(lmstudio_resolve_cli)"; then
    # An incompatible CLI can wait forever without returning a failure status.
    # Kill the command's process group after the grace period, not just its shell.
    if lms_output="$(timeout --kill-after=1s 5s "$LMS_CMD" ls 2>"$lms_stderr")"; then
        discovery_succeeded=true
    else
        status=$?
        if ((status == 124 || status == 137)); then
            failure_summary="LM Studio model discovery timed out after 5 seconds"
        else
            error_summary=""
            IFS= read -r error_summary <"$lms_stderr" || true
            failure_summary="LM Studio model discovery failed with status $status"
            [[ -z "$error_summary" ]] || failure_summary+=": ${error_summary:0:240}"
        fi
    fi
fi

if [[ "$discovery_succeeded" == true ]]; then
    raw_models="$(awk '
        /^LLM/,/^$/ {
            if (NF > 0 && $1 != "LLM" && $1 != "PARAMS") print $1
        }
    ' <<<"$lms_output")"
    if [[ -s "$lms_stderr" ]]; then
        while IFS= read -r line; do
            [[ -n "$line" ]] && printf 'Warning: lms ls: %s\n' "$line" >&2
        done <"$lms_stderr"
    fi
else
    printf 'Warning: %s; using cached models if available.\n' "$failure_summary" >&2
    raw_models=""
    if [[ -f "$MODEL_CACHE_FILE" && -r "$MODEL_CACHE_FILE" ]]; then
        raw_models="$(<"$MODEL_CACHE_FILE")"
    fi
fi

# Revalidate cached identifiers too. Cache model names rather than executable
# menu actions so both fallback artifacts use the normal rendering path.
MODELS="$(awk '
    NF {
        if ($0 !~ /^[A-Za-z0-9][A-Za-z0-9._\/-]*$/) {
            print "Warning: skipping unsafe LM Studio model identifier: " $0 > "/dev/stderr"
            next
        }
        id = $0
        gsub(/\//, "-", id)
        if (id in seen) next
        seen[id] = 1
        if (accepted < 20) {
            print
            accepted++
        }
    }
' <<<"$raw_models")"

if [[ "$discovery_succeeded" == true ]]; then
    model_cache_tmp="$(mktemp "$MODEL_CACHE_FILE.tmp.XXXXXX")"
    if [[ -n "$MODELS" ]]; then
        printf '%s\n' "$MODELS" >"$model_cache_tmp"
    fi
    mv -f "$model_cache_tmp" "$MODEL_CACHE_FILE"
    model_cache_tmp=""
fi

if [[ -z "$MODELS" ]]; then
    write_empty_menu
    exit 0
fi

{
    printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>'
    printf '%s\n' '<interface>'
    printf '%s\n' '  <object class="GtkMenu" id="menu">'

    first=true
    while IFS= read -r model; do
        [[ -n "$model" ]] || continue
        model_id="${model//\//-}"

        if [[ "$first" == false ]]; then
            printf '%s\n' '    <child>'
            printf '      <object class="GtkSeparatorMenuItem" id="separator_%s"/>\n' "$model_id"
            printf '%s\n' '    </child>'
        fi
        first=false

        printf '%s\n' '    <child>'
        printf '      <object class="GtkMenuItem" id="%s">\n' "$model_id"
        printf '        <property name="label">%s</property>\n' "$model"
        printf '%s\n' '      </object>'
        printf '%s\n' '    </child>'
    done <<<"$MODELS"

    printf '%s\n' '  </object>'
    printf '%s\n' '</interface>'
} >"$MENU_FILE"

{
    printf '%s\n' '// Auto-generated menu actions for LM Studio models'
    printf '%s\n' '// This file should be included in waybar config.jsonc menu-actions section'
    printf '%s\n' '{'

    first=true
    while IFS= read -r model; do
        [[ -n "$model" ]] || continue
        model_id="${model//\//-}"
        action="\$HOME/.config/waybar/scripts/lmstudio_change_model.sh \\\"$model\\\""
        [[ "$first" == true ]] || printf '%s\n' ','
        first=false
        printf '            "%s": "%s"' "$model_id" "$action"
    done <<<"$MODELS"

    printf '\n%s\n' '}'
} >"$CONFIG_SNIPPET_FILE"
