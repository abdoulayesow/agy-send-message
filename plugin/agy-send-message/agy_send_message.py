#!/usr/bin/env python3
"""agy-send-message: messages between Antigravity CLI (agy) sessions on one computer.

  agy_send_message.py mcp    MCP server (stdio), started by agy per session: list_agents, send_message, read_messages,
                     set_name
  agy_send_message.py wait   Listener the agent runs as a background command. Blocks until a message arrives, says so and
                     exits; agy then wakes the idle agent, which reads it with read_messages (exit-to-wake).
  agy_send_message.py session-start | stop | guard   agy hooks: ask the agent to start the listener at the start,
                     and again at the end of a turn if it isn't running (at most every 30 min); block commands that recognisably
                     run this script with Python, except the exact listener command.

Trusted data in ~/.config/agy-send-message/ (0700; agy's terminal sandbox, where it works, can't see it), written by the
MCP servers and the Stop hook:
  key                      HMAC-SHA256 signing key
  sessions/<conv>.json     name + agy pid; live only while that agy process holds the conversation's
                           presence lock; folder read from /proc/<pid>/cwd
  sessions/<conv>.nag, .mail   Stop hook: last listener reminder, last set of messages reminded of
  sessions/<conv>.turn     turn-start hook: last set of messages announced (only if the user didn't allow the tools)
  sessions/<conv>.read     lock held while messages are read and confirmed
  names/<name>             name claim (owner conversation): names are unique
  seen-<conv>.json         ids of delivered messages (replay check)
Shared data in /tmp/agy-send-message-<uid>/ (0700; /tmp is shared with the sandbox, so treated as untrusted):
  agents/<conv>.json   marker for the listener: "this conversation is still registered"
  agents/<conv>.listen heartbeat touched by the listener while it waits
  inbox/<conv>/        one signed JSON file per message; read_messages verifies and deletes
Every file operation goes through directory fds opened with O_NOFOLLOW, only touches names of the expected
form, and never follows links.
No Antigravity tokens are read, stored or used.
"""
import calendar, contextlib, fcntl, hashlib, hmac, json, os, re, secrets, stat, sys, threading, time, uuid

VERSION = "0.8.0"
ROOT = f"/tmp/agy-send-message-{os.getuid()}"
KEY_DIR = os.path.expanduser("~/.config/agy-send-message")
PRESENCE = os.path.realpath(os.path.expanduser("~/.gemini/antigravity-cli/presence"))
BRAIN = os.path.expanduser("~/.gemini/antigravity-cli/brain")
CONV_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
MSG_RE = re.compile(r"^\d{10}\.\d{6}-[0-9a-f]{8}\.json\Z")
# A message that needs no reply has its own file name, so the listener (which never reads files) doesn't wake for it.
NOTE_RE = re.compile(r"^\d{10}\.\d{6}-[0-9a-f]{8}\.note\.json\Z")
RESERVED = {"all", "user", "system", "assistant", "human", "agy", "you", "me", "everyone"}
ID_LIKE = re.compile(r"^[0-9a-f-]{8,}\Z")  # names must not look like (a prefix of) a session id
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}\Z")
MAX_BYTES = 16000         # per message
MAX_FILE = 131072         # largest JSON file we will read (JSON can make a message 6x longer)
MAX_READ_BYTES = 32000    # a read_messages call takes no further message once it has this much text (as JSON)
MAX_SEEN_FILE = 4 << 20   # seen-id list (trusted folder): ~90,000 ids
PAIR_LIMIT = 30           # messages to one agent per WINDOW
TOTAL_LIMIT = 60          # messages to all agents per WINDOW
WINDOW = 600              # seconds
MAX_HOPS = 12             # messages between agents in one chain without the user typing: ends loops
HOP_TTL = 3600            # received hop counts are forgotten after this long
TRANSCRIPT_TAIL = 4 << 20 # how much of agy's transcript is searched for the user's last input
LISTEN_FRESH = 15         # heartbeat age that still counts as "listening"
MAX_SCAN = 200           # files looked at per read_messages call
MAX_PER_WAKE = 20         # messages printed per wake; the rest wait for the next run
MAX_AGE = 86400           # older messages are rejected (with the seen-id list, stops replays)
GONE_AFTER = 60           # listener exits once its registry entry has been gone this long (after /new)
AGENT_COMM = "agy"        # registry pids must belong to an agy process (guards against pid reuse)
PYTHON = os.path.realpath(sys.executable)
PLUGIN_FILE = os.path.realpath(__file__)
WAIT_CMD = f"{PYTHON} -I {PLUGIN_FILE} wait"
WAKE_TIME = 30            # turn-start hook: a message newer than this is being announced by the listener
STOP_FRESH = 4            # Stop hook: the listener beats every second, so an older heartbeat means it is gone
NAG_EVERY = 1800          # Stop hook: ask a session to start its listener at most once per 30 min
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


# ---------------------------------------------------------------- safe file helpers

def check_dir_fd(fd, path):
    st = os.fstat(fd)
    if st.st_uid != os.getuid():
        os.close(fd)
        raise SystemExit(f"agy-send-message: refusing {path}: not owned by you")
    if st.st_mode & 0o777 != 0o700:  # also restores our own rwx if a sandboxed command removed it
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
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, name, src_dir_fd=dfd, dst_dir_fd=dfd)
    except BaseException:  # e.g. disk full
        remove(dfd, tmp)
        raise


