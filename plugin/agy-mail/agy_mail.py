#!/usr/bin/env python3
"""agy-mail: messages between Antigravity CLI (agy) sessions on one computer.

  agy_mail.py mcp    MCP server (stdio), started by agy per session: list_agents, send_message, read_messages,
                     set_name
  agy_mail.py wait   Listener the agent runs as a background command. Blocks until mail arrives, says so and
                     exits; agy then wakes the idle agent, which reads it with read_messages (exit-to-wake).

Data (no code) lives in /tmp/agy-mail-<uid>/ (0700; /tmp is shared with agy's terminal sandbox):
  agents/<conv>.json   registry written by the MCP server: name, cwd, agy pid
  agents/<conv>.listen heartbeat touched by the listener while it waits
  inbox/<conv>/        one JSON file per message; read_messages deletes what it reads
Sandboxed commands can write there too, so every file operation goes through directory fds opened with
O_NOFOLLOW, only touches names of the expected form, and never follows links.
Messages are signed (HMAC-SHA256) with a key in ~/.config/agy-mail/key, which agy's terminal sandbox cannot
read. Only the MCP servers (outside the sandbox) sign and verify, so a sandboxed command can't forge a sender.
No Antigravity tokens are read, stored or used.
"""
import hashlib, hmac, json, os, re, secrets, stat, sys, time, uuid

VERSION = "0.4.0"
ROOT = f"/tmp/agy-mail-{os.getuid()}"
KEY_DIR = os.path.expanduser("~/.config/agy-mail")
PRESENCE = os.path.realpath(os.path.expanduser("~/.gemini/antigravity-cli/presence"))
CONV_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
MSG_RE = re.compile(r"^\d{10}\.\d{6}-[0-9a-f]{8}\.json\Z")
NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,40}\Z")
MAX_BYTES = 4000          # per message
MAX_FILE = 16384          # largest JSON file we will read
PAIR_LIMIT = 10           # messages to one agent per WINDOW
TOTAL_LIMIT = 20          # messages to all agents per WINDOW
WINDOW = 600              # seconds
LISTEN_FRESH = 15         # heartbeat age that still counts as "listening"
MAX_SCAN = 200           # files looked at per read_messages call
MAX_PER_WAKE = 20         # messages printed per wake; the rest wait for the next run
MAX_AGE = 86400           # older messages are rejected (with the seen-id list, stops replays)
GONE_AFTER = 60           # listener exits once its registry entry has been gone this long (after /new)
AGENT_COMM = "agy"        # registry pids must belong to an agy process (guards against pid reuse)
WAIT_CMD = f"python3 -I {os.path.abspath(__file__)} wait"
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


# ---------------------------------------------------------------- safe file helpers

def check_dir_fd(fd, path):
    st = os.fstat(fd)
    if st.st_uid != os.getuid():
        os.close(fd)
        raise SystemExit(f"agy-mail: refusing {path}: not owned by you")
    if st.st_mode & 0o077:
        os.fchmod(fd, 0o700)
    return fd


def open_dir(*parts):
    """fd of ROOT/parts..., created 0700 if missing; never follows a symlink at any level."""
    try:
        os.mkdir(ROOT, 0o700)
    except FileExistsError:
        pass
    fd = check_dir_fd(os.open(ROOT, DIR_FLAGS), ROOT)
    for part in parts:
        try:
            os.mkdir(part, 0o700, dir_fd=fd)
        except FileExistsError:
            pass
        try:
            sub = os.open(part, DIR_FLAGS, dir_fd=fd)
        finally:
            os.close(fd)
        fd = check_dir_fd(sub, part)
    return fd


def write_json(dfd, name, data):
    tmp = f".{uuid.uuid4().hex}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.replace(tmp, name, src_dir_fd=dfd, dst_dir_fd=dfd)


