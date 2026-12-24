"""Three test sessions a, b, c for chains of messages, and what drives them."""
import atexit, json, os, shutil, subprocess, time

from common import Fake, m, read


def transcript(conv, *steps):
    folder = os.path.join(m.BRAIN, conv, ".system_generated", "logs")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "transcript.jsonl"), "w") as f:
        for source, kind, at in steps:
            stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))
            f.write(json.dumps({"source": source, "type": kind, "created_at": stamp,
                                "content": '"type": "USER_INPUT"'}) + "\n")

USER, WAKE = ("USER_EXPLICIT", "USER_INPUT"), ("SYSTEM", "SYSTEM_MESSAGE")
A, B, C = (f"33333333-0000-0000-0000-00000000000{x}" for x in "abc")
sleepers = [subprocess.Popen(["sleep", "120"]) for _ in range(3)]
for sleeper in sleepers:
    atexit.register(sleeper.kill)
a, b, c = Fake(A, "hop-a"), Fake(B, "hop-b"), Fake(C, "hop-c")
for one, proc in zip((a, b, c), sleepers):
    one.agy_pid = proc.pid
    one.register()

def restart():
    for one in (a, b, c):
        one.clear_hops()
        one.sent = []
        read(one, {})
        one.clear_hops()
    shutil.rmtree(m.BRAIN, ignore_errors=True)

def send(src, dst, text="x"):
    return m.tool_send(src, {"to": dst.name, "message": text})

def waiting_hops(conv):
    folder = os.path.join(m.ROOT, "inbox", conv)
    return [json.load(open(os.path.join(folder, f)))["hops"] for f in sorted(os.listdir(folder))]

def chain(*ring):
    """Pass a message round the ring until it is refused; returns hop counts, last answers."""
    counts, i = [], 0
    while i < 30:
        src, dst = ring[i % len(ring)], ring[(i + 1) % len(ring)]
        out = send(src, dst)
        if out.startswith("Error"):
            return counts, out, last
        counts += waiting_hops(dst._conv)
        last = read(dst, {})
        i += 1
    return counts, "never refused", last