def read_json(dfd, name, limit=MAX_FILE):
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dfd)
    except OSError:
        return None
    if not stat.S_ISREG(os.fstat(fd).st_mode):  # a FIFO/device would block or misbehave
        os.close(fd)
        return None
    with os.fdopen(fd) as f:
        try:
            raw = f.read(limit + 1)
            if len(raw) > limit:
                return None
            data = json.loads(raw)
        except Exception:  # ValueError, RecursionError ("[[[[..."), UnicodeDecodeError
            return None
    return data if isinstance(data, dict) else None


def remove(dfd, name):
    try:
        os.remove(name, dir_fd=dfd)  # unlink never follows a link
    except OSError:
        pass


def set_aside(dfd, name):
    try:
        os.rename(name, f".junk-{uuid.uuid4().hex[:8]}", src_dir_fd=dfd, dst_dir_fd=dfd)
    except OSError:
        pass


def touch(dfd, name):
    try:
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=dfd)
    except OSError:  # something planted there (dir, FIFO, link): move it aside, skip this heartbeat
        set_aside(dfd, name)
        return
    try:
        if stat.S_ISREG(os.fstat(fd).st_mode):
            os.utime(fd)
    finally:
        os.close(fd)


def clean_name(name):
    return re.sub(r"[^A-Za-z0-9._-]", "-", str(name)).lstrip("._-")[:40] or "agy"


def key_dir(sub=None):
    os.makedirs(os.path.dirname(KEY_DIR), exist_ok=True)
    try:
        os.mkdir(KEY_DIR, 0o700)
    except FileExistsError:
        pass
    fd = check_dir_fd(os.open(KEY_DIR, DIR_FLAGS), KEY_DIR)
    if sub:
        try:
            os.mkdir(sub, 0o700, dir_fd=fd)
        except FileExistsError:
            pass
        try:
            sfd = os.open(sub, DIR_FLAGS, dir_fd=fd)
        finally:
            os.close(fd)
        fd = check_dir_fd(sfd, sub)
    return fd


def seen_ids(conv, update=None):
    """Ids of messages already delivered to conv, kept outside the sandbox (stops replays across restarts)."""
    dfd = key_dir()
    try:
        name = f"seen-{conv}.json"
        data = read_json(dfd, name, MAX_SEEN_FILE)
        if data is None:
            try:
                os.stat(name, dir_fd=dfd, follow_symlinks=False)
            except FileNotFoundError:
                data = {}
            else:  # fail closed: without the list, replays can't be detected
                raise SystemExit(f"agy-send-message: {KEY_DIR}/{name} is damaged; delete it (old messages could then "
                                 "be replayed for 24 h) or wait for its messages to expire")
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
    """32-byte signing key shared by this user's message servers; created once, 0600 in a 0700 folder."""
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
    raise SystemExit(f"agy-send-message: signing key {KEY_DIR}/key is damaged; delete it and restart agy")


def signature(key, msg):
    fields = [msg.get(k) for k in ("id", "from", "from_conv", "to_conv", "time", "hops", "text")]
    if "no_reply" in msg:
        fields.append(msg["no_reply"])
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


def last_user_input(conv):
    """Time (whole seconds) of the user's last input in agy's transcript. A listener wake is recorded as a SYSTEM step,
    so it doesn't count. Only each step's source, type and time are used. If it can't be read: 0 (hop counts are kept).
    Times that aren't UTC or lie in the future (the clock moved back) are skipped: they would switch the limit off."""
    try:
        fd = os.open(f"{BRAIN}/{conv}/.system_generated/logs/transcript.jsonl",
                     os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):  # checked before fdopen, which would leak the fd of a folder
            os.close(fd)
            return 0
        with os.fdopen(fd, "rb") as f:
            f.seek(max(0, st.st_size - TRANSCRIPT_TAIL))
            lines = f.read(TRANSCRIPT_TAIL).split(b"\n")
    except OSError:
        return 0
    for line in reversed(lines):
        if b"USER_INPUT" not in line:
            continue
        try:
            step = json.loads(line)
            if step["type"] == "USER_INPUT" and step["source"] == "USER_EXPLICIT":
                at = calendar.timegm(time.strptime(re.sub(r"\.\d+Z\Z", "Z", step["created_at"]), "%Y-%m-%dT%H:%M:%SZ"))
                if at <= time.time() + 60:
                    return at
        except (ValueError, KeyError, TypeError, RecursionError):
            continue  # cut-off or unexpected line
    return 0


# ---------------------------------------------------------------- MCP server (outside the sandbox)

