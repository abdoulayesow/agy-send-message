#!/bin/sh
# Install the agy-send-message plugin into Antigravity CLI. Undo with scripts/uninstall.sh.
set -eu
cd "$(dirname "$0")/.."
[ "$(uname -s)" = Linux ] || { echo "agy-send-message: Linux only for now." >&2; exit 1; }
command -v agy >/dev/null || { echo "agy-send-message: 'agy' not found on PATH." >&2; exit 1; }
command -v python3 >/dev/null || { echo "agy-send-message: 'python3' not found on PATH." >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "agy-send-message: needs Python 3.8+." >&2; exit 1; }
case "${1:-}" in ""|--allow-tools|--no-allow-tools) ;; *) echo "usage: $0 [--allow-tools|--no-allow-tools]" >&2; exit 2 ;; esac

# Refuse while agy sessions run this plugin (their message servers or listeners would recreate old state).
refuse_if_in_use() {
  sessions=$(python3 -I - <<'PY'
import os, sys
me, found = {os.getpid(), os.getppid()}, set()
for pid in filter(str.isdigit, os.listdir("/proc")):
    if int(pid) in me:
        continue
    try:
        args = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
        if not (any(a.endswith((b"/agy_send_message.py", b"/agy_mail.py")) for a in args) and
                any(a in (b"mcp", b"wait") for a in args)):
            continue
        found.add(f"  process {pid}")
        up = pid
        for _ in range(8):  # name the agy session it belongs to
            up = open(f"/proc/{up}/stat", errors="replace").read().rsplit(")", 1)[1].split()[1]
            if open(f"/proc/{up}/comm", errors="replace").read().strip() == "agy":
                folder = ascii(os.readlink(f"/proc/{up}/cwd"))[1:-1]
                found.discard(f"  process {pid}")
                found.add(f"  agy in {folder} (process {up})")
                break
    except (OSError, IndexError, ValueError):
        continue
print("\n".join(sorted(found)))
sys.exit(0 if found else 3)
PY
  ) && code=0 || code=$?
  if [ "$code" -ne 3 ]; then  # 3 = none; anything else, also a failed check, stops the install
    [ "$code" -eq 0 ] || sessions="  (the check failed)"
    echo "agy-send-message: agy sessions are using the plugin:" >&2
    printf '%s\n' "$sessions" >&2
    echo "Close them (if you are an agy agent, that includes this session: install from a plain terminal instead)," \
         "then run this again." >&2
    exit 1
  fi
}
refuse_if_in_use
new=$(python3 -I -c 'import json; print(json.load(open("plugin/agy-send-message/plugin.json"))["version"])')
echo "agy-send-message $new: running the self-test (about a minute) ..."
python3 -I tests/test_edge.py >/dev/null || { echo "agy-send-message: self-test failed; not installing. Details: python3 -I tests/test_edge.py" >&2; exit 1; }
refuse_if_in_use  # one may have started meanwhile
# An upgrade keeps the current approval setting, unless an option says otherwise. All entries present = the user said yes
# (also when an upgrade failed halfway); none = "no" only if the plugin is installed.
current=
if [ -z "${1:-}" ]; then
  current=$(python3 -I scripts/permissions.py status 2>/dev/null) || current=
  if [ "$current" != yes ] && ! agy plugin list 2>/dev/null | grep -qE '^- agy-send-message \('; then current=; fi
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
  *) if [ "$current" = yes ]; then
       echo "Keeping the current setting: sessions may send and receive messages without asking (change: --no-allow-tools)."
       allow=y
     elif [ "$current" = no ]; then
       echo "Keeping the current setting: agy asks before messages are sent or read (change: --allow-tools)."
       allow=n
     elif [ -t 0 ]; then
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
echo "Installed agy-send-message $new. Restart your agy sessions (also after an upgrade); each joins on its first prompt."
