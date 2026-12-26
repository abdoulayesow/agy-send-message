"""Upgrade test: the installed plugin is replaced while agy may start its guard or listener at any moment.
Temporary folders only; agy sessions may be open. Run: python3 -I tests/test_deploy.py (about half a minute)"""
import json, os, shutil, subprocess, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SCRIPTS = os.path.join(REPO, "scripts")
PLUGIN = os.path.join(REPO, "plugin", "agy-send-message")
PYTHON = os.path.realpath(sys.executable)
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
import deploy  # noqa: E402

tmp = tempfile.mkdtemp(prefix="agy-deploy-test-")
tempfile.tempdir = tmp  # staged copies, too
deploy.MACOS = False  # each system's rules are checked by name, on any system
failed = 0

# 0.8.0 was one file without a package.
ONE_FILE = '''import json, os, sys
WAIT = f"{os.path.realpath(sys.executable)} -I {os.path.realpath(__file__)} wait"
if sys.argv[1] == "guard":
    command = json.load(sys.stdin)["toolCall"]["args"]["CommandLine"]
    if "agy_send_message" in command and command != WAIT:
        print(json.dumps({"decision": "deny", "reason": "(0.8.0 0.8.0)"}))
'''

# Runs `switch` and stops it at the given operation: with an error (disk full), or at once (killed, half a file written).
STOP_AT = '''import os, shutil, sys
sys.dont_write_bytecode = True
scripts, staged, installed, at, kind = sys.argv[1:]
sys.path.insert(0, scripts)
import deploy
count = 0
def stopping(real):
    def run(*args, **kw):
        global count
        count += 1
        if count == int(at):
            if real is write_new:
                with open(args[1] + deploy.NEW, "wb") as f:
                    f.write(b"import jso")
            if kind == "killed":
                os._exit(9)
            raise OSError(28, "No space left on device")
        return real(*args, **kw)
    return run
write_new, deploy.check_guard = deploy.write_new, lambda staged: None
deploy.write_new = stopping(write_new)
for module, name in ((os, "replace"), (os, "sync"), (os, "remove"), (os, "utime")):
    setattr(module, name, stopping(getattr(module, name)))
deploy.switch(staged, installed, sessions_open=True)
'''


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  ({detail})"), flush=True)


def variant(version):
    """A staged copy of a plugin whose version is visible in two of its modules: the guard's reason names both."""
    source = os.path.join(tmp, "source-" + version, "agy-send-message")
    shutil.copytree(PLUGIN, source, ignore=shutil.ignore_patterns("__pycache__"))
    current = '.'.join(map(str, deploy.version(PLUGIN)))
    deploy.rewrite(os.path.join(source, "msgcode", "base.py"), f'VERSION = "{current}"', f'VERSION = "{version}"')
    deploy.rewrite(os.path.join(source, "msgcode", "guard.py"), "from .base import ", "from .base import VERSION, ")
    deploy.rewrite(os.path.join(source, "msgcode", "guard.py"), '"nothing added: " + ',
                   f'"nothing added: " + f"({{VERSION}} {version})" + ')
    deploy.rewrite(os.path.join(source, "plugin.json"), f'"version": "{current}"', f'"version": "{version}"')
    return deploy.stage(PYTHON, source)


def one_file(folder):
    os.makedirs(folder)
    with open(os.path.join(folder, "agy_send_message.py"), "w") as f:
        f.write(ONE_FILE)
    with open(os.path.join(folder, "plugin.json"), "w") as f:
        json.dump({"name": "agy-send-message", "version": "0.8.0"}, f)
    for name in ("hooks.json", "mcp_config.json"):  # as in 0.8.0: they name plain python3
        shutil.copy(os.path.join(PLUGIN, name), folder)


def run(folder, name, stdin=""):
    # The entry by its bare name: install.sh would take it for a session otherwise.
    env = {k: v for k, v in os.environ.items() if k != "ANTIGRAVITY_CONVERSATION_ID"}
    return subprocess.run([PYTHON, "-I", "agy_send_message.py", name], cwd=folder, env=env, input=stdin,
                          capture_output=True, text=True, timeout=30)


