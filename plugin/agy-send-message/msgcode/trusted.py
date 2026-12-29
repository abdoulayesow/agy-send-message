"""The one lock for changes of the trusted records, and reading a folder of them."""
import contextlib, fcntl, os, threading, time

from .base import CONV_RE, NAME_RE
from .files import key_dir, read_json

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


def named_records(sub):
    """(conv, record) of every trusted record in this folder that has a valid name."""
    dfd = key_dir(sub)
    try:
        for f in os.listdir(dfd):
            conv = f[:-5]
            if f.endswith(".json") and CONV_RE.match(conv):
                rec = read_json(dfd, f)
                if rec and NAME_RE.match(str(rec.get("name", ""))):
                    yield conv, rec
    finally:
        os.close(dfd)


# Last on purpose: see app.py.
TRUSTED_COMPLETE = True
