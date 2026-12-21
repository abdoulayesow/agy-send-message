#!/bin/sh
# Remove the agy-send-message plugin and its message folder. Restart running agy sessions afterwards:
# a listener that is already running keeps waiting until its agy session exits.
set -eu
if agy plugin list 2>/dev/null | grep -qE '^- agy-send-message \('; then
  agy plugin uninstall agy-send-message
else
  echo "agy-send-message plugin is not installed (nothing to uninstall)."
fi
rm -rf "/tmp/agy-send-message-$(id -u)" "$HOME/.config/agy-send-message"
python3 -I "$(dirname "$0")/permissions.py" remove
echo "Uninstalled agy-send-message. Restart your agy sessions."