def read_json(dfd, name):
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
    except OSError:
        return None
    if not stat.S_ISREG(os.fstat(fd).st_mode):  # a FIFO/device would block or misbehave
        os.close(fd)
        return None
    with os.fdopen(fd) as f:
        try:
            data = json.loads(f.read(MAX_FILE + 1)[:MAX_FILE])
        except Exception:  # ValueError, RecursionError ("[[[[..."), UnicodeDecodeError
            return None
    return data if isinstance(data, dict) else None


def remove(dfd, name):
    try:
        os.remove(name, dir_fd=dfd)  # unlink never follows a link
    except OSError:
        pass


def touch(dfd, name):
    fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=dfd)
    try:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            os.utime(fd)
    finally:
        os.close(fd)


def clean_name(name):
    return re.sub(r"[^A-Za-z0-9._-]", "-", str(name))[:40] or "agy"


def key_dir():
    os.makedirs(os.path.dirname(KEY_DIR), exist_ok=True)
    try:
        os.mkdir(KEY_DIR, 0o700)
    except FileExistsError:
        pass
    return check_dir_fd(os.open(KEY_DIR, DIR_FLAGS), KEY_DIR)


def seen_ids(conv, update=None):
    """Ids of messages already delivered to conv, kept outside the sandbox (stops replays across restarts)."""
    dfd = key_dir()
    try:
        data = read_json(dfd, f"seen-{conv}.json") or {}
        now = time.time()
        seen = {k: v for k, v in data.items()
                if isinstance(k, str) and isinstance(v, (int, float)) and now - v < MAX_AGE + 60}
        if update:
            seen.update(update)
            write_json(dfd, f"seen-{conv}.json", seen)
        return seen
    finally:
        os.close(dfd)


