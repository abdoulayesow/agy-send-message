"""What tests need that not every system offers the same way: an output that can't be written, a process called agy."""
import os, subprocess, sys

# Linux: a process renames itself, then runs the command as its child.
RENAME = ("import ctypes, subprocess, sys; ctypes.CDLL(None).prctl(15, {!r}, 0, 0, 0); "
          "sys.exit(subprocess.run(sys.argv[1:]).returncode)")
# Elsewhere the kernel takes the name from the started file, so it has to be a program of its own.
LAUNCHER = r"""
#include <errno.h>
#include <sys/wait.h>
#include <unistd.h>

int main(int argc, char **argv) {
    int status;
    pid_t child;
    if (argc < 2) return 2;
    child = fork();
    if (child < 0) return 127;
    if (child == 0) {
        execvp(argv[1], argv + 1);
        _exit(127);
    }
    while (waitpid(child, &status, 0) < 0)
        if (errno != EINTR) return 127;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
}
"""


def unwritable():
    """A new file descriptor on which every write fails; the caller closes it."""
    if os.path.exists("/dev/full"):
        return os.open("/dev/full", os.O_WRONLY)
    read_end, write_end = os.pipe()
    os.close(read_end)
    return write_end


def under_name(name):
    """Command prefix: what follows runs as the child of a process with this name (bytes). Linux only."""
    return [sys.executable, "-I", "-c", RENAME.format(name)]


def compiled_agy(folder):
    """The same for the name agy without prctl (macOS): a small C launcher, built once below `folder`."""
    where = os.path.join(folder, "as-agy")  # its own folder: a test may have a stand-in command `agy` elsewhere
    program = os.path.join(where, "agy")
    if not os.path.exists(program):
        os.makedirs(where, exist_ok=True)
        with open(program + ".c", "w", encoding="utf-8") as f:
            f.write(LAUNCHER)
        subprocess.run(["cc", "-o", program, program + ".c"], check=True, timeout=60)
    return [program]


def has_agy(folder):
    """Whether under_agy works here. An install runs these tests too, and a Mac may have a Python but no C compiler: without
    developer tools `cc` would only open Apple's window that asks to install them, so it isn't started then."""
    if sys.platform == "linux":
        return True
    try:
        subprocess.run(["xcode-select", "-p"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        compiled_agy(folder)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"no process called agy: {error}")
        return False
    return True


def under_agy(folder):
    """Command prefix: what follows runs as the child of a process named agy."""
    return under_name(b"agy") if sys.platform == "linux" else compiled_agy(folder)
