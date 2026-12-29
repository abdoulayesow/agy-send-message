"""The macOS lookups (msgcode/macos.py): made-up bytes and a fake system library everywhere, the real calls on a Mac.

Checks named "macOS: ..." run on a Mac only; the runner expects them nowhere else."""
import ctypes, errno, os, struct, subprocess, sys, types

from common import HERE, ME, PLUGIN, check, m
from portable import compiled_agy, has_agy

OTHER = "22222222-0000-0000-0000-00000000000c"
PID, UID = 4321, os.getuid()


def info(pid=PID, parent=77, name=b"agy", uid=UID, status=2):
    """struct proc_bsdshortinfo, 64 bytes."""
    return struct.pack("4I16sII24x", pid, parent, pid, status, name, 0, uid)


def vnode(dev, ino):
    """struct vnode_fdinfo, 176 bytes: the device at 24, the file number at 32."""
    return struct.pack("24xI4xQ136x", dev & 0xffffffff, ino)


def fds(*numbers, kind=1):
    return b"".join(struct.pack("iI", number, kind) for number in numbers)


def procargs(args, count=None, env=(b"HOME=/x", b"SECRET=1")):
    """What sysctl KERN_PROCARGS2 gives: the count, the program's path, padding, the arguments, the environment."""
    return (struct.pack("i", len(args) if count is None else count) + b"/usr/bin/python3\0\0\0\0"
            + b"".join(a + b"\0" for a in (*args, *env)))


def copy_out(buffer, size, answer):
    """The answer into the caller's buffer, cut to its size; a number is the errno of a failing call."""
    if isinstance(answer, int):
        ctypes.set_errno(answer)
        return None
    data = answer[:size]
    ctypes.memmove(buffer, data, len(data))
    return len(data)


class Lib:
    """The system library, answering from tables."""

    def __init__(self, **tables):
        self.info, self.files, self.folders, self.vnodes, self.args, self.pids = {}, {}, {}, {}, {}, b""
        self.sizes, self.on_file = [], lambda: None
        vars(self).update(tables)

    def proc_pidinfo(self, pid, flavor, arg, buffer, size):
        self.sizes.append(size)
        table = {13: self.info, 1: self.files, 9: self.folders}[flavor]
        return copy_out(buffer, size, table.get(pid, errno.ESRCH)) or 0

    def proc_pidfdinfo(self, pid, number, flavor, buffer, size):
        self.on_file()
        return copy_out(buffer, size, self.vnodes.get(number, errno.EBADF) if flavor == 1 else errno.EINVAL) or 0

    def proc_listpids(self, kind, uid, buffer, size):
        self.sizes.append(size)
        return copy_out(buffer, size, self.pids if (kind, uid) == (4, UID) else errno.EINVAL) or 0

    def sysctl(self, name, parts, buffer, length, new, new_length):
        self.sizes.append(length._obj.value)
        key = name[2] if list(name)[:2] == [1, 49] and parts == 3 else None
        got = copy_out(buffer, length._obj.value, self.args.get(key, errno.EINVAL))
        if got is None:
            return -1
        length._obj.value = got
        return 0


def use(**tables):
    m.MAC_LIB = Lib(**tables)
    return m.MAC_LIB


def outcome(function, *args):
    """The answer, or ("error", class, errno)."""
    try:
        return function(*args)
    except OSError as e:
        return "error", type(e).__name__, e.errno


def is_error(result):
    return isinstance(result, tuple) and result[0] == "error"


def patched(name, value, action):
    real = getattr(m, name)
    setattr(m, name, value)
    try:
        return action()
    finally:
        setattr(m, name, real)


def lock(conv):
    path = os.path.join(m.PRESENCE, conv + ".lock")
    with open(path, "w"):
        pass
    st = os.lstat(path)
    return path, vnode(st.st_dev, st.st_ino)


# ---- name, parent, owner
use(info={PID: info()})
got = m.mac_process_info(PID)
check("mac lookups: name, parent and owner are read from the process's record", got == ("agy", 77, UID), got)

use(info={PID: info(status=5)})
got = outcome(m.mac_process_info, PID), outcome(m.mac_process_info, PID + 1)
check("mac lookups: a missing process and a zombie count as ended", got == (None, None), got)