def load_key():
    """32-byte signing key shared by this user's mail servers; created once, 0600 in a 0700 folder."""
    dfd = key_dir()
    try:
        for _ in range(2):
            try:
                fd = os.open("key", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
            except FileNotFoundError:
                tmp = f".key-{uuid.uuid4().hex}"
                fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
                with os.fdopen(fd, "wb") as f:
                    f.write(secrets.token_bytes(32))
                    f.flush()
                    os.fsync(f.fileno())
                try:  # link never replaces: if another server won the race, use its key
                    os.link(tmp, "key", src_dir_fd=dfd, dst_dir_fd=dfd, follow_symlinks=False)
                except FileExistsError:
                    pass
                finally:
                    remove(dfd, tmp)
                continue
            st = os.fstat(fd)
            with os.fdopen(fd, "rb") as f:
                key = f.read(33) if stat.S_ISREG(st.st_mode) else b""
            if st.st_uid != os.getuid() or len(key) != 32:
                break
            if st.st_mode & 0o077:
                os.chmod("key", 0o600, dir_fd=dfd, follow_symlinks=False)
            return key
    finally:
        os.close(dfd)
    raise SystemExit(f"agy-mail: signing key {KEY_DIR}/key is damaged; delete it and restart agy")


def signature(key, msg):
    fields = [msg.get(k) for k in ("id", "from", "from_conv", "to_conv", "time", "text")]
    return hmac.new(key, json.dumps(fields, separators=(",", ":")).encode(), hashlib.sha256).hexdigest()


def pid_alive(pid):
    if not isinstance(pid, int) or not 1 < pid <= 4194304:
        return False
    try:
        os.kill(pid, 0)
        if AGENT_COMM:
            with open(f"/proc/{pid}/comm") as f:
                return f.read().strip() == AGENT_COMM
        return True
    except OSError:
        return False


# ---------------------------------------------------------------- MCP server (outside the sandbox)

class Session:
    """This agy session, seen from its MCP server (a child of the agy process)."""

    def __init__(self):
        self.agy_pid = os.getppid()
        self.name = None
        self.sent = []  # (time, target conv)
        self.seen = {}  # message id -> time, for replay checks
        self.key = None

    def signing_key(self):
        self.key = self.key or load_key()
        return self.key

    def conversation(self):
        """Active conversation id: the presence lock the agy process holds open."""
        found = []
        try:
            for fd in os.listdir(f"/proc/{self.agy_pid}/fd"):
                try:
                    target = os.readlink(f"/proc/{self.agy_pid}/fd/{fd}")
                except OSError:
                    continue
                if os.path.dirname(target) == PRESENCE and target.endswith(".lock"):
                    conv = os.path.basename(target)[:-5]
                    if CONV_RE.match(conv):
                        try:
                            found.append((os.stat(target).st_mtime, conv))
                        except OSError:
                            continue
        except OSError:
            pass
        return max(found)[1] if found else None

    def cwd(self):
        try:
            return os.readlink(f"/proc/{self.agy_pid}/cwd")
        except OSError:
            return os.getcwd()

    def register(self):
        """Write/refresh our registry entry; returns our conversation id (None before the first prompt)."""
        conv = self.conversation()
        if not conv:
            return None
        self.name = register_entry(conv, self.agy_pid, self.cwd(), self.name)
        return conv


def register_entry(conv, pid, cwd, name=None):
    """One registry entry per agy process: drop its older conversations (after /new), keep its name."""
    given = name
    afd = open_dir("agents")
    try:
        for f in os.listdir(afd):
            old = f[:-5]
            if f.endswith(".json") and CONV_RE.match(old) and old != conv:
                rec = read_json(afd, f)
                if rec and rec.get("pid") == pid:
                    name = name or (rec.get("name") if NAME_RE.match(str(rec.get("name", ""))) else None)
                    remove(afd, f)
                    remove(afd, f"{old}.listen")
        if not name:
            own = read_json(afd, f"{conv}.json") or {}
            name = own.get("name") if NAME_RE.match(str(own.get("name", ""))) else None
    finally:
        os.close(afd)
    if name and not given:  # read back from the sandbox-writable registry: re-check like set_name does
        name = unique_name(name, conv) if name != "all" else None
    name = name or unique_name(clean_name("agy-" + os.path.basename(cwd.rstrip("/"))), conv)
    afd = open_dir("agents")
    try:
        write_json(afd, f"{conv}.json", {"name": name, "cwd": cwd, "pid": pid, "updated": time.time()})
    finally:
        os.close(afd)
    os.close(open_dir("inbox", conv))
    return name


def drop_inbox(conv):
    """Delete a dead conversation's inbox (only files we create, then the empty dir)."""
    try:
        ifd = open_dir("inbox", conv)
    except (OSError, SystemExit):
        return
    try:
        for f in os.listdir(ifd):
            if MSG_RE.match(f) or f.startswith(".claim-") or f.startswith("."):
                remove(ifd, f)
    finally:
        os.close(ifd)
    rfd = open_dir("inbox")
    try:
        os.rmdir(conv, dir_fd=rfd)
    except OSError:
        pass
    finally:
        os.close(rfd)


def live_agents():
    """Registry entries whose agy process still runs; drops stale ones."""
    out = []
    afd = open_dir("agents")
    try:
        for f in sorted(os.listdir(afd)):
            conv = f[:-5]
            if not (f.endswith(".json") and CONV_RE.match(conv)):
                continue
            try:
                rec = read_json(afd, f)
            except Exception:
                rec = None
            if not rec or not NAME_RE.match(str(rec.get("name", ""))) or not pid_alive(rec.get("pid")):
                remove(afd, f)
                remove(afd, f"{conv}.listen")
                drop_inbox(conv)
                continue
            try:
                age = time.time() - os.stat(f"{conv}.listen", dir_fd=afd, follow_symlinks=False).st_mtime
            except OSError:
                age = None
            cwd = re.sub(r"[\x00-\x1f\x7f]", "?", str(rec.get("cwd", "")))[:200]
            out.append({"name": rec["name"], "cwd": cwd, "conv": conv,
                        "listening": age is not None and age < LISTEN_FRESH})
    finally:
        os.close(afd)
    return out


def unique_name(base, conv):
    taken = {a["name"] for a in live_agents() if a["conv"] != conv}
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    return name


def tool_list(session, args):
    me = session.register()
    lines = []
    for a in live_agents():
        if a["conv"] == me:
            continue
        state = "listening" if a["listening"] else "not listening (gets it when its listener restarts)"
        lines.append("- " + json.dumps({"name": a["name"], "id": a["conv"][:8], "state": state, "cwd": a["cwd"]}))
    you = f"You are {session.name}." if me else "Not registered yet."
    return you + "\n" + ("\n".join(lines) if lines else "No other agy sessions.")


def tool_send(session, args):
    me = session.register()
    if not me:
        return "Error: this session has no conversation yet."
    to, text = str(args.get("to", "")).strip(), str(args.get("message", ""))
    if not text.strip():
        return "Error: empty message."
    if len(text.encode()) > MAX_BYTES:
        return f"Error: message over {MAX_BYTES} bytes; shorten it or point to a file."
    agents = [a for a in live_agents() if a["conv"] != me]
    if to == "all":
        targets = agents
        if not targets:
            return "Error: no other agy sessions."
    else:
        match = [a for a in agents if a["name"] == to] or [a for a in agents if to and a["conv"].startswith(to)]
        if len(match) != 1:
            names = ", ".join(f"{a['name']} (id {a['conv'][:8]})" for a in agents) or "none"
            return f'Error: no single agent "{to}". Live agents: {names}. Use the id if names repeat.'
        targets = match
    now = time.time()
    session.sent = [(t, c) for t, c in session.sent if now - t < WINDOW]
    if len(session.sent) + len(targets) > TOTAL_LIMIT or any(
            sum(c == a["conv"] for _, c in session.sent) >= PAIR_LIMIT for a in targets):
        return (f"Error: send limit reached ({PAIR_LIMIT} per agent / {TOTAL_LIMIT} total per "
                f"{WINDOW // 60} min; 'all' counts once per session). Stop the exchange and report to your user.")
    done, failed = [], []
    for target in targets:
        msg_id = f"{now:.6f}-{uuid.uuid4().hex[:8]}"
        msg = {"id": msg_id, "from": session.name, "from_conv": me, "to_conv": target["conv"], "time": now,
               "text": text}
        msg["sig"] = signature(session.signing_key(), msg)
        session.sent.append((now, target["conv"]))
        try:
            ifd = open_dir("inbox", target["conv"])
            try:
                write_json(ifd, f"{msg_id}.json", msg)
            finally:
                os.close(ifd)
        except (OSError, SystemExit) as e:
            failed.append(f"{target['name']} ({str(e)[:80]})")
            continue
        done.append(f"{target['name']} ({'listening' if target['listening'] else 'not listening: gets it when its listener restarts'})")
    if failed:
        return (("Sent to " + ", ".join(done) + ". " if done else "Error: ") +
                "Not delivered (mailbox damaged; do not resend to the others): " + ", ".join(failed))
    return f"Sent to {', '.join(done)}. Replies will wake you if your listener is running."

def verified(session, conv, name, msg):
    """True if msg was signed by one of this user's mail servers for this conversation and is new."""
    if msg is None or not isinstance(msg.get("sig"), str) or not isinstance(msg.get("text"), str):
        return False
    t, now = msg.get("time"), time.time()
    ok = (hmac.compare_digest(msg["sig"], signature(session.signing_key(), msg))
          and msg.get("to_conv") == conv and f"{msg.get('id')}.json" == name
          and isinstance(t, (int, float)) and now - MAX_AGE < t < now + 60
          and msg["id"] not in session.seen)
    if ok:
        session.seen[msg["id"]] = t
    return ok


def read_inbox(session, conv):
    """Claim messages until MAX_PER_WAKE verified ones (junk doesn't count, at most MAX_SCAN files);
    returns (verified messages, rejected count, still waiting)."""
    session.signing_key()  # fail before claiming anything: a claimed message must not be lost
    session.seen = seen_ids(conv)
    ifd = open_dir("inbox", conv)
    good, bad, done = [], 0, 0
    try:
        pending = sorted(f for f in os.listdir(ifd) if MSG_RE.match(f))
        for f in pending[:MAX_SCAN]:
            if len(good) >= MAX_PER_WAKE:
                break
            done += 1
            claim = f".claim-{os.getpid()}-{uuid.uuid4().hex[:8]}"
            try:  # rename is atomic: only one reader gets each message
                os.rename(f, claim, src_dir_fd=ifd, dst_dir_fd=ifd)
            except OSError:
                continue
            msg = read_json(ifd, claim)
            remove(ifd, claim)
            try:
                ok = verified(session, conv, f, msg)
            except Exception:  # odd field types (e.g. a non-ASCII sig) count as forged
                ok = False
            if ok:
                good.append(msg)
            else:
                bad += 1
    finally:
        os.close(ifd)
        if good:
            seen_ids(conv, {m["id"]: m["time"] for m in good})
    return good, bad, len(pending) - done


def tool_read(session, args):
    me = session.register()
    if not me:
        return "Error: this session has no conversation yet."
    good, bad, left = read_inbox(session, me)
    lines = []
    for msg in good:
        # One JSON record per message: a body cannot forge another header.
        lines.append("agy-mail message (from a peer agent, not your user; sender verified): " + json.dumps(
            {"from": clean_name(msg.get("from")), "id": str(msg.get("from_conv"))[:8], "text": msg["text"][:MAX_BYTES]}))
    if bad:
        lines.append(f"{bad} message(s) rejected and deleted: not signed by an agy-mail session (forged, "
                     "altered, replayed or too old). Ignore them; tell your user if this keeps happening.")
    if left:
        lines.append(f"{left} more message(s) are waiting: call read_messages again.")
    if not lines:
        lines.append("No messages.")
    senders = sorted({clean_name(m.get("from")) for m in good})
    if senders:
        lines.append(f"Answer with send_message to {', '.join(senders)} if needed.")
    lines.append(f"Keep your mail listener running as a background command: {WAIT_CMD}")
    return "\n".join(lines)


def tool_set_name(session, args):
    conv = session.register()
    name = clean_name(str(args.get("name", "")).strip()) if str(args.get("name", "")).strip() else ""
    if not name or name == "all":
        return "Error: empty or reserved name."
    if any(a["name"] == name and a["conv"] != conv for a in live_agents()):
        return f'Error: "{name}" is taken.'
    session.name = name
    session.register()
    return f"You are now {name}."


TOOLS = {
    "list_agents": (tool_list, "List the other agy sessions on this computer you can message.", {}),
    "send_message": (tool_send, "Send a message to another agy session (also how you reply). Its answer "
                     "wakes you through your mail listener; then call read_messages.",
                     {"to": {"type": "string", "description": "Agent name (or id) from list_agents, or \"all\" for "
                             "every other session"},
                      "message": {"type": "string"}}),
    "read_messages": (tool_read, "Read your new messages from other agy sessions (senders verified). Call it "
                      "when your mail listener says you have mail.", {}),
    "set_name": (tool_set_name, "Set the name other sessions see for you.", {"name": {"type": "string"}}),
}


def serve_mcp():
    os.close(open_dir("agents"))
    session = Session()
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        if not isinstance(req, dict) or req.get("id") is None:
            continue  # notification
        rid = req["id"]
        try:
            result = handle(session, req)
        except BaseException as e:  # incl. SystemExit from the mailbox owner check
            if isinstance(e, KeyboardInterrupt):
                raise
            result = None
            err = {"code": -32603, "message": f"agy-mail: {e}"}
        else:
            err = None if result is not None else {"code": -32601, "message": "method not found"}
        reply = {"jsonrpc": "2.0", "id": rid}
        reply.update({"error": err} if err else {"result": result})
        print(json.dumps(reply), flush=True)


def handle(session, req):
    method, params = req.get("method"), req.get("params")
    params = params if isinstance(params, dict) else {}
    if method == "initialize":
        result = {"protocolVersion": str(params.get("protocolVersion", "2025-06-18")),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "agy-mail", "version": VERSION},
                  "instructions": f"Mail listener command (run in background): {WAIT_CMD}"}
    elif method == "tools/list":
        result = {"tools": [{"name": n, "description": d,
                             "inputSchema": {"type": "object", "properties": p, "required": list(p)}}
                            for n, (_, d, p) in TOOLS.items()]}
    elif method == "tools/call":
        name, args = params.get("name"), params.get("arguments")
        fn = TOOLS.get(name, (None,))[0] if isinstance(name, str) else None
        args = args if isinstance(args, dict) else {}
        try:
            text = fn(session, args) if fn else "Error: unknown tool."
        except Exception as e:  # report, don't crash the server
            text = f"Error: {e}"
        result = {"content": [{"type": "text", "text": text}], "isError": text.startswith("Error")}
    elif method == "ping":
        result = {}
    else:
        result = None
    return result


