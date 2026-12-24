"""The signing key, and the signature that shows a message came from one of this user's message servers."""
import hashlib, hmac, json, os, secrets, stat, uuid

from .base import KEY_DIR
from .files import key_dir, remove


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


# Last on purpose: see app.py.
SIGNING_COMPLETE = True
