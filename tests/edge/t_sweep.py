"""The message server closes ended sessions by itself, and what was kept for them goes after 24 h."""
import atexit, os, subprocess, threading, time

from common import Fake, check, drop, m

agys = [subprocess.Popen(["sleep", "60"]) for _ in range(3)]
for one in agys:
    atexit.register(one.kill)
IDS = [f"88888888-0000-0000-0000-00000000000{i}" for i in range(9)]
OLD, YOUNG, BOTH, ENDED, SERVER, LATER = IDS[:6]


def inbox(conv):
    return os.path.join(m.ROOT, "inbox", conv)


def closed(conv):
    return os.path.join(m.KEY_DIR, "closed", f"{conv}.json")


def kept_files(conv):
    """What must outlive a closed session: its seen list and read lock."""
    return [os.path.join(m.KEY_DIR, f"seen-{conv}.json"), os.path.join(m.KEY_DIR, "sessions", f"{conv}.read")]


def age(*paths):
    for path in paths:
        os.utime(path, (time.time() - 90000,) * 2)


def close_record(conv):
    """A session with mail, closed by another one."""
    m.write_record(conv, "gone-" + conv[-1], 4194303)
    m.seen_ids(conv, {"x": time.time()})
    os.close(m.read_lock(conv))
    drop(conv, 1)
    m.retire(conv, m.records()[conv])


for conv in (OLD, YOUNG, BOTH):
    close_record(conv)
m.write_record(BOTH, "back", agys[0].pid)  # killed while resuming: a live record and the closed one
age(closed(OLD), closed(BOTH), *kept_files(OLD), *kept_files(YOUNG))
m.clean_leftovers()
check("cleanup: a closed session and its mail are deleted after 24 h", not os.path.exists(closed(OLD))
      and not os.path.exists(inbox(OLD)) and not any(map(os.path.exists, kept_files(OLD))))
check("cleanup: a younger one keeps its mail, seen list and read lock", os.path.exists(closed(YOUNG))
      and m.waiting(YOUNG) and all(map(os.path.exists, kept_files(YOUNG))))
check("cleanup: an old closed record of a live session leaves its inbox", len(m.waiting(BOTH)) == 1
      and not os.path.exists(closed(BOTH)), m.waiting(BOTH))


def serve(conv, proc):
    """The registering thread of this session's message server."""
    session = Fake(conv, None)
    session.agy_pid = proc.pid
    threading.Thread(target=m.keep_registered, args=(session,), daemon=True).start()


def wait_for(condition):
    deadline = time.monotonic() + 10
    while not condition() and time.monotonic() < deadline:
        time.sleep(0.05)
    return condition()


m.write_record(ENDED, "ended", 4194303)
drop(ENDED, 1)
serve(SERVER, agys[1])
swept = wait_for(lambda: ENDED not in m.records())
check("sweep: a message server closes ended sessions though nobody lists them", swept
      and m.closed_records().get(ENDED) == "ended" and len(m.waiting(ENDED)) == 1, m.records())

# 0.10.0 deletes the inbox of every ended record it finds in sessions/.
for conv, rec in m.records().items():
    if m.pid_alive(rec["pid"]) is False:
        m.drop_inbox(conv)
check("a 0.10.0 session looking afterwards finds nothing to delete", len(m.waiting(ENDED)) == 1
      and len(m.waiting(YOUNG)) == 1)


def broken(*args, **kwargs):
    raise OSError(28, "no space")


real = m.retire
m.retire = broken
m.write_record("88888888-0000-0000-0000-0000000000ff", "stays", 4194303)
serve(LATER, agys[2])
registered = wait_for(lambda: LATER in m.records())
check("sweep: an error in it doesn't stop registering", registered, m.records())
m.retire = real
