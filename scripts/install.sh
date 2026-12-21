#!/bin/sh
# Install the agy-send-message plugin into Antigravity CLI. Undo with scripts/uninstall.sh.
set -eu
cd "$(dirname "$0")/.."
[ "$(uname -s)" = Linux ] || { echo "agy-send-message: Linux only for now." >&2; exit 1; }
command -v agy >/dev/null || { echo "agy-send-message: 'agy' not found on PATH." >&2; exit 1; }
command -v python3 >/dev/null || { echo "agy-send-message: 'python3' not found on PATH." >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "agy-send-message: needs Python 3.8+." >&2; exit 1; }
python3 -I tests/test_edge.py >/dev/null || { echo "agy-send-message: self-test failed; not installing." >&2; exit 1; }
if pgrep -f 'agy_mail.py|agy_send_message.py' >/dev/null 2>&1; then
  echo "agy-send-message: close your running agy sessions first (they use the plugin), then run this again." >&2
  exit 1
fi
if agy plugin list 2>/dev/null | grep -qE '^- agy-send-message \('; then agy plugin uninstall agy-send-message; fi
# Versions before 0.6.0 were called agy-mail: remove that plugin and its folders.
if agy plugin list 2>/dev/null | grep -qE '^- agy-mail \('; then agy plugin uninstall agy-mail; fi
rm -rf "/tmp/agy-mail-$(id -u)" "$HOME/.config/agy-mail"
agy plugin install ./plugin/agy-send-message
# Optional: let sessions use the 4 message tools without an approval question each time.
case "${1:-}" in
  --allow-tools) allow=y ;;
  --no-allow-tools) allow=n ;;
  *) if [ -t 0 ]; then
       printf "Let agy sessions use the message tools without asking each time? [Y/n] "
       read -r allow || allow=n
     else
       allow=ask
     fi ;;
esac
case "$allow" in
  n|N|no|No) echo "Skipped. Add them later with: python3 -I scripts/permissions.py add" ;;
  ask) echo "Not changing agy permissions (no terminal to ask). To allow the message tools without approval" \
            "questions: ./scripts/install.sh --allow-tools, or python3 -I scripts/permissions.py add" ;;
  *) python3 -I scripts/permissions.py add ;;
esac
echo "Installed. Restart your agy sessions (also after an upgrade); each joins on its first prompt."
