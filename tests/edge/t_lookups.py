"""Lookups of running processes that fail or can't be trusted: a wrong "ended" would delete a session's name and messages."""
import errno, json, os, sys, time

from common import ME, PEER, Fake, check, child, drop, m

OTHER = "22222222-0000-0000-0000-00000000000c"


def refuse(*args):
    raise PermissionError(13, "not permitted")


def patched(holder, name, value, action):
    """What `action` returns while holder.name is `value`."""
    real = getattr(holder, name)
    setattr(holder, name, value)
    try:
        return action()
    finally:
        setattr(holder, name, real)


def session_files(conv, name):
    return [os.path.join(m.KEY_DIR, "sessions", f"{conv}.json"), os.path.join(m.KEY_DIR, "names", name),
            os.path.join(m.ROOT, "agents", f"{conv}.json"), os.path.join(m.ROOT, "inbox", conv)]


# A session whose process can't be looked up.
m.claim_name("unsure", PEER, os.getppid())
m.write_record(PEER, "unsure", os.getppid())
drop(PEER, 1)
FILES, RECORD = session_files(PEER, "unsure"), m.records()[PEER]


def while_unknown():
    listed = [a["name"] for a in m.live_agents()]
    m.forget(PEER, RECORD)
    return listed, m.claim_name("unsure", OTHER, os.getpid())


listed, taken = patched(m, "process_info", refuse, while_unknown)
check("lookup error: the session's record, name and messages stay", all(map(os.path.exists, FILES)) and not taken,
      [f for f in FILES if not os.path.exists(f)] or taken)
later = [a["name"] for a in m.live_agents()]
check("lookup error: the session is hidden from lists until the next good answer", listed == [] and later == ["unsure"],
      (listed, later))

# Ended: no such process, or one of another user that got the number.
gone = patched(m, "AGENT_COMM", None, lambda: m.pid_alive(4194303))
own_uid = os.getuid()
theirs = patched(os, "getuid", lambda: own_uid + 1, lambda: m.pid_alive(os.getppid()))
check("lookup: a missing process or another user's counts as ended", gone is False and theirs is False, (gone, theirs))


# Processes whose arguments can't be read: only one that may be Python can be a session of ours. None: it ended.
NAMES = {4194001: "python3", 4194003: "Python", 4194004: "PYTHON3.13", 4194005: "", 4194006: OSError(5, "no"),
         4194007: "bash", 4194008: "trustd", 4194009: None}
VANISHED = 4194002


def unreadable_args(pid):
    raise PermissionError(13, "not permitted") if pid != VANISHED else FileNotFoundError(2, "gone")


def named(pid):
    if isinstance(NAMES[pid], OSError):
        raise NAMES[pid]
    return None if NAMES[pid] is None else (NAMES[pid], 1, os.getuid())


def listed_sessions():
    return patched(m, "arguments", unreadable_args, lambda: patched(m, "process_info", named, m.open_sessions))


got = patched(m, "own_processes", lambda: [*NAMES, VANISHED], listed_sessions)
found = sorted(int(line.split()[1]) for line in got)
check("lookup error: a Python or unnamed process that can't be read counts as a possibly open session, others don't",
      found == [4194001, 4194003, 4194004, 4194005, 4194006], got)

# The open files of agy, only partly readable.
m.PRESENCE = os.path.realpath(os.path.join(m.ROOT, "presence"))
os.makedirs(m.PRESENCE)
OLD = open(os.path.join(m.PRESENCE, ME + ".lock"), "w")
os.utime(OLD.name, (time.time() - 100,) * 2)
session = m.Session()
session.agy_pid = os.getpid()
session.register()
drop(ME, 2)
NEW = open(os.path.join(m.PRESENCE, OTHER + ".lock"), "w")
# The system's lookup of one open file, which each system has its own way: (holder, name, is the answer about the older
# lock's file, what rules out that a file is a lock: closed meanwhile, on Linux also a path too long to read). Replaced
# below the code that handles the error, or it isn't tested.
if sys.platform == "darwin":
    st = os.stat(OLD.name)
    OLDER = m.mac_file_id(st.st_dev, st.st_ino)
    PER_FILE = (m, "mac_ask", lambda name, raw: name == "proc_pidfdinfo" and m.mac_decode_file(raw) == OLDER,
                [OSError(errno.EBADF, "closed")])
else:
    PER_FILE = (os, "readlink", lambda path, target: target == OLD.name,
                [FileNotFoundError(2, "closed"), OSError(errno.ENAMETOOLONG, "too long")])
HOLDER, LOOKUP, IS_OLDER, NO_LOCK = PER_FILE


def all_but_one(error):
    """The per-file lookup as if the older lock's file gave this error."""
    real = getattr(HOLDER, LOOKUP)

    def answer(first, *args, **kwargs):
        found = real(first, *args, **kwargs)
        if IS_OLDER(first, found):
            raise error
        return found
    return answer


name = str(session.name)
got = patched(HOLDER, LOOKUP, all_but_one(PermissionError(13, "not permitted")), session.register)
kept = all(map(os.path.exists, session_files(ME, name)))
check("lookup: a half-read file list never switches the conversation", got is None and session.conv == ME and kept,
      (got, session.conv, kept))
got = [patched(HOLDER, LOOKUP, all_but_one(error), session.conversation) for error in NO_LOCK]
check("lookup: a file closed while reading, or one that can't be a lock, is no error", got == [OTHER] * len(NO_LOCK), got)
OLD.close()
NEW.close()

# A message server whose parent is not agy: the test process, while only "agy" counts.
DEAD = "11111111-0000-0000-0000-0000000000dd"
SERVED = "33333333-0000-0000-0000-000000000001"
m.write_record(DEAD, "dead", 4194303)
leftover = os.path.join(m.KEY_DIR, "sessions", "44444444-0000-0000-0000-000000000001.nag")
with open(leftover, "w"):
    pass
os.utime(leftover, (time.time() - 90000,) * 2)
calls = [("list_agents", {}), ("set_name", {"name": "me-too"}), ("read_messages", {})]
requests = "".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": n, "arguments": a}}) + "\n"
                   for i, (n, a) in enumerate(calls))
p = child(f"m.AGENT_COMM = 'agy'; m.Session.conversation = lambda self: {SERVED!r}; m.serve_mcp(); import time; time.sleep(1)",
          stdin=requests)
check("unrecognised parent: the server registers and deletes nothing",
      p.returncode == 0 and SERVED not in m.records() and DEAD in m.records() and os.path.exists(leftover),
      (p.stderr[-300:], list(m.records()), os.path.exists(leftover)))
answers = [json.loads(line)["result"] for line in p.stdout.splitlines()]
check("unrecognised parent: every tool says why",
      len(answers) == 3 and all(a["isError"] and "does not recognise" in a["content"][0]["text"] for a in answers), answers)