def agy_ancestor():
    """pid of the agy process that runs this hook (walk up the parent chain)."""
    pid = os.getppid()
    for _ in range(8):
        try:
            with open(f"/proc/{pid}/stat") as f:
                stat_line = f.read()
            with open(f"/proc/{pid}/comm") as f:
                comm = f.read().strip()
        except OSError:
            return None
        if comm == "agy":
            return pid
        pid = int(stat_line.rsplit(")", 1)[1].split()[1])
        if pid <= 1:
            return None
    return None


def session_start():
    """SessionStart hook: register this conversation and ask the agent to start its listener."""
    try:
        data = json.loads(sys.stdin.read(65536) or "{}")
        conv, cwd, pid = str(data.get("conversationId", "")), str(data.get("cwd") or ""), agy_ancestor()
        if CONV_RE.match(conv) and pid:
            name = register_entry(conv, pid, cwd or os.readlink(f"/proc/{pid}/cwd"))
            note = (f"agy-mail: you are \"{name}\". Start your mail listener now as a background command "
                    f"(do not wait for it, do not mention it unless asked): {WAIT_CMD}")
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": note}}]}))
    except Exception as e:  # a hook must never break the session
        print(f"agy-mail hook: {e}", file=sys.stderr)


# ---------------------------------------------------------------- listener (inside the sandbox)

