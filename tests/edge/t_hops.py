"""Hop limit: a chain of messages between agents ends unless the user types."""
import json, os, time

from common import PEER, check, delivered, m, read, signed
from trio import A, B, C, USER, WAKE, a, b, c, chain, restart, send, transcript, waiting_hops

counts, refused, last = chain(a, b)
check("ping-pong: hops count up to 12, the 13th message is refused",
      counts == list(range(1, 13)) and refused.startswith("Error: hop limit"), f"{counts} {refused}")
check("the 12th message says not to answer", "don't answer" in last and "Answer with send_message" not in last, last)
transcript(A, USER + (time.time() - 60,), WAKE + (time.time() + 5,), ("SYSTEM", "USER_INPUT", time.time() + 5))
check("a listener wake or an older user input doesn't reset it", send(a, b).startswith("Error: hop limit"))
check("to all: refused as a whole at the limit", m.tool_send(a, {"to": "all", "message": "x"}).startswith("Error: hop")
      and not waiting_hops(B) and not waiting_hops(C))
transcript(A, USER + (time.time() + 5,), WAKE + (time.time() + 6,))
check("a new user input resets it", send(a, b).startswith("Sent") and waiting_hops(B) == [1])
restart()
counts, refused, _ = chain(a, b, c)
check("three sessions in a ring stop too", counts == list(range(1, 13)) and "hop limit" in refused, f"{counts}")
restart()
chain(a, b)
read(b, {})
c_out = send(c, a)
read(a, {})
check("an ended chain doesn't block answering a new request", c_out.startswith("Sent")
      and send(a, c).startswith("Sent") and waiting_hops(C) == [2])
check("... but the ended chain stays ended", send(a, b).startswith("Error: hop limit"))
a.hops = {k: (h, t, read - m.HOP_TTL - 1) for k, (h, t, read) in a.hops.items()}
check("hop counts expire after an hour, also for a third session", send(a, b).startswith("Sent")
      and send(a, c).startswith("Sent") and waiting_hops(B)[-1:] + waiting_hops(C)[-1:] == [1, 1])
restart()
signed(A, 720, from_conv=B, **{"from": "hop-b"}, hops=m.MAX_HOPS)
signed(A, 721, from_conv=C, **{"from": "hop-c"}, hops=1)
got = read(a, {})
check("one read, two senders: only the ended chain is refused", "reached with hop-b (" in got
      and "send_message to hop-c if" in got and send(a, b).startswith("Error: hop") and send(a, c).startswith("Sent")
      and waiting_hops(C) == [2], got)
restart()
signed(A, 722, from_conv=B, hops=m.MAX_HOPS, time=time.time() - 30)
transcript(A, USER + (time.time() - 10,))
got = read(a, {})
check("user typed while the 12th message was waiting: it may be answered", "don't answer" not in got
      and send(a, b).startswith("Sent") and waiting_hops(B) == [1], got)
restart()
laps, out = 0, ""
while laps < 12 and not out.startswith("Error"):  # ring a -> b -> c -> a; a also reads an unrelated message each lap
    for src, dst in ((a, b), (b, c), (c, a)):
        out = send(src, dst)
        if out.startswith("Error"):
            break
        read(dst, {})
    signed(A, 730 + laps, from_conv=PEER, hops=1)
    read(a, {})
    laps += 1
check("an unrelated message in between doesn't restart a ring", "hop limit" in out and laps <= 5, f"{laps} {out}")
restart()
a.sent = [(time.monotonic(), "other")] * 60
check("60 messages in total per 10 min", send(a, b).startswith("Error: send limit"))
restart()
chain(a, b)
a._conv = "33333333-0000-0000-0000-0000000000aa"
check("/new starts without hop counts", send(a, b).startswith("Sent"))
a._conv = A
a.register()
restart()
log = os.path.join(m.BRAIN, A, ".system_generated", "logs", "transcript.jsonl")
before = m.last_user_input(A)
transcript(A, USER + (time.time(),))
with open(log, "a") as f:
    f.write('{"type": "USER_INPUT"\n{"type": "USER_INPUT", "source": "USER_EXPLICIT", "created_at": 5}\n["USER_INPUT"]\n')
