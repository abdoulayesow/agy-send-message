#!/bin/sh
# Install the agy-send-message plugin into Antigravity CLI. Undo with scripts/uninstall.sh.
set -eu
CDPATH= cd -- "$(dirname "$0")/.."
. scripts/find-python.sh
command -v agy >/dev/null || { echo "agy-send-message: 'agy' not found on PATH." >&2; exit 1; }
find_python || { echo "agy-send-message: not installed: needs a working Python 3.8+ (python3 on PATH; on macOS:" \
  "xcode-select --install, or Homebrew's python)." >&2; exit 1; }
case "${1:-}" in ""|--allow-tools|--no-allow-tools) ;; *) echo "usage: $0 [--allow-tools|--no-allow-tools]" >&2; exit 2 ;; esac
# The one Python that agy will start the plugin with; also used below (see scripts/deploy.py).
py=$("$py" -I scripts/deploy.py pick) || { echo "agy-send-message: not installed: needs a working Python 3.8+." >&2; exit 1; }

plugins=$(agy plugin list) || { echo "agy-send-message: not installed: \`agy plugin list\` failed." >&2; exit 1; }
listed() { printf '%s\n' "$plugins" | grep -qE "^- $1 \("; }

# Open agy sessions keep the version they started with until they are restarted. That works only if both versions
# understand each other's messages; else refuse (their message servers or listeners would recreate old state).
check_sessions() {
  sessions=$("$py" -I scripts/deploy.py sessions) && code=0 || code=$?
  if [ "$code" -eq 3 ]; then sessions=; return; fi
  if [ "$code" -eq 0 ] && listed agy-send-message && "$py" -I scripts/deploy.py keeps-sessions; then return; fi
  [ "$code" -eq 0 ] || { echo "agy-send-message: not installed: can't check for open agy sessions." >&2; exit 1; }
  echo "agy-send-message: agy sessions are using the plugin, and this version can't be installed while they are open:" >&2
  printf '%s\n' "$sessions" >&2
  echo "Close them (if you are an agy agent, that includes this session: install from a plain terminal instead)," \
       "then run this again." >&2
  exit 1
}
check_sessions
new=$("$py" -I -c 'import json; print(json.load(open("plugin/agy-send-message/plugin.json"))["version"])')
echo "agy-send-message $new: running the self-test (about half a minute) ..."
"$py" -I tests/test_edge.py >/dev/null || { echo "agy-send-message: self-test failed; not installing. Details: python3 -I tests/test_edge.py" >&2; exit 1; }
check_sessions  # one may have started or ended meanwhile
# An upgrade keeps the current approval setting, unless an option says otherwise. All entries present = the user said yes
# (also when an upgrade failed halfway); none = "no" only if the plugin is installed.
current=
if [ -z "${1:-}" ]; then
  current=$("$py" -I scripts/permissions.py status 2>/dev/null) || current=
  if [ "$current" != yes ] && ! listed agy-send-message; then current=; fi
fi
# Made before anything is changed, so that a failure here leaves the installed plugin as it is.
staged=$("$py" -I scripts/deploy.py stage "$py")
trap 'rm -rf "${staged%/*}"' EXIT
trap 'exit 130' HUP INT TERM
if [ -z "$sessions" ]; then
  # Versions before 0.6.0 were called agy-mail: remove that plugin and its folders.
  if listed agy-mail; then agy plugin uninstall agy-mail; fi
  rm -rf "/tmp/agy-mail-$(id -u)" "$HOME/.config/agy-mail"
  # Never with sessions open: agy may replace the folder in a way that leaves them without the guard for a moment.
  if ! listed agy-send-message || [ ! -e "$HOME/.gemini/config/plugins/agy-send-message" ]; then
    agy plugin install "$staged"
  fi
fi
# An upgrade; after a first install it completes what agy copied.
"$py" -I scripts/deploy.py switch "$staged" ${sessions:+--sessions-open}
mac_warning() {
  [ "$os" != Darwin ] ||
    echo "On macOS it is not yet tested whether the plugin's guard blocks variations of the listener command: no is safer for now."
}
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
       mac_warning
       printf "Allow? [y/N] "
       read -r allow || allow=n
     else
       allow=ask
     fi ;;
esac
case "$allow" in
  y|Y|yes|Yes|YES) "$py" -I scripts/permissions.py add ${sessions:+--keep-old} ||
     echo "Could not add the allow entries: agy will ask for approval. See the error above." >&2 ;;
  ask) echo "Not changing agy permissions: no terminal to ask the user. Ask the user whether agy sessions may" \
            "send and receive messages without approval questions (message tools + listener command); only if they say yes, run:" \
            "python3 -I scripts/permissions.py add" >&2
       mac_warning >&2 ;;
  *) # "no" also takes back an earlier yes
     "$py" -I scripts/permissions.py remove || echo "Could not check agy permissions; look for agy-send-message" \
       "entries in ~/.gemini/antigravity-cli/settings.json yourself." >&2
     echo "To allow later: python3 -I scripts/permissions.py add" ;;
esac
"$py" -I scripts/deploy.py command "$py" || echo "Could not install the agy-send-message command; the plugin works without it." >&2
if [ -n "$sessions" ]; then
  echo "Installed agy-send-message $new. These agy sessions keep the old version until you restart them:"
  printf '%s\n' "$sessions"
else
  echo "Installed agy-send-message $new. Each agy session joins on its first prompt."
fi