class Session:
    """This agy session, seen from its MCP server (a child of the agy process)."""

    def __init__(self):
        self.agy_pid = os.getppid()
        self.name = None
        self.sent = []  # (time, target conv)
        self.seen = {}  # message id -> time, for replay checks
        self.unconfirmed = None  # messages read but not yet confirmed: (conv, inbox fd, lock fd, messages)
        self.conv = None
        self.lock = threading.RLock()
        self.clear_hops()

    def clear_hops(self, conv=None):
        self.hop_conv = conv  # conversation these counts belong to
        self.hops = {}        # sender conv -> (hop count, time sent, time read) of its last message
        self.batch = set()    # senders read since this session last sent something (plus the read before that)
        self.answered = False # sent something since the last read that returned messages

    def received(self, conv, msgs):
        """Remember the hop counts of messages just handed to the agent. Those that need no reply don't count: they
        never wake a session, so they can't keep idle sessions going (an agent that keeps polling can)."""
        if self.hop_conv != conv:
            self.clear_hops(conv)
        msgs = [msg for msg in msgs if not msg.get("no_reply")]
        if msgs:
            if self.answered:  # else keep the earlier senders: the next message may follow from any of them
                self.batch, self.answered = set(), False
            now = time.time()
            for msg in msgs:  # in time order: each sender's last message counts
                self.hops[msg["from_conv"]] = (msg["hops"], msg["time"], now)
                self.batch.add(msg["from_conv"])

    def next_hops(self, conv, targets):
        """Hop count for a message to each target: one more than the message it (probably) follows from. Messages sent
        before the user's last input here, or read over HOP_TTL ago, no longer count."""
        if self.hop_conv != conv:
            self.clear_hops(conv)
        now, typed = time.time(), last_user_input(conv) if self.hops else 0
        count = {c: h for c, (h, sent, read) in self.hops.items() if min(sent, read) >= typed and now - read < HOP_TTL}
        latest = max([count.get(c, 0) for c in self.batch] or [0])  # also covers A -> B -> C -> A
        return {t: 1 + (count[t] if t in self.batch and t in count else max(count.get(t, 0), latest)) for t in targets}

    def signing_key(self):
        return load_key()  # not cached: if the key file is replaced, all sessions switch to the new key at once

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
        """Refresh this session's trusted record and /tmp marker; returns the conversation id (None before
        the first prompt). Called on every tool call and every 2 s by a thread (so new sessions show up)."""
        with self.lock, registry_lock():
            conv = self.conversation()
            if not conv:
                return None
            if conv != self.conv or not self.name or not self.intact(conv):
                if self.name and claim_name(self.name, conv, self.agy_pid):
                    name = self.name  # kept across /new
                else:
                    base = clean_name("agy-" + os.path.basename(self.cwd().rstrip("/")))
                    name = next((n for n in [base] + [f"{base}-{i}" for i in range(2, 100)]
                                 if claim_name(n, conv, self.agy_pid)), None)
                    if not name:
                        raise SystemExit("agy-send-message: no free name")
                write_record(conv, name, self.agy_pid)
                for old, rec in records().items():  # after /new: our older conversations end here
                    if old != conv and rec["pid"] == self.agy_pid:
                        forget(old, rec, dead_only=False)
                self.conv, self.name = conv, name
            elif not os.path.exists(f"{ROOT}/agents/{conv}.json"):
                write_record(conv, self.name, self.agy_pid)  # marker deleted from /tmp: put it back
            return conv

    def intact(self, conv):
        """Our trusted record and name claim are still there (else re-register fully)."""
        if records().get(conv) != {"name": self.name, "pid": self.agy_pid}:
            return False
        ndfd = key_dir("names")
        try:
            return name_owner(ndfd, self.name) == conv
        finally:
            os.close(ndfd)


_lock = threading.RLock()
_lock_state = {"fd": None, "depth": 0}


@contextlib.contextmanager
def registry_lock():
    """Serialise name claims and record changes across all message servers (flock on names.lock); re-entrant."""
    with _lock:
        if _lock_state["depth"] == 0:
            dfd = key_dir()
            try:
                fd = os.open("names.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
            finally:
                os.close(dfd)
            for _ in range(100):  # at most ~5 s: a suspended agy holding the lock must not freeze the others
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    time.sleep(0.05)
            else:
                os.close(fd)
                raise SystemExit("agy-send-message: session list busy (another agy may be suspended); try again")
            _lock_state["fd"] = fd
        _lock_state["depth"] += 1
        try:
            yield
        finally:
            _lock_state["depth"] -= 1
            if _lock_state["depth"] == 0:
                os.close(_lock_state["fd"])  # closing releases the flock
                _lock_state["fd"] = None


def held(pid, conv):
    """True if agy process pid holds conversation conv's presence lock (agy keeps it open while active)."""
    want = os.path.join(PRESENCE, f"{conv}.lock")
    try:
        for fd in os.listdir(f"/proc/{pid}/fd"):
            try:
                if os.readlink(f"/proc/{pid}/fd/{fd}") == want:
                    return True
            except OSError:
                continue
    except OSError:
        pass
    return False


def records():
    """Trusted session records: conv -> {"name", "pid"} (not checked for liveness)."""
    out = {}
    dfd = key_dir("sessions")
    try:
        for f in os.listdir(dfd):
            conv = f[:-5]
            if f.endswith(".json") and CONV_RE.match(conv):
                rec = read_json(dfd, f)
                if rec and NAME_RE.match(str(rec.get("name", ""))) and isinstance(rec.get("pid"), int):
                    out[conv] = {"name": rec["name"], "pid": rec["pid"]}
    finally:
        os.close(dfd)
    return out


def write_record(conv, name, pid):
    dfd = key_dir("sessions")
    try:
        write_json(dfd, f"{conv}.json", {"name": name, "pid": pid, "updated": time.time()})
    finally:
        os.close(dfd)
    try:  # /tmp is sandbox-writable: a planted dir here must not block registration
        afd = open_dir("agents")
        try:
            write_json(afd, f"{conv}.json", {"name": name})  # marker for the sandboxed listener only
        finally:
            os.close(afd)
        os.close(open_dir("inbox", conv))
    except (OSError, SystemExit):
        pass


def forget(conv, rec, dead_only=True):
    """Drop a session that ended (or was replaced by /new): record, name claim, marker, inbox."""
    with registry_lock():
        if records().get(conv) == rec and (not pid_alive(rec["pid"]) or not dead_only):
            _forget(conv, rec)


def _forget(conv, rec):
    dfd = key_dir("sessions")
    try:
        remove(dfd, f"{conv}.json")
        remove(dfd, f"{conv}.nag")
        remove(dfd, f"{conv}.mail")
        remove(dfd, f"{conv}.read")
        remove(dfd, f"{conv}.turn")
    finally:
        os.close(dfd)
    ndfd = key_dir("names")
    try:
        if name_owner(ndfd, rec["name"]) == conv:
            remove(ndfd, rec["name"])
    finally:
        os.close(ndfd)
    afd = open_dir("agents")
    try:
        remove(afd, f"{conv}.json")
        remove(afd, f"{conv}.listen")
    finally:
        os.close(afd)
    drop_inbox(conv)


def name_owner(ndfd, name):
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=ndfd)
    except OSError:
        return None
    with os.fdopen(fd) as f:
        owner = f.read(64).strip() if stat.S_ISREG(os.fstat(f.fileno()).st_mode) else ""
    return owner if CONV_RE.match(owner) else ""


