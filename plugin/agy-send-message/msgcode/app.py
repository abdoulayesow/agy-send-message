"""What ../agy_send_message.py can run. Imports every module, so that a missing or damaged one is noticed at the start."""
# The marks are the last line of each module: importing one fails if the file was cut short.
from .base import BASE_COMPLETE
from .files import FILES_COMPLETE
from .settings import SETTINGS_COMPLETE
from .signing import SIGNING_COMPLETE
from .macos import MACOS_COMPLETE
from .processes import PROCESSES_COMPLETE
from .agy import AGY_COMPLETE
from .trusted import TRUSTED_COMPLETE
from .inbox import INBOX_COMPLETE
from .listener import LISTENER_COMPLETE, wait
from .peers import PEERS_COMPLETE
from .registry import REGISTRY_COMPLETE
from .session import SESSION_COMPLETE
from .tools import TOOLS_COMPLETE
from .server import SERVER_COMPLETE, serve_mcp
from .guard import GUARD_COMPLETE, guard_hook
from .hooks import HOOKS_COMPLETE, session_start, stop_hook, turn_start_hook

# Last on purpose, too: without this table the entry file treats the plugin as damaged.
COMMANDS = {"mcp": serve_mcp, "wait": wait, "session-start": session_start, "turn-start": turn_start_hook, "stop": stop_hook,
            "guard": guard_hook}
