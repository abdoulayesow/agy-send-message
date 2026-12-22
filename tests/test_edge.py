"""Edge cases for agy_send_message.py that don't need live agy sessions.  Run: python3 -I tests/test_edge.py

Uses a private temporary message folder (never /tmp/agy-send-message-<uid>), writes no bytecode, cleans up after itself.
"""
import contextlib, sys, threading
sys.dont_write_bytecode = True
import json, os, shutil, subprocess, tempfile, time  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(HERE, "..", "plugin", "agy-send-message")
sys.path.insert(0, PLUGIN)
import agy_send_message as m  # noqa: E402

m.ROOT = tempfile.mkdtemp(prefix="agy-send-message-test-")
m.KEY_DIR = os.path.join(m.ROOT, "config", "agy-send-message")
m.BRAIN = os.path.join(m.ROOT, "brain")  # agy transcripts
m.AGENT_COMM = None  # fake sessions are this python process, not agy
m.held = lambda pid, conv: True  # ... and hold no agy presence lock
ME, PEER = "11111111-0000-0000-0000-00000000000a", "11111111-0000-0000-0000-00000000000b"
# Prelude for child processes: same private message folder, no agy parent lookup.
PRELUDE = (f"import sys; sys.dont_write_bytecode = True; sys.path.insert(0, {PLUGIN!r}); import agy_send_message as m; "
           f"m.ROOT = {m.ROOT!r}; m.KEY_DIR = {m.KEY_DIR!r}; m.BRAIN = {m.BRAIN!r}; m.AGENT_COMM = None; m.held = lambda pid, conv: True; m.agy_ancestor = lambda: None; ")


def child(code, conv=None, stdin=None, timeout=10):
    env = {k: v for k, v in os.environ.items() if k != "ANTIGRAVITY_CONVERSATION_ID"}
    if conv:
        env["ANTIGRAVITY_CONVERSATION_ID"] = conv
    return subprocess.run([sys.executable, "-I", "-c", PRELUDE + code], env=env, input=stdin,
                          capture_output=True, text=True, timeout=timeout)


def delivered(out):
    return [json.loads(l.split(": ", 1)[1]) for l in out.splitlines() if l.startswith("agy-send-message message")]


def read(session, args):
    """read_messages as the message server runs it: the messages are confirmed once the answer is out."""
    out = m.tool_read(session, args)
    m.confirm_read(session)
    return out


def drop(conv, n, **fields):
    """Write a message file straight into an inbox (as a sandboxed command could)."""
    t = 1700000000 + n if "time" not in fields else fields["time"]
    msg = dict({"id": f"{t:.6f}-{n:08x}", "from": "x", "from_conv": ME, "to_conv": conv, "time": t,
                "text": str(n)}, **fields)
    m.write_json(m.open_dir("inbox", conv), f"{msg['id']}.json", msg)
    return msg


def signed(conv, n, **fields):
    msg = dict({"id": f"{time.time():.6f}-{n:08x}", "from": "agy-a", "from_conv": ME, "to_conv": conv,
                "time": time.time(), "hops": 1, "text": str(n)}, **fields)
    msg["sig"] = m.signature(m.load_key(), msg)
    m.write_json(m.open_dir("inbox", conv), f"{msg['id']}.json", msg)
    return msg


class Fake(m.Session):
    def __init__(self, conv, name):
        super().__init__()
        self.agy_pid, self._conv, self.name = os.getpid(), conv, name

    def conversation(self):
        return self._conv


results = []


def check(label, ok, detail=""):
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + label + (f"  ({detail})" if detail and not ok else ""))


