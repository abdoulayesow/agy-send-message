#!/bin/sh
# Remove the agy-mail plugin and its mailbox. Restart running agy sessions afterwards:
# a listener that is already running keeps waiting until its agy session exits.
set -eu
if agy plugin list 2>/dev/null | grep -q 'agy-mail'; then
  agy plugin uninstall agy-mail
else
  echo "agy-mail plugin is not installed (nothing to uninstall)."
fi
rm -rf "/tmp/agy-mail-$(id -u)" "$HOME/.config/agy-mail"
echo "Uninstalled agy-mail. Restart your agy sessions."
