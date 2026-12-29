"""All we know about agy's own files and processes: presence locks, transcript, settings, process names."""
import calendar, json, os, re, stat, time

from .base import AGENT_COMM, BRAIN, CLOCK_SLACK, TRANSCRIPT_TAIL, WAIT_CMD
from .processes import arguments, open_locks, own_processes, process_info, working_folder


def pid_alive(pid):
    """True: an agy process of this user runs as pid. False: it ended. None: can't tell, so delete nothing."""
    if not isinstance(pid, int) or not 1 < pid <= 4194304:
        return False
    try:
        found = process_info(pid)
    except OSError:
        return None
    if found is None:
        return False
    name, _, owner = found
    return owner == os.getuid() and (not AGENT_COMM or name == AGENT_COMM)


def held(pid, conv):
    """True if agy process pid holds conversation conv's presence lock (agy keeps it open while active)."""
    try:
        return conv in open_locks(pid)
    except OSError:
        return False  # can't tell: hidden until the next good answer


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
                if at <= time.time() + CLOCK_SLACK:
                    return at
        except (ValueError, KeyError, TypeError, RecursionError):
            continue  # cut-off or unexpected line
    return 0


def agy_ancestor():
    """pid of the agy process that runs this hook (walk up the parent chain), None if none does; OSError if it can't
    be told."""
    pid = os.getppid()
    for _ in range(8):
        found = process_info(pid)
        if found is None:
            return None
        name, parent, _ = found
        if name == "agy":
            return pid
        pid = parent
        if pid <= 1:
            return None
    return None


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


def open_sessions():
    """One line per agy session (or process) of this user that runs this plugin's message server or listener."""
    me, found = {os.getpid(), os.getppid()}, set()
    for pid in own_processes():
        if pid in me:
            continue
        try:
            args = arguments(pid)
        except (FileNotFoundError, ProcessLookupError):
            continue  # ended meanwhile
        except OSError:  # listed, so that the installer doesn't take it for closed
            if may_be_ours(pid):
                found.add(f"  process {pid} (can't be read: it may be an agy session)")
            continue
        if any(a.endswith((b"/agy_send_message.py", b"/agy_mail.py")) for a in args) and (b"mcp" in args or b"wait" in args):
            found.add(session_of(pid))
    return sorted(found)


def may_be_ours(pid):
    """For a process whose arguments can't be read (macOS protects system programs): only Python runs this plugin,
    so another name rules it out."""
    try:
        found = process_info(pid)
    except OSError:
        return True
    return found is not None and (not found[0] or found[0].lower().startswith("python"))


def session_of(pid):
    """The agy session a process belongs to, as text; the process itself if there is none."""
    try:
        found = process_info(pid)
        for _ in range(8):
            if not found:
                break
            up = found[1]
            found = process_info(up)
            if found and found[0] == "agy":
                folder = ascii(working_folder(up))[1:-1]
                return f"  agy in {folder} (process {up})"
    except OSError:
        pass
    return f"  process {pid}"


# Last on purpose: see app.py.
AGY_COMPLETE = True
