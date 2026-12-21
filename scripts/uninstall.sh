#!/bin/sh
# Remove the agy-send-message plugin, its folders and its agy "always allow" entries. Close your agy sessions
# first: a running agy may write its settings back from memory, and a running listener keeps waiting until its
# agy session exits.
set -eu
if agy plugin list 2>/dev/null | grep -qE '^- agy-send-message \('; then
  agy plugin uninstall agy-send-message
else
  echo "agy-send-message plugin is not installed (nothing to uninstall)."
fi
rm -rf "/tmp/agy-send-message-$(id -u)" "$HOME/.config/agy-send-message"
python3 -I "$(dirname "$0")/permissions.py" remove
echo "Uninstalled agy-send-message. Restart your agy sessions."
