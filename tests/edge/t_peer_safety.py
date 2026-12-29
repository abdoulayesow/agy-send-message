"""Peers when in doubt: an unreadable record, lock or folder, the same id twice, and two at the same moment."""
import json, os, time

from common import ME, check, m
from peering import IDS, age, agy_session, claim, error_of, kill, path, rows, saved, serve, start_child

AGY2, AGY3 = "99999999-0000-0000-0000-0000000000f0", "99999999-0000-0000-0000-0000000000f1"
sender, other = agy_session(ME, "sender"), agy_session(AGY2, None)


def refused(name):
    return m.tool_set_name(other, {"name": name}).startswith("Error")


def open_files():
    return len(os.listdir("/dev/fd"))


# Unknown: something that isn't a regular file stands where the lock should be.
TARGET = os.path.join(m.ROOT, "elsewhere")
with open(TARGET, "w"):
    pass
KINDS = {"folder": os.mkdir, "FIFO": os.mkfifo, "link": lambda lock: os.symlink(TARGET, lock)}
for number, (kind, plant) in enumerate(KINDS.items()):
    conv, name = IDS[number], f"odd-{kind}"
    m.write_peer(conv, name, "/x")
    m.claim_name(name, conv, None)
    lock = path("peers", f"{conv}.lock")
    plant(lock)
    m.retire_ended()
    taken = not refused(name)
    check(f"peer with a {kind} for a lock: hidden, nothing changed, name kept",
          m.peer_alive(conv) is None and conv not in rows() and saved("peers", f"{conv}.json") and not saved("closed", f"{conv}.json")
          and not taken and claim(name) == conv, (rows().get(conv), taken))
    before = open_files()
    error = error_of(m.hold_peer_lock, conv)
    check(f"peer with a {kind} for a lock: its server gets an error, the file stays, nothing is left open",
          "lock" in error and os.path.lexists(lock) and open_files() == before, (error, before, open_files()))
    (os.rmdir if kind == "folder" else os.remove)(lock)
    m.retire_ended()

HELD = IDS[3]
fd = m.hold_peer_lock(HELD)
before = open_files()
errors = [error_of(m.hold_peer_lock, HELD) for _ in range(3)] + [m.peer_alive(HELD) for _ in range(3)]
check("peer: refused and probing calls leave no file open", open_files() == before and errors[3:] == [True] * 3,
      (errors, before, open_files()))
os.close(fd)

# The record is unreadable, or gone, while its server runs.
BROKEN = IDS[4]
server = serve(BROKEN, "broken")
m.tool_send(sender, {"to": "broken", "message": "waits"})
m.seen_ids(BROKEN, {"x": time.time()})
for label, damage in (("an unreadable", "{"), ("no", None)):
    record = path("peers", f"{BROKEN}.json")
    if damage is None:
        os.remove(record)
    else:
        with open(record, "w") as f:
            f.write(damage)
    m.write_json(m.key_dir("closed"), f"{BROKEN}.json", {"name": "broken"})
    age(path("closed", f"{BROKEN}.json"), path(f"seen-{BROKEN}.json"))
    m.clean_leftovers()
    m.retire_ended()
    taken = not refused("broken")
    check(f"live peer with {label} record: keeps its name, waiting mail and seen list",
          not taken and claim("broken") == BROKEN and len(m.waiting(BROKEN)) == 1 and saved(f"seen-{BROKEN}.json"),
          (taken, m.waiting(BROKEN)))
kill(server)

RENAMED = IDS[5]
server = serve(RENAMED, "old-name")
m.write_peer(RENAMED, "new-name", "/x")
check("live peer: a claim on a name it no longer has is given away", not refused("old-name") and claim("old-name") == AGY2)
kill(server)
m.retire_ended()

# The same id in both folders (made by hand): the agy session counts.
BOTH = IDS[6]
twin = agy_session(BOTH, "twin")
fd = m.hold_peer_lock(BOTH)
m.write_peer(BOTH, "shadow", "/x")
listed = [a["name"] for a in m.live_agents() if a["conv"] == BOTH]
os.close(fd)
m.retire_ended()
check("peer with the id of an agy session: listed once, and the agy session loses nothing",
      listed == ["twin"] and claim("twin") == BOTH and os.path.exists(os.path.join(m.ROOT, "agents", f"{BOTH}.json"))
      and BOTH in m.records() and not saved("closed", f"{BOTH}.json"), listed)