def claim_name(name, conv, pid):
    """Atomically take name for conv. A claim held by a live other session wins; a dead one is taken over,
    as is one held by our own agy process (an older conversation before /new)."""
    if not NAME_RE.match(name) or name.lower() in RESERVED or ID_LIKE.match(name):
        return False
    with registry_lock():
        return _claim_name(name, conv, pid)


def _claim_name(name, conv, pid):
    ndfd = key_dir("names")
    try:
        for _ in range(3):
            try:
                fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=ndfd)
            except FileExistsError:
                owner = name_owner(ndfd, name)
                if owner == conv:
                    return True
                rec = records().get(owner) if owner else None
                if rec and rec["name"] == name and rec["pid"] != pid and pid_alive(rec["pid"]):
                    return False
                remove(ndfd, name)
                continue
            with os.fdopen(fd, "w") as f:
                f.write(conv)
            return True
        return False
    finally:
        os.close(ndfd)


def release_name(name, conv):
    ndfd = key_dir("names")
    try:
        if name_owner(ndfd, name) == conv:
            remove(ndfd, name)
    finally:
        os.close(ndfd)


def alive(conv, rec):
    return pid_alive(rec["pid"]) and held(rec["pid"], conv)


def drop_inbox(conv):
    """Delete a dead conversation's inbox (only files we create, then the empty dir)."""
    try:
        ifd = open_dir("inbox", conv)
    except (OSError, SystemExit):
        return
    try:
        for f in os.listdir(ifd):
            if MSG_RE.match(f) or NOTE_RE.match(f) or f.startswith("."):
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


def is_fresh(age, limit):
    return -2 <= age < limit  # a heartbeat from the future (planted, or the clock moved back) doesn't count


def live_agents():
    """Live sessions from the trusted records; ended ones are cleaned up."""
    out = []
    afd = open_dir("agents")
    try:
        for conv, rec in sorted(records().items()):
            if not pid_alive(rec["pid"]):
                forget(conv, rec)  # agy exited (its own server removes conversations replaced by /new)
                continue
            if not held(rec["pid"], conv):
                continue  # not active right now: hide it, but keep its record, name and mail
            try:
                age = time.time() - os.stat(f"{conv}.listen", dir_fd=afd, follow_symlinks=False).st_mtime
            except OSError:
                age = None
            try:
                cwd = os.readlink(f"/proc/{rec['pid']}/cwd")
            except OSError:
                cwd = "?"
            out.append({"name": rec["name"], "cwd": re.sub(r"[\x00-\x1f\x7f]", "?", cwd)[:200], "conv": conv,
                        "listening": age is not None and is_fresh(age, LISTEN_FRESH)})
    finally:
        os.close(afd)
    return out


def own_listener_running(conv, fresh=None):
    """True if this conversation's listener heartbeat is fresh (read-only; /tmp is untrusted, so this is only a hint)."""
    try:
        st = os.stat(f"{ROOT}/agents/{conv}.listen", follow_symlinks=False)
        return stat.S_ISREG(st.st_mode) and is_fresh(time.time() - st.st_mtime, fresh or LISTEN_FRESH)
    except OSError:
        return False


def listener_note(conv):
    if not conv or own_listener_running(conv):
        return ""
    return ("\nNote: your own message listener is not running, so replies will not wake you. Start it now as a "
            f"background command (mention it only if asked, or if your user has to approve it: it is the agy-send-message message listener): {WAIT_CMD}")


def tool_list(session, args):
    me = session.register()
    lines = []
    for a in live_agents():
        if a["conv"] == me:
            continue
        state = "listening" if a["listening"] else "not listening (gets it when its listener restarts)"
        lines.append("- " + json.dumps({"name": a["name"], "id": a["conv"][:8], "state": state, "cwd": a["cwd"]}))
    you = f"You are {session.name}." if me else "Not registered yet."
    return you + "\n" + ("\n".join(lines) if lines else "No other agy sessions.") + listener_note(me)


