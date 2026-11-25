#!/usr/bin/env bash
# Generate a validated machine-local Waybar config. The tracked config.jsonc is
# the base; an untracked config.local.jsonc replaces its top-level keys. The LM
# Studio menu is generated only when the merged config defines custom/lmstudio,
# so the bar starts from the base config alone.

set -euo pipefail

CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/waybar"
TEMPLATE_CONFIG_FILE="${WAYBAR_TEMPLATE_CONFIG:-$HOME/.config/waybar/config.jsonc}"
LOCAL_CONFIG_FILE="${WAYBAR_LOCAL_CONFIG:-$HOME/.config/waybar/config.local.jsonc}"
GENERATED_CONFIG_FILE="${WAYBAR_GENERATED_CONFIG:-$CACHE_DIR/config.generated.jsonc}"
MENU_FILE="${LMSTUDIO_MENU_FILE:-$CACHE_DIR/lmstudio_menu.xml}"
MENU_ACTIONS_FILE="${LMSTUDIO_MENU_ACTIONS_FILE:-$CACHE_DIR/lmstudio_menu_actions.jsonc}"
TEMP_RESOLVER="${HOME}/.config/waybar/scripts/temperature_resolve_path.sh"
GENERATOR="${HOME}/.config/waybar/scripts/lmstudio_generate_menu.sh"

mkdir -p "$CACHE_DIR" \
    "$(dirname "$GENERATED_CONFIG_FILE")" \
    "$(dirname "$MENU_FILE")" \
    "$(dirname "$MENU_ACTIONS_FILE")"

staged_menu="$(mktemp "${MENU_FILE}.tmp.XXXXXX")"
staged_actions="$(mktemp "${MENU_ACTIONS_FILE}.tmp.XXXXXX")"
staged_config="$(mktemp "${GENERATED_CONFIG_FILE}.tmp.XXXXXX")"
cleanup() {
    rm -f "$staged_menu" "$staged_actions" "$staged_config"
}
trap cleanup EXIT

TEMP_HWMON_PATH="$("$TEMP_RESOLVER" 2>/dev/null || true)"
if [[ -n "$TEMP_HWMON_PATH" && -r "$TEMP_HWMON_PATH" ]]; then
    printf '%s\n' "$TEMP_HWMON_PATH" >"$CACHE_DIR/temperature_hwmon_path"
else
    : >"$CACHE_DIR/temperature_hwmon_path"
fi
export TEMP_HWMON_PATH

# Merge the base and local config into the staged path. Prints "lmstudio" when
# the merged config defines the optional LM Studio module, otherwise "base".
config_profile="$(python3 - "$TEMPLATE_CONFIG_FILE" "$LOCAL_CONFIG_FILE" "$staged_config" <<'PY'
import json
import sys
from pathlib import Path

BACKSLASH = chr(92)


class JsoncError(ValueError):
    pass


def strip_jsonc_comments(text):
    """Return text with // and /* */ comments replaced by whitespace.

    String contents are kept. A comment becomes a space (newlines inside it
    are kept), so it still separates tokens: "2/* */4" stays invalid instead
    of becoming 24. An unterminated block comment raises JsoncError.
    """
    out = []
    i = 0
    in_string = False
    while i < len(text):
        char = text[i]
        if in_string:
            out.append(char)
            if char == BACKSLASH:
                out.append(text[i + 1 : i + 2])
                i += 2
                continue
            if char == '"':
                in_string = False
            i += 1
        elif char == '"':
            in_string = True
            out.append(char)
            i += 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            if end < 0:
                line = text.count("\n", 0, i) + 1
                raise JsoncError(f"unterminated block comment starting on line {line}")
            out.append(" " + "\n" * text.count("\n", i, end))
            i = end + 2
        else:
            out.append(char)
            i += 1
    return "".join(out)


