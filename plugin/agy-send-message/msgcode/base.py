"""Settings, limits and name patterns that several modules use. Imports no other module of the package."""
import json, os, re, sys

VERSION = "0.10.1"
ROOT = f"/tmp/agy-send-message-{os.getuid()}"
KEY_DIR = os.path.expanduser("~/.config/agy-send-message")
PRESENCE = os.path.realpath(os.path.expanduser("~/.gemini/antigravity-cli/presence"))
BRAIN = os.path.expanduser("~/.gemini/antigravity-cli/brain")
CONV_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
MSG_RE = re.compile(r"^\d{10}\.\d{6}-[0-9a-f]{8}\.json\Z")
# A message that needs no reply has its own file name, so the listener (which never reads files) doesn't wake for it.
NOTE_RE = re.compile(r"^\d{10}\.\d{6}-[0-9a-f]{8}\.note\.json\Z")
RESERVED = {"all", "user", "system", "assistant", "human", "agy", "you", "me", "everyone"}
ID_LIKE = re.compile(r"^[0-9a-f-]{8,}\Z")  # names must not look like (a prefix of) a session id
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}\Z")
MAX_BYTES = 16000         # per message
MAX_FILE = 131072         # largest JSON file we will read (JSON can make a message 6x longer)
MAX_READ_BYTES = 32000    # a read_messages call takes no further message once it has this much text (as JSON)
MAX_SEEN_FILE = 4 << 20   # seen-id list (trusted folder): ~90,000 ids
WINDOW = 600              # seconds, for the send limits (settings.py)
CLOCK_SLACK = 60          # seconds a recorded time may lie ahead of now; further ahead means the clock moved back
HOP_TTL = 3600            # received hop counts are forgotten after this long
TRANSCRIPT_TAIL = 4 << 20 # how much of agy's transcript is searched for the user's last input
LISTEN_FRESH = 15         # heartbeat age that still counts as "listening"
MAX_SCAN = 200           # files looked at per read_messages call
MAX_PER_WAKE = 20         # messages printed per wake; the rest wait for the next run
MAX_AGE = 86400           # older messages are rejected (with the seen-id list, stops replays)
KEEP_SEEN = 172800        # ids of read messages are kept this long, for the sender's message status
OUTBOX = 20               # a session's own last messages whose status list_agents shows
GONE_AFTER = 60           # listener exits once its registry entry has been gone this long (after /new)
AGENT_COMM = "agy"        # registry pids must belong to an agy process (guards against pid reuse)
# The file agy starts, not this one: it is part of the listener command, which must equal agy's allow entry.
PLUGIN_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "agy_send_message.py")


def interpreter():
    """The Python agy starts this plugin with (written into mcp_config.json at install), so that every process names
    the same one in the listener command; this one if none is written there. Never raises."""
    try:
        with open(os.path.join(os.path.dirname(PLUGIN_FILE), "mcp_config.json")) as f:
            command = json.load(f)["mcpServers"]["messages"]["command"]
        if os.path.isabs(command):
            return command
    except Exception:
        pass
    return os.path.realpath(sys.executable)


PYTHON = interpreter()
WAIT_CMD = f"{PYTHON} -I {PLUGIN_FILE} wait"
# The same command with another interpreter, as a session started before an upgrade names it: the whole command only.
OTHER_WAIT_CMD = re.compile(r"/(?:[A-Za-z0-9._+-]+/)*python3[A-Za-z0-9._+-]* -I " + re.escape(PLUGIN_FILE) + r" wait\Z")
WAKE_TIME = 30            # turn-start hook: a message newer than this is being announced by the listener
STOP_FRESH = 4            # Stop hook: the listener beats every second, so an older heartbeat means it is gone


def clean_name(name):
    return re.sub(r"[^A-Za-z0-9._-]", "-", str(name)).lstrip("._-")[:40] or "agy"


def is_fresh(age, limit):
    return -2 <= age < limit  # a heartbeat from the future (planted, or the clock moved back) doesn't count


# Last on purpose: see app.py.
BASE_COMPLETE = True
