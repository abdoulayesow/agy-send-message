"""What list_agents says about this session's own last messages."""
import json, os, time

from common import check, child, delivered, m, read, signed
from trio import A, B, C, a, b, c, send

ROOT = os.path.join(m.ROOT, "inbox")


def states(session=a):
    """{first words: state} from list_agents."""
    lines = m.tool_list(session, {}).splitlines()
    return {x["text"]: x["state"] for x in (json.loads(l[2:]) for l in lines if l.startswith("- ")) if "text" in x}


def age(text, seconds):
    """Make a sent message look older, wherever its time is kept."""
    for i, msg in enumerate(a.outbox):
        if msg["text"] == text:
            a.outbox[i] = dict(msg, time=msg["time"] - seconds)


check("status: nothing sent yet, nothing shown", "last messages" not in m.tool_list(a, {}))
send(a, b, "one")
m.tool_send(a, {"to": b.name, "message": "news", "no_reply": True})
check("status: waiting", states() == {"one": "waiting", "news": "waiting"}, states())
out = m.tool_read(b, {})
check("status: still waiting while the answer is on its way", states()["one"] == "waiting", states())
m.confirm_read(b)
check("status: read", states() == {"one": "read", "news": "read"} and len(delivered(out)) == 2, states())
check("status: only the sender sees it", states(b) == {}, states(b))

with open(os.path.join(ROOT, B, m.file_name({"id": a.outbox[0]["id"]})), "w") as f:
    f.write("{}")  # put back by a sandboxed command
check("status: a planted file can't turn read into waiting", states()["one"] == "read", states())
read(b, {})

send(a, b, "old")
age("old", 25 * 3600)
age("one", 25 * 3600)
check("status: expired after 24 h if still not read", states()["old"] == "expired" and states()["one"] == "read", states())
read(b, {})
a.outbox[-1]["id"] = "1700000000.000000-0000000a"  # read and forgotten (0.8.0 forgets after 24 h), or never
check("status: over 24 h old and no trace: unknown", states()["old"] == "unknown", states())

now = time.time()
m.seen_ids(B, {"x-30h": now - 30 * 3600, "x-50h": now - 50 * 3600})
kept = m.seen_ids(B, {"x-now": now})
check("ids of read messages are kept for 48 h", "x-30h" in kept and "x-50h" not in kept, kept)
stale = signed(B, 5, from_conv=A, time=now - 25 * 3600)
check("messages older than 24 h are still rejected", "1 message(s) expired" in read(b, {}), stale["id"])

send(a, b, "damaged")
path = os.path.join(m.KEY_DIR, f"seen-{B}.json")
os.rename(path, path + ".good")
with open(path, "w") as f:
    f.write("{cut")
got = states()
os.replace(path + ".good", path)
check("status: unknown if the receiver's list is damaged, no error", got["damaged"] == "unknown", got)

send(a, c, "to c")
send(a, c, "read by c")
[first] = [msg for msg in a.outbox if msg["text"] == "read by c"]
m.seen_ids(C, {first["id"]: first["time"]})
CLOSED = "waiting (session closed, kept 24 h)"
record = m.records()[C]
m.retire(C, record, replaced=True)
got = states()
check("status: waiting for a closed session", got["to c"] == CLOSED and got["read by c"] == "read, then session ended", got)
age("to c", 25 * 3600)
check("status: expired if the closed session's message is too old", states()["to c"] == "expired", states())
age("to c", -25 * 3600)
m.write_record(C, record["name"], record["pid"])  # back, the closed record not yet removed
got = states()
check("status: a resumed session is live again", got["to c"] == "waiting" and got["read by c"] == "read", got)
m.retire(C, record, replaced=True)
os.remove(os.path.join(m.KEY_DIR, "closed", f"{C}.json"))
m.drop_inbox(C)
got = states()
check("status: receiver ended before reading", got["to c"] == "not read (session ended)"
      and got["read by c"] == "read, then session ended", got)
check("status: the tool's text names the state of a closed session", CLOSED in m.TOOLS["list_agents"][1])

for i in range(25):
    a.sent = []
    send(a, b, f"many {i} " + "x" * 100 + "\n- {}")
got = [json.loads(l[2:]) for l in m.tool_list(a, {}).splitlines() if l.startswith("- ") and '"text"' in l]
check("status: the last 20, newest first, shortened to one line each", len(got) == 20 and got[0]["text"].startswith("many 24 ")
      and all(len(x["text"]) <= 60 for x in got) and got[0]["to"] == b.name and "sent" in got[0], got[:2])
a._conv = "33333333-0000-0000-0000-00000000000d"
check("status: a new conversation starts without the old one's messages", states() == {}, states())
