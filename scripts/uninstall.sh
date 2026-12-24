#!/bin/sh
# Remove the agy-send-message plugin, its folders and its agy "always allow" entries. Only with all agy sessions closed:
# a running agy may write its settings back from memory, and its listener command would then be allowed without the
# plugin's guard.
set -eu
CDPATH= cd -- "$(dirname "$0")/.."
sessions=$(python3 -I scripts/deploy.py sessions) && code=0 || code=$?
if [ "$code" -ne 3 ]; then  # 3 = none
  [ "$code" -eq 0 ] || { echo "agy-send-message: not removed: can't check for open agy sessions." >&2; exit 1; }
  echo "agy-send-message: not removed: agy sessions are using the plugin:" >&2
  printf '%s\n' "$sessions" >&2
  echo "Close them, then run this again from a plain terminal." >&2
  exit 1
fi
python3 -I scripts/permissions.py remove  # first: no allowed command without the guard
if agy plugin list 2>/dev/null | grep -qE '^- agy-send-message \('; then
  agy plugin uninstall agy-send-message
else
  echo "agy-send-message plugin is not installed (nothing to uninstall)."
fi
rm -rf "$HOME/.gemini/config/plugins/agy-send-message" "/tmp/agy-send-message-$(id -u)"  # agy may leave files it didn't copy
python3 -I scripts/deploy.py remove-command
config="$HOME/.config/agy-send-message"
if [ -d "$config" ]; then
  find "$config/" -mindepth 1 -maxdepth 1 ! -name settings.json -exec rm -rf {} +
  if [ -e "$config/settings.json" ]; then echo "Kept your settings: $config/settings.json"; else rm -rf "$config"; fi
fi
echo "Uninstalled agy-send-message."