def load_object(path, label):
    try:
        data = json.loads(strip_jsonc_comments(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"Error: Invalid {label} {path}: {exc}", file=sys.stderr)
        raise SystemExit(1)
    if not isinstance(data, dict):
        print(f"Error: {label} {path} must contain a JSON object", file=sys.stderr)
        raise SystemExit(1)
    return data


template_file, local_file, staged_config_file = map(Path, sys.argv[1:])
config = load_object(template_file, "Waybar config")
if local_file.is_file():
    config.update(load_object(local_file, "local Waybar config"))

staged_config_file.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
print("lmstudio" if isinstance(config.get("custom/lmstudio"), dict) else "base")
PY
)"

if [[ "$config_profile" == "lmstudio" ]]; then
    # Generate into staged paths. Validation failures therefore leave all final
    # LM menu, action, and generated-config artifacts untouched.
    LMSTUDIO_MENU_FILE="$staged_menu" \
    LMSTUDIO_MENU_ACTIONS_FILE="$staged_actions" \
        "$GENERATOR"

    python3 - \
        "$staged_config" \
        "$staged_menu" \
        "$staged_actions" \
        "$MENU_FILE" <<'PY'
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree

(
    staged_config_file,
    staged_menu_file,
    staged_actions_file,
    final_menu_file,
) = map(Path, sys.argv[1:])

config = json.loads(staged_config_file.read_text(encoding="utf-8"))
actions_text = re.sub(r"//.*?$", "", staged_actions_file.read_text(encoding="utf-8"), flags=re.MULTILINE)

try:
    menu_actions = json.loads(actions_text)
except json.JSONDecodeError as exc:
    print(f"Error: Invalid LM Studio menu actions: {exc}", file=sys.stderr)
    raise SystemExit(1)

if not isinstance(menu_actions, dict) or not all(
    isinstance(key, str) and isinstance(value, str)
    for key, value in menu_actions.items()
):
    print("Error: LM Studio menu actions must be a string-to-string object", file=sys.stderr)
    raise SystemExit(1)

try:
    menu_root = ElementTree.parse(staged_menu_file).getroot()
except (OSError, ElementTree.ParseError) as exc:
    print(f"Error: Invalid LM Studio menu XML: {exc}", file=sys.stderr)
    raise SystemExit(1)

menu_items = [
    element
    for element in menu_root.iter("object")
    if element.get("class") == "GtkMenuItem"
]
menu_item_ids = [element.get("id") for element in menu_items]
if len(menu_item_ids) != len(set(menu_item_ids)):
    print("Error: LM Studio menu contains duplicate item IDs", file=sys.stderr)
    raise SystemExit(1)

if menu_actions:
    if set(menu_item_ids) != set(menu_actions):
        print("Error: LM Studio menu item IDs do not match menu actions", file=sys.stderr)
        raise SystemExit(1)
elif menu_item_ids == ["no-models"]:
    sensitive = menu_items[0].find("./property[@name='sensitive']")
    if sensitive is None or (sensitive.text or "").strip().lower() != "false":
        print("Error: Empty LM Studio menu item must be insensitive", file=sys.stderr)
        raise SystemExit(1)
else:
    print("Error: Empty LM Studio actions require the no-models menu item", file=sys.stderr)
    raise SystemExit(1)

module = config["custom/lmstudio"]
module.setdefault("menu", "on-click-right")
module["menu-file"] = str(final_menu_file)
module["menu-actions"] = menu_actions

staged_config_file.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
PY

    # Commit the already validated set. Each replace is same-filesystem and
    # atomic; no final artifact is touched before every staged artifact passes
    # validation.
    mv -f "$staged_menu" "$MENU_FILE"
    staged_menu=""
    mv -f "$staged_actions" "$MENU_ACTIONS_FILE"
    staged_actions=""
fi

mv -f "$staged_config" "$GENERATED_CONFIG_FILE"
staged_config=""

printf 'Generated Waybar config: %s\n' "$GENERATED_CONFIG_FILE"
if [[ -n "$TEMP_HWMON_PATH" ]]; then
    printf 'Temperature sensor cache: %s\n' "$TEMP_HWMON_PATH"
else
    printf '%s\n' 'Warning: no CPU temperature path found; custom/temperature may show N/A' >&2
fi
