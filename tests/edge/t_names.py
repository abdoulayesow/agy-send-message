"""Names, the session list, /new."""
import os, subprocess, sys

from common import PEER, PRELUDE, Fake, check, child, m
from pair import me, peer

# Names and the session list come only from the trusted folder, never from /tmp.
SPOOF = "11111111-0000-0000-0000-0000000000ee"
sleeper = subprocess.Popen(["sleep", "30"])  # its own live pid, like a separate agy process
m.write_json(m.open_dir("agents"), f"{SPOOF}.json", {"name": "agy-b", "cwd": "/s", "pid": sleeper.pid})
check("planted /tmp registry entry is ignored", all(a["conv"] != SPOOF for a in m.live_agents()))
spoof = Fake(SPOOF, None)
spoof.agy_pid = sleeper.pid
spoof.register()
check("new session gets a default name, not a planted one", spoof.name not in ("agy-b", "agy-a"), spoof.name)
check("a live session's name can't be taken", "taken" in m.tool_set_name(spoof, {"name": "agy-b"}))
sleeper.kill()
sleeper.wait()
check("an ended session's name is free again", m.tool_set_name(me, {"name": spoof.name}).startswith("You are"))
m.tool_set_name(me, {"name": "agy-a"})
check("id-like names refused", "reserved" in m.tool_set_name(me, {"name": PEER[:8]}))
check("short id prefix not accepted as a target", m.tool_send(me, {"to": "1111", "message": "x"}).startswith("Error"))
check("'all' is a reserved name", "reserved" in m.tool_set_name(me, {"name": "all"}))

# Five sessions starting at once in one folder: five different names.
code = ("import time; s = m.Session(); s.agy_pid = __import__('os').getpid(); s.conversation = lambda: CONV; "
        "s.cwd = lambda: '/race'; s.register(); print(s.name, flush=True); time.sleep(3)")
racers = [subprocess.Popen([sys.executable, "-I", "-c", PRELUDE + code.replace(
    "CONV", repr(f"22222222-0000-0000-0000-00000000000{i}"))], stdout=subprocess.PIPE, text=True) for i in range(5)]
names = [p.communicate(timeout=20)[0].strip() for p in racers]
check("5 sessions starting at once get 5 different names", len(set(names)) == 5 and all(names), names)
m.live_agents()  # racers exited: cleaned up

# Reserved names.
check("reserved names refused", all("reserved" in m.tool_set_name(me, {"name": n}) for n in ("user", "System")))

# After /new: the old conversation's listener exits once its entry is gone.
OLD = "11111111-0000-0000-0000-0000000000e0"
m.write_json(m.open_dir("agents"), f"{OLD}.json", {"name": "old"})
p = child("m.GONE_AFTER = 1; import threading, os, time; "
          f"threading.Timer(1.5, lambda: os.remove(m.ROOT + '/agents/{OLD}.json')).start(); m.wait()",
          conv=OLD, timeout=15)
check("old listener exits after its conversation is replaced", "has stopped" in p.stdout, p.stdout)

# /new in the same agy process: entry replaced, name kept.
NEW = "11111111-0000-0000-0000-00000000000c"
peer._conv = NEW
peer.register()
convs = [a["conv"] for a in m.live_agents()]
check("/new: one entry per agy process, name kept", peer.name == "agy-b" and NEW in convs and PEER not in convs
      and not os.path.exists(os.path.join(m.ROOT, "agents", PEER + ".json")), f"{peer.name} {convs}")

# A disk that ignores upper/lower case (macOS): "Case" and "case" are one file. On a disk that tells them apart this is
# imitated: a hard link, removed together.
CASE = "22222222-0000-0000-0000-00000000000d"
NAMES = os.path.join(m.KEY_DIR, "names")
real_remove = m.remove


def remove_any_case(dfd, name):
    for entry in os.listdir(dfd):
        if entry.lower() == name.lower():
            real_remove(dfd, entry)


other_agy = subprocess.Popen(["sleep", "30"])
m.claim_name("case-app", CASE, other_agy.pid)
m.write_record(CASE, "case-app", other_agy.pid)
IGNORES_CASE = os.path.exists(os.path.join(NAMES, "CASE-APP"))


def as_one_file(name, other):
    if not IGNORES_CASE:
        os.link(os.path.join(NAMES, name), os.path.join(NAMES, other))


if not IGNORES_CASE:
    m.remove = remove_any_case
try:
    as_one_file("case-app", "case-App")
    answer = m.tool_set_name(me, {"name": "case-App"})
    check("a live session's name can't be taken in other letter case", "taken" in answer
          and os.path.exists(os.path.join(NAMES, "case-app")), answer)
    other_agy.kill()
    other_agy.wait()
    m.live_agents()
    before = me.name
    as_one_file(before, before.upper())
    answer = m.tool_set_name(me, {"name": before.upper()})
    with open(os.path.join(NAMES, before.upper())) if os.path.exists(os.path.join(NAMES, before.upper())) else open(os.devnull) as f:
        check("changing only the letter case keeps the name", answer.startswith("You are") and f.read() == me._conv, answer)
    m.tool_set_name(me, {"name": before})
finally:
    m.remove = real_remove
    other_agy.kill()
    other_agy.wait()
m.tool_set_name(me, {"name": "agy-a"})
