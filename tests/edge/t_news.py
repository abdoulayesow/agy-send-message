"""Messages that need no reply; argument names."""
import json, os, subprocess, sys, time

from common import PLUGIN, PRELUDE, check, child, delivered, m, read, signed
from trio import A, B, C, a, b, c, chain, restart, send

# Messages that need no reply: no wake, shown at the next turn, outside the hop count.
def tell(src, to, text="fyi", flag=True):
    return m.tool_send(src, {"to": to, "message": text, "no_reply": flag})

def turn(conv, allowed=True, **extra):
    return child(f"m.agy_ancestor = lambda: 1; m.listener_allowed = lambda: {allowed}; m.turn_start_hook()",
                 stdin=json.dumps(dict({"conversationId": conv}, **extra))).stdout

def listener(conv, seconds):
    p = subprocess.Popen([sys.executable, "-I", "-c", PRELUDE + "m.wait()"], stdout=subprocess.PIPE, text=True,
                         env=dict(os.environ, ANTIGRAVITY_CONVERSATION_ID=conv))
    try:
        return p.communicate(timeout=seconds)[0]
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        return "still listening"

none = turn(B)
r = tell(a, "hop-b", "tests are green")
check("no reply: sender is told that nobody is woken", "without waking" in r and "Replies will" not in r
      and "listener" not in r, r)
check("no reply: listener keeps listening, Stop hook has nothing to announce", listener(B, 2.5) == "still listening"
      and not m.waiting(B))
hint = turn(B)
check("no reply: announced at the start of a turn only", none == "" and turn(B, invocationNum=3) == ""
      and "1 message(s)" in json.loads(hint)["injectSteps"][0]["systemMessage"]["systemMessage"]
      and json.loads(turn(B, invocationNum="0")) == json.loads(hint) and "tests are green" not in hint
      and turn("x") == "", hint)
send(c, b, "a question")
check("no reply: a normal message still wakes; no second hint then", "1 new message(s)" in listener(B, 5) and turn(B) == "")
got = read(b, {})
check("no reply: read together, marked, only the question is to be answered",
      [(x["text"], x.get("no_reply")) for x in delivered(got)] == [("a question", None), ("tests are green", True)]
      and "send_message to hop-c if" in got and "don't answer them" in got
      and not os.listdir(os.path.join(m.ROOT, "inbox", B)), got)
tell(a, "hop-b")
first, again = turn(B, allowed=False), turn(B, allowed=False)
tell(a, "hop-b")
more, always = turn(B, allowed=False), [turn(B), turn(B)]
check("tools not allowed: each set of messages announced once; allowed: every turn until read",
      "1 message(s)" in first and again == "" and "2 message(s)" in more and all(always), f"{first} {again} {more} {always}")
read(b, {})
old = time.time() - 60
signed(B, 840, from_conv=C, id=f"{old:.6f}-{840:08x}", time=old, text="missed")
missed = turn(B, allowed=False)
tell(a, "hop-b")
check("a normal message the agent missed is announced too, alone or with others",
      "1 message(s)" in missed and "2 message(s)" in turn(B, allowed=False), missed)
read(b, {})
for i in range(25):
    a.sent = []
    tell(a, "hop-b", f"news {i}")
send(c, b, "urgent")
got = read(b, {})
check("no reply: a pile of news doesn't delay a question", delivered(got)[0]["text"] == "urgent"
      and len(delivered(got)) == 20 and "6 more" in got, got[:300])
read(b, {})
restart()
counts, refused, _ = chain(a, b)
check("no reply: still possible after the hop limit, and doesn't reset it", refused.startswith("Error: hop")
      and tell(a, "hop-b", flag="true").startswith("Sent") and "don't answer them" in read(b, {})
      and tell(b, "hop-a").startswith("Sent") and len(delivered(read(a, {}))) == 1
      and send(a, b).startswith("Error: hop limit"))
