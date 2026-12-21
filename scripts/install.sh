#!/bin/sh
# Install the agy-mail plugin into Antigravity CLI. Undo with scripts/uninstall.sh.
set -eu
cd "$(dirname "$0")/.."
[ "$(uname -s)" = Linux ] || { echo "agy-mail: Linux only for now." >&2; exit 1; }
command -v agy >/dev/null || { echo "agy-mail: 'agy' not found on PATH." >&2; exit 1; }
command -v python3 >/dev/null || { echo "agy-mail: 'python3' not found on PATH." >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "agy-mail: needs Python 3.8+." >&2; exit 1; }
python3 -I tests/test_edge.py >/dev/null || { echo "agy-mail: self-test failed; not installing." >&2; exit 1; }
if agy plugin list 2>/dev/null | grep -q 'agy-mail'; then agy plugin uninstall agy-mail; fi
agy plugin install ./plugin/agy-mail
echo "Installed. Restart your agy sessions (also after an upgrade); each joins on its first prompt."
