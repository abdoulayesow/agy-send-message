"""Records of Copilot sessions (peers). One is alive while its message server holds a flock on peers/<id>.lock.

The lock is taken, probed and deleted only under registry_lock: a probe holds it for a moment, and a server that starts
just then would take that for a second server."""
import contextlib, fcntl, os, stat, time

from .base import CONV_RE, VERSION
from .files import key_dir, remove, write_json
from .trusted import named_records, registry_lock


def peer_records():
    """conv -> record. None if the folder can't be read: then it isn't known who is a peer, so delete nothing."""
    try:
        return dict(named_records("peers"))
    except (OSError, SystemExit):  # agy sessions must go on
        return None


def write_peer(conv, name, cwd):
    dfd = key_dir("peers")
    try:
        write_json(dfd, f"{conv}.json", {"name": name, "agent": "copilot", "cwd": cwd, "version": VERSION,
                                         "updated": time.time()})
    finally:
        os.close(dfd)


def _open_lock(conv, flags):
    dfd = key_dir("peers")
    try:
        return os.open(f"{conv}.lock", flags | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=dfd)
    finally:
        os.close(dfd)


def _take(fd):
    """Lock the open lock file; OSError if another holds it (BlockingIOError) or it isn't a regular file."""
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        raise OSError("not a regular file")
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def hold_peer_lock(conv):
    """Make conv alive: returns the fd, which the caller keeps open for as long as it serves."""
    with registry_lock():
        fd = None
        try:
            fd = _open_lock(conv, os.O_CREAT)
            _take(fd)
            return fd
        except OSError as e:
            if fd is not None:
                os.close(fd)
            if isinstance(e, BlockingIOError):
                raise SystemExit("agy-send-message: this Copilot session is already open in another process; close it there first")
            raise SystemExit(f"agy-send-message: can't lock peers/{conv}.lock ({e}); check that file, then try again")


def holds_peer_lock(conv, fd):
    """False if the file locked as fd is no longer the one at the path: then its server takes the lock again."""
    dfd = key_dir("peers")
    try:
        there = os.stat(f"{conv}.lock", dir_fd=dfd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    finally:
        os.close(dfd)
    return os.path.samestat(there, os.fstat(fd))


@contextlib.contextmanager
def probed(conv):
    """Yields True (its server runs), False (ended) or None (can't tell), under the registry lock. A lock file found free
    stays locked until the block ends."""
    with registry_lock():
        fd, alive = None, None
        try:
            try:
                fd = _open_lock(conv, 0)
                _take(fd)
                alive = False
            except FileNotFoundError:
                alive = False
            except BlockingIOError:
                alive = True
            except OSError:
                pass  # unknown
            yield alive
        finally:
            if fd is not None:
                os.close(fd)


def peer_alive(conv):
    with probed(conv) as alive:
        return alive


def _locked_ids():
    """Ids that have a lock file, held or not."""
    dfd = key_dir("peers")
    try:
        return {f[:-5] for f in os.listdir(dfd) if f.endswith(".lock") and CONV_RE.match(f[:-5])}
    finally:
        os.close(dfd)


def peer_ids():
    """Ids with a peer record or a lock file (the record may be unreadable). None if the folder can't be read."""
    found = peer_records()
    return None if found is None else set(found) | _locked_ids()


def lone_peer_locks(known):
    """Ids that have a lock file but are not in known."""
    return _locked_ids() - set(known)


def drop_peer_lock(conv):
    """Only for an ended one, inside probed()."""
    dfd = key_dir("peers")
    try:
        remove(dfd, f"{conv}.lock")
    finally:
        os.close(dfd)


# Last on purpose: see app.py.
PEERS_COMPLETE = True
