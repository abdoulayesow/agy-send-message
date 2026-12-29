"""Sessions that were closed, or replaced by /new: their mail and name are kept until they come back."""
import os, subprocess, sys, time

from common import ME, PRELUDE, Fake, check, delivered, m, read

A, B, C = (f"77777777-0000-0000-0000-00000000000{x}" for x in "abc")
procs = []


def agy():
    """A process that stands for one agy."""
    procs.append(subprocess.Popen(["sleep", "60"]))
    return procs[-1]


def close(proc):
    proc.kill()
    proc.wait()


def start(conv, name=None, proc=None):
    """A session of its own agy process: (session, process)."""
    proc = proc or agy()
    session = Fake(conv, None)
    session.agy_pid = proc.pid
    session.register()
    if name:
        m.tool_set_name(session, {"name": name})
    return session, proc


def send(to, text):
    return m.tool_send(sender, {"to": to, "message": text})


def mail(conv):
    return m.waiting(conv)


def saved(*parts):
    return os.path.exists(os.path.join(m.KEY_DIR, *parts))


sender, _ = start(ME, "sender", agy())

# A closed session, then another one looks.
a, proc = start(A, "keeper")
send("keeper", "for later")
close(proc)
listed = m.tool_list(sender, {})
check("closed session: another session's look keeps its mail and name",
      len(mail(A)) == 1 and saved("closed", f"{A}.json") and m.closed_records().get(A) == "keeper"
      and not saved("sessions", f"{A}.json") and not saved("names", "keeper") and '"name": "keeper"' not in listed,
      (mail(A), listed))
check("closed session: new mail to it is refused", send("keeper", "more").startswith("Error") and len(mail(A)) == 1, mail(A))


class Killed(BaseException):
    pass


def die(*args):
    raise Killed


b, proc = start(B, "halfway")
send("halfway", "kept")
close(proc)
record, real_remove = m.records()[B], m.remove
m.remove = die
try:
    m.retire(B, record)
except Killed:
    pass
finally:
    m.remove = real_remove
between = saved("closed", f"{B}.json") and saved("sessions", f"{B}.json")
m.live_agents()
check("killed while closing: the next look finishes it, mail kept",
      between and not saved("sessions", f"{B}.json") and saved("closed", f"{B}.json") and len(mail(B)) == 1, (between, mail(B)))

# The closed record can't be written: a file stands where the folder should be.
c, proc = start(C, "stuck")
send("stuck", "kept")
close(proc)
folder = os.path.join(m.KEY_DIR, "closed")
os.rename(folder, folder + ".good")
with open(folder, "w"):
    pass
listed, other = m.tool_list(sender, {}), None
try:
    other, _ = start("77777777-0000-0000-0000-00000000000d")
except (OSError, SystemExit) as e:
    other = e
kept = saved("sessions", f"{C}.json") and saved("names", "stuck") and len(mail(C)) == 1
os.remove(folder)
os.rename(folder + ".good", folder)
check("closed record can't be written: nothing removed, list and register still work",
      kept and listed.startswith("You are sender") and isinstance(other, Fake) and other.name, (kept, listed, other))



def got(session):
    return [msg["text"] for msg in delivered(read(session, {}))]


def resume(conv, proc=None):
    """As after a restart of agy: a new server that knows no name yet."""
    return start(conv, proc=proc)


# Resume after another session looked.
a2, proc_a = resume(A)
first, second = got(a2), got(a2)
check("resume: waiting mail delivered exactly once, custom name back", first == ["for later"] and second == []
      and a2.name == "keeper" and not saved("closed", f"{A}.json"), (first, second, a2.name))

# Resume before anyone looked: the record still names the old process.
E = "77777777-0000-0000-0000-0000000000e0"
d, proc = start("77777777-0000-0000-0000-0000000000d1", "early")
send("early", "early mail")
close(proc)
d2, _ = resume(d._conv)
check("resume before anyone looked: custom name and mail", d2.name == "early" and got(d2) == ["early mail"], d2.name)

# The name went to another session meanwhile.
e, proc = start(E, "wanted")
send("wanted", "to the first")
close(proc)
m.live_agents()
start("77777777-0000-0000-0000-0000000000e1", "wanted")
e2, _ = resume(E)
check("resume with the name taken meanwhile: another name, mail delivered",
      e2.name != "wanted" and m.NAME_RE.match(e2.name) and got(e2) == ["to the first"], e2.name)

# A live record wins over a leftover closed one (killed between writing one and removing the other).
m.write_json(m.key_dir("closed"), f"{E}.json", {"name": "older"})
e3, _ = resume(E, procs[-1])
check("resume: a leftover closed record is removed and doesn't change the name",
      e3.name == e2.name and not saved("closed", f"{E}.json"), (e3.name, e2.name))

