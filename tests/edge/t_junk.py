"""Two readers at once, planted junk, broken inbox folders."""
import json, os, subprocess, sys

from common import ME, PEER, PRELUDE, check, child, delivered, m, read, signed
from pair import inbox, me, peer

# Two readers on one inbox (two message servers): every message read exactly once.
msgs = [signed(PEER, 100 + i, text=str(i)) for i in range(30)]
code = ("m.MAX_PER_WAKE = 100; import json; s = m.Session(); "
        f"print(json.dumps([x['text'] for x in m.read_inbox(s, {PEER!r})[0]]), flush=True); m.time.sleep(1); m.confirm_read(s)")
procs = [subprocess.Popen([sys.executable, "-I", "-c", PRELUDE + code], stdout=subprocess.PIPE, text=True)
         for _ in range(2)]
texts = []
for p in procs:
    texts += json.loads(p.communicate(timeout=15)[0] or "[]")
check("two readers: no duplicates, nothing lost", sorted(texts, key=int) == [str(i) for i in range(30)],
      f"{len(texts)} read")
for f in os.listdir(inbox):
    os.remove(os.path.join(inbox, f))

# Planted junk can't break the tools or the listener.
BAD = "11111111-0000-0000-0000-0000000000bb"
with open(os.path.join(m.KEY_DIR, "sessions", BAD + ".json"), "w") as f:
    f.write("[" * 16000)
check("deeply nested junk session record is ignored", m.tool_list(me, {}).startswith("You are agy-a"))
with open(os.path.join(inbox, "1700004000.000000-0000abcd.json"), "w") as f:
    f.write("[" * 16000)
signed(PEER, 8, text="after junk")
got = read(peer, {})
check("reader skips a junk message and delivers the next", [x["text"] for x in delivered(got)] == ["after junk"]
      and "1 message(s) rejected" in got, got[-300:])
# Planted non-files where the listener writes its heartbeat: moved aside, listener keeps working.
os.symlink("/etc/hosts", os.path.join(m.ROOT, "agents", ME + ".listen"))
signed(ME, 10, text="still works")
p = child("m.wait()", conv=ME)
check("planted heartbeat link: listener still announces mail", "1 new message(s)" in p.stdout
      and "Traceback" not in p.stderr, p.stdout + p.stderr[-200:])
os.mkdir(os.path.join(m.ROOT, "agents", ME + ".listen"))
p = child("m.wait()", conv=ME)
check("planted heartbeat dir: listener still announces mail", "1 new message(s)" in p.stdout, p.stdout + p.stderr[-200:])
check("planted heartbeat dir is moved aside", not os.path.lexists(os.path.join(m.ROOT, "agents", ME + ".listen")))
read(me, {})
for f in os.listdir(os.path.join(m.ROOT, "agents")):
    if f.startswith(".junk-"):
        path = os.path.join(m.ROOT, "agents", f)
        os.rmdir(path) if os.path.isdir(path) and not os.path.islink(path) else os.remove(path)

# Inbox made read-only by a sandboxed command: permissions restored, message read, no wake loop.
stuck = signed(PEER, 11, text="after chmod")
os.chmod(inbox, 0o500)
got = read(peer, {})
check("read-only inbox repaired: message delivered", [x["text"] for x in delivered(got)] == ["after chmod"]
      and os.stat(inbox).st_mode & 0o777 == 0o700, got)
check("message shows its age", '"sent": "just now"' in got, got)

check("name check rejects a trailing newline", m.NAME_RE.match("evil\n") is None)

p = child("m.wait()")
check("listener refuses without conversation id", p.returncode != 0 and "background command" in p.stderr,
      p.stderr)

# Deeply nested JSON on the server's input: that line is skipped, the next one is answered.
ping = '{"jsonrpc":"2.0","id":7,"method":"ping"}'
p = child("m.Session.conversation = lambda self: None; m.serve_mcp()", stdin="[" * 200000 + "\n" + ping + "\n")
check("deeply nested input doesn't stop the message server", p.returncode == 0 and '"id": 7' in p.stdout,
      p.stdout[-200:] + p.stderr[-300:])