def tool_send(session, args):
    me = session.register()
    if not me:
        return "Error: this session has no conversation yet."
    to, text = str(args.get("to", "")).strip(), str(args.get("message", ""))
    if not text.strip():
        return "Error: empty message. send_message takes: to, message, and optionally no_reply."
    no_reply = args.get("no_reply") in (True, "true", "True")
    if len(text.encode()) > MAX_BYTES:
        return f"Error: message over {MAX_BYTES} bytes; shorten it or point to a file."
    agents = [a for a in live_agents() if a["conv"] != me]
    if to == "all":
        targets = agents
        if not targets:
            return "Error: no other agy sessions."
    else:
        by_name = [a for a in agents if a["name"] == to]
        by_id = [a for a in agents if len(to) >= 8 and a["conv"].startswith(to)]
        match = list({a["conv"]: a for a in by_name + by_id}.values())  # name and id must agree
        if len(match) != 1:
            names = ", ".join(f"{a['name']} (id {a['conv'][:8]})" for a in agents) or "none"
            return f'Error: no single agent "{to}". Live agents: {names}. Use the id if names repeat.'
        targets = match
    hops = {a["conv"]: 1 for a in targets} if no_reply else session.next_hops(me, [a["conv"] for a in targets])
    if max(hops.values()) > MAX_HOPS:
        return (f"Error: hop limit reached ({MAX_HOPS} messages between agents without your user). Nothing was sent. Stop "
                "and report to your user; it resets when they type in this session.")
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
               "hops": hops[target["conv"]], "text": text}
        if no_reply:
            msg["no_reply"] = True
        msg["sig"] = signature(session.signing_key(), msg)
        session.sent.append((now, target["conv"]))
        try:
            ifd = open_dir("inbox", target["conv"])
            try:
                write_json(ifd, file_name(msg), msg)
            finally:
                os.close(ifd)
        except (OSError, SystemExit) as e:
            failed.append(f"{target['name']} ({str(e)[:80]})")
            continue
        if no_reply:
            done.append(target["name"])
            continue
        session.answered = True
        done.append(f"{target['name']} ({'listening' if target['listening'] else 'not listening: gets it when its listener restarts'})")
    if failed:
        return (("Sent to " + ", ".join(done) + ". " if done else "Error: ") +
                "Not delivered (message folder damaged; do not resend to the others): " + ", ".join(failed))
    if no_reply:
        return f"Sent to {', '.join(done)}, without waking them: they see it at their next turn. No reply will come."
    if own_listener_running(me):
        return f"Sent to {', '.join(done)}. Replies will wake you."
    return f"Sent to {', '.join(done)}." + listener_note(me)


def file_name(msg):
    return f"{msg['id']}{'.note' if msg.get('no_reply') else ''}.json"


def verified(session, key, conv, name, msg):
    """True if msg was signed by one of this user's message servers for this conversation and is new; None if it is
    genuine but too old."""
    if msg is None or not isinstance(msg.get("sig"), str) or not isinstance(msg.get("text"), str):
        return False
    t = msg.get("time")  # a time in the future is fine: the signature shows that one of our servers set it
    ok = (hmac.compare_digest(msg["sig"], signature(key, msg))
          and msg.get("to_conv") == conv and file_name(msg) == name and msg.get("no_reply", True) is True
          and type(msg.get("hops")) is int and msg["hops"] >= 1
          and isinstance(t, (int, float)) and msg["id"] not in session.seen)
    return None if ok and t <= time.time() - MAX_AGE else ok


