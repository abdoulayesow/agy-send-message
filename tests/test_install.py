"""Install script test with a stand-in `agy` and a temporary home folder. Run: python3 -I tests/test_install.py (a few seconds).
Needs all agy sessions that use the plugin closed (the script looks at running processes)."""
import json, os, shutil, subprocess, sys, tempfile, time

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
tmp = tempfile.mkdtemp(prefix="agy-install-test-")
home, code = os.path.join(tmp, "home"), os.path.join(tmp, "code")
settings = os.path.join(home, ".gemini/antigravity-cli/settings.json")
failed = 0

AGY = """#!/bin/sh
[ "$2" = list ] && { [ -e "$HOME/installed" ] && echo "- agy-send-message (enabled, 0)"; exit 0; }
[ "$2" = install ] && touch "$HOME/installed"
[ "$2" = uninstall ] && rm -f "$HOME/installed"
exit 0
"""


def install(*args):
    env = dict(os.environ, HOME=home, PATH=os.path.join(tmp, "bin") + ":" + os.environ["PATH"])
    p = subprocess.run(["sh", os.path.join(code, "scripts/install.sh"), *args], env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=30)
    return p.returncode, p.stdout + p.stderr


def allow():
    try:
        with open(settings) as f:
            return json.load(f)["permissions"]["allow"]
    except FileNotFoundError:
        return []


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  ({detail})"))


try:
    for sub in ("plugin", "scripts"):
        shutil.copytree(os.path.join(REPO, sub), os.path.join(code, sub))
    os.makedirs(os.path.join(code, "tests"))
    open(os.path.join(code, "tests/test_edge.py"), "w").close()  # the real self-test has its own run
    os.makedirs(home)
    os.makedirs(os.path.join(tmp, "bin"))
    with open(os.path.join(tmp, "bin/agy"), "w") as f:
        f.write(AGY)
    os.chmod(os.path.join(tmp, "bin/agy"), 0o755)

    rc, out = install()
    if rc == 1 and "sessions are using the plugin" in out:
        print("NOT RUN: close these first, then run this test again.\n" + out)
        sys.exit(1)
    check("first install without a terminal: asks, changes no permission", rc == 0 and "Ask the user" in out and not allow(), out)
    rc, out = install()
    check("upgrade after no answer: stays without permissions", rc == 0 and "agy asks before" in out and not allow(), out)
    rc, out = install("--allow-tools")
    check("--allow-tools: 5 entries", rc == 0 and len(allow()) == 5, out)
    with open(settings) as f:
        data = json.load(f)
    data["permissions"]["allow"] = [e.replace("/python3", "/old-python3") for e in allow()] + ["command(ls)"]
    with open(settings, "w") as f:
        json.dump(data, f)
    rc, out = install()
    check("upgrade: keeps the yes, follows a new Python, leaves other entries", rc == 0 and "without asking" in out
          and len(allow()) == 6 and "command(ls)" in allow() and "old-python3" not in str(allow()), f"{out} {allow()}")
    os.remove(os.path.join(home, "installed"))
    rc, out = install()
    check("again after an upgrade that failed halfway: keeps the yes", rc == 0 and "without asking" in out and len(allow()) == 6, out)
    data["permissions"]["allow"] = [e for e in allow() if "wait" not in e]
    with open(settings, "w") as f:
        json.dump(data, f)
    rc, out = install()
    check("only some entries (older version): asks again, adds nothing", rc == 0 and "Ask the user" in out and len(allow()) == 5, out)
    rc, out = install("--no-allow-tools")
    check("--no-allow-tools: only the plugin's entries removed", rc == 0 and allow() == ["command(ls)"], out)
    busy = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "/x/agy_send_message.py", "mcp"])
    time.sleep(.5)
    rc, out = install()
    busy.kill()
    busy.wait()
    check("plugin in use: refuses and names the process", rc == 1 and f"process {busy.pid}" in out
          and os.path.exists(os.path.join(home, "installed")), out)
    # Started by a process whose name isn't valid text, in a folder whose name holds a line break.
    odd = os.path.join(tmp, "odd\n  all closed")
    os.mkdir(odd)
    start = ("import ctypes, subprocess, sys; ctypes.CDLL(None).prctl(15, {!r}, 0, 0, 0); "
             "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(8)', '/x/agy_send_message.py', 'mcp']); "
             "print(p.pid, flush=True); p.wait()")
    for name, want in ((b"caf\xc3", "process {}"), (b"agy", "odd\\n  all closed (process")):
        parent = subprocess.Popen([sys.executable, "-c", start.format(name)], cwd=odd, stdout=subprocess.PIPE, text=True)
        pid = parent.stdout.readline().strip()
        time.sleep(.3)
        rc, out = install()
        os.kill(int(pid), 9)
        parent.wait()
        check(f"in use, started by {name!r}: refused, one line per session", rc == 1 and want.format(pid) in out
              and "\n  all closed" not in out, out)
    rc, out = install("--maybe")
    check("unknown option refused", rc == 2 and "usage" in out, out)
finally:
    shutil.rmtree(tmp)
print("FAILED" if failed else "all passed")
sys.exit(bool(failed))
