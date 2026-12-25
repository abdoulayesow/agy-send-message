"""Which sessions exist and what they are called. Trusted records, changed only under one lock."""
import contextlib, fcntl, os, re, stat, threading, time

from .base import CONV_RE, ID_LIKE, LISTEN_FRESH, NAME_RE, RESERVED, is_fresh
from .files import key_dir, open_dir, read_json, remove, write_json
from .processes import working_folder
from .agy import held, pid_alive
from .inbox import drop_inbox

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
        if records().get(conv) == rec and (pid_alive(rec["pid"]) is False or not dead_only):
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
    as is one held by our own agy process (an older conversation before /new). On a disk that ignores upper/lower case
    (macOS), "App" finds the claim of "app"."""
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
                if rec and rec["name"].lower() == name.lower() and rec["pid"] != pid and pid_alive(rec["pid"]) is not False:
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


def live_agents():
    """Live sessions from the trusted records; ended ones are cleaned up."""
    out = []
    afd = open_dir("agents")
    try:
        for conv, rec in sorted(records().items()):
            alive = pid_alive(rec["pid"])
            if alive is False:
                forget(conv, rec)  # agy exited (its own server removes conversations replaced by /new)
            if not alive or not held(rec["pid"], conv):
                continue  # not active or unknown right now: hide it, but keep its record, name and mail
            try:
                age = time.time() - os.stat(f"{conv}.listen", dir_fd=afd, follow_symlinks=False).st_mtime
            except OSError:
                age = None
            try:
                cwd = working_folder(rec["pid"])
            except OSError:
                cwd = "?"
            out.append({"name": rec["name"], "cwd": re.sub(r"[\x00-\x1f\x7f]", "?", cwd)[:200], "conv": conv,
                        "listening": age is not None and is_fresh(age, LISTEN_FRESH)})
    finally:
        os.close(afd)
    return out


# Last on purpose: see app.py.
REGISTRY_COMPLETE = True
