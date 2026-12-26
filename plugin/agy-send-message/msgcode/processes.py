"""What the system says about running processes: Linux's /proc here, macos.py on macOS.

A lookup has three outcomes, and every function keeps them apart: the answer; the process ended; unknown (an OSError),
on which callers delete nothing. A wrong "ended" would delete a session's name and messages."""
import errno, os, sys

from .base import CONV_RE, PRESENCE
from .macos import mac_arguments, mac_open_locks, mac_own_processes, mac_process_info, mac_working_folder


def process_info(pid):
    """(name, parent's pid, owner's uid) of a process; None if there is none; OSError if it can't be told."""
    try:
        owner = os.stat(f"/proc/{pid}").st_uid
        try:
            with open(f"/proc/{pid}/stat", errors="replace") as f:
                line = f.read()
        except PermissionError:
            if owner == os.getuid():
                raise
            return "", 0, owner  # another user's: knowing that is enough
    except (FileNotFoundError, ProcessLookupError):
        return None
    name = line[line.index("(") + 1:line.rindex(")")].strip()
    return name, int(line.rsplit(")", 1)[1].split()[1]), owner


def open_locks(pid):
    """Ids of the conversations whose presence lock the process holds open. OSError unless all its files were read."""
    found = set()
    for fd in os.listdir(f"/proc/{pid}/fd"):
        try:
            target = os.readlink(f"/proc/{pid}/fd/{fd}")
        except OSError as error:
            if error.errno in (errno.ENOENT, errno.ENAMETOOLONG):
                continue  # closed while we were reading, or a path longer than a lock's can be
            raise
        conv, suffix = os.path.splitext(os.path.basename(target))
        if os.path.dirname(target) == PRESENCE and suffix == ".lock" and CONV_RE.match(conv):
            found.add(conv)
    return found


def working_folder(pid):
    return os.readlink(f"/proc/{pid}/cwd")


def arguments(pid):
    """The process's arguments, as bytes."""
    with open(f"/proc/{pid}/cmdline", "rb") as f:
        return f.read().split(b"\0")


def own_processes():
    """pids of this user's processes; OSError if they can't be listed."""
    found = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            if os.stat(f"/proc/{pid}").st_uid == os.getuid():
                found.append(int(pid))
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue  # ended meanwhile, or not ours
    return found


if sys.platform == "darwin":  # no /proc there: the same five lookups, with the same outcomes
    process_info, open_locks = mac_process_info, mac_open_locks
    working_folder, arguments, own_processes = mac_working_folder, mac_arguments, mac_own_processes


# Last on purpose: see app.py.
PROCESSES_COMPLETE = True
