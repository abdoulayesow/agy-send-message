"""Messages are deleted only after the answer is out; keys and folders lost meanwhile."""
import json, os, subprocess, sys, time

from common import PRELUDE, check, child, delivered, m, read, signed
from trio import A, B, a, b, restart, send

# Messages are deleted only after the answer is out.
a_inbox = os.path.join(m.ROOT, "inbox", A)

def server(conv, pid, calls, env="", kill=False):
    """A real message server (mcp mode) for conv; returns its answers' texts."""
    code = (f"m.Session.conversation = lambda self: {conv!r}; m.os.getppid = lambda: {pid}; {env}"
            + ("m.confirm_read = lambda *a, **k: m.os.kill(m.os.getpid(), 9) if a[0].unconfirmed else None; " if kill else "")
            + "m.serve_mcp()")
    reqs = "".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call",
                               "params": {"name": "read_messages", "arguments": {}}}) + "\n" for i in range(calls))
    out = child(code, stdin=reqs).stdout
    return [json.loads(x)["result"]["content"][0]["text"] for x in out.splitlines()]

for i in range(3):
    signed(A, 800 + i, from_conv=B, text=f"keep {i}")
first = server(A, a.agy_pid, 1, kill=True)
again = server(A, a.agy_pid, 2)
want = [f"keep {i}" for i in range(3)]
check("server killed before it confirmed: messages delivered again, then once only",
      [x["text"] for x in delivered(first[0])] == want and [x["text"] for x in delivered(again[0])] == want
      and again[1].startswith("No messages.") and not os.listdir(a_inbox), f"{first} {again}")
signed(A, 810, from_conv=B, text="answer failed")
real, m.read_answer = m.read_answer, lambda *x: 1 / 0
try:
    read(a, {})
except ZeroDivisionError:
    pass
m.read_answer = real
check("an answer that failed doesn't use up its messages", len(delivered(read(a, {}))) == 1)

FULL = ("import resource; resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0)); "
        "m.Session.register = lambda s: s.conversation(); ")
signed(A, 811, from_conv=B, text="disk full")
full = server(A, a.agy_pid, 2, env=FULL)
check("list of delivered messages can't be saved: delivered once, inbox empty, no leftover file",
      len(delivered(full[0])) == 1 and full[1].startswith("No messages.") and not os.listdir(a_inbox)
      and not [f for f in os.listdir(m.KEY_DIR) if f.endswith(".tmp")], full)
signed(A, 814, from_conv=B, text="disk full, log too")
full = server(A, a.agy_pid, 2, env=FULL + "from portable import unwritable; sys.stderr = open(unwritable(), 'w'); ")
check("... also when the error can't be logged: server goes on", len(full) == 2 and len(delivered(full[0])) == 1
      and full[1].startswith("No messages.") and not os.listdir(a_inbox), full)
os.mkdir(os.path.join(a_inbox, "1700005000.000000-0000abcd.json"))
os.mkdir(os.path.join(a_inbox, "1700005000.000000-0000abcd.json", "x"))
got = read(a, {})
check("a planted folder is moved aside, not announced again", "1 message(s) rejected" in got and not m.waiting(A), got)

signed(A, 812, from_conv=B, text="clock moved back", time=time.time() + 7200)
got = read(a, {})
check("signed message from the future (clock moved back) is delivered", len(delivered(got)) == 1, got)
os.remove(os.path.join(m.KEY_DIR, "key"))
r = send(b, a, "new key")
signed(A, 813, from_conv=B, text="from a new session")
got = read(a, {})
check("deleted signing key: running sessions agree on the new one", r.startswith("Sent")
      and [x["text"] for x in delivered(got)] == ["new key", "from a new session"], r + got)
for i in range(6):
    signed(A, 820 + i, from_conv=B, text="\x01" * 5000)
got = read(a, {})
check("escaped characters count towards the size of a read", len(delivered(got)) == 2 and "4 more" in got, len(got))
read(a, {})
restart()

# Inbox replaced while the listener waits: it follows.
p = subprocess.Popen([sys.executable, "-I", "-c", PRELUDE + "m.wait()"], stdout=subprocess.PIPE, text=True,
                     env=dict(os.environ, ANTIGRAVITY_CONVERSATION_ID=A))
time.sleep(1.5)
limit = time.time() + 10
while not m.own_listener_running(A) and time.time() < limit:
    time.sleep(0.1)
check("a waiting listener shows a fresh heartbeat", m.own_listener_running(A))
os.rename(a_inbox, a_inbox + ".moved")
signed(A, 830, from_conv=B)
try:
    out = p.communicate(timeout=6)[0]
except subprocess.TimeoutExpired:
    p.kill()
    out = p.communicate()[0]
check("inbox replaced while listening: new message still announced", "1 new message(s)" in out, out)
