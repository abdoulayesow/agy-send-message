# Sourced by install.sh and uninstall.sh: refuses other systems; find_python puts in $py a Python 3.8+ that runs their
# helpers. On macOS, /usr/bin/python3 without the developer tools only opens Apple's window asking to install them, so
# it is never run then. The order is that of scripts/deploy.py, which picks the Python written into the plugin.
os=$(uname -s)
case "$os" in
  Linux|Darwin) ;;
  *) echo "agy-send-message: works on Linux and macOS only, not on $os." >&2; exit 1 ;;
esac

works() { "$1" -I -c 'import sys; sys.exit(sys.version_info < (3, 8))' >/dev/null 2>&1; }

find_python() {
  if [ "$os" = Linux ]; then
    py=python3
    command -v python3 >/dev/null
    return
  fi
  for py in /Library/Developer/CommandLineTools/usr/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 \
    "$(command -v python3)" /usr/bin/python3; do
    if [ "$py" -ef /usr/bin/python3 ] && ! xcode-select -p >/dev/null 2>&1; then continue; fi
    if works "$py"; then return 0; fi
  done
  return 1
}