# Somebody else changed the record between the look and the closing.
STALE = IDS[7]
kill(serve(STALE, "newer"))
m.retire_peer(STALE, dict(m.peer_records()[STALE], name="earlier"))
check("peer: closing with an outdated record changes nothing",
      saved("peers", f"{STALE}.json") and saved("peers", f"{STALE}.lock") and not saved("closed", f"{STALE}.json"))
m.retire_ended()
record = m.records()[BOTH]
m.retire(BOTH, {"name": "earlier", "pid": 4194303})
check("agy session: closing with an outdated record changes nothing",
      m.records().get(BOTH) == record and claim("twin") == BOTH and not saved("closed", f"{BOTH}.json"))

LATE = IDS[8]
os.close(m.hold_peer_lock(LATE))
real = m.lone_peer_locks


def written_meanwhile(known):
    found = real(known)
    m.write_peer(LATE, "late", "/x")
    return found


m.lone_peer_locks = written_meanwhile
try:
    m.retire_ended_peers()
finally:
    m.lone_peer_locks = real
check("peer: a record written while the sweep looks keeps its lock file", saved("peers", f"{LATE}.lock"))
m.retire_ended()

# A damaged peers folder.
HIDDEN, GONE = IDS[9], IDS[10]
server = serve(HIDDEN, "hidden")
del sender.outbox[:]
m.tool_send(sender, {"to": "hidden", "message": "read"})
m.seen_ids(HIDDEN, {sender.outbox[-1]["id"]: time.time()})
m.tool_send(sender, {"to": "hidden", "message": "waiting"})
gone = agy_session(GONE, "gone")
m.tool_send(sender, {"to": "gone", "message": "closed"})
m.retire(GONE, m.records()[GONE], replaced=True)
m.seen_ids(HIDDEN, {"x": time.time()})
age(path(f"seen-{HIDDEN}.json"))
folder = path("peers")
os.rename(folder, folder + ".good")
with open(folder, "w"):
    pass
try:
    listed = m.tool_list(sender, {})
    status = m.sent_status(sender, ME)
    late = agy_session(AGY3, "later")
    sent = m.tool_send(sender, {"to": late.name, "message": "still"})
    m.retire_ended()
    m.clean_leftovers()
    refused_it = m.tool_set_name(other, {"name": "hidden"})
    error = None
except (OSError, SystemExit) as e:
    listed, status, sent, refused_it, error = "", "", "", "", e
check("damaged peers folder: agy sessions still list, register and send",
      error is None and listed.startswith("You are sender") and late.name and sent.startswith("Sent to"), (error, listed, sent))
check("damaged peers folder: cleanup deletes nothing and a peer's name stays", saved(f"seen-{HIDDEN}.json")
      and refused_it.startswith("Error") and claim("hidden") == HIDDEN, refused_it)
check("damaged peers folder: status calls no receiver ended without knowing, and a closed one stays closed",
      "session ended" not in status and status.count('"state": "read"') == 1 and '"state": "waiting"' in status
      and '"state": "waiting (session closed, kept 24 h)"' in status, status)
os.remove(folder)
os.rename(folder + ".good", folder)
kill(server)

# A probe in another process is stopped while it holds the lock; the server starting now has to wait for it.
RACE = IDS[11]
os.close(m.hold_peer_lock(RACE))
prober = start_child(f"import sys\nwith m.probed({RACE!r}):\n    print('probing', flush=True); sys.stdin.readline()")
prober.stdout.readline()
waits, real_sleep = [], time.sleep


def let_the_probe_go(seconds):
    """The server's first wait for the registry lock ends the probe."""
    waits.append(seconds)
    if prober.poll() is None:
        prober.stdin.write("\n")
        prober.stdin.flush()
        prober.wait()


time.sleep = let_the_probe_go
try:
    error = error_of(lambda: os.close(m.hold_peer_lock(RACE)))
finally:
    time.sleep = real_sleep
check("a server starting while another process probes waits for it and is not told it is open already",
      not error and waits, (error, len(waits)))