def guard(folder, addition=""):
    command = f"{PYTHON} -I {os.path.realpath(folder)}/agy_send_message.py wait{addition}"
    p = run(folder, "guard", json.dumps({"toolCall": {"args": {"CommandLine": command}}}))
    return p.stdout + p.stderr


def whole(answer, *versions):
    """The guard denied, and all its code came from one of these versions."""
    return '"deny"' in answer and "damaged" not in answer and any(f"({v} {v})" in answer for v in versions)


def complete(folder, version):
    left = [path for path in deploy.files_in(folder) if path.endswith(deploy.NEW)]
    return whole(guard(folder, " > x"), version) and guard(folder) == "" and not left \
        and '.'.join(map(str, deploy.version(folder) or ())) == version


def stand_in(path, body):
    """A program in the temporary folder."""
    path = os.path.join(tmp, "mac", path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, 0o755)
    return path


def picked(pythons, path, system="/none"):
    """What `pick` writes in on macOS, or why it refuses."""
    deploy.MACOS, deploy.MAC_PYTHONS = True, tuple(pythons)
    try:
        return deploy.pick(system=system, path=path)
    except SystemExit as e:
        return str(e)
    finally:
        deploy.MACOS = False


def mac_choice():
    runs = f'exec "{PYTHON}" "$@"'
    clt, brew, local = (stand_in(f"{d}/python3", runs) for d in ("clt", "brew", "local"))
    shim = os.path.dirname(stand_in("shim/python3", runs))
    got = []
    for gone in (None, clt, brew, local):
        if gone:
            os.remove(gone)
        got.append(picked((clt, brew, local), shim))
    check("macOS: command line tools, then Homebrew's links, then python3 on PATH", got == [clt, brew, local, PYTHON], got)
    keg = stand_in("python@3.13/python3", runs)
    os.symlink(keg, brew)
    got = [picked((keg, brew), shim), picked((), os.path.dirname(stand_in("odd/python3", f"echo '{keg}'")))]
    check("macOS: a path with @ is passed over, a link to it is written in unresolved", got[0] == brew
          and "interpreter" in got[1] and "brew link" in got[1], got)

    ran = os.path.join(tmp, "mac", "stub-ran")
    stub = stand_in("usr/python3", f'echo x >> "{ran}"; {runs}')
    other = os.path.join(tmp, "mac", "python3")
    os.symlink(stub, other)  # the same file under another name
    tools = stand_in("tools/xcode-select", "exit 2")
    before = os.environ["PATH"]
    os.environ["PATH"] = os.path.dirname(tools) + ":" + before
    try:
        got = picked((other,), os.path.dirname(stub), system=stub)
        check("macOS without developer tools: /usr/bin/python3 is never run", "3.8" in got and not os.path.exists(ran), got)
        stand_in("tools/xcode-select", "exit 0")
        got = picked((), os.path.dirname(stub), system=stub)
        check("macOS with developer tools: /usr/bin/python3 is asked, the real Python written in", got == PYTHON
              and os.path.exists(ran), got)
        got = picked((), os.path.dirname(stand_in("own/python3", f"echo '{stub}'")), system=stub)
        itself = os.path.join(tmp, "mac", "itself", "python3")
        stand_in("itself/python3", f"echo '{itself}'")
        got = got, picked((), os.path.dirname(itself), system=itself)
        check("macOS: /usr/bin/python3 itself is never written in", got[0] == PYTHON and "needs Python 3.8+" in got[1], got)
        got = picked((), os.path.dirname(stand_in("old/python3", "exit 1")), system=stub)
        check("macOS with developer tools: a broken python3 on PATH doesn't hide the one of the tools", got == PYTHON, got)
        os.environ["PATH"] = os.path.join(tmp, "nothing here")
        os.remove(ran)
        got = deploy.opens_apples_window(stub, stub)
        check("macOS without xcode-select: /usr/bin/python3 is not trusted", got is True and not os.path.exists(ran), got)
    finally:
        os.environ["PATH"] = before
    with open(os.path.join(SCRIPTS, "find-python.sh")) as f:
        text = f.read()
    listed = text[text.index("for py in"):]
    places = [listed.find(python) for python in deploy.MAC_PYTHONS]
    check("macOS: find-python.sh tries the same Pythons in the same order", -1 not in places and places == sorted(places), places)