got = []
for code in (errno.EPERM, errno.EIO, 0):
    use(info={PID: code})
    got.append((outcome(m.mac_process_info, PID), patched("process_info", m.mac_process_info, lambda: m.pid_alive(PID))))
check("mac lookups: not permitted or any other failure is unknown, never ended",
      got == [(("error", "PermissionError", errno.EPERM), None), (("error", "OSError", errno.EIO), None),
              (("error", "OSError", errno.EIO), None)], got)

got = []
for answer in (info()[:40], info(pid=PID + 1)):
    use(info={PID: answer})
    got.append(outcome(m.mac_process_info, PID))
check("mac lookups: a short answer or another process's is unknown", got == [("error", "OSError", errno.EIO)] * 2, got)

m.AGENT_COMM = "agy"
use(info={PID: info(uid=UID + 1), PID + 1: info(pid=PID + 1)})
got = patched("process_info", m.mac_process_info, lambda: (m.pid_alive(PID), m.pid_alive(PID + 1)))
m.AGENT_COMM = None
check("mac lookups: another user's process counts as ended", got == (False, True), got)

# ---- which presence locks are open
m.PRESENCE = os.path.realpath(os.path.join(m.ROOT, "presence"))
use(files={PID: fds(3)}, vnodes={3: vnode(1, 2)})
got = outcome(m.mac_open_locks, PID)
os.makedirs(m.PRESENCE)
(MINE, HELD), (_, FREE) = lock(ME), lock(OTHER)
device, number = struct.unpack("24xI4xQ136x", HELD)
with open(os.path.join(m.PRESENCE, "notes.txt"), "w") as f:
    st = os.fstat(f.fileno())
use(files={PID: fds(3, 4, 5) + fds(6, kind=2)},
    vnodes={3: HELD, 4: vnode(device + 1, number), 5: vnode(st.st_dev, st.st_ino), 6: FREE})
check("mac lookups: open locks are matched by device and file number; no presence folder, no locks",
      got == set() and outcome(m.mac_open_locks, PID) == {ME}, (got, outcome(m.mac_open_locks, PID)))
got = m.mac_file_id((7 << 32) + 5, 9), m.mac_file_id(-1, 9)
check("mac lookups: devices are compared on 32 bits", got == ((5, 9), (0xffffffff, 9)), got)

use(files={PID: fds(3, 4)}, vnodes={3: HELD})
got = outcome(m.mac_open_locks, PID)
check("mac lookups: a file closed while reading is no error", got == {ME}, got)
got = []
for answer in (errno.EPERM, errno.ESRCH, errno.ENOTSUP, HELD[:100], HELD[:-1]):
    use(files={PID: fds(3, 4)}, vnodes={3: HELD, 4: answer})
    got.append(is_error(outcome(m.mac_open_locks, PID)))
for files in (errno.EPERM, errno.ESRCH, fds(3) + b"\0\0\0"):
    use(files={PID: files}, vnodes={3: HELD})
    got.append(is_error(outcome(m.mac_open_locks, PID)))
check("mac lookups: any other failure while reading the open files makes the lock list unknown", got == [True] * 8, got)

moved = os.path.join(m.PRESENCE, "33333333-0000-0000-0000-000000000001.lock")
got = []
for change, undo in ((lambda: os.rename(MINE, moved), lambda: os.rename(moved, MINE)),
                     (lambda: os.rename(MINE, MINE + ".old"), lambda: os.rename(MINE + ".old", MINE))):
    lib = use(files={PID: fds(3)}, vnodes={3: HELD})
    lib.on_file = change
    got.append(m.mac_open_locks(PID))
    undo()
check("mac lookups: a lock file replaced or removed while reading gives no wrong conversation", got == [set(), set()], got)

# ---- working folder
path = os.fsencode(m.ROOT)
use(folders={PID: struct.pack("152x1024s1176x", path), PID + 1: struct.pack("152x1024s", path), PID + 2: bytes(2352)})
got = [outcome(m.mac_working_folder, pid) for pid in (PID, PID + 1, PID + 2, PID + 3)]
check("mac lookups: the working folder is read; a short or empty answer is an error",
      got[0] == m.ROOT and got[1:] == [("error", "OSError", errno.EIO)] * 2 + [("error", "ProcessLookupError", errno.ESRCH)], got)

