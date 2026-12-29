"""Copilot sessions (peers) for the peer topics: real child processes hold their locks."""
import atexit, os, subprocess, sys, time

from common import PRELUDE, Fake, m

IDS = [f"99999999-0000-0000-0000-0000000000{i:02d}" for i in range(40)]
SERVE = ("import sys; fd = m.hold_peer_lock({conv!r}); m.write_peer({conv!r}, {name!r}, {cwd!r}); "
         "m.open_mailbox({conv!r}, {name!r}); m.claim_name({name!r}, {conv!r}, None); print('held', flush=True); sys.stdin.read()")


def start_child(code):
    proc = subprocess.Popen([sys.executable, "-I", "-c", PRELUDE + code], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    atexit.register(proc.kill)
    return proc


def serve(conv, name, cwd="/work/dir"):
    """A message server of a Copilot session, holding its lock."""
    proc = start_child(SERVE.format(conv=conv, name=name, cwd=cwd))
    line = proc.stdout.readline()
    if line != "held\n":
        raise SystemExit("the server didn't start: " + line + proc.stdout.read())
    return proc


def kill(proc):
    proc.kill()
    proc.wait()


def agy_session(conv, name):
    """A registered agy session of its own agy process (sessions of one process replace each other)."""
    proc = subprocess.Popen(["sleep", "120"])
    atexit.register(proc.kill)
    session = Fake(conv, name)
    session.agy_pid = proc.pid
    session.register()
    return session


def path(*parts):
    return os.path.join(m.KEY_DIR, *parts)


def saved(*parts):
    return os.path.lexists(path(*parts))


def claim(name):
    with open(path("names", name)) as f:
        return f.read()


def rows():
    return {a["conv"]: a for a in m.live_agents()}


def error_of(call, *args):
    try:
        call(*args)
    except (OSError, SystemExit) as e:
        return str(e) or type(e).__name__
    return ""


def age(*paths):
    for one in paths:
        os.utime(one, (time.time() - 90000,) * 2)