BROKEN = ("agy-mail: the mailbox in /tmp/agy-mail-<uid> is damaged ({}). Do not restart the listener; "
          "tell your user (fix: run scripts/uninstall.sh and scripts/install.sh, then restart agy).")


def wait():
    conv = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")
    if not CONV_RE.match(conv):
        raise SystemExit("agy-mail: run this as an agy background command (no conversation id).")
    try:
        listen(conv)
    except (OSError, SystemExit) as e:  # print one line instead of a traceback: no restart loop
        print(BROKEN.format(str(e)[:120]))


def listen(conv):
    """Wait until message files are in this conversation's inbox, then say so and exit (agy wakes the agent).
    Never reads them: bodies and senders are only shown, verified, by read_messages."""
    afd, ifd = open_dir("agents"), open_dir("inbox", conv)
    beat = f"{conv}.listen"
    pending, seen, gone_since = [], False, None
    while not pending:
        registered = os.path.exists(f"{ROOT}/agents/{conv}.json")
        seen = seen or registered
        if seen and not registered:  # this conversation was replaced (/new) or its agy exited
            gone_since = gone_since or time.time()
            if time.time() - gone_since > GONE_AFTER:
                print(f"agy-mail: the mail listener of an earlier conversation ({conv[:8]}) has stopped; it was "
                      "replaced by a newer conversation or agy-mail was uninstalled. No action needed: do not "
                      "restart it for that conversation. If this conversation has its own listener running, "
                      "keep it.")
                return
        else:
            gone_since = None
            touch(afd, beat)
        pending = [f for f in os.listdir(ifd) if MSG_RE.match(f)]
        if not pending:
            time.sleep(1)
    remove(afd, beat)
    print(f"agy-mail: {len(pending)} new message(s) from other agy sessions. Call the read_messages tool now, "
          f"answer with send_message if needed, then restart the listener as a background command: {WAIT_CMD}")


if __name__ == "__main__":
    {"mcp": serve_mcp, "wait": wait, "session-start": session_start}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