# ---- arguments
ARGS = [b"/usr/bin/python3", b"-I", b"/p/agy_send_message.py", b"mcp"]
use(args={PID: procargs(ARGS), PID + 1: procargs([b"a", b""]), PID + 2: procargs([])})
got = [outcome(m.mac_arguments, pid) for pid in (PID, PID + 1, PID + 2)]
check("mac lookups: only the counted arguments are returned, never the environment behind them",
      got == [ARGS, [b"a", b""], []], got)

got = []
for raw in (procargs([b"a"], count=3, env=()), procargs([b"a"], count=-1), b"\1\0", struct.pack("i", 1) + b"no end"):
    use(args={PID: raw}, info={PID: info()})
    got.append(outcome(m.mac_arguments, PID))
use(args={PID: errno.EINVAL}, info={PID: info()})
got.append(outcome(m.mac_arguments, PID))
use(args={PID: errno.EINVAL}, info={PID: errno.EPERM})
got.append(outcome(m.mac_arguments, PID))
check("mac lookups: arguments cut short or a failing call are unknown",
      got == [("error", "OSError", errno.EIO)] * 4 + [("error", "OSError", errno.EINVAL), ("error", "PermissionError", errno.EPERM)],
      got)

got = []
for process in (errno.ESRCH, info(status=5), info(uid=UID + 1)):
    use(args={PID: errno.EINVAL}, info={PID: process})
    got.append(outcome(m.mac_arguments, PID))
check("mac lookups: arguments of an ended process, or of a number another user got, are those of an ended one",
      got == [("error", "ProcessLookupError", errno.ESRCH)] * 3, got)

# ---- all processes, and lists that don't fit
use(pids=b"")
got = outcome(m.mac_own_processes)
check("mac lookups: a user without processes has an empty list, not an unknown one", got == [], got)

use(pids=struct.pack("4i", 12, 0, 13, 14))
got = [m.mac_own_processes()]
for answer in (errno.EPERM, b"\1\0\0\0\1"):
    use(pids=answer)
    got.append(outcome(m.mac_own_processes)[:2])
check("mac lookups: this user's processes are listed; a failing call or half an entry is an error",
      got == [[12, 13, 14], ("error", "PermissionError"), ("error", "OSError")], got)

lib = use(pids=struct.pack("5i", *range(2, 7)), files={PID: fds(8, 9, 3)}, vnodes={3: HELD}, args={PID: procargs(ARGS)})
got = patched("MAC_LIST_BYTES", 8, lambda: (m.mac_own_processes(), m.mac_open_locks(PID)))
got += (patched("MAC_ARG_BYTES", 16, lambda: m.mac_arguments(PID)),)
check("mac lookups: a full buffer is asked for again, larger", got == ([2, 3, 4, 5, 6], {ME}, ARGS)
      and lib.sizes[:3] == [8, 16, 32], (got, lib.sizes))
got = patched("MAC_MOST_BYTES", 16, lambda: patched("MAC_LIST_BYTES", 8, lambda: outcome(m.mac_own_processes)))
check("mac lookups: a list that never fits is an error, not a part of it", got == ("error", "OSError", errno.EIO), got)

names = {"proc_pidinfo": 5, "proc_pidfdinfo": 5, "proc_listpids": 4, "sysctl": 6}
fake = types.SimpleNamespace(**{name: types.SimpleNamespace() for name in names})
m.mac_declare(fake, ctypes)
got = {name: (len(f.argtypes), f.restype) for name, f in vars(fake).items()}
check("mac lookups: every system function has its argument and result types declared",
      got == {name: (count, ctypes.c_int) for name, count in names.items()}, got)


