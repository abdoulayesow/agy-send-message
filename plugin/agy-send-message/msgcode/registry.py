"""Which sessions exist and what they are called. Trusted records, changed only under one lock."""
import os, re, stat, time

from .base import CONV_RE, ID_LIKE, LISTEN_FRESH, NAME_RE, RESERVED, VERSION, is_fresh
from .files import key_dir, open_dir, remove, write_json
from .processes import working_folder
from .agy import held, pid_alive
from .trusted import named_records, registry_lock
from .inbox import open_mailbox
from .peers import drop_peer_lock, lone_peer_locks, peer_alive, peer_ids, peer_records, probed


def records():
    """Trusted session records: conv -> {"name", "pid"} (not checked for liveness)."""
    return {conv: {"name": rec["name"], "pid": rec["pid"]} for conv, rec in named_records("sessions")
            if isinstance(rec.get("pid"), int)}


def recorded():
    """(ids with a session record, a peer record or a peer lock file; whether the peers could be read). If they couldn't,
    any other id may still be a peer."""
    peers = peer_ids()
    return set(records()) | (peers or set()), peers is not None


def closed_records():
    """Closed conversations, whose mail is kept: conv -> the name it had. None known if the folder is damaged."""
    try:
        return {conv: rec["name"] for conv, rec in named_records("closed")}
    except (OSError, SystemExit):  # listing sessions and registering must go on
        return {}


def write_record(conv, name, pid):
    dfd = key_dir("sessions")
    try:
        write_json(dfd, f"{conv}.json", {"name": name, "pid": pid, "version": VERSION, "updated": time.time()})
    finally:
        os.close(dfd)
    open_mailbox(conv, name)


def retire(conv, rec, replaced=False):
    """Close a session that ended (pid unknown: not ended) or was replaced by another conversation of its process.
    Its inbox, read lock and seen list stay for a resume. The closed record is written first and the session record
    removed last: killed in between, the next look does it all again."""
    with registry_lock():
        if records().get(conv) != rec or not (replaced or pid_alive(rec["pid"]) is False):
            return
        if not _close(conv, {"name": rec["name"]}):
            if replaced:  # not closed, but don't wake a replaced one
                remove_marker(conv)
            return
        dfd = key_dir("sessions")
        try:
            remove(dfd, f"{conv}.json")
        finally:
            os.close(dfd)


def retire_peer(conv, rec):
    """Close a Copilot session whose server ended, as retire does; its lock file goes last."""
    with probed(conv) as alive:
        if alive is not False or (peer_records() or {}).get(conv) != rec:
            return
        # an agy session with the same id keeps everything: only the peer's own files go
        if conv not in records() and not _close(conv, {"name": rec["name"], "agent": rec.get("agent")}):
            return
        dfd = key_dir("peers")
        try:
            remove(dfd, f"{conv}.json")
        finally:
            os.close(dfd)
        drop_peer_lock(conv)


def retire_ended_peers():
    """Close all ended Copilot sessions, and remove free lock files left without a record. The registry lock is taken only
    if there is something to look at."""
    found = peer_records()
    if found is None:
        return
    for conv, rec in found.items():
        retire_peer(conv, rec)
    for conv in lone_peer_locks(found):
        with probed(conv) as alive:
            now = peer_records()  # again, under the lock
            if alive is False and now is not None and conv not in now:
                drop_peer_lock(conv)


def _close(conv, closed):
    """What closing means for both kinds of session, before the record is removed. False: the closed record can't be
    written (nowhere to keep the name), and nothing was removed."""
    try:
        dfd = key_dir("closed")
        try:
            write_json(dfd, f"{conv}.json", closed)
        finally:
            os.close(dfd)
    except (OSError, SystemExit):
        return False
    remove_marker(conv)
    ndfd = key_dir("names")
    try:
        if name_owner(ndfd, closed["name"]) == conv:
            remove(ndfd, closed["name"])
    finally:
        os.close(ndfd)
    dfd = key_dir("sessions")
    try:
        for suffix in ("nag", "mail", "turn"):
            remove(dfd, f"{conv}.{suffix}")
    finally:
        os.close(dfd)
    return True


def remove_marker(conv):
    """The listener's marker and heartbeat."""
    try:  # /tmp is sandbox-writable: a damaged folder there must not stop the rest
        afd = open_dir("agents")
    except (OSError, SystemExit):
        return
    try:
        remove(afd, f"{conv}.json")
        remove(afd, f"{conv}.listen")
    finally:
        os.close(afd)


def drop_closed(conv):
    """This conversation is back: its closed record is no longer needed."""
    try:
        dfd = key_dir("closed")
    except (OSError, SystemExit):  # registering must go on; a live record wins over a leftover anyway
        return
    try:
        remove(dfd, f"{conv}.json")
    finally:
        os.close(dfd)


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
                if owner and _is_kept(owner, name, pid):
                    return False
                remove(ndfd, name)
                continue
            with os.fdopen(fd, "w") as f:
                f.write(conv)
            return True
        return False
    finally:
        os.close(ndfd)


def _is_kept(owner, name, pid):
    """Whether another conversation's claim on name stands: a session that is alive, or may be, has it."""
    rec = records().get(owner)
    if rec:
        return rec["name"].lower() == name.lower() and rec["pid"] != pid and pid_alive(rec["pid"]) is not False
    peers = peer_records()
    if peers is None:  # the owner may be a peer
        return True
    peer = peers.get(owner)
    if peer and peer["name"].lower() != name.lower():
        return False
    return peer_alive(owner) is not False  # without a readable record it may be any name


def release_name(name, conv):
    ndfd = key_dir("names")
    try:
        if name_owner(ndfd, name) == conv:
            remove(ndfd, name)
    finally:
        os.close(ndfd)


def live_agents():
    """Live sessions of both kinds from the trusted records; ended ones are closed."""
    out = []
    afd = open_dir("agents")
    try:
        agy = records()
        for conv, rec in sorted(agy.items()):
            alive = pid_alive(rec["pid"])
            if alive is False:
                retire(conv, rec)  # agy exited (its own server retires conversations replaced by /new)
            if not alive or not held(rec["pid"], conv):
                continue  # not active or unknown right now: hide it, but keep its record, name and mail
            try:
                cwd = working_folder(rec["pid"])
            except OSError:
                cwd = "?"
            out.append(_listed(afd, conv, rec["name"], "agy", cwd))
        for conv, rec in sorted((peer_records() or {}).items()):
            alive = peer_alive(conv)
            if alive is False:
                retire_peer(conv, rec)
            if alive and conv not in agy:
                out.append(_listed(afd, conv, rec["name"], "copilot", str(rec.get("cwd", "?"))))
    finally:
        os.close(afd)
    return out


def _listed(afd, conv, name, agent, cwd):
    try:
        age = time.time() - os.stat(f"{conv}.listen", dir_fd=afd, follow_symlinks=False).st_mtime
    except OSError:
        age = None
    return {"name": name, "agent": agent, "cwd": re.sub(r"[\x00-\x1f\x7f]", "?", cwd)[:200], "conv": conv,
            "listening": age is not None and is_fresh(age, LISTEN_FRESH)}


# Last on purpose: see app.py.
REGISTRY_COMPLETE = True
