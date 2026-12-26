"""The lookups of processes.py for macOS, which has no /proc: asked of the system library through ctypes.

The same three outcomes: the answer; the process ended; unknown (an OSError). Sizes and offsets are those of XNU's
bsd/sys/proc_info.h; an answer of any other size is unknown. Decoding is apart from asking and works on plain bytes."""
import errno, os, struct

from .base import CONV_RE, PRESENCE

# proc_pidinfo, proc_pidfdinfo and proc_listpids: what to ask for, and the size of one answer or list entry
LIST_FDS, SHORT_INFO, FOLDERS, FD_VNODE, BY_UID = 1, 13, 9, 1, 4
INFO_BYTES, FOLDERS_BYTES, VNODE_BYTES, FD_ENTRY_BYTES, PID_BYTES = 64, 2352, 176, 8, 4
CTL_KERN, KERN_PROCARGS2 = 1, 49  # sysctl: a process's arguments
FD_IS_FILE, ZOMBIE = 1, 5
MAC_LIST_BYTES = 8192    # first try for a list; one that fills the buffer is asked for again, twice as large
MAC_ARG_BYTES = 1 << 20  # ... and for the arguments: macOS's own limit for them
MAC_MOST_BYTES = 1 << 23
MAC_LIB = None           # the system library, from the first lookup on


def mac_library():
    """(ctypes, the system library). Loaded at the first lookup, not at import: the guard and the listener look nothing
    up, so a problem here can't touch them."""
    global MAC_LIB
    import ctypes
    if MAC_LIB is None:
        library = ctypes.CDLL(None, use_errno=True)
        mac_declare(library, ctypes)
        MAC_LIB = library  # only now: another thread must not get it undeclared
    return ctypes, MAC_LIB


def mac_declare(library, ctypes):
    number, unsigned, pointer = ctypes.c_int, ctypes.c_uint32, ctypes.c_void_p
    for name, takes in (
            ("proc_pidinfo", [number, number, ctypes.c_uint64, pointer, number]),
            ("proc_pidfdinfo", [number, number, number, pointer, number]),
            ("proc_listpids", [unsigned, unsigned, pointer, number]),
            ("sysctl", [ctypes.POINTER(number), ctypes.c_uint, pointer, ctypes.POINTER(ctypes.c_size_t), pointer,
                        ctypes.c_size_t])):
        function = getattr(library, name)
        function.argtypes, function.restype = takes, number


def mac_error(code):
    return OSError(code or errno.EIO, os.strerror(code or errno.EIO))  # a failure without a reason is unknown, too


def mac_ask(name, *args, size, can_be_empty=False):
    """What this function of the library wrote into a buffer of this size. Nothing written and no errno is unknown,
    unless an empty answer is possible."""
    ctypes, library = mac_library()
    buffer = ctypes.create_string_buffer(size)
    ctypes.set_errno(0)
    got = getattr(library, name)(*args, buffer, size)
    if can_be_empty and got == 0 and not ctypes.get_errno():
        return b""
    if not 0 < got <= size:
        raise mac_error(ctypes.get_errno())
    return buffer.raw[:got]


def mac_sysctl(pid, size):
    ctypes, library = mac_library()
    name, length = (ctypes.c_int * 3)(CTL_KERN, KERN_PROCARGS2, pid), ctypes.c_size_t(size)
    buffer = ctypes.create_string_buffer(size)
    ctypes.set_errno(0)
    if library.sysctl(name, 3, buffer, ctypes.byref(length), None, 0):
        raise mac_error(ctypes.get_errno())
    return buffer.raw[:length.value]


def mac_whole(ask, size):
    """What ask(size) returns once it doesn't fill the buffer: a full one may have been cut off."""
    while size <= MAC_MOST_BYTES:
        raw = ask(size)
        if len(raw) < size:
            return raw
        size *= 2
    raise mac_error(errno.EIO)


def mac_decode_info(raw, pid):
    """(name, parent's pid, owner's uid) from a proc_bsdshortinfo; None for a zombie: it ended and holds nothing."""
    if len(raw) != INFO_BYTES or struct.unpack_from("I", raw)[0] != pid:
        raise mac_error(errno.EIO)
    parent, status, name, owner = struct.unpack_from("4xI4xI16s4xI", raw)
    if status == ZOMBIE:
        return None
    return name.split(b"\0")[0].decode("utf-8", "replace"), parent, owner


