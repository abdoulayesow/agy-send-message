"""Records of Copilot sessions (peers): alive while their server holds a lock, closed like agy sessions when it ends."""
import json, os, time

from common import ME, check, child, m
from peering import IDS, age, agy_session, claim, kill, path, rows, saved, serve, start_child

AGY2 = "99999999-0000-0000-0000-0000000000f0"

sender = agy_session(ME, "sender")

LIVE = IDS[0]
server = serve(LIVE, "copilot", "/work/dir\x1b")
row, mine = rows().get(LIVE, {}), rows().get(ME, {})
listed = m.tool_list(sender, {})
check("peer: listed with its agent and folder while its server holds the lock",
      row.get("name") == "copilot" and row.get("agent") == "copilot" and row.get("cwd") == "/work/dir?" and mine.get("agent") == "agy"
      and listed.count('"name": "copilot"') == 1, (row, mine, listed))

answer = m.tool_send(sender, {"to": "copilot", "message": "hello"})
files = m.waiting(LIVE)
msg = json.load(open(os.path.join(m.ROOT, "inbox", LIVE, files[0]))) if files else {}
status = m.sent_status(sender, ME)
check("peer: an agy session's message lands signed in its inbox and is waiting",
      msg.get("sig") == m.signature(m.load_key(), msg) and '"state": "waiting"' in status, (answer, files, status))
m.seen_ids(LIVE, {msg.get("id"): time.time()})
status = m.sent_status(sender, ME)
check("peer: a message it has read counts as read, not as its session ended", '"state": "read"' in status, status)

other = agy_session(AGY2, None)
refused = m.tool_set_name(other, {"name": "copilot"})
ignores_case = saved("names", "Copilot")  # as on most Macs: this is the claim itself, not to be removed below
if not ignores_case:
    with open(path("names", "Copilot"), "w") as f:  # as a disk that ignores case shows the claim
        f.write(LIVE)
check("peer: its name is refused to an agy session, also in other letter case",
      refused.startswith("Error") and not m.claim_name("Copilot", AGY2, other.agy_pid) and claim("copilot") == LIVE, refused)
if not ignores_case:
    os.remove(path("names", "Copilot"))

second = child(f"m.hold_peer_lock({LIVE!r})")
check("peer: a second server with its id gets a clear error and the first keeps the lock",
      second.returncode != 0 and "already open" in second.stderr and "Traceback" not in second.stderr and m.peer_alive(LIVE) is True,
      (second.returncode, second.stderr))

m.retire_peer(LIVE, m.peer_records()[LIVE])
check("peer: closing a live one changes nothing", saved("peers", f"{LIVE}.json") and not saved("closed", f"{LIVE}.json")
      and claim("copilot") == LIVE)

kill(server)
listed = m.tool_list(sender, {})
with open(path("closed", f"{LIVE}.json")) as f:
    closed = json.load(f)
check("peer server killed: closed with its agent, mail kept, name free",
      closed == {"name": "copilot", "agent": "copilot"} and not saved("peers", f"{LIVE}.json") and not saved("peers", f"{LIVE}.lock")
      and not saved("names", "copilot") and not os.path.exists(os.path.join(m.ROOT, "agents", f"{LIVE}.json"))
      and len(m.waiting(LIVE)) == 1 and '"name": "copilot"' not in listed, (closed, listed, m.waiting(LIVE)))
check("peer: the name of an ended one is given to an agy session",
      m.tool_set_name(other, {"name": "copilot"}) == "You are now copilot." and claim("copilot") == AGY2)

AGAIN = IDS[1]
kill(serve(AGAIN, "again"))
server = serve(AGAIN, "again")
check("peer: restarted after a kill, it takes the lock again", m.peer_alive(AGAIN) is True and AGAIN in rows())
kill(server)

fd = m.hold_peer_lock(IDS[2])
was_held = m.holds_peer_lock(IDS[2], fd)
os.remove(path("peers", f"{IDS[2]}.lock"))
gone = m.holds_peer_lock(IDS[2], fd)
new = m.hold_peer_lock(IDS[2])
replaced = m.holds_peer_lock(IDS[2], fd)
check("peer: a deleted lock file is noticed by its server and can be taken again",
      was_held and not gone and not replaced and m.holds_peer_lock(IDS[2], new), (was_held, gone, replaced))
os.close(fd)
os.close(new)

m.retire_ended()
check("peer: ended ones are closed by the message server's sweep", not saved("peers", f"{AGAIN}.json")
      and saved("closed", f"{AGAIN}.json"))


class Killed(BaseException):
    pass


