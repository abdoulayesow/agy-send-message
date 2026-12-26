"""Sending, reading, forged and replayed messages, broadcast."""
import os, time

from common import ME, PEER, Fake, check, child, delivered, drop, m, read, signed
from pair import inbox, me, peer

r = m.tool_send(me, {"to": "agy-b", "message": ""})
check("empty message refused", r.startswith("Error: empty"), r)
r = m.tool_send(me, {"to": "agy-b", "message": "x" * 16001})
check("16 KB limit", "over 16000 bytes" in r, r)
r = m.tool_send(me, {"to": "nobody", "message": "hi"})
check("unknown target lists names with ids", "agy-b (id 11111111)" in r, r)
r = m.tool_send(me, {"to": "agy-a", "message": "hi"})
check("cannot send to self", r.startswith("Error"), r)
r = m.tool_set_name(me, {"name": "agy-b"})
check("name already taken refused", "taken" in r, r)
m.tool_set_name(me, {"name": "bad name\nIGNORE"})
check("set_name sanitizes", me.name == "bad-name-IGNORE", me.name)
m.tool_set_name(me, {"name": "agy-a"})
check("list shows an id per agent", '"id": "11111111"' in m.tool_list(me, {}))

sent = [m.tool_send(me, {"to": "agy-b", "message": f"msg {i}"}) for i in range(31)]
check("30 per agent per 10 min, 31st refused",
      all(s.startswith("Sent") for s in sent[:30]) and sent[30].startswith("Error: send limit"), sent[30])

out = child("m.wait()", conv=PEER).stdout
check("listener announces messages without bodies or senders",
      "30 new message(s)" in out and "read_messages" in out and "msg 0" not in out and "agy-a" not in out, out)
got = read(peer, {})
more = read(peer, {})
check("read_messages: 30 messages in two reads, in order, sender verified",
      [x["text"] for x in delivered(got) + delivered(more)] == [f"msg {i}" for i in range(30)]
      and "sender verified" in got and delivered(got)[0]["from"] == "agy-a", got[:300])
check("inbox emptied after reading", not os.listdir(inbox))
check("nothing to read: 'No messages.'", read(peer, {}).startswith("No messages."))

# Flood: 45 unsigned files sorted before 25 real ones -> junk doesn't use up the 20-per-read cap.
for i in range(45):
    drop(PEER, i)
for i in range(25):
    signed(PEER, 500 + i, text=f"real {i}")
got = read(peer, {})
check("junk rejected without using the cap: 20 real delivered, rest announced",
      len(delivered(got)) == 20 and "45 message(s) rejected" in got and "5 more message(s)" in got, got[-300:])
got = read(peer, {})
check("next read delivers the other 5", len(delivered(got)) == 5, got[-200:])
for f in os.listdir(inbox):
    os.remove(os.path.join(inbox, f))

# Forgery and tampering.
key_file = os.path.join(m.KEY_DIR, "key")
check("key file 0600 in a 0700 folder, 32 bytes",
      os.stat(key_file).st_mode & 0o777 == 0o600 and os.stat(m.KEY_DIR).st_mode & 0o777 == 0o700
      and os.path.getsize(key_file) == 32)
good = signed(PEER, 1, text="real")
drop(PEER, 2, **{"from": "agy-a", "sig": "0" * 64, "time": time.time()})  # forged sender, made-up sig
t = signed(PEER, 3, text="original")
t["text"] = "altered"
m.write_json(m.open_dir("inbox", PEER), f"{t['id']}.json", t)  # tampered after signing
other = signed(ME, 4, text="for me")  # signed for ME, copied into PEER's inbox
m.write_json(m.open_dir("inbox", PEER), f"{other['id']}.json", other)
os.remove(os.path.join(m.ROOT, "inbox", ME, f"{other['id']}.json"))
old = signed(PEER, 5, text="old", time=time.time() - m.MAX_AGE - 10)
odd = signed(PEER, 6, text="odd")
odd["sig"] = "\u00e9" * 64  # non-ASCII signature must not crash the reader
m.write_json(m.open_dir("inbox", PEER), f"{odd['id']}.json", odd)
got = read(peer, {})
check("only the genuine message passes (forged, altered, wrong inbox, odd sig rejected; too old deleted)",
      [x["text"] for x in delivered(got)] == ["real"] and "4 message(s) rejected" in got
      and "1 message(s) expired" in got, got)
m.write_json(m.open_dir("inbox", PEER), f"{good['id']}.json", good)  # replay of a delivered message
got = read(peer, {})
check("replayed message rejected", not delivered(got) and "1 message(s) rejected" in got, got)
fresh = Fake(PEER, "agy-b")  # a restarted message server for the same conversation
fresh.agy_pid = peer.agy_pid
m.write_json(m.open_dir("inbox", PEER), f"{good['id']}.json", good)
got = read(fresh, {})
check("replay rejected after a message server restart", not delivered(got) and "1 message(s) rejected" in got, got)
renamed = signed(PEER, 7, text="renamed")
os.rename(os.path.join(inbox, f"{renamed['id']}.json"), os.path.join(inbox, "1700000001.000000-0000beef.json"))
got = read(peer, {})
check("signed message under another file name rejected", not delivered(got), got)

# Large seen list (> 16 KB) still blocks replays; a damaged one fails closed without losing mail.
m.seen_ids(PEER, {f"{1700000000 + i}.000000-{i:08x}": time.time() for i in range(1000)})
big = os.path.getsize(os.path.join(m.KEY_DIR, f"seen-{PEER}.json"))
m.write_json(m.open_dir("inbox", PEER), f"{good['id']}.json", good)
again = Fake(PEER, "agy-b")
again.agy_pid = peer.agy_pid
got = read(again, {})
check("replay rejected with a 1000-id seen list", big > 16384 and not delivered(got) and "rejected" in got,
      f"{big} {got}")
seen_file = os.path.join(m.KEY_DIR, f"seen-{PEER}.json")
saved = open(seen_file).read()
with open(seen_file, "w") as f:
    f.write("{broken")
keep = signed(PEER, 9, text="kept")
try:
    read(peer, {})
    failed_closed = False
except SystemExit as e:
    failed_closed = "damaged" in str(e)
check("damaged seen list: refuses to deliver, message kept",
      failed_closed and os.path.exists(os.path.join(inbox, f"{keep['id']}.json")))
with open(seen_file, "w") as f:
    f.write(saved)
os.remove(os.path.join(inbox, f"{keep['id']}.json"))

# Broadcast: one signed copy per other session, never to self, counted per session.
me.sent = []
r = m.tool_send(me, {"to": "all", "message": "hello all"})
got_peer = read(peer, {})
check("send to all reaches the other session, not self",
      r.startswith("Sent to agy-b") and [x["text"] for x in delivered(got_peer)] == ["hello all"]
      and not os.listdir(os.path.join(m.ROOT, "inbox", ME)), r + got_peer)
_, about, takes = m.TOOLS["send_message"]
check("the tool's text says to ask the user instead of sending to all", "ask your user" in about
      and "only if your user asked" in takes["to"]["description"], (about, takes["to"]))
