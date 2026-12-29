"""Malformed requests, leftovers of old conversations, dead sessions."""
import json, os, time

from common import PEER, check, child, m

# MCP server survives malformed requests.
reqs = ['{"jsonrpc":"2.0","id":1,"method":"tools/call","params":[1,2]}',
        '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":["x"]}}',
        '{"jsonrpc":"2.0","id":3,"method":"nope"}', 'not json', '[1]',
        '{"jsonrpc":"2.0","id":4,"method":"ping"}']
p = child("m.Session.conversation = lambda self: None; m.serve_mcp()", stdin="\n".join(reqs) + "\n")
ids = [json.loads(l)["id"] for l in p.stdout.splitlines()]
check("MCP server survives malformed requests", ids == [1, 2, 3, 4] and p.returncode == 0,
      p.stdout + p.stderr[-300:])

# Leftovers of old conversations.
GONE, sess = "44444444-0000-0000-0000-000000000001", os.path.join(m.KEY_DIR, "sessions")
stale = [os.path.join(sess, GONE + ".nag"), os.path.join(sess, GONE + ".mail"),
         os.path.join(sess, GONE + ".read"), os.path.join(sess, GONE + ".turn"),
         os.path.join(m.KEY_DIR, f"seen-{GONE}.json")]
keep = [os.path.join(sess, PEER + ".nag"), os.path.join(sess, "notes.nag"), os.path.join(m.KEY_DIR, "seen-x.json"),
        os.path.join(m.KEY_DIR, "key"), os.path.join(sess, GONE[:-1] + "2.nag")]
m.write_record(PEER, "agy-b", os.getppid())
for f in stale + keep:
    with open(f, "a"):
        pass
    if f != keep[-1]:  # the last one is recent
        os.utime(f, (time.time() - 90000,) * 2)
p = child("import time; m.Session.conversation = lambda self: None; "
          "m.threading.Thread(target=m.keep_registered, args=(m.Session(),), daemon=True).start(); time.sleep(1)")
check("server start: old reminder files and seen lists deleted, others kept",
      not any(map(os.path.exists, stale)) and all(map(os.path.exists, keep)))

# Dead agy process: off the list, its mail kept for a resume.
DEAD = "11111111-0000-0000-0000-0000000000dd"
m.write_record(DEAD, "dead", 4194303 if not m.pid_alive(4194303) else 4194302)
m.write_json(m.open_dir("inbox", DEAD), "1700003000.000000-00000000.json", {"from": "x", "text": "lost"})
gone = all(a["conv"] != DEAD for a in m.live_agents())
check("dead session: off the list, its mail kept", gone and DEAD not in m.records() and len(m.waiting(DEAD)) == 1)

m.AGENT_COMM = "agy"
check("pid reuse guard: a non-agy pid is not alive", not m.pid_alive(os.getpid()))