restart()
check("no reply: to all", tell(a, "all").startswith("Sent") and len(m.waiting(B, m.NOTE_RE)) == 1
      and len(m.waiting(C, m.NOTE_RE)) == 1 and not m.waiting(B))
restart()
a.sent = [(time.monotonic(), B)] * m.PAIR_LIMIT
check("no reply: send limits apply", tell(a, "hop-b").startswith("Error: send limit"))
restart()
box = m.open_dir("inbox", A)
for n, change in enumerate(("strip", "add", "rename", "false")):
    msg = {"id": f"{time.time():.6f}-{n:08x}", "from": "hop-b", "from_conv": B, "to_conv": A, "time": time.time(),
           "hops": 1, "text": change}
    if change != "add":
        msg["no_reply"] = change != "false"
    msg["sig"] = m.signature(m.load_key(), msg)
    if change == "strip":
        del msg["no_reply"]
    if change == "add":
        msg["no_reply"] = True
    m.write_json(box, msg["id"] + (".note.json" if change == "add" else ".json"), msg)
os.close(box)
got = read(a, {})
check("no reply: the mark can't be added, removed or hidden", not delivered(got) and "4 message(s) rejected" in got, got)
tools = m.handle(a, {"method": "tools/list"})["tools"]
check("no_reply is optional, other arguments stay required", [t["inputSchema"]["required"] for t in tools]
      == [[], ["to", "message"], [], ["name"]], tools)
restart()

# Handover sent as news (team test): every text about no_reply says who gets a normal message.
def call(tool, args):
    r = m.handle(a, {"method": "tools/call", "params": {"name": tool, "arguments": args}})
    return r["content"][0]["text"], r["isError"]

send_tool = next(t for t in tools if t["name"] == "send_message")
with open(os.path.join(PLUGIN, "rules", "AGENTS.md")) as f:
    rule = f.read()
texts = [" ".join(x.split()) for x in (rule, send_tool["description"],
         send_tool["inputSchema"]["properties"]["no_reply"]["description"], tell(a, "hop-b"))]
check("no reply: rule, tool, argument and result say to send the next step as a normal message",
      all("next step" in x and "normal message" in x for x in texts), texts)
read(b, {})
restart()

# Guessed argument names (team test): named in the error, nothing sent.
def nothing_sent():
    return not m.waiting(B) and not m.waiting(B, m.NOTE_RE)

r, err = call("send_message", {"Recipient": "hop-b", "Message": "hi"})
check("wrong argument names are named, with the right ones", err and "Recipient, Message" in r
      and "to, message, no_reply (optional)" in r and nothing_sent(), r)
for wrong in ("noReply", "No-Reply", "NO_REPLY"):
    r, err = call("send_message", {"to": "hop-b", "message": "fyi", wrong: True})
    check(f"{wrong} doesn't send a waking message", err and wrong in r and nothing_sent(), r)
r, err = call("send_message", {"to": "hop-b", "message": "hi", "text": "more"})
check("a synonym beside the right name is refused too", err and "text" in r and nothing_sent(), r)
r, err = call("send_message", {"message": "hi"})
check("missing `to` is named", err and "Missing argument(s): to." in r and nothing_sent(), r)
r, err = call("set_name", {"new_name": "other"})
check("set_name with a wrong name: named, name unchanged", err and "new_name" in r
      and "set_name takes: name." in r and a.name == "hop-a", r)
r, err = call("send_message", {"to": "hop-b", "message": ""})
check("a really empty message keeps its own error", err and r.startswith("Error: empty message"), r)
r, err = call("send_message", {"message": "hi", "toolSummary": "Sending"})
check("a missing argument is named first, whatever agy adds", err and "nothing was done. Missing argument(s): to." in r, r)
r, err = call("send_message", {"to": "hop-b", "message": "hi", "toolSummary": "Sending"})
check("a harmless extra argument still sends", not err and len(m.waiting(B)) == 1, r)
read(b, {})
restart()
