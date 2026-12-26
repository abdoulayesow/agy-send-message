"""Part of test_install.py: how install.sh and uninstall.sh treat other systems and processes that can't be read.
`t` is that test's module, with its temporary folders and helpers."""
import os, pty, subprocess, sys

# Appended to the copied plugin: the process named in the environment can't be read, as protected ones on macOS.
UNREADABLE = """
import os
_arguments = arguments


def arguments(pid):
    if str(pid) == os.environ.get("TEST_UNREADABLE"):
        raise PermissionError(13, "not permitted")
    return _arguments(pid)
"""


def unreadable_checks(t):
    t.installed_version("0.7.2")
    for program, name, stops in (((sys.executable, "-c", "import time; time.sleep(30)"), "a Python", True),
                                 (("sleep", "30"), "another program's", False)):
        process = t.open_session(program)
        os.environ["TEST_UNREADABLE"] = str(process.pid)
        before = t.installed_files(), t.allow()
        results = [t.install()] + ([t.uninstall()] if stops else [])
        del os.environ["TEST_UNREADABLE"]
        t.close(process)
        if stops:
            ok = all(rc == 1 and f"process {process.pid} (can't be read" in out for rc, out in results) \
                and before == (t.installed_files(), t.allow())
        else:
            ok = results[0][0] == 0
        t.check(f"{name} process that can't be read: {'install and uninstall stop' if stops else 'no obstacle'}", ok, results)


def mac_copy(t):
    """The copied installer as on a Mac, with stand-ins in the temporary folder for its programs and Pythons."""
    real = os.path.realpath(sys.executable)
    mac = os.path.join(t.tmp, "mac")
    pythons = {"/Library/Developer/CommandLineTools/usr/bin/python3": t.script("mac/clt/python3", f'exec "{real}" "$@"'),
               "/opt/homebrew/bin/python3": os.path.join(mac, "brew/python3"),  # not there
               "/usr/local/bin/python3": os.path.join(mac, "local/python3"),
               "/usr/bin/python3": t.script("mac/usr/python3", f'echo x >> "{mac}/stub-ran"; exec "{real}" "$@"')}
    with open(os.path.join(t.REPO, "scripts/find-python.sh")) as f:
        text = f.read()
    for path, stand_in in pythons.items():
        if path not in text:
            raise SystemExit(f"can't redirect {path} in find-python.sh")
        text = text.replace(path, stand_in)
    with open(os.path.join(t.code, "scripts/find-python.sh"), "w") as f:
        f.write(text)
    *ours, stub = pythons.values()
    t.configure(MACOS=True, SYSTEM=stub, MAC_PYTHONS=tuple(ours))
    programs = os.path.dirname(t.script("mac/bin/uname", "echo Darwin"))
    t.script("mac/bin/xcode-select", '[ -e "$HOME/developer-tools" ]')
    return programs, ours[0], stub, os.path.join(mac, "stub-ran")


def answer_no(t, path):
    """What install.sh shows a user who has a terminal and answers no."""
    master, slave = pty.openpty()
    try:
        os.write(master, b"n\n")
        env = dict(os.environ, HOME=t.home, TMPDIR=t.stages, PATH=":".join([*path, os.path.join(t.tmp, "bin"), os.environ["PATH"]]))
        p = subprocess.run(["sh", os.path.join(t.code, "scripts/install.sh")], env=env, stdin=slave, capture_output=True, text=True,
                           timeout=30)
    finally:
        os.close(master)
        os.close(slave)
    return p.returncode, p.stdout + p.stderr


def mac_checks(t):
    real = os.path.realpath(sys.executable)
    programs, clt, stub, stub_ran = mac_copy(t)
    broken = os.path.dirname(t.script("mac/broken/python3", "exit 127"))
    rc, out = t.install("--allow-tools", path=[programs, broken])
    t.check("macOS: installs with the command line tools' Python, whatever python3 is on PATH", rc == 0 and t.all_name(clt)
          and not os.path.exists(stub_ran), out)
    busy = t.open_session()
    t.installed_version("0.9.0")
    before = t.installed_files(), t.allow()
    rc, out = t.install(path=[programs, broken])
    t.check("macOS: sessions of 0.9.0 open: refused, nothing changed", rc == 1 and f"process {busy.pid}" in out
          and before == (t.installed_files(), t.allow()), out)
    t.close(busy)
    rc, out = t.uninstall(path=[programs, broken])
    t.check("macOS: uninstall uses that one Python for every step", rc == 0 and not os.path.exists(t.INSTALLED)
          and t.allow() == ["command(ls)"], out)

    os.remove(clt)
    path = [programs, os.path.dirname(stub)]
    results = [t.install(path=path), t.uninstall(path=path)]
    t.check("macOS without developer tools or another Python: both scripts stop, /usr/bin/python3 never runs",
          all(rc == 1 and "3.8" in out for rc, out in results) and not os.path.exists(stub_ran), results)
    open(os.path.join(t.home, "developer-tools"), "w").close()
    rc, out = t.install("--allow-tools", path=path)
    ok = rc == 0 and os.path.exists(stub_ran) and t.all_name(real)
    t.check("macOS with developer tools only: /usr/bin/python3 helps, the real Python is written in", ok, f"{out} {t.commands()}")
    rc, out = t.uninstall(path=path)
    t.check("macOS with developer tools only: uninstall works", rc == 0 and not os.path.exists(t.INSTALLED), out)
    t.script("mac/clt/python3", f'[ "$2" = -c ] && exec "{real}" -I -c "import sys; sys.version_info = (3, 7, 9); $3"; exit 1')
    results = [t.install(path=path), t.uninstall(path=path), answer_no(t, path), t.uninstall(path=path)]
    t.check("macOS: who is asked about approvals hears that the guard is untested there, with and without a terminal",
            all(rc == 0 for rc, _ in results) and all("no is safer for now" in results[i][1] for i in (0, 2))
            and "Ask the user" in results[0][1] and "Allow? [y/N]" in results[2][1], results)
    results = [t.install("--allow-tools", path=path), t.uninstall(path=path)]
    t.check("macOS: a Python older than 3.8 is passed over", all(rc == 0 for rc, _ in results), results)

    other = os.path.dirname(t.script("other/uname", "echo FreeBSD"))
    results = [t.install(path=[other]), t.uninstall(path=[other])]
    t.check("another system: both scripts refuse and say why", all(rc == 1 and "Linux and macOS" in out for rc, out in results)
          and not os.path.exists(t.INSTALLED), results)