def stop_everywhere(case):
    """Stop the upgrade at its 1st, 2nd, ... operation until it runs through; what went wrong, and how many stops."""
    start, prepare, new, kind = case
    wrong, at = [], 0
    while True:
        at += 1
        folder = os.path.join(tmp, f"{start}-{kind}-{at}", "agy-send-message")
        prepare(folder)
        p = subprocess.run([PYTHON, "-I", "-c", STOP_AT, SCRIPTS, new, folder, str(at), kind], capture_output=True, text=True)
        if p.returncode == 0:
            return wrong, at - 1
        denied, allowed = guard(folder, " > x"), guard(folder)
        if not whole(denied, start, "9.0.2") or allowed:
            wrong.append(f"{start} {kind} at {at}: {denied} {allowed}")
        deploy.switch(new, folder)
        if not complete(folder, "9.0.2"):
            wrong.append(f"{start} {kind} at {at}: not completed by the next run")
        shutil.rmtree(folder)


try:
    first, second = variant("9.0.1"), variant("9.0.2")

    def package_version(folder):
        one_file(folder)
        deploy.switch(first, folder)

    cases = [(start, prepare, second, kind) for start, prepare in (("0.8.0", one_file), ("9.0.1", package_version))
             for kind in ("killed", "error")]
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(stop_everywhere, cases))
    check("upgrade stopped at any operation: guard complete and working, the next run finishes",
          all(not wrong and stops > 8 for wrong, stops in results), results)

    folder = os.path.join(tmp, "busy", "agy-send-message")
    package_version(folder)
    done, odd, runs = threading.Event(), [], []

    def keep_starting():
        while not done.is_set():
            denied, listener = guard(folder, " > x"), run(folder, "wait")
            runs.append(1)
            if not whole(denied, "9.0.1", "9.0.2") or "damaged" in listener.stdout + listener.stderr:
                odd.append(denied + listener.stdout + listener.stderr)

    real_check, deploy.check_guard = deploy.check_guard, lambda staged: None
    threads = [threading.Thread(target=keep_starting) for _ in range(4)]
    for t in threads:
        t.start()
    try:
        i, end = 0, time.monotonic() + 60
        while i < 200 or (len(runs) < 50 and time.monotonic() < end):  # however fast this computer starts processes
            deploy.switch(first if i % 2 else second, folder)
            i += 1
    finally:
        done.set()
        for t in threads:
            t.join()
    deploy.check_guard = real_check
    check("guard and listener started during 200 upgrades: always one whole version", not odd and len(runs) >= 20,
          f"{len(runs)} {odd[:3]}")

    both = []
    for _ in range(10):
        ps = [subprocess.Popen([PYTHON, "-I", os.path.join(SCRIPTS, "deploy.py"), "switch", staged],
                               env=dict(os.environ, HOME=os.path.join(tmp, "home")), stderr=subprocess.DEVNULL)
              for staged in (first, second)]
        home_copy = os.path.join(tmp, "home", ".gemini/config/plugins/agy-send-message")
        both.append([p.wait(60) for p in ps])
        both[-1].append(os.path.isdir(home_copy))
        os.makedirs(home_copy, exist_ok=True)  # the first round has nothing installed: both must refuse
    check("two installers at once: one whole version; nothing installed: refused", both[0] == [1, 1, False]
          and all(x == [0, 0, True] for x in both[1:]) and (complete(home_copy, "9.0.1") or complete(home_copy, "9.0.2")), both)

    deploy.switch(second, folder)
    before = {path: os.stat(os.path.join(folder, path)).st_mtime_ns for path in deploy.files_in(folder)}
    deploy.switch(second, folder)
    check("same version again: nothing rewritten", before == {path: os.stat(os.path.join(folder, path)).st_mtime_ns
                                                               for path in deploy.files_in(folder)})
    package = deploy.package_in_use(folder)
    os.truncate(os.path.join(folder, package, "files.py"), 300)
    os.remove(os.path.join(folder, "hooks.json"))
    broken = guard(folder, " > x")
    deploy.switch(second, folder)
    check("same version again: repairs damaged and missing files", "damaged" in broken and complete(folder, "9.0.2")
          and os.path.exists(os.path.join(folder, "hooks.json")), broken)

    deploy.switch(first, folder)
    names = sorted(name for name in os.listdir(folder) if name.startswith("msgcode"))
    for name in names:
        os.utime(os.path.join(folder, name), (time.time() - 600,) * 2)
    deploy.switch(first, folder)
    later = [name for name in os.listdir(folder) if name.startswith("msgcode")]
    check("the previous package stays for processes that are just starting, a later install deletes it", len(names) == 2
          and package in names and len(later) == 1 and package not in later and complete(folder, "9.0.1"), f"{names} {later}")

    bad = os.path.join(tmp, "bad", "agy-send-message")
    shutil.copytree(second, bad)
    with open(os.path.join(bad, package, "app.py"), "w") as f:
        f.write("1 / 0\n")
    try:
        deploy.switch(bad, folder)
        refused = ""
    except SystemExit as e:
        refused = str(e)
    check("a new version that doesn't work here is not installed", "doesn't work here" in refused and complete(folder, "9.0.1"), refused)

    link = os.path.join(tmp, "link")
    os.symlink(folder, link)
    try:
        deploy.switch(second, link)
        refused = ""
    except SystemExit as e:
        refused = str(e)
    check("plugin folder is a link: refused, its target unchanged", "is a link" in refused and complete(folder, "9.0.1"), refused)

    many = os.path.join(tmp, "many", "agy-send-message")
    one_file(many)
    since, got = deploy.SAME_FORMAT_SINCE, []
    for staged in (first, second):
        deploy.switch(staged, many, sessions_open=True)
        deploy.SAME_FORMAT_SINCE = "9.0.0"
        got.append(deploy.keeps_sessions(second, many))
        deploy.SAME_FORMAT_SINCE = since
        got.append(deploy.keeps_sessions(second, many))
    deploy.switch(second, many)
    deploy.SAME_FORMAT_SINCE = "9.0.0"
    got.append(deploy.keeps_sessions(second, many))
    deploy.SAME_FORMAT_SINCE = since
    check("the oldest session still open counts, until an install without sessions", got == [False, True, False, True, True], got)
    with open(os.path.join(many, "plugin.json"), "w") as f:
        json.dump({"version": "9.0.1"}, f)
    check("an upgrade that stopped before plugin.json is not mistaken for the older version", not deploy.keeps_sessions(first, many))

    one_file(os.path.join(tmp, "versions"))
    folder = os.path.join(tmp, "versions")
    plugin_json, got = os.path.join(folder, "plugin.json"), {}
    for text in ("0.7.2", "0.8.0", "9.0.1", "9.0.2", "10.0.0", "0.8", "", 5, None):
        with open(plugin_json, "w") as f:
            f.write("{cut" if text is None else json.dumps({"version": text}))
        got[text] = deploy.keeps_sessions(second, folder)
    check("sessions may stay open only from 0.8.0 on and not for a downgrade",
          [k for k, v in got.items() if v] == ["0.8.0", "9.0.1", "9.0.2"], got)

    got = {}
    for mac in (False, True):
        deploy.MACOS = mac
        for text in ("0.8.0", "0.9.0", "0.10.0", "9.0.1"):
            with open(plugin_json, "w") as f:
                json.dump({"version": text}, f)
            got[mac, text] = deploy.keeps_sessions(second, folder)
    deploy.MACOS = False
    check("on macOS sessions may stay open only from 0.10.0 on, on Linux from 0.8.0 as before",
          [k for k, v in got.items() if not v] == [(True, "0.8.0"), (True, "0.9.0")], got)
    mac_choice()
finally:
    shutil.rmtree(tmp)
print("FAILED" if failed else "all passed")
sys.exit(bool(failed))
