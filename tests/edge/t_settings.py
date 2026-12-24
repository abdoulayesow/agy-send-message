"""The user's settings file, read by real processes."""
import json, os, shutil, subprocess, sys

from common import PEER, PLUGIN, check, child, m
from pair import me, peer

HOME = os.path.join(m.ROOT, "settings-home")
FOLDER = os.path.join(HOME, ".config", "agy-send-message")
FILE = os.path.join(FOLDER, "settings.json")
DEFAULTS = [12, 30, 60, 1800]
os.makedirs(FOLDER, mode=0o700)


def in_use(content):
    """[hops, per session, total, reminder seconds] of a process that finds this file."""
    if isinstance(content, bytes):
        with open(FILE, "wb") as f:
            f.write(content)
    elif content is not None:
        with open(FILE, "w") as f:
            json.dump(content, f)
    code = (f"import sys; sys.dont_write_bytecode = True; sys.path.insert(0, {PLUGIN!r}); from msgcode import settings as s, tools, hooks; "
            "print([tools.MAX_HOPS, tools.PAIR_LIMIT, tools.TOTAL_LIMIT, hooks.NAG_EVERY])")
    p = subprocess.run([sys.executable, "-I", "-c", code], env=dict(os.environ, HOME=HOME), capture_output=True, text=True, timeout=10)
    return json.loads(p.stdout) if p.stdout else p.stderr


check("settings: no file, the defaults", in_use(None) == DEFAULTS, in_use(None))
got = in_use({"max_hops": 20, "messages_per_session": 5, "messages_total": 7, "reminder_minutes": 60, "other": 1})
check("settings: all four are used", got == [20, 5, 7, 3600], got)
got = [in_use(dict(zip(m.BOUNDS, x))) for x in ((2, 1, 1, 5), (30, 60, 120, 1440), (2, 1, 1, 0))]
check("settings: lowest and highest values", got == [[2, 1, 1, 300], [30, 60, 120, 86400], [2, 1, 1, 0]], got)
got = [in_use(dict(zip(m.BOUNDS, x))) for x in ((1, 0, 0, 4), (31, 61, 121, 1441), (2.0, True, "5", None), (-1, [], {}, -5))]
check("settings: out of bounds or not a whole number means the default", got == [DEFAULTS] * 4, got)
got = in_use({"max_hops": 99, "messages_total": 7})
check("settings: one bad value doesn't spoil the others", got == [12, 30, 7, 1800], got)
got = [in_use(x) for x in (b"", b"{cut", b"\xff\xfe", b"[" * 100000, b"[1]", b"null", b'{"max_hops": 20}' + b" " * 200000)]
check("settings: a damaged or huge file means the defaults, no error", got == [DEFAULTS] * len(got), got)
os.rename(FILE, FILE + ".real")
with open(FILE + ".real", "w") as f:
    json.dump({"max_hops": 20}, f)
os.symlink(FILE + ".real", FILE)
linked = in_use(None)
os.remove(FILE)
os.mkfifo(FILE)
check("settings: a link or a pipe instead of the file is ignored", [linked, in_use(None)] == [DEFAULTS] * 2, linked)
shutil.rmtree(FOLDER)
check("settings: no folder, the defaults, and it isn't created", in_use(None) == DEFAULTS and not os.path.exists(FOLDER))

# What the settings do.
m.PAIR_LIMIT, m.TOTAL_LIMIT = 2, 3
got = [m.tool_send(me, {"to": peer.name, "message": "x"}) for _ in range(3)]
check("settings: the sender's own limit counts and is named", got[1].startswith("Sent") and "(2 per agent / 3 total" in got[2], got)
m.PAIR_LIMIT, m.TOTAL_LIMIT, m.MAX_HOPS = 30, 60, 3
me.next_hops = lambda conv, targets: {t: 4 for t in targets}
low = m.tool_send(me, {"to": peer.name, "message": "x"})
m.MAX_HOPS = 30
high = m.tool_send(me, {"to": peer.name, "message": "far travelled"})
m.MAX_HOPS = 2
got = m.tool_read(peer, {})
m.confirm_read(peer)
check("settings: a higher hop limit of the sender doesn't make the receiver reject", "limit reached (3" in low and high.startswith("Sent")
      and "far travelled" in got and "rejected" not in got and "don't answer" in got, got)
stop = json.dumps({"conversationId": PEER, "terminationReason": "NO_TOOL_CALL"})
got = [child(f"m.NAG_EVERY = {seconds}; m.agy_ancestor = lambda: 1; m.listener_allowed = lambda: True; m.stop_hook()", stdin=stop).stdout
       for seconds in (0, 1800)]
due = child(f"m.NAG_EVERY = 0; print(m.nag_due({PEER!r}))").stdout
check("settings: reminder 0 = never asked to start the listener", due == "False\n" and got[0] == ""
      and "listener is not running" in got[1], got)
