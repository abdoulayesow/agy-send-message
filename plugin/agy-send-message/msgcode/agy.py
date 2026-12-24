"""All we know about agy's own files and processes: presence locks, transcript, settings, process names."""
import calendar, json, os, re, stat, time

from .base import AGENT_COMM, BRAIN, PRESENCE, TRANSCRIPT_TAIL, WAIT_CMD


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
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if int(pid) in me:
            continue
        try:
            if os.stat(f"/proc/{pid}").st_uid != os.getuid():
                continue  # another user's agy
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                args = f.read().split(b"\0")
            if any(a.endswith((b"/agy_send_message.py", b"/agy_mail.py")) for a in args) and (b"mcp" in args or b"wait" in args):
                found.add(session_of(pid))
        except (OSError, IndexError, ValueError):
            continue
    return sorted(found)


def session_of(pid):
    """The agy session a process belongs to, as text; the process itself if there is none."""
    up = pid
    try:
        for _ in range(8):
            with open(f"/proc/{up}/stat", errors="replace") as f:
                up = f.read().rsplit(")", 1)[1].split()[1]
            with open(f"/proc/{up}/comm", errors="replace") as f:
                if f.read().strip() == "agy":
                    folder = ascii(os.readlink(f"/proc/{up}/cwd"))[1:-1]
                    return f"  agy in {folder} (process {up})"
    except (OSError, IndexError):
        pass
    return f"  process {pid}"


# Last on purpose: see app.py.
AGY_COMPLETE = True
