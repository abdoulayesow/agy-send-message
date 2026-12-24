"""Safe file helpers: everything goes through directory fds, never follows a link and checks the owner."""
import json, os, stat, uuid

from .base import KEY_DIR, MAX_FILE, ROOT

DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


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


# Last on purpose: see app.py.
FILES_COMPLETE = True