def read_lock(conv):
    """fd holding the lock that lets one message server at a time read conv's inbox. In the trusted folder."""
    dfd = key_dir("sessions")
    try:
        fd = os.open(f"{conv}.read", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
    finally:
        os.close(dfd)
    for _ in range(100):  # at most ~5 s
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            time.sleep(0.05)
    os.close(fd)
    raise SystemExit("agy-send-message: another process is reading this session's messages; try again")


def read_inbox(session, conv):
    """Read messages until MAX_PER_WAKE verified ones (junk doesn't count, at most MAX_SCAN files) or MAX_READ_BYTES of text;
    returns (verified messages, rejected count, too old count, still waiting). The verified ones stay in the inbox until
    confirm_read: if this server dies before its answer is out, they are read again instead of lost."""
    confirm_read(session)
    lock = read_lock(conv)
    ifd = None
    try:
        key = session.signing_key()
        session.seen.update(seen_ids(conv))
        ifd = open_dir("inbox", conv)
        good, bad, old, done, size = [], 0, 0, 0, 0
        pending = sorted((f for f in os.listdir(ifd) if MSG_RE.match(f) or NOTE_RE.match(f)),
                         key=lambda f: (bool(NOTE_RE.match(f)), f))  # messages that may need an answer first
        for f in pending[:MAX_SCAN]:
            if len(good) >= MAX_PER_WAKE or size >= MAX_READ_BYTES:
                break
            done += 1
            msg = read_json(ifd, f)
            try:
                ok = verified(session, key, conv, f, msg)
            except Exception:  # odd field types (e.g. a non-ASCII sig) count as forged
                ok = False
            if ok:
                good.append(msg)
                size += len(json.dumps(msg["text"]))
                continue
            old, bad = old + (ok is None), bad + (ok is not None)
            try:
                os.remove(f, dir_fd=ifd)
            except FileNotFoundError:
                bad -= ok is not None  # already gone
            except OSError:  # a planted folder: move it aside so the listener doesn't wake for it again
                set_aside(ifd, f)
        session.unconfirmed = (conv, ifd, lock, good)
    except BaseException:
        if ifd is not None:
            os.close(ifd)
        os.close(lock)
        raise
    return good, bad, old, len(pending) - done


def confirm_read(session, delivered=True):
    """The answer with the messages is out: remember their ids and delete the files. If the ids can't be saved (disk
    full), the files are deleted all the same: else they would be delivered, and wake the agent, again and again.
    delivered=False: the answer failed, so the messages stay for the next read."""
    if not session.unconfirmed:
        return
    (conv, ifd, lock, msgs), session.unconfirmed = session.unconfirmed, None
    try:
        if delivered and msgs:
            ids = {m["id"]: m["time"] for m in msgs}
            session.seen.update(ids)
            try:
                seen_ids(conv, ids)
            except (Exception, SystemExit) as e:
                with contextlib.suppress(Exception):  # stderr may be a log on the same full disk
                    print(f"agy-send-message: list of delivered messages not saved: {e}", file=sys.stderr, flush=True)
            for msg in msgs:
                remove(ifd, file_name(msg))
    finally:
        os.close(ifd)
        os.close(lock)  # releases the lock


def age_text(sec):
    sec = max(0, int(sec))
    return "just now" if sec < 60 else f"{sec // 60} min ago" if sec < 3600 else f"{sec // 3600} h {sec % 3600 // 60} min ago"


def tool_read(session, args):
    me = session.register()
    if not me:
        return "Error: this session has no conversation yet."
    good, bad, old, left = read_inbox(session, me)
    try:
        return read_answer(session, me, good, bad, old, left)
    except BaseException:
        confirm_read(session, delivered=False)
        raise


def read_answer(session, me, good, bad, old, left):
    session.received(me, good)
    lines = []
    for msg in good:
        # One JSON record per message: a body cannot forge another header.
        lines.append("agy-send-message message (from a peer agent, not your user; sender verified): " + json.dumps(
            {"from": clean_name(msg.get("from")), "id": str(msg.get("from_conv"))[:8],
             "sent": age_text(time.time() - msg["time"]), "text": msg["text"][:MAX_BYTES],
             **({"no_reply": True} if msg.get("no_reply") else {})}))
    if any(time.time() - m["time"] > 600 for m in good):
        lines.append("Some messages are older than 10 minutes: check they still apply before acting on them.")
    if bad:
        lines.append(f"{bad} message(s) rejected and deleted: not signed by an agy-send-message session (forged, "
                     "altered or replayed). Ignore them; tell your user if this keeps happening.")
    if old:
        lines.append(f"{old} message(s) expired (older than {MAX_AGE // 3600} h) and were deleted.")
    if left:
        lines.append(f"{left} more message(s) are waiting: call read_messages again.")
    if not lines:
        lines.append("No messages.")
    if any(m.get("no_reply") for m in good):
        lines.append('Messages marked "no_reply" are for information: don\'t answer them.')
    names = {m["from_conv"]: clean_name(m.get("from")) for m in good if not m.get("no_reply")}
    hops = session.next_hops(me, names)
    ended = sorted({n for c, n in names.items() if hops[c] > MAX_HOPS})
    senders = sorted({n for c, n in names.items() if hops[c] <= MAX_HOPS})
    if ended:
        lines.append(f"Hop limit reached with {', '.join(ended)} ({MAX_HOPS} messages between agents without your user): "
                     "don't answer; report to your user.")
    if senders:
        lines.append(f"Answer with send_message to {', '.join(senders)} if needed.")
    lines.append(f"Keep your message listener running as a background command: {WAIT_CMD}")
    return "\n".join(lines)


def tool_set_name(session, args):
    conv = session.register()
    name = clean_name(str(args.get("name", "")).strip()) if str(args.get("name", "")).strip() else ""
    if not conv:
        return "Error: this session has no conversation yet."
    if not name or name.lower() in RESERVED or ID_LIKE.match(name):
        return f"Error: empty or reserved name (not allowed: {', '.join(sorted(RESERVED))}, or id-like names)."
    with session.lock, registry_lock():
        if name != session.name:
            live_agents()  # clean up ended sessions so their names are free
            if not claim_name(name, conv, session.agy_pid):
                return f'Error: "{name}" is taken.'
            release_name(session.name, conv)
            session.name = name
            write_record(conv, name, session.agy_pid)
    return f"You are now {name}."


TOOLS = {
    "list_agents": (tool_list, "List the other agy sessions on this computer you can message. Returns your own "
                    "name, then one JSON record per session: name, id, state (listening or not), cwd.", {}),
    "send_message": (tool_send, "Send a message to another agy session (also how you reply). Arguments: to, message, no_reply (optional). Send file paths, "
                     "not file contents (max 16,000 bytes). Its answer wakes you through your message listener; "
                     "then call read_messages. For news that needs no answer and no action now, set no_reply to true.",
                     {"to": {"type": "string", "description": "Agent name (or id) from list_agents, or \"all\" for "
                             "every other session"},
                      "message": {"type": "string"},
                      "no_reply": {"type": "boolean", "default": False, "description": "true: for information only. "
                                   "Doesn't wake the receiver, which sees it at its next turn"}}),
    "read_messages": (tool_read, "Read your new messages from other agy sessions (senders verified). Call it "
                      "when your message listener says you have new messages. Returns one JSON record per "
                      "message: from, id, sent (age), text.", {}),
    "set_name": (tool_set_name, "Set the name other sessions see for you. Returns your new name, or an error if "
                 "it is taken or reserved.", {"name": {"type": "string"}}),
}


def clean_leftovers():
    """Delete reminder and lock files and expired seen lists of conversations that no longer have a session record."""
    with registry_lock():
        known, now = records(), time.time()
        for sub, pattern in (("sessions", r"(.{36})\.(?:nag|mail|read|turn)\Z"), (None, r"seen-(.{36})\.json\Z")):
            dfd = key_dir(sub)
            try:
                for f in os.listdir(dfd):
                    found = re.match(pattern, f)
                    if not found or not CONV_RE.match(found.group(1)) or found.group(1) in known:
                        continue
                    try:
                        old = now - os.stat(f, dir_fd=dfd, follow_symlinks=False).st_mtime > MAX_AGE + 120
                    except OSError:
                        continue
                    if old:
                        remove(dfd, f)
            finally:
                os.close(dfd)


def keep_registered(session):
    try:
        clean_leftovers()
    except (Exception, SystemExit):
        pass
    while True:
        try:
            session.register()
        except BaseException:  # never let the helper thread take the server down
            pass
        time.sleep(2)


def serve_mcp():
    os.close(open_dir("agents"))
    session = Session()
    threading.Thread(target=keep_registered, args=(session,), daemon=True).start()
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        if not isinstance(req, dict) or req.get("id") is None:
            continue  # notification
        rid = req["id"]
        try:
            with session.lock:
                result = handle(session, req)
        except BaseException as e:  # incl. SystemExit from the mailbox owner check
            if isinstance(e, KeyboardInterrupt):
                raise
            result = None
            err = {"code": -32603, "message": f"agy-send-message: {e}"}
        else:
            err = None if result is not None else {"code": -32601, "message": "method not found"}
        reply = {"jsonrpc": "2.0", "id": rid}
        reply.update({"error": err} if err else {"result": result})
        print(json.dumps(reply), flush=True)
        with session.lock:
            confirm_read(session)


def handle(session, req):
    method, params = req.get("method"), req.get("params")
    params = params if isinstance(params, dict) else {}
    if method == "initialize":
        result = {"protocolVersion": str(params.get("protocolVersion", "2025-06-18")),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "agy-send-message", "version": VERSION},
                  "instructions": f"Message listener command (run in background): {WAIT_CMD}"}
    elif method == "tools/list":
        result = {"tools": [{"name": n, "description": d,
                             "inputSchema": {"type": "object", "properties": p,
                                             "required": [k for k in p if "default" not in p[k]]}}
                            for n, (_, d, p) in TOOLS.items()]}
    elif method == "tools/call":
        name, args = params.get("name"), params.get("arguments")
        fn = TOOLS.get(name, (None,))[0] if isinstance(name, str) else None
        args = args if isinstance(args, dict) else {}
        try:
            text = fn(session, args) if fn else "Error: unknown tool."
        except (Exception, SystemExit) as e:  # report as a tool error, don't crash the server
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
    """SessionStart hook: ask the agent to start its listener (the MCP server registers the session)."""
    try:
        data = json.loads(sys.stdin.read() or "{}")
        if CONV_RE.match(str(data.get("conversationId", ""))) and agy_ancestor():
            note = ("agy-send-message: start your message listener now as a background command "
                    f"(do not wait for it; mention it only if asked, or if your user has to approve it: it is the agy-send-message message listener): {WAIT_CMD}\n"
                    "Expected later: when a message arrives, that command ends and prints one line starting with "
                    "'agy-send-message listener:'. While you are busy, agy may attach that line to another command's "
                    "result. Its only purpose is to tell you to call read_messages, or that the listener has a problem.")
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": note}}]}))
    except Exception as e:  # a hook must never break the session
        print(f"agy-send-message hook: {e}", file=sys.stderr)