# /new in one agy process.
NEW = "77777777-0000-0000-0000-0000000000f2"
f, proc = start("77777777-0000-0000-0000-0000000000f1", "renewed")
OLD = f._conv
send("renewed", "before /new")
f._conv = NEW
f.register()
check("/new: the earlier conversation's mail is kept, the name goes on",
      f.name == "renewed" and len(mail(OLD)) == 1 and m.closed_records().get(OLD) == "renewed"
      and OLD not in m.records() and m.records()[NEW]["name"] == "renewed", (f.name, mail(OLD), m.records()))

# Two conversations on one agy process (a shared server): A, B, A.
ONE, TWO = "77777777-0000-0000-0000-0000000000a1", "77777777-0000-0000-0000-0000000000a2"
s, proc = start(ONE, "shared")
send("shared", "for the first")
s._conv = TWO
s.register()
s._conv = ONE
s.register()
check("two conversations on one agy process: the first one's mail is still there", got(s) == ["for the first"])

# A kept message and a listener of a conversation that isn't registered: it must not wake its agent for it.
g, proc = start("77777777-0000-0000-0000-0000000000b1", "sleeping")
send("sleeping", "kept for you")
close(proc)
m.live_agents()
wait = subprocess.Popen([sys.executable, "-I", "-c", PRELUDE + "m.wait()"], stdout=subprocess.PIPE, text=True,
                        env=dict(os.environ, ANTIGRAVITY_CONVERSATION_ID=g._conv))
beat = os.path.join(m.ROOT, "agents", f"{g._conv}.listen")
deadline = time.monotonic() + 10
while not os.path.exists(beat) and wait.poll() is None and time.monotonic() < deadline:
    time.sleep(0.05)
time.sleep(1.5)  # it looks every second
quiet = wait.poll() is None
resume(g._conv)
try:
    out = wait.communicate(timeout=10)[0]
except subprocess.TimeoutExpired:
    wait.kill()
    out = "no output"
check("kept mail: the listener reports it only once its conversation is registered", quiet and "1 new message" in out,
      (quiet, out))

# An open agy that has only a default name switches to a closed conversation: that one's given name comes back.
IDS = [f"77777777-0000-0000-0000-0000000000c{i}" for i in range(6)]
h, proc = start(IDS[0], "given")
send("given", "waiting")
close(proc)
m.live_agents()
i, _ = start(IDS[1])
i._conv = IDS[0]
i.register()
named, _ = start(IDS[2], "chosen")
j, proc = start(IDS[3], "other")
close(proc)
m.live_agents()
named._conv = IDS[3]
named.register()
check("resume inside an open agy: a given name replaces a default one, not another given one",
      i.name == "given" and got(i) == ["waiting"] and named.name == "chosen", (i.name, named.name))

# /new while the closed record can't be written: no wake for the old conversation, and closed once it works again.
k, _ = start(IDS[4], "blocked")
send("blocked", "kept")
os.rename(folder, folder + ".good")
with open(folder, "w"):
    pass
k._conv = IDS[5]
k.register()
silent = not os.path.exists(os.path.join(m.ROOT, "agents", f"{IDS[4]}.json")) and IDS[4] in m.records()
os.remove(folder)
os.rename(folder + ".good", folder)
k.register()
check("/new with an unwritable closed folder: no wake for the old conversation, closed later, mail kept",
      silent and IDS[4] not in m.records() and m.closed_records().get(IDS[4]) == "blocked" and len(mail(IDS[4])) == 1,
      (silent, m.records().get(IDS[4])))

# The receiver is resumed while its sender looks at the status.
before = dict(m.records())
reads, real_records = [], m.records


def resumed_meanwhile():
    reads.append(1)
    return {c: r for c, r in before.items() if c != IDS[5]} if len(reads) == 1 else before


sender.outbox[:] = [dict(sender.outbox[-1], to="blocked", to_conv=IDS[5], id="1700000000.000000-0000000b", time=time.time())]
m.seen_ids(IDS[5], {"1700000000.000000-0000000b": time.time()})
m.records = resumed_meanwhile
try:
    status = m.sent_status(sender, ME)
finally:
    m.records = real_records
check("status: right though the receiver is resumed at that moment", '"state": "read"' in status, status)

# The session's folder was deleted: it can't be told, but the name goes on after /new.
def no_folder():
    raise FileNotFoundError(2, "deleted")


n, _ = start("77777777-0000-0000-0000-0000000000d2", "homeless")
n.cwd, n._conv = no_folder, "77777777-0000-0000-0000-0000000000d3"
try:
    n.register()
    error = None
except OSError as e:
    error = e
check("/new after the session's folder was deleted: registered, name kept", error is None and n.name == "homeless"
      and n._conv in m.records(), error)

for one in procs:
    close(one)