damaged = m.last_user_input(A)
os.rename(log, log + ".real")
os.symlink(log + ".real", log)
check("transcript: missing or a link = no reset, damaged lines skipped",
      before == 0 and damaged > 0 and m.last_user_input(A) == 0)
old_tail, m.TRANSCRIPT_TAIL = m.TRANSCRIPT_TAIL, 500
os.remove(log)
transcript(A, *[WAKE + (time.time(),)] * 50, USER + (time.time(),))
in_tail = m.last_user_input(A)
transcript(A, USER + (time.time(),), *[WAKE + (time.time(),)] * 50)
check("transcript: only the end of a long file is read", in_tail > 0 and m.last_user_input(A) == 0)
m.TRANSCRIPT_TAIL = old_tail
restart()
for n, hops in enumerate((None, 0, -1, True, "1", 1.0)):
    signed(A, 700 + n, from_conv=B, hops=hops)
low = signed(A, 710, from_conv=B, hops=m.MAX_HOPS)
low["hops"] = 1  # lowered after signing
m.write_json(m.open_dir("inbox", A), f"{low['id']}.json", low)
got = read(a, {})
check("missing, odd or altered hop counts are rejected", not delivered(got) and "7 message(s) rejected" in got, got)
check("16,000 control characters arrive intact", send(a, b, "\x01" * 16000).startswith("Sent")
      and delivered(read(b, {}))[0]["text"] == "\x01" * 16000)
for _ in range(5):
    send(a, b, "y" * 15000)
reads = [read(b, {}) for _ in range(2)]
check("one read stops after 32,000 bytes, the next continues", [len(delivered(x)) for x in reads] == [3, 2]
      and "2 more message(s)" in reads[0], [len(delivered(x)) for x in reads])

signed(A, 723, from_conv=B, hops=m.MAX_HOPS, time=time.time() + 1800)  # sent before the clock moved back
read(a, {})
blocked = send(a, b)
a.hops = {k: (h, t, seen_at - 10) for k, (h, t, seen_at) in a.hops.items()}
transcript(A, USER + (time.time(),))
check("typing resets the count also after the clock moved back", blocked.startswith("Error: hop limit")
      and send(a, b).startswith("Sent"))
restart()

# Times in the transcript that would switch the limit off, or be misread.
def typed_at(*stamps):
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "w") as f:
        for stamp in stamps:
            f.write(json.dumps({"source": USER[0], "type": USER[1], "created_at": stamp}) + "\n")
    return m.last_user_input(A)

check("transcript: a future input is skipped for the one before it",
      typed_at("2026-01-02T03:04:05Z", "2099-01-01T00:00:00Z") == 1767323045)
check("transcript: only UTC times count, with or without fractions", typed_at("2026-01-02T03:04:05+05:00") == 0
      and typed_at("2026-01-02T03:04:05.123Z") == 1767323045)
os.remove(log)
os.mkdir(log)
before = len(os.listdir("/dev/fd"))
for _ in range(20):
    m.last_user_input(A)
check("transcript: a folder in its place leaks no file handles", len(os.listdir("/dev/fd")) == before)
restart()

# The computer's clock set back an hour, then time passes.
real_time, real_monotonic = time.time, time.monotonic
restart()
filled = [send(a, b) for _ in range(m.PAIR_LIMIT)]
blocked = send(a, b)
try:
    time.time, time.monotonic = lambda: real_time() - 3600, lambda: real_monotonic() + m.WINDOW + 60
    again = send(a, b)
finally:
    time.time, time.monotonic = real_time, real_monotonic
check("clock set back: the send limit still ends after 10 minutes", all(x.startswith("Sent") for x in filled)
      and blocked.startswith("Error: send limit") and again.startswith("Sent"), f"{blocked} {again}")
restart()
chain(a, b)
blocked = send(a, b)
try:
    time.time = lambda: real_time() - 3600
    transcript(A, USER + (time.time(),))
    again = send(a, b)
finally:
    time.time = real_time
check("clock set back: the next user input still resets the hop limit", blocked.startswith("Error: hop limit")
      and again.startswith("Sent"), again)
later = send(a, b)  # the clock has caught up: the old counts look newer than the user's typing
check("clock set back: the old hop counts don't return when the clock has caught up", later.startswith("Sent"), later)
restart()
