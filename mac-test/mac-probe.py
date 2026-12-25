"""Read-only check for macOS: can Python ask the system about the open agy sessions? Shows counts and yes/no only, no folder or
conversation names. Changes nothing except a temporary folder, which it deletes. Run on a Mac: python3 -I mac-probe.py"""
import collections, ctypes, fcntl, os, platform, shutil, struct, subprocess, sys, tempfile, time

PRESENCE = os.path.expanduser("~/.gemini/antigravity-cli/presence")
FD_LIST, FD_FILE, SHORT_INFO, FOLDERS = 1, 1, 13, 9  # flavors of proc_pidinfo and proc_pidfdinfo
LAUNCHER = """#include <stdlib.h>
#include <unistd.h>
#include <sys/wait.h>
int main(int c, char **v) { int s; pid_t p = fork(); if (p < 0) return 1;
  if (!p) { execvp(v[1], v + 1); _exit(127); } waitpid(p, &s, 0); return WEXITSTATUS(s); }
"""


def load():
    lib = ctypes.CDLL(None, use_errno=True)
    c_int, c_ptr = ctypes.c_int, ctypes.c_void_p
    lib.proc_pidinfo.argtypes = [c_int, c_int, ctypes.c_uint64, c_ptr, c_int]
    lib.proc_pidfdinfo.argtypes = [c_int, c_int, c_int, c_ptr, c_int]
    lib.proc_listpids.argtypes = [ctypes.c_uint32, ctypes.c_uint32, c_ptr, c_int]
    lib.sysctl.argtypes = [ctypes.POINTER(c_int), ctypes.c_uint, c_ptr, ctypes.POINTER(ctypes.c_size_t), c_ptr, ctypes.c_size_t]
    return lib


def answer(function, *args, size):
    """What the system wrote into a buffer of this size; OSError if it refused."""
    buffer = ctypes.create_string_buffer(size)
    ctypes.set_errno(0)
    got = function(*args, buffer, size)
    if got <= 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    return buffer.raw[:got]


def info(pid):
    """(parent, name, owner)"""
    raw = answer(LIB.proc_pidinfo, pid, SHORT_INFO, 0, size=64)
    if len(raw) != 64 or struct.unpack_from("I", raw)[0] != pid:
        raise ValueError(f"unexpected answer, {len(raw)} bytes")
    return struct.unpack_from("I", raw, 4)[0], raw[16:32].split(b"\0")[0].decode("utf-8", "replace"), struct.unpack_from("I", raw, 36)[0]


def open_files(pid):
    """({(device, inode)}, errors by name) of the regular files and folders this process has open."""
    raw = answer(LIB.proc_pidinfo, pid, FD_LIST, 0, size=8 * 8192)
    found, errors = set(), collections.Counter()
    for number, kind in struct.iter_unpack("iI", raw):
        if kind != 1:
            continue
        try:
            one = answer(LIB.proc_pidfdinfo, pid, number, FD_FILE, size=176)
            if len(one) != 176:
                raise ValueError(f"{len(one)} bytes")
            found.add((struct.unpack_from("I", one, 24)[0], struct.unpack_from("Q", one, 32)[0]))
        except (OSError, ValueError) as error:
            errors[str(error)] += 1
    return found, dict(errors)


def folder(pid):
    raw = answer(LIB.proc_pidinfo, pid, FOLDERS, 0, size=2352)
    return os.fsdecode(raw[152:152 + 1024].split(b"\0")[0]) if len(raw) == 2352 else f"{len(raw)} bytes"


def arguments(pid):
    name, size = (ctypes.c_int * 3)(1, 49, pid), ctypes.c_size_t(1 << 20)
    buffer = ctypes.create_string_buffer(size.value)
    if LIB.sysctl(name, 3, buffer, ctypes.byref(size), None, 0):
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    raw = buffer.raw[:size.value]
    count, rest = struct.unpack_from("i", raw)[0], raw[4:]
    return rest[rest.index(b"\0"):].lstrip(b"\0").split(b"\0")[:count]


def attempt(function, *args):
    try:
        return function(*args)
    except Exception as error:
        return f"FAILED {error!r}"


