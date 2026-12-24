"""The Stop hook: missing listener, waiting messages."""
import contextlib, json, os, threading, time

from common import ME, check, child, m

os.close(m.open_dir("agents"))  # where listeners leave their heartbeat

# Stop hook: asks once to start a missing listener; silent when it runs or after a continuation.
def stop(**extra):
    d = dict({"conversationId": ME, "terminationReason": "NO_TOOL_CALL", "continuationActive": False}, **extra)
    return child("m.agy_ancestor = lambda: 1; m.listener_allowed = lambda: True; m.stop_hook()",
                 stdin=json.dumps(d)).stdout.strip()
beat = os.path.join(m.ROOT, "agents", ME + ".listen")
with contextlib.suppress(FileNotFoundError):
    os.remove(beat)
asked = json.loads(stop() or "{}")
quiet = [stop(), stop(continuationActive=True), stop(terminationReason="USER_CANCELED")]  # 1st: rate limit
nag = os.path.join(m.KEY_DIR, "sessions", ME + ".nag")
os.utime(nag, (time.time() - m.NAG_EVERY - 5,) * 2)
open(beat, "w").close()
quiet.append(stop())  # listener running: silent even when a reminder is due
os.utime(beat, (time.time() - m.STOP_FRESH - 2,) * 2)
again = json.loads(stop() or "{}")  # stale heartbeat, reminder due again
os.remove(beat)
check("stop hook: asks to start a missing listener, at most every 30 min", asked.get("decision") == "continue"
      and m.WAIT_CMD in asked.get("reason", "") and quiet == ["", "", "", ""]
      and again.get("decision") == "continue", f"{asked} {quiet} {again}")

# A busy agent ignored the listener's line: the hook reminds it although the 30-min limit is active.
mail = m.open_dir("inbox", ME)
for f in os.listdir(mail):
    os.unlink(f, dir_fd=mail)
os.utime(nag, (time.time(),) * 2)
none = stop()
m.write_json(mail, "1700009000.000000-0000000a.json", {"x": 1})
first, start, same = json.loads(stop() or "{}"), json.loads(stop() or "{}"), stop()
m.write_json(mail, "1700009001.000000-0000000b.json", {"x": 1})
more, cont = json.loads(stop() or "{}"), stop(continuationActive=True)
big = json.loads(stop(lastUserInput="x" * 70000) or "{}")
for f in os.listdir(mail):
    os.unlink(f, dir_fd=mail)
check("stop hook: waiting messages get one reminder per new mail despite the 30-min limit, then one for the listener, then none",
      none == "" and "read_messages" in first.get("reason", "") and same == ""
      and "Start it now" in start.get("reason", "")
      and "2 message(s)" in more.get("reason", "") and cont == "" and "Start it now" in big.get("reason", ""),
      f"{none} {first} {start} {same} {more} {cont} {big}")
os.remove(nag)
big = json.loads(stop(lastUserInput="x" * 70000) or "{}")
check("stop hook: works after a very long user message", big.get("decision") == "continue", str(big))

def quiet_nag():
    with contextlib.suppress(FileNotFoundError):
        os.remove(nag)
def beat_at(offset):
    open(beat, "w").close()
    os.utime(beat, (time.time() + offset,) * 2)
quiet_nag(); beat_at(-7)
gone = json.loads(stop() or "{}")
quiet_nag(); beat_at(3600)
future = json.loads(stop() or "{}")
os.remove(beat); quiet_nag()
t = threading.Timer(1, beat_at, (1,)); t.start()  # the listener starts while the hook waits
late = stop(); t.join()
check("stop hook: 7 s old or future heartbeat = gone; listener starting during the hook = quiet",
      gone.get("decision") == future.get("decision") == "continue" and late == "", f"{gone} {future} {late}")
m.write_json(mail, "1700009002.000000-0000000c.json", {"x": 1})
running = stop()  # mail with a live listener: it will end and wake the agent itself
os.remove(beat); open(nag, "w").close()
told = json.loads(stop() or "{}")
for f in os.listdir(mail):
    os.unlink(f, dir_fd=mail)
forgot = json.loads(stop() or "{}")  # read the mail, forgot the listener
check("stop hook: after a mail reminder it may ask once more for the listener", running == ""
      and "read_messages" in told.get("reason", "") and "Start it now" in forgot.get("reason", ""), f"{running} {told} {forgot}")

no_entry = child("m.agy_ancestor = lambda: 1; m.SETTINGS = '/nonexistent'; m.stop_hook()",
                 stdin=json.dumps({"conversationId": ME, "terminationReason": "NO_TOOL_CALL"})).stdout.strip()
check("stop hook: quiet when the user didn't allow the listener command", no_entry == "", no_entry)

# list_agents / send_message warn when the caller's own listener isn't running.
note = m.listener_note(ME)
open(beat, "w").close()
check("own-listener note only when it isn't running", m.WAIT_CMD in note and m.listener_note(ME) == "")
os.remove(beat)