try:
    me, peer = Fake(ME, "agy-a"), Fake(PEER, "agy-b")
    peer.agy_pid = os.getppid()  # a different live process: one registry entry per agy process
    peer.register()
    inbox = os.path.join(m.ROOT, "inbox", PEER)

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
    # Names and the session list come only from the trusted folder, never from /tmp.
    SPOOF = "11111111-0000-0000-0000-0000000000ee"
    sleeper = subprocess.Popen(["sleep", "30"])  # its own live pid, like a separate agy process
    m.write_json(m.open_dir("agents"), f"{SPOOF}.json", {"name": "agy-b", "cwd": "/s", "pid": sleeper.pid})
    check("planted /tmp registry entry is ignored", all(a["conv"] != SPOOF for a in m.live_agents()))
    spoof = Fake(SPOOF, None)
    spoof.agy_pid = sleeper.pid
    spoof.register()
    check("new session gets a default name, not a planted one", spoof.name not in ("agy-b", "agy-a"), spoof.name)
    check("a live session's name can't be taken", "taken" in m.tool_set_name(spoof, {"name": "agy-b"}))
    sleeper.kill()
    sleeper.wait()
    check("an ended session's name is free again", m.tool_set_name(me, {"name": spoof.name}).startswith("You are"))
    m.tool_set_name(me, {"name": "agy-a"})
    check("id-like names refused", "reserved" in m.tool_set_name(me, {"name": PEER[:8]}))
    check("short id prefix not accepted as a target", m.tool_send(me, {"to": "1111", "message": "x"}).startswith("Error"))
    check("'all' is a reserved name", "reserved" in m.tool_set_name(me, {"name": "all"}))

    # Five sessions starting at once in one folder: five different names.
    code = ("import time; s = m.Session(); s.agy_pid = __import__('os').getpid(); s.conversation = lambda: CONV; "
            "s.cwd = lambda: '/race'; s.register(); print(s.name, flush=True); time.sleep(3)")
    racers = [subprocess.Popen([sys.executable, "-I", "-c", PRELUDE + code.replace(
        "CONV", repr(f"22222222-0000-0000-0000-00000000000{i}"))], stdout=subprocess.PIPE, text=True) for i in range(5)]
    names = [p.communicate(timeout=20)[0].strip() for p in racers]
    check("5 sessions starting at once get 5 different names", len(set(names)) == 5 and all(names), names)
    m.live_agents()  # racers exited: cleaned up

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
    os.symlink("/etc/hostname", os.path.join(m.ROOT, "agents", ME + ".listen"))
    signed(ME, 10, text="still works")
    p = child("m.wait()", conv=ME)
    check("planted heartbeat link: listener still announces mail", "1 new message(s)" in p.stdout
          and "Traceback" not in p.stderr, p.stdout + p.stderr[-200:])
    os.mkdir(os.path.join(m.ROOT, "agents", ME + ".listen"))
    p = child("m.wait()", conv=ME)
    check("planted heartbeat dir: listener still announces mail", "1 new message(s)" in p.stdout, p.stdout + p.stderr[-200:])
    read(me, {})
    for f in os.listdir(os.path.join(m.ROOT, "agents")):
        if f.startswith(".junk-"):
            os.rmdir(os.path.join(m.ROOT, "agents", f)) if os.path.isdir(os.path.join(m.ROOT, "agents", f)) and not os.path.islink(os.path.join(m.ROOT, "agents", f)) else os.remove(os.path.join(m.ROOT, "agents", f))

    # Inbox made read-only by a sandboxed command: permissions restored, message read, no wake loop.
    stuck = signed(PEER, 11, text="after chmod")
    os.chmod(inbox, 0o500)
    got = read(peer, {})
    check("read-only inbox repaired: message delivered", [x["text"] for x in delivered(got)] == ["after chmod"]
          and os.stat(inbox).st_mode & 0o777 == 0o700, got)
    check("message shows its age", '"sent": "just now"' in got, got)

    # Reserved names.
    check("reserved names refused", all("reserved" in m.tool_set_name(me, {"name": n}) for n in ("user", "System")))

    check("name check rejects a trailing newline", m.NAME_RE.match("evil\n") is None)

    p = child("m.wait()")
    check("listener refuses without conversation id", p.returncode != 0 and "background command" in p.stderr,
          p.stderr)

    # After /new: the old conversation's listener exits once its entry is gone.
    OLD = "11111111-0000-0000-0000-0000000000e0"
    m.write_json(m.open_dir("agents"), f"{OLD}.json", {"name": "old"})
    p = child("m.GONE_AFTER = 1; import threading, os, time; "
              f"threading.Timer(1.5, lambda: os.remove(m.ROOT + '/agents/{OLD}.json')).start(); m.wait()",
              conv=OLD, timeout=15)
    check("old listener exits after its conversation is replaced", "has stopped" in p.stdout, p.stdout)

    # /new in the same agy process: entry replaced, name kept.
    NEW = "11111111-0000-0000-0000-00000000000c"
    peer._conv = NEW
    peer.register()
    convs = [a["conv"] for a in m.live_agents()]
    check("/new: one entry per agy process, name kept", peer.name == "agy-b" and NEW in convs and PEER not in convs
          and not os.path.exists(os.path.join(m.ROOT, "agents", PEER + ".json")), f"{peer.name} {convs}")

    # SessionStart hook outside agy: silent, no failure, message folder untouched.
    p = child("m.session_start()", stdin=json.dumps({"conversationId": ME, "cwd": "/x"}))
    check("hook is silent and safe outside agy", p.returncode == 0 and p.stdout == "", p.stdout + p.stderr)

    # PreToolUse guard: the allow entry is a prefix match in agy, so anything else using the script is blocked.
    def guard(cmd, name="run_command"):
        d = {"conversationId": ME, "toolCall": {"name": name, "args": {"CommandLine": cmd}}}
        out = child("m.guard_hook()", stdin=json.dumps(d)).stdout.strip()
        return json.loads(out).get("decision") if out else ""
    W, F = m.WAIT_CMD, m.PLUGIN_FILE
    renamed = guard(W + " > x", name="Bash")
    blocked = [W + " > ~/.bashrc", W + ">x", W + " extra", W + "; rm x", W + " & date", "x=1 " + W,
               W.replace(" wait", " mcp"), W.replace("agy_send_message", "agy_send_\"\"message") + " >x",
               W.replace("agy_send_message", "agy_send_'m'essage") + " >x", "ls; " + W + " > x",
               W + " > f #" + "x" * 70000, W.replace("message", "mess$'\\x61'ge") + " > f",
               W.replace("message", "mess$'\\141'ge") + " > f", W.replace("message", "mess$@age") + " > f",
               W.replace("message.py", "messag?.py") + " > f", W.replace("python", "pyth$'\\x6f'n") + " > f",
               "python3 -I ~/.gemini/config/plugins/agy-send-message/agy_send_message.py wait"]
    allowed = [guard(W), guard(" " + W + " "), guard("ls -la"), guard("npm test"), guard("grep -rn agy_send_message ."),
               guard("git -C ~/src/agy-send-message status"), guard(f"cat {F}"),
               guard("cd ~/agy-send-message && python3 -I tests/test_edge.py"), guard('python3 wait.py -i "$X"'),
               guard("for f in *; do python3 lint.py -i $f --wait; done"),
               guard('cd ~/agy-tools && python3 wait_for.py "$URL"')]
    check("guard hook: blocks the script except the exact listener command",
          [guard(c) for c in blocked] == ["deny"] * len(blocked) and allowed == [""] * len(allowed) and renamed == "deny",
          f"{[guard(c) for c in blocked]} {allowed}")
    bad = [child("m.guard_hook()", stdin=x).stdout.strip() for x in
           ("{bad json", '{"x": 1}', '{"toolCall": {"name": "run_command", "args": {"CommandLine": 5}}}')]
    worse = [child("m.guard_hook()", stdin=x).stdout.strip() for x in
             ('{"toolCall": "' + W + ' > x', '{"toolCall": {"name": "run_command", "args": {"CommandLine": "'
              + W + ' >x"}}' + " " * 70000 + "!", '{"toolCall": {"args": {"CommandLine": "\\u0061gy"}}}x')]
    raw = subprocess.run([sys.executable, "-I", "-c", PRELUDE + "m.guard_hook()"], capture_output=True, input=
                         json.dumps({"toolCall": {"args": {"CommandLine": W + " > f #@"}}}).encode().replace(b"@", b"\xff"))
    worse.append(raw.stdout.decode().strip())
    check("guard hook: fails closed only for input that may concern the plugin", bad == ["", "", ""]
          and all(json.loads(o or "{}").get("decision") == "deny" for o in worse), f"{bad} {worse}")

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
          and "2 message(s)" in more.get("reason", "") and cont == "" and "Start it now" in big.get("reason", ""), f"{none} {first} {start} {same} {more} {cont} {big}")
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

    # MCP server survives malformed requests.
    reqs = ['{"jsonrpc":"2.0","id":1,"method":"tools/call","params":[1,2]}',
            '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":["x"]}}',
            '{"jsonrpc":"2.0","id":3,"method":"nope"}', 'not json', '[1]',
            '{"jsonrpc":"2.0","id":4,"method":"ping"}']
    p = child("m.Session.conversation = lambda self: None; m.serve_mcp()", stdin="\n".join(reqs) + "\n")
    ids = [json.loads(l)["id"] for l in p.stdout.splitlines()]
    check("MCP server survives malformed requests", ids == [1, 2, 3, 4] and p.returncode == 0,
          p.stdout + p.stderr[-300:])

    # Hop limit: a chain of messages between agents ends unless the user types.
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
    a.sent = [(time.time(), "other")] * 60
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
    before = len(os.listdir("/proc/self/fd"))
    for _ in range(20):
        m.last_user_input(A)
    check("transcript: a folder in its place leaks no file handles", len(os.listdir("/proc/self/fd")) == before)
    restart()

    # Messages that need no reply: no wake, shown at the next turn, outside the hop count.
    def tell(src, to, text="fyi", flag=True):
        return m.tool_send(src, {"to": to, "message": text, "no_reply": flag})

    def turn(conv, allowed=True, **extra):
        return child(f"m.agy_ancestor = lambda: 1; m.listener_allowed = lambda: {allowed}; m.turn_start_hook()", stdin=json.dumps(dict({"conversationId": conv}, **extra))).stdout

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
    a.sent = [(time.time(), B)] * m.PAIR_LIMIT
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

    signed(A, 811, from_conv=B, text="disk full")
    full = server(A, a.agy_pid, 2, env="import resource; resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0)); m.Session.register = lambda s: s.conversation(); ")
    check("list of delivered messages can't be saved: delivered once, inbox empty, no leftover file",
          len(delivered(full[0])) == 1 and full[1].startswith("No messages.") and not os.listdir(a_inbox)
          and not [f for f in os.listdir(m.KEY_DIR) if f.endswith(".tmp")], full)
    signed(A, 814, from_conv=B, text="disk full, log too")
    full = server(A, a.agy_pid, 2, env="import resource; resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0)); m.Session.register = lambda s: s.conversation(); sys.stderr = open('/dev/full', 'w'); ")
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
    os.rename(a_inbox, a_inbox + ".moved")
    signed(A, 830, from_conv=B)
    try:
        out = p.communicate(timeout=6)[0]
    except subprocess.TimeoutExpired:
        p.kill()
        out = p.communicate()[0]
    check("inbox replaced while listening: new message still announced", "1 new message(s)" in out, out)

    for proc in sleepers:
        proc.kill()
        proc.wait()

    # Leftovers of old conversations.
    GONE, sess = "44444444-0000-0000-0000-000000000001", os.path.join(m.KEY_DIR, "sessions")
    stale = [os.path.join(sess, GONE + ".nag"), os.path.join(sess, GONE + ".mail"), os.path.join(sess, GONE + ".read"), os.path.join(sess, GONE + ".turn"),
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

    # Dead agy process: entry and inbox pruned.
    DEAD = "11111111-0000-0000-0000-0000000000dd"
    m.write_record(DEAD, "dead", 4194303 if not m.pid_alive(4194303) else 4194302)
    m.write_json(m.open_dir("inbox", DEAD), "1700003000.000000-00000000.json", {"from": "x", "text": "lost"})
    gone = all(a["conv"] != DEAD for a in m.live_agents())
    check("dead session pruned, inbox removed", gone and not os.path.exists(os.path.join(m.ROOT, "inbox", DEAD)))

    m.AGENT_COMM = "agy"
    check("pid reuse guard: a non-agy pid is not alive", not m.pid_alive(os.getpid()))
finally:
    shutil.rmtree(m.ROOT, ignore_errors=True)

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
