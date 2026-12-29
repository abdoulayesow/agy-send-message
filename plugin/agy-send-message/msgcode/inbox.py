"""Messages on disk: which are waiting, reading and verifying them, and deleting them once they are delivered."""
import contextlib, fcntl, hmac, json, os, sys, time

from .base import KEEP_SEEN, KEY_DIR, MAX_AGE, MAX_PER_WAKE, MAX_READ_BYTES, MAX_SCAN, MAX_SEEN_FILE, MSG_RE, NOTE_RE, ROOT
from .files import key_dir, open_dir, read_json, remove, set_aside, write_json
from .signing import signature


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
                if isinstance(k, str) and isinstance(v, (int, float)) and now - v < KEEP_SEEN}
        if update:
            seen.update(update)
            write_json(dfd, f"seen-{conv}.json", seen)
        return seen
    finally:
        os.close(dfd)


def message_state(msg, is_recorded, is_closed):
    """What became of a message this session sent; the receiver has a session record, a closed one, or neither (a record
    wins). "read" comes from its trusted list; its inbox is in the untrusted folder and only a hint. The list is looked
    at twice: the message may be read in between."""
    conv, too_old = msg["to_conv"], msg["time"] <= time.time() - MAX_AGE
    was_read = "read" if is_recorded else "read, then session ended"  # ended: whether it was acted on is open
    waits = "waiting (session closed, kept 24 h)" if is_closed and not is_recorded else "waiting"
    try:
        if msg["id"] in seen_ids(conv):
            return was_read
        if os.path.lexists(f"{ROOT}/inbox/{conv}/{file_name(msg)}"):
            return "expired" if too_old else waits
        if msg["id"] in seen_ids(conv):
            return was_read
    except SystemExit:  # its list is damaged
        return "unknown"
    return "unknown" if is_recorded or is_closed or too_old else "not read (session ended)"


def open_mailbox(conv, name):
    """The marker for the sandboxed listener, and the inbox."""
    try:  # /tmp is sandbox-writable: a planted dir here must not block registration
        afd = open_dir("agents")
        try:
            write_json(afd, f"{conv}.json", {"name": name})
        finally:
            os.close(afd)
        os.close(open_dir("inbox", conv))
    except (OSError, SystemExit):
        pass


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


def waiting(conv, kind=MSG_RE):
    """Names of message files in this conversation's inbox (untrusted folder: only names, only a hint)."""
    try:
        return sorted(f for f in os.listdir(f"{ROOT}/inbox/{conv}") if kind.match(f))
    except OSError:
        return []


# Last on purpose: see app.py.
INBOX_COMPLETE = True