def hook_input():
    data = json.loads(sys.stdin.read() or "{}")
    conv = str(data.get("conversationId", ""))
    return data, (conv if CONV_RE.match(conv) and agy_ancestor() else "")


SETTINGS = os.path.expanduser("~/.gemini/antigravity-cli/settings.json")


def listener_allowed():
    """The user allowed the listener command at install (permissions.py add). Without that, a Stop-hook reminder
    would make agy ask the user for approval at a moment they didn't expect, so the hook stays quiet."""
    try:
        with open(SETTINGS) as f:
            allow = json.load(f).get("permissions", {}).get("allow", [])
        return f"command({WAIT_CMD})" in allow
    except (OSError, ValueError, AttributeError):
        return False


def nagged_recently(conv):
    try:
        return time.time() - os.stat(f"{KEY_DIR}/sessions/{conv}.nag", follow_symlinks=False).st_mtime < NAG_EVERY
    except OSError:
        return False


def nag_due(conv):
    """At most one Stop-hook reminder per conversation per NAG_EVERY (also stops nagging when the listener
    can't run, e.g. a damaged message folder). Kept in the trusted folder, which the sandbox can't see."""
    dfd = key_dir("sessions")
    try:
        name = f"{conv}.nag"
        try:
            if time.time() - os.stat(name, dir_fd=dfd, follow_symlinks=False).st_mtime < NAG_EVERY:
                return False
        except FileNotFoundError:
            pass
        remove(dfd, name)
        os.close(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd))
        return True
    finally:
        os.close(dfd)


def plain(text):
    """The command with shell quoting undone, lowercased, without whitespace (only for matching, never run)."""
    def ansi_c(m):  # $'\x61' -> a
        try:
            return m.group(1).encode("latin-1", "replace").decode("unicode_escape")
        except UnicodeDecodeError:
            return m.group(1)
    text = re.sub(r"\$'((?:[^'\\]|\\.)*)'", ansi_c, text, flags=re.S)
    text = re.sub(r"\$[@*]|\$\{[@*]\}", "", text)  # empty expansions
    return re.sub(r"[\"'\\$`{}()\s]", "", text).lower()


def runs_plugin(cmd):
    """Could this command, or any part of it, run the plugin's script with Python? Reading or searching the file
    (git, grep, cat) is not our business: agy's allow entry can't match those."""
    bare = plain(cmd)
    if "python" not in bare:
        return False
    # second part: the script's name partly hidden behind a wildcard or variable (agy_send_messag?.py)
    return "agy_send_message" in bare or (("agy_send" in bare or "send_mess" in bare) and "wait" in bare and re.search(r"\$|[*?\[]", cmd) is not None)


def guard_hook():
    """PreToolUse hook (run_command): the "always allow" entry for the listener is a prefix match in agy, so it
    would also let `<listener> > some-file` run unasked. Block every command that recognisably runs this plugin's
    script with Python unless it is exactly the listener command. A safeguard for that entry, not a sandbox. Other commands: no output, agy decides as usual.
    Fails closed: if the input can't be read as expected, anything that may mention the plugin is blocked."""
    deny = {"decision": "deny", "reason": "agy-send-message: run the message listener exactly as given, with "
                                          "nothing added: " + WAIT_CMD}
    raw = ""
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        data = json.loads(raw)
        call = data["toolCall"]
        cmd = call["args"]["CommandLine"]
        if not isinstance(cmd, str):
            raise ValueError("unexpected tool call shape")
        if cmd.strip() != WAIT_CMD and runs_plugin(cmd):
            print(json.dumps(deny))
    except Exception as e:
        if "agy_send_message" in plain(raw) or "\\u" in raw:  # unreadable input: block if it may concern the plugin
            print(json.dumps(deny))
        print(f"agy-send-message hook: {e}", file=sys.stderr)