# ---- when the plugin chooses them and loads ctypes
def as_system(platform, code, stdin=""):
    """`code` in a fresh Python that takes itself for this system while the plugin is loaded."""
    start = (f"import sys; sys.dont_write_bytecode = True; sys.path.append({HERE!r}); sys.platform = {platform!r}; "
             f"from package import load; m = load({PLUGIN!r}); m.ROOT = {m.ROOT!r}; m.KEY_DIR = {m.KEY_DIR!r}\n")
    env = dict(os.environ, ANTIGRAVITY_CONVERSATION_ID=OTHER)
    p = subprocess.run([sys.executable, "-I", "-c", start + code], input=stdin, env=env, capture_output=True, text=True,
                       timeout=20)
    return p.stdout.strip() or p.stderr[-500:]


LOOKUPS = "process_info open_locks working_folder arguments own_processes"
code = f"print([getattr(m, n) is getattr(m, 'mac_' + n) for n in {LOOKUPS.split()!r}])"
got = as_system("darwin", code), as_system("linux", code)
check("mac lookups: the plugin takes them on macOS, and not on Linux", got == (str([True] * 5), str([False] * 5)), got)

os.close(m.open_dir("inbox", OTHER))
with open(os.path.join(m.ROOT, "inbox", OTHER, "1700000000.000000-0000000a.json"), "w"):
    pass
os.close(m.open_dir("agents"))
with open(os.path.join(m.ROOT, "agents", f"{OTHER}.json"), "w"):  # registered: else the listener doesn't report mail
    pass
code = ("seen = ['ctypes' in sys.modules]\nm.guard_hook(); seen.append('ctypes' in sys.modules)\n"
        "m.wait(); seen.append('ctypes' in sys.modules)\nprint(seen)")
command = '{"toolCall": {"args": {"CommandLine": "python3 agy_send_message.py wait > f"}}}'
got = as_system("darwin", code, stdin=command)
check("mac lookups: loading the plugin, the guard and the listener don't load ctypes",
      '"deny"' in got and "1 new message(s)" in got and got.endswith("[False, False, False]"), got)


# ---- the real system
def patched_uid(uid, action):
    real = os.getuid
    os.getuid = lambda: uid
    try:
        return action()
    finally:
        os.getuid = real


def real_mac():
    m.MAC_LIB = None
    got = m.mac_process_info(os.getpid()), m.mac_working_folder(os.getpid()), m.mac_arguments(os.getpid())
    check("macOS: own name, parent, owner, folder and arguments are right",
          got[0][1:] == (os.getppid(), UID) and os.path.samefile(got[1], os.getcwd())
          and got[2][-1] == os.fsencode(sys.argv[-1]) and os.getpid() in m.mac_own_processes(), got)
    got = outcome(m.mac_process_info, 1)  # launchd, root's
    check("macOS: another user's process is answered, with its owner", got is not None and got[-1] == 0, got)
    is_agy = has_agy(m.ROOT)
    with open(MINE, "r+b") as held:
        sleeper = [sys.executable, "-I", "-c", "import sys; sys.stdin.read()"]
        p = subprocess.Popen((compiled_agy(m.ROOT) if is_agy else []) + sleeper, stdin=subprocess.PIPE, pass_fds=[held.fileno()])
        try:
            got = m.mac_process_info(p.pid), m.mac_open_locks(p.pid), m.mac_arguments(p.pid)[1:]
        finally:
            p.communicate(timeout=10)
    name = "macOS: a process called agy is found as agy, with the lock it holds"
    if is_agy:
        check(name, got[0][:2] == ("agy", os.getpid()) and got[1] == {ME} and got[2] == [os.fsencode(a) for a in sleeper], got)
    else:
        print(f"SKIPPED {name}")
    got = m.mac_process_info(p.pid), outcome(m.mac_arguments, p.pid)
    check("macOS: an ended process counts as ended", got[0] is None and got[1][1] == "ProcessLookupError", got)
    got = patched_uid(UID + 12345, lambda: outcome(m.mac_own_processes))
    check("macOS: a user without processes has an empty list", got == [], got)
    closed = os.open(MINE, os.O_RDONLY)
    os.close(closed)
    got = outcome(m.mac_file, os.getpid(), closed)
    check("macOS: a descriptor closed meanwhile is skipped, not an error", got is None, got)


if sys.platform == "darwin":
    real_mac()
