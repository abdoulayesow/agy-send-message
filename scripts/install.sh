#!/bin/sh
# Install the agy-send-message plugin into Antigravity CLI. Undo with scripts/uninstall.sh.
set -eu
cd "$(dirname "$0")/.."
[ "$(uname -s)" = Linux ] || { echo "agy-send-message: Linux only for now." >&2; exit 1; }
command -v agy >/dev/null || { echo "agy-send-message: 'agy' not found on PATH." >&2; exit 1; }
command -v python3 >/dev/null || { echo "agy-send-message: 'python3' not found on PATH." >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "agy-send-message: needs Python 3.8+." >&2; exit 1; }
python3 -I tests/test_edge.py >/dev/null || { echo "agy-send-message: self-test failed; not installing. Details: python3 -I tests/test_edge.py" >&2; exit 1; }
case "${1:-}" in ""|--allow-tools|--no-allow-tools) ;; *) echo "usage: $0 [--allow-tools|--no-allow-tools]" >&2; exit 2 ;; esac
# Refuse while agy sessions run this plugin (their message servers or listeners would recreate old state).
if python3 -I - <<'PY'
import os, sys
me = {os.getpid(), os.getppid()}
for pid in filter(str.isdigit, os.listdir("/proc")):
    if int(pid) in me:
        continue
    try:
        args = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
    except OSError:
        continue
    if any(a.endswith((b"/agy_send_message.py", b"/agy_mail.py")) for a in args) and \
            any(a in (b"mcp", b"wait") for a in args):
        sys.exit(0)
sys.exit(1)
PY
then
  echo "agy-send-message: agy sessions are using the plugin. Close them (if you are an agy agent, that includes" \
       "this session: install from a plain terminal instead), then run this again." >&2
  exit 1
fi
if agy plugin list 2>/dev/null | grep -qE '^- agy-send-message \('; then agy plugin uninstall agy-send-message; fi
# Versions before 0.6.0 were called agy-mail: remove that plugin and its folders.
if agy plugin list 2>/dev/null | grep -qE '^- agy-mail \('; then agy plugin uninstall agy-mail; fi
rm -rf "/tmp/agy-mail-$(id -u)" "$HOME/.config/agy-mail"
agy plugin install ./plugin/agy-send-message
# Optional: let sessions send and receive without approval questions (4 message tools + the listener command).
case "${1:-}" in
  --allow-tools) allow=y ;;
  --no-allow-tools) allow=n ;;
  *) if [ -t 0 ]; then
       echo "Let agy sessions send and receive messages without asking you each time? This allows the 4 message"
       echo "tools and the listener command. Where agy's terminal sandbox is unavailable (some Ubuntu setups),"
       echo "the listener then runs outside the sandbox; it only touches its own message folder."
       printf "Allow? [y/N] "
       read -r allow || allow=n
     else
       allow=ask
     fi ;;
esac
case "$allow" in
  y|Y|yes|Yes|YES) python3 -I scripts/permissions.py add ||
     echo "Could not add the allow entries: agy will ask for approval. See the error above." >&2 ;;
  ask) echo "Not changing agy permissions: no terminal to ask the user. Ask the user whether agy sessions may" \
            "send and receive messages without approval questions (message tools + listener command); only if they say yes, run:" \
            "python3 -I scripts/permissions.py add" ;;
  *) # "no" also takes back an earlier yes
     python3 -I scripts/permissions.py remove || echo "Could not check agy permissions; look for agy-send-message" \
       "entries in ~/.gemini/antigravity-cli/settings.json yourself." >&2
     echo "To allow later: python3 -I scripts/permissions.py add" ;;
esac
echo "Installed. Restart your agy sessions (also after an upgrade); each joins on its first prompt."