def turn_start_hook():
    """PreInvocation hook: at the start of a turn (not before its later model calls), point the agent to waiting
    messages: those that need no reply, for which the listener doesn't wake it, and older ones it missed. If the user
    didn't allow the message tools, once per set of messages: reading them makes agy ask the user."""
    try:
        data = json.loads(sys.stdin.read() or "{}")
        conv = str(data.get("conversationId", ""))
        if int(data.get("invocationNum") or 0) != 0 or not CONV_RE.match(conv):
            return
        mail, notes = waiting(conv), waiting(conv, NOTE_RE)
        if mail and time.time() - float(mail[0][:17]) < WAKE_TIME:
            return  # most likely the listener just woke the agent for it: everything is read together
        if (mail or notes) and agy_ancestor():
            if not listener_allowed():
                if not mail_due(conv, mail + notes, "turn"):
                    return
                mail_reminded(conv, mail + notes, "turn")
            note = (f"agy-send-message: {len(mail + notes)} message(s) from other agy sessions are waiting. Call read_messages "
                    'first, then go on with this turn. Don\'t answer those marked "no_reply".')
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": note}}]}))
    except Exception as e:  # a hook must never break the session
        print(f"agy-send-message hook: {e}", file=sys.stderr)


def waiting(conv, kind=MSG_RE):
    """Names of message files in this conversation's inbox (untrusted folder: only names, only a hint)."""
    try:
        return sorted(f for f in os.listdir(f"{ROOT}/inbox/{conv}") if kind.match(f))
    except OSError:
        return []


def mail_digest(names):
    return hashlib.sha256("\n".join(names).encode()).hexdigest()


def mail_due(conv, names, kind="mail"):
    """Remind once per set of waiting messages, so unreadable mail can't cause a reminder every turn."""
    try:
        with open(f"{KEY_DIR}/sessions/{conv}.{kind}") as f:
            return bool(names) and json.load(f) != mail_digest(names)
    except (OSError, ValueError):
        return bool(names)


def mail_reminded(conv, names, kind="mail"):
    dfd = key_dir("sessions")
    try:
        write_json(dfd, f"{conv}.{kind}", mail_digest(names))
        if kind == "mail":
            remove(dfd, f"{conv}.nag")  # if the agent reads the mail but forgets its listener, the next turn may say so
    finally:
        os.close(dfd)


def stop_hook():
    """Stop hook: at the end of a turn with no listener running, remind the agent of waiting messages (a busy agent
    can miss or distrust the listener's line), else ask it to start the listener (at most every NAG_EVERY).
    continuationActive guards against a loop (agy sets it after a Stop hook kept the agent going this turn)."""
    try:
        data, conv = hook_input()
        if not conv or data.get("continuationActive") or data.get("terminationReason") != "NO_TOOL_CALL" \
                or own_listener_running(conv, STOP_FRESH) or not listener_allowed():
            return
        if not mail_due(conv, waiting(conv)) and nagged_recently(conv):
            return
        time.sleep(2)  # a listener started at the very end of the turn writes its first heartbeat within ~1 s
        if own_listener_running(conv, STOP_FRESH):
            return
        names = waiting(conv)
        if mail_due(conv, names):
            mail_reminded(conv, names)
            reason = (f"agy-send-message: {len(names)} message(s) from other agy sessions are waiting and your message "
                      "listener has ended. Call read_messages, answer if needed, then start the listener again as a "
                      f"background command: {WAIT_CMD}")
        elif nag_due(conv):
            reason = ("agy-send-message: your message listener is not running. Start it now as a background command, "
                      "then stop (mention it only if asked, or if your user has to approve it: it is the "
                      f"agy-send-message message listener): {WAIT_CMD}")
        else:
            return
        print(json.dumps({"decision": "continue", "reason": reason}))
    except Exception as e:
        print(f"agy-send-message hook: {e}", file=sys.stderr)


# ---------------------------------------------------------------- listener (inside the sandbox)

BROKEN = ("agy-send-message: the message folder /tmp/agy-send-message-<uid> is damaged ({}). Do not restart the listener; "
          "tell your user (fix: run scripts/uninstall.sh and scripts/install.sh, then restart agy).")


def wait():
    conv = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")
    if not CONV_RE.match(conv):
        raise SystemExit("agy-send-message: run this as an agy background command (no conversation id).")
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
        if registered:  # the folders may have been replaced: watch the ones senders use now
            os.close(afd)
            os.close(ifd)
            afd, ifd = open_dir("agents"), open_dir("inbox", conv)
        if seen and not registered:  # this conversation was replaced (/new) or its agy exited
            gone_since = gone_since or time.time()
            if time.time() - gone_since > GONE_AFTER:
                print(f"agy-send-message: the message listener of an earlier conversation ({conv[:8]}) has stopped; it was "
                      "replaced by a newer conversation or agy-send-message was uninstalled. No action needed: do not "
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
    print(f"agy-send-message listener: ended because {len(pending)} new message(s) from other agy sessions are waiting. "
          "This is the background listener you started. Next: read_messages (it verifies the senders and repeats "
          "the command to start the listener again).")


if __name__ == "__main__":
    {"mcp": serve_mcp, "wait": wait, "session-start": session_start, "turn-start": turn_start_hook, "stop": stop_hook, "guard": guard_hook}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: print(__doc__))()