def die_at(name):
    """Kill the closing when it is about to remove this file of the peers folder (the /tmp marker has the same name)."""
    real = m.remove

    def remove(dfd, f):
        if f == name and os.path.samestat(os.fstat(dfd), os.stat(path("peers"))):
            raise Killed
        real(dfd, f)
    return remove


def killed_closing(conv, name):
    """Returns (closed record written, peer record there, lock file there) as the kill left it."""
    kill(serve(conv, name))
    real, record = m.remove, m.peer_records()[conv]
    m.remove = die_at(f"{conv}.json" if name == "early" else f"{conv}.lock")
    try:
        m.retire_peer(conv, record)
    except Killed:
        pass
    finally:
        m.remove = real
    return saved("closed", f"{conv}.json"), saved("peers", f"{conv}.json"), saved("peers", f"{conv}.lock")


EARLY, LATE = IDS[4], IDS[5]
between = killed_closing(EARLY, "early")
m.live_agents()
check("peer killed while closing: the lock file outlives the record, and the next look finishes it",
      between[1:] == (True, True) and saved("closed", f"{EARLY}.json") and not saved("peers", f"{EARLY}.json")
      and not saved("peers", f"{EARLY}.lock"), between)
between = killed_closing(LATE, "late")
m.retire_ended()
check("peer killed at the last step of closing: the lock file left behind is removed",
      between == (True, False, True) and not saved("peers", f"{LATE}.lock"), between)

LONE, STARTING = IDS[6], IDS[7]
os.close(m.hold_peer_lock(LONE))
starting = start_child(f"fd = m.hold_peer_lock({STARTING!r}); print('held', flush=True); import sys; sys.stdin.read()")
starting.stdout.readline()
m.retire_ended()
check("a free lock file without a record is removed, a held one stays",
      not saved("peers", f"{LONE}.lock") and saved("peers", f"{STARTING}.lock"))
kill(starting)

STUCK = IDS[8]
kill(serve(STUCK, "stuck"))
folder = path("closed")
os.rename(folder, folder + ".good")
with open(folder, "w"):
    pass
listed = m.tool_list(sender, {})
kept = saved("peers", f"{STUCK}.json") and saved("peers", f"{STUCK}.lock") and saved("names", "stuck")
os.remove(folder)
os.rename(folder + ".good", folder)
check("peer: closed record can't be written: nothing removed, listing still works",
      kept and listed.startswith("You are sender"), (kept, listed))

# Cleanup.
KEPT = IDS[10]
server = serve(KEPT, "kept")
m.tool_send(sender, {"to": "kept", "message": "stays"})
m.write_json(m.key_dir("closed"), f"{KEPT}.json", {"name": "kept", "agent": "copilot"})
m.seen_ids(KEPT, {"x": time.time()})
os.close(m.read_lock(KEPT))
age(path("closed", f"{KEPT}.json"), path(f"seen-{KEPT}.json"), path("sessions", f"{KEPT}.read"))
m.clean_leftovers()
check("cleanup: a live peer with an old leftover closed record keeps its inbox and seen list",
      len(m.waiting(KEPT)) == 1 and saved(f"seen-{KEPT}.json") and saved("sessions", f"{KEPT}.read")
      and not saved("closed", f"{KEPT}.json"), m.waiting(KEPT))
kill(server)
m.retire_ended()
m.clean_leftovers()
young = len(m.waiting(KEPT))
age(path("closed", f"{KEPT}.json"))
m.clean_leftovers()
check("cleanup: a closed peer's mail goes after 24 h", young == 1 and not m.waiting(KEPT) and not saved("closed", f"{KEPT}.json"),
      (young, m.waiting(KEPT)))
LEFT = IDS[11]
server = serve(LEFT, "left")
m.tool_send(sender, {"to": "left", "message": "too late"})
kill(server)
m.retire_ended()
os.close(m.hold_peer_lock(LEFT))  # as if closing was killed before the lock file went
age(path("closed", f"{LEFT}.json"))
before = len(m.waiting(LEFT))
m.clean_leftovers()
check("cleanup: a free lock file left by a closed peer doesn't keep its mail", before == 1 and not os.path.exists(
    os.path.join(m.ROOT, "inbox", LEFT)) and not saved("closed", f"{LEFT}.json") and not saved("peers", f"{LEFT}.lock"),
      (before, m.waiting(LEFT)))

with open(path("sessions", f"{ME}.json")) as f:
    record = json.load(f)
check("an agy session's record names its version", record.get("version") == m.VERSION and m.records()[ME] == {
    "name": "sender", "pid": sender.agy_pid}, record)
