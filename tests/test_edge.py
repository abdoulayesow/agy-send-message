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
m.AGENT_COMM = None  # fake sessions are this python process, not agy
m.held = lambda pid, conv: True  # ... and hold no agy presence lock
ME, PEER = "11111111-0000-0000-0000-00000000000a", "11111111-0000-0000-0000-00000000000b"
# Prelude for child processes: same private message folder, no agy parent lookup.
PRELUDE = (f"import sys; sys.dont_write_bytecode = True; sys.path.insert(0, {PLUGIN!r}); import agy_send_message as m; "
           f"m.ROOT = {m.ROOT!r}; m.KEY_DIR = {m.KEY_DIR!r}; m.AGENT_COMM = None; m.held = lambda pid, conv: True; m.agy_ancestor = lambda: None; ")


def child(code, conv=None, stdin=None, timeout=10):
    env = {k: v for k, v in os.environ.items() if k != "ANTIGRAVITY_CONVERSATION_ID"}
    if conv:
        env["ANTIGRAVITY_CONVERSATION_ID"] = conv
    return subprocess.run([sys.executable, "-I", "-c", PRELUDE + code], env=env, input=stdin,
                          capture_output=True, text=True, timeout=timeout)


def delivered(out):
    return [json.loads(l.split(": ", 1)[1]) for l in out.splitlines() if l.startswith("agy-send-message message")]


def drop(conv, n, **fields):
    """Write a message file straight into an inbox (as a sandboxed command could)."""
    t = 1700000000 + n if "time" not in fields else fields["time"]
    msg = dict({"id": f"{t:.6f}-{n:08x}", "from": "x", "from_conv": ME, "to_conv": conv, "time": t,
                "text": str(n)}, **fields)
    m.write_json(m.open_dir("inbox", conv), f"{msg['id']}.json", msg)
    return msg


def signed(conv, n, **fields):
    msg = dict({"id": f"{time.time():.6f}-{n:08x}", "from": "agy-a", "from_conv": ME, "to_conv": conv,
                "time": time.time(), "text": str(n)}, **fields)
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
    r = m.tool_send(me, {"to": "agy-b", "message": "x" * 4001})
    check("4 KB limit", "over 4000 bytes" in r, r)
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

    sent = [m.tool_send(me, {"to": "agy-b", "message": f"msg {i}"}) for i in range(11)]
    check("10 per agent per 10 min, 11th refused",
          all(s.startswith("Sent") for s in sent[:10]) and sent[10].startswith("Error: send limit"), sent[10])

    out = child("m.wait()", conv=PEER).stdout
    check("listener announces messages without bodies or senders",
          "10 new message(s)" in out and "read_messages" in out and "msg 0" not in out and "agy-a" not in out, out)
    got = m.tool_read(peer, {})
    check("read_messages: 10 messages, in order, sender verified",
          [x["text"] for x in delivered(got)] == [f"msg {i}" for i in range(10)]
          and "sender verified" in got and delivered(got)[0]["from"] == "agy-a", got[:300])
    check("inbox emptied after reading", not os.listdir(inbox))
    check("nothing to read: 'No messages.'", m.tool_read(peer, {}).startswith("No messages."))

    # Flood: 45 unsigned files sorted before 25 real ones -> junk doesn't use up the 20-per-read cap.
    for i in range(45):
        drop(PEER, i)
    for i in range(25):
        signed(PEER, 500 + i, text=f"real {i}")
    got = m.tool_read(peer, {})
    check("junk rejected without using the cap: 20 real delivered, rest announced",
          len(delivered(got)) == 20 and "45 message(s) rejected" in got and "5 more message(s)" in got, got[-300:])
    got = m.tool_read(peer, {})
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
    got = m.tool_read(peer, {})
    check("only the genuine message passes (forged, altered, wrong inbox, too old, odd sig rejected)",
          [x["text"] for x in delivered(got)] == ["real"] and "5 message(s) rejected" in got, got)
    m.write_json(m.open_dir("inbox", PEER), f"{good['id']}.json", good)  # replay of a delivered message
    got = m.tool_read(peer, {})
    check("replayed message rejected", not delivered(got) and "1 message(s) rejected" in got, got)
    fresh = Fake(PEER, "agy-b")  # a restarted message server for the same conversation
    fresh.agy_pid = peer.agy_pid
    m.write_json(m.open_dir("inbox", PEER), f"{good['id']}.json", good)
    got = m.tool_read(fresh, {})
    check("replay rejected after a message server restart", not delivered(got) and "1 message(s) rejected" in got, got)
    renamed = signed(PEER, 7, text="renamed")
    os.rename(os.path.join(inbox, f"{renamed['id']}.json"), os.path.join(inbox, "1700000001.000000-0000beef.json"))
    got = m.tool_read(peer, {})
    check("signed message under another file name rejected", not delivered(got), got)

    # Large seen list (> 16 KB) still blocks replays; a damaged one fails closed without losing mail.
    m.seen_ids(PEER, {f"{1700000000 + i}.000000-{i:08x}": time.time() for i in range(1000)})
    big = os.path.getsize(os.path.join(m.KEY_DIR, f"seen-{PEER}.json"))
    m.write_json(m.open_dir("inbox", PEER), f"{good['id']}.json", good)
    again = Fake(PEER, "agy-b")
    again.agy_pid = peer.agy_pid
    got = m.tool_read(again, {})
    check("replay rejected with a 1000-id seen list", big > 16384 and not delivered(got) and "rejected" in got,
          f"{big} {got}")
    seen_file = os.path.join(m.KEY_DIR, f"seen-{PEER}.json")
    saved = open(seen_file).read()
    with open(seen_file, "w") as f:
        f.write("{broken")
    keep = signed(PEER, 9, text="kept")
    try:
        m.tool_read(peer, {})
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
    got_peer = m.tool_read(peer, {})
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
            f"print(json.dumps([x['text'] for x in m.read_inbox(s, {PEER!r})[0]]))")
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
    got = m.tool_read(peer, {})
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
    m.tool_read(me, {})
    for f in os.listdir(os.path.join(m.ROOT, "agents")):
        if f.startswith(".junk-"):
            os.rmdir(os.path.join(m.ROOT, "agents", f)) if os.path.isdir(os.path.join(m.ROOT, "agents", f)) and not os.path.islink(os.path.join(m.ROOT, "agents", f)) else os.remove(os.path.join(m.ROOT, "agents", f))

    # Inbox made read-only by a sandboxed command: permissions restored, message read, no wake loop.
    stuck = signed(PEER, 11, text="after chmod")
    os.chmod(inbox, 0o500)
    got = m.tool_read(peer, {})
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
