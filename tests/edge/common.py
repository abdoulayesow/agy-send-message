"""What every topic file needs: the plugin redirected to a private temporary folder, test sessions, `check`.

The runner (../test_edge.py) gives each topic its own TMPDIR and deletes it afterwards.
"""
import json, os, subprocess, sys, tempfile, time

from package import load

HERE = os.path.dirname(os.path.realpath(__file__))
PLUGIN = os.path.join(HERE, "..", "..", "plugin", "agy-send-message")
m = load(PLUGIN)
REAL = (m.ROOT, m.KEY_DIR, m.BRAIN)
m.ROOT = tempfile.mkdtemp(prefix="agy-send-message-test-")
m.KEY_DIR = os.path.join(m.ROOT, "config", "agy-send-message")
m.BRAIN = os.path.join(m.ROOT, "brain")  # agy transcripts
m.AGENT_COMM = None  # fake sessions are this python process, not agy
m.held = lambda pid, conv: True  # ... and hold no agy presence lock
if any(os.path.realpath(m.ROOT).startswith(os.path.realpath(path)) for path in REAL):
    raise SystemExit(f"the temporary folder {m.ROOT} is inside the real message folders")
if m.modules_with(REAL):
    raise SystemExit(f"still the real message folders: {m.modules_with(REAL)}")
ME, PEER = "11111111-0000-0000-0000-00000000000a", "11111111-0000-0000-0000-00000000000b"
# Prelude for child processes: same private message folder, no agy parent lookup.
PRELUDE = (f"import sys; sys.dont_write_bytecode = True; sys.path.append({HERE!r}); "
           f"from package import load; m = load({PLUGIN!r}); "
           f"m.ROOT = {m.ROOT!r}; m.KEY_DIR = {m.KEY_DIR!r}; m.BRAIN = {m.BRAIN!r}; m.AGENT_COMM = None; "
           "m.held = lambda pid, conv: True; m.agy_ancestor = lambda: None; ")


def child(code, conv=None, stdin=None, timeout=10):
    env = {k: v for k, v in os.environ.items() if k != "ANTIGRAVITY_CONVERSATION_ID"}
    if conv:
        env["ANTIGRAVITY_CONVERSATION_ID"] = conv
    return subprocess.run([sys.executable, "-I", "-c", PRELUDE + code], env=env, input=stdin,
                          capture_output=True, text=True, timeout=timeout)


def delivered(out):
    return [json.loads(l.split(": ", 1)[1]) for l in out.splitlines() if l.startswith("agy-send-message message")]


def read(session, args):
    """read_messages as the message server runs it: the messages are confirmed once the answer is out."""
    out = m.tool_read(session, args)
    m.confirm_read(session)
    return out


def drop(conv, n, **fields):
    """Write a message file straight into an inbox (as a sandboxed command could)."""
    t = 1700000000 + n if "time" not in fields else fields["time"]
    msg = dict({"id": f"{t:.6f}-{n:08x}", "from": "x", "from_conv": ME, "to_conv": conv, "time": t,
                "text": str(n)}, **fields)
    m.write_json(m.open_dir("inbox", conv), f"{msg['id']}.json", msg)
    return msg


def signed(conv, n, **fields):
    msg = dict({"id": f"{time.time():.6f}-{n:08x}", "from": "agy-a", "from_conv": ME, "to_conv": conv,
                "time": time.time(), "hops": 1, "text": str(n)}, **fields)
    msg["sig"] = m.signature(m.load_key(), msg)
    m.write_json(m.open_dir("inbox", conv), f"{msg['id']}.json", msg)
    return msg


class Fake(m.Session):
    def __init__(self, conv, name):
        super().__init__()
        self.agy_pid, self._conv, self.name = os.getpid(), conv, name

    def conversation(self):
        return self._conv



def check(label, ok, detail=""):
    """One result line; the runner reads it. Further lines of the detail are indented, so that they can't look like one."""
    detail = str(detail).replace("\n", "\n     ")
    print(("PASS " if ok else "FAIL ") + label + (f"  ({detail})" if detail and not ok else ""), flush=True)