def mac_decode_numbers(raw):
    """The descriptors of a process's open files, without its sockets, pipes and so on."""
    if len(raw) % FD_ENTRY_BYTES:
        raise mac_error(errno.EIO)
    return [number for number, kind in struct.iter_unpack("iI", raw) if kind == FD_IS_FILE]


def mac_file_id(device, number):
    """What two looks at one file agree on. The system's answer has 32 bits of the device, stat may give more."""
    return device & 0xffffffff, number


def mac_decode_file(raw):
    if len(raw) != VNODE_BYTES:
        raise mac_error(errno.EIO)
    return mac_file_id(*struct.unpack_from("24xI4xQ", raw))


def mac_decode_folder(raw):
    folder = raw[152:152 + 1024].split(b"\0")[0]
    if len(raw) != FOLDERS_BYTES or not folder:
        raise mac_error(errno.EIO)
    return os.fsdecode(folder)


def mac_decode_arguments(raw):
    """The arguments from KERN_PROCARGS2: their count, the program's path, zeros, the arguments, then the environment,
    which is never split off. Known limit: an empty first argument looks like padding, and one entry of the environment
    then counts as an argument; callers only compare arguments, they never show them."""
    try:
        count = struct.unpack_from("i", raw)[0]
        rest = raw[4:]
        parts = rest[rest.index(b"\0"):].lstrip(b"\0").split(b"\0", max(count, 0))
    except (struct.error, ValueError):
        raise mac_error(errno.EIO) from None
    if not 0 <= count < len(parts):  # each argument ends with a zero
        raise mac_error(errno.EIO)
    return parts[:count]


def mac_process_info(pid):
    try:
        raw = mac_ask("proc_pidinfo", pid, SHORT_INFO, 0, size=INFO_BYTES)  # answered for other users' processes too
    except ProcessLookupError:
        return None
    return mac_decode_info(raw, pid)


def mac_lock_files():
    """{file id: conversation} of the presence locks that exist now."""
    found = {}
    try:
        with os.scandir(PRESENCE) as entries:
            for entry in entries:
                conv, suffix = os.path.splitext(entry.name)
                if suffix != ".lock" or not CONV_RE.match(conv):
                    continue
                try:
                    st = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                found[mac_file_id(st.st_dev, st.st_ino)] = conv
    except FileNotFoundError:
        pass  # no folder: no locks
    return found


def mac_file(pid, number):
    """The file id behind one descriptor; None if it was closed meanwhile."""
    try:
        raw = mac_ask("proc_pidfdinfo", pid, number, FD_VNODE, size=VNODE_BYTES)
    except OSError as error:
        if error.errno == errno.EBADF:
            return None
        raise
    return mac_decode_file(raw)


def mac_open_locks(pid):
    before = mac_lock_files()
    raw = mac_whole(lambda size: mac_ask("proc_pidinfo", pid, LIST_FDS, 0, size=size), MAC_LIST_BYTES)
    held = {mac_file(pid, number) for number in mac_decode_numbers(raw)}
    after = mac_lock_files()
    # only locks that were the same file before and after: a freed file number can be given to another lock
    return {conv for file, conv in before.items() if file in held and after.get(file) == conv}


def mac_working_folder(pid):
    return mac_decode_folder(mac_ask("proc_pidinfo", pid, FOLDERS, 0, size=FOLDERS_BYTES))


def mac_arguments(pid):
    try:
        return mac_decode_arguments(mac_whole(lambda size: mac_sysctl(pid, size), MAC_ARG_BYTES))
    except OSError:
        found = mac_process_info(pid)  # sysctl says "invalid argument" also for an ended process: ask which it is
        if found is None or found[2] != os.getuid():
            raise ProcessLookupError(errno.ESRCH, "the process ended") from None
        raise


def mac_own_processes():
    raw = mac_whole(lambda size: mac_ask("proc_listpids", BY_UID, os.getuid(), size=size, can_be_empty=True),
                    MAC_LIST_BYTES)  # a user without processes has none
    if len(raw) % PID_BYTES:
        raise mac_error(errno.EIO)
    return [pid for pid, in struct.iter_unpack("i", raw) if pid > 0]


# Last on purpose: see app.py.
MACOS_COMPLETE = True