def check_self():
    me = os.getpid()
    print("own parent and owner right:", attempt(lambda: (info(me)[0], info(me)[2]) == (os.getppid(), os.getuid())))
    print("own folder right:", attempt(lambda: os.path.samefile(folder(me), os.getcwd())))
    print("own arguments right:", attempt(lambda: arguments(me)[-1] == os.fsencode(sys.argv[-1])))
    with tempfile.NamedTemporaryFile() as f:
        st = os.fstat(f.fileno())
        print("own open file found:", attempt(lambda: (st.st_dev & 0xffffffff, st.st_ino) in open_files(me)[0]))


def check_sessions():
    raw = answer(LIB.proc_listpids, 4, os.getuid(), size=4 * 16384)
    pids = [pid for pid, in struct.iter_unpack("i", raw) if pid > 0]
    names = {pid: attempt(info, pid) for pid in pids}
    agy = [pid for pid, found in names.items() if found[1] == "agy"]
    print(f"my processes: {len(pids)}, could not be asked: {sum(isinstance(n, str) for n in names.values())}, called agy: {len(agy)}")
    locks = {}
    for entry in os.scandir(PRESENCE):
        st = entry.stat(follow_symlinks=False)
        locks[(st.st_dev & 0xffffffff, st.st_ino)] = entry.name
    print("lock files:", len(locks))
    for pid in agy:
        start = time.time()
        got = attempt(open_files, pid)
        spent = (time.time() - start) * 1000
        text = got if isinstance(got, str) else f"open files {len(got[0])}, locks {len(got[0] & set(locks))}, errors {got[1] or 'none'}"
        print(f"  agy {pid}: {text}, folder readable: {os.path.isdir(attempt(folder, pid))}, {spent:.1f} ms")
    python = [pid for pid, found in names.items() if "python" in found[1].lower()]
    args = {pid: attempt(arguments, pid) for pid in python}
    servers = [pid for pid, a in args.items() if not isinstance(a, str) and b"mcp" in a
               and any(x.endswith(b"/agy_send_message.py") for x in a)]
    print(f"python processes: {len(python)}, arguments unreadable: {sum(isinstance(a, str) for a in args.values())}, "
          f"message servers: {len(servers)}, of these with agy as parent: {sum(names[pid][0] in agy for pid in servers)}")


def check_test_process(work):
    """Ways for our tests to start a process that the system calls agy."""
    ways = {"copy of bash": lambda path: shutil.copy("/bin/bash", path), "link to bash": lambda path: os.symlink("/bin/bash", path)}
    if shutil.which("cc"):
        source = os.path.join(work, "launcher.c")
        with open(source, "w") as f:
            f.write(LAUNCHER)
        ways["small C program"] = lambda path: subprocess.run(["cc", "-o", path, source], check=True, capture_output=True, timeout=60)
    for way, make in ways.items():
        path = os.path.join(work, way.replace(" ", "-"), "agy")
        os.mkdir(os.path.dirname(path))

        def started():
            make(path)
            command = [path, "/bin/sleep", "3"] if "C" in way else [path, "-c", "/bin/sleep 3; true"]
            p = subprocess.Popen(command, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                time.sleep(1)
                return info(p.pid)[1] if p.poll() is None else f"ended with {p.returncode}"
            finally:
                p.kill()
                p.wait()
        print(f"test process, {way}: called", attempt(started))


def check_disk(work):
    os.mkdir(os.path.join(work, "Case"))
    print("temporary disk ignores upper/lower case:", os.path.exists(os.path.join(work, "case")))
    print("home disk ignores upper/lower case:", os.path.exists(PRESENCE.replace("/presence", "/PRESENCE")))
    fd = os.open(work, os.O_RDONLY)
    print("lock on a folder:", attempt(lambda: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB) or "works"))
    os.close(fd)


if __name__ == "__main__":
    if sys.platform != "darwin":
        raise SystemExit("mac-probe: for macOS only.")
    LIB = load()
    print(f"macOS {platform.mac_ver()[0]} {platform.machine()}, Python {platform.python_version()} {os.path.realpath(sys.executable)}")
    check_self()
    print("sessions:", attempt(check_sessions) or "done")
    folder_for_tests = tempfile.mkdtemp(prefix="agy-mac-probe-")
    try:
        check_disk(folder_for_tests)
        check_test_process(folder_for_tests)
    finally:
        shutil.rmtree(folder_for_tests, ignore_errors=True)
