"""The agy-send-message command: installed, version, update from a local git repository, settings.
Temporary folders only, no network. Needs all agy sessions that use the plugin closed. Run: python3 -I tests/test_cli.py (a few seconds)"""
import json, os, pty, re, shutil, signal, subprocess, sys, tempfile, time
sys.dont_write_bytecode = True
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "edge"))
from portable import under_agy  # noqa: E402

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
tmp = tempfile.mkdtemp(prefix="agy-cli-test-")
home, work, remote = os.path.join(tmp, "home"), os.path.join(tmp, "work"), os.path.join(tmp, "remote.git")
COMMAND = os.path.join(home, ".local/bin/agy-send-message")
PLUGIN = os.path.join(home, ".gemini/config/plugins/agy-send-message")
CONFIG = os.path.join(home, ".config/agy-send-message")
URL = "https://github.com/abdoulayesow/agy-send-message.git"
ENV = dict(os.environ, HOME=home, PATH=f"{tmp}/bin:{home}/.local/bin:{os.environ['PATH']}", TMPDIR=os.path.join(tmp, "stage"),
           GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
AGY = """#!/bin/sh
P="$HOME/.gemini/config/plugins"
[ "$2" = list ] && [ -e "$P/agy-send-message" ] && echo "- agy-send-message (enabled, 0)"
[ "$2" = install ] && mkdir -p "$P" && cp -R "$3" "$P/"
exit 0
"""
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  ({detail})"), flush=True)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, 0o755)


def replace(path, old, new):
    with open(path) as f:
        text = f.read()
    if old not in text:
        raise SystemExit(f"{path}: expected {old!r}")
    write(path, text.replace(old, new))


def git(*args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=work, env=ENV, check=True,
                   capture_output=True, timeout=30)


def release(version, inside=None, self_test=""):
    """Commit and tag a version; `inside`: the version its files really have."""
    plugin = os.path.join(work, "plugin/agy-send-message")
    for sub in ("plugin", "scripts"):
        shutil.rmtree(os.path.join(work, sub), ignore_errors=True)
        shutil.copytree(os.path.join(REPO, sub), os.path.join(work, sub), ignore=shutil.ignore_patterns("__pycache__"))
    with open(os.path.join(plugin, "plugin.json")) as f:
        now = json.load(f)["version"]
    replace(os.path.join(plugin, "plugin.json"), now, inside or version)
    replace(os.path.join(plugin, "msgcode/base.py"), f'VERSION = "{now}"', f'VERSION = "{inside or version}"')
    replace(os.path.join(work, "scripts/cli.py"), URL, remote)
    replace(os.path.join(work, "scripts/install.sh"), "/tmp/agy-mail-", f"{tmp}/agy-mail-")
    write(os.path.join(work, "tests/test_edge.py"), self_test)  # the real self-test has its own run
    git("add", "-A")
    git("commit", "--quiet", "--allow-empty", "-m", version)
    git("tag", "v" + version)
    git("push", "--quiet", "origin", "v" + version)


def run(*args, terminal=False, as_agy=False):
    command = [COMMAND, *args]
    if as_agy:
        command = under_agy(tmp) + command
    master, slave = pty.openpty()
    try:
        p = subprocess.run(command, env=ENV, stdin=slave if terminal else subprocess.DEVNULL, capture_output=True, text=True, timeout=90)
    finally:
        os.close(master)
        os.close(slave)
    return p.returncode, p.stdout + p.stderr


def git_on_mac(xcode_select):
    """Would git open Apple's window: Apple's git on a Mac, another git there, the same path on Linux."""
    tools = os.path.join(tmp, "tools")
    write(os.path.join(tools, "xcode-select"), "#!/bin/sh\n" + xcode_select + "\n")
    code = ("import runpy, sys; cli = runpy.run_path(sys.argv[1]); ask = cli['opens_apples_window']; got = []\n"
            "for system, git in (('darwin', '/usr/bin/git'), ('darwin', '/opt/homebrew/bin/git'), ('linux', '/usr/bin/git')):\n"
            "    sys.platform = system; got.append(ask(git))\nprint(got)")
    p = subprocess.run([sys.executable, "-I", "-c", code, os.path.join(work, "scripts/cli.py")], capture_output=True, text=True,
                       env=dict(ENV, PATH=tools + ":" + ENV["PATH"]), timeout=20)
    return tuple(json.loads(p.stdout.lower())) if p.returncode == 0 else p.stderr


def installed():
    with open(os.path.join(PLUGIN, "plugin.json")) as f:
        return json.load(f)["version"]


def saved():
    with open(os.path.join(CONFIG, "settings.json")) as f:
        return json.load(f)


try:
    os.makedirs(work)
    os.makedirs(ENV["TMPDIR"])
    write(os.path.join(tmp, "bin/agy"), AGY)
    subprocess.run(["git", "init", "--quiet", "--bare", remote], env=ENV, check=True, timeout=30)
    git("init", "--quiet")
    git("remote", "add", "origin", remote)
    release("9.0.1")

    write(COMMAND, "#!/bin/sh\necho mine\n")
    p = subprocess.run(["sh", os.path.join(work, "scripts/install.sh"), "--allow-tools"], env=ENV, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=60)
    if p.returncode == 1 and "sessions are using the plugin" in p.stderr:
        print("NOT RUN: close these first, then run this test again.\n" + p.stderr)
        sys.exit(1)
    check("another program of that name is never overwritten, the plugin is installed", p.returncode == 0 and run()[1] == "mine\n"
          and "is another program" in p.stderr and installed() == "9.0.1", p)
    os.remove(COMMAND)
    p = subprocess.run(["sh", os.path.join(work, "scripts/install.sh")], env=ENV, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=60)
    rc, out = run("version")
    check("installed with the plugin; version", p.returncode == 0 and rc == 0 and out.startswith("agy-send-message 9.0.1\n"), f"{p} {out}")
    got = [run(*args) for args in ((), ("--help",), ("nonsense",), ("settings", "max_hops"))]
    check("usage", [rc for rc, _ in got] == [0, 0, 2, 2] and all("settings NAME VALUE" in out for _, out in got), got)

    check("update on a Mac without developer tools: Apple's git is not run", git_on_mac("exit 2") == (True, False, False)
          and git_on_mac("exit 0") == (False, False, False), (git_on_mac("exit 2"), git_on_mac("exit 0")))
    code = ("import runpy, sys; cli = runpy.run_path(sys.argv[1]); shared = cli['update'].__globals__\n"
            "shared['opens_apples_window'] = lambda git: True; shared['newest_tag'] = lambda: sys.exit('git was run'); cli['update']()")
    p = subprocess.run([sys.executable, "-I", "-c", code, os.path.join(work, "scripts/cli.py")], env=ENV, capture_output=True,
                       text=True, timeout=20)
    check("update: stops before it runs such a git", p.returncode == 1 and "needs git" in p.stderr, p)
    rc, out = run("update")
    check("update: up to date", rc == 0 and "Checking for updates..." in out and "up to date (9.0.1)" in out, out)
    release("9.0.10")
    release("9.0.9")
    git("tag", "v99-test")
    git("push", "--quiet", "origin", "v99-test")
    rc, out = run("update")
    check("update: to the highest version, not the last tag; allow entries kept", rc == 0 and "Current version: 9.0.1\n" in out
          and "Updated from 9.0.1 to 9.0.10." in out and installed() == "9.0.10"
          and run("version")[1].startswith("agy-send-message 9.0.10"), out)
    with open(os.path.join(home, ".gemini/antigravity-cli/settings.json")) as f:
        check("update: approvals stay as they were", len(json.load(f)["permissions"]["allow"]) == 5)
    check("update: nothing left in the temporary folder", os.listdir(ENV["TMPDIR"]) == [], os.listdir(ENV["TMPDIR"]))

    settings_file = os.path.join(home, ".gemini/antigravity-cli/settings.json")
    with open(settings_file) as f:
        agy = json.load(f)
    agy["permissions"]["allow"].pop()
    write(settings_file, json.dumps(agy))
    release("9.0.11")
    rc, out = run("update")
    check("update: shows what the installer wants the user to decide", rc == 0 and "Updated from 9.0.10 to 9.0.11." in out
          and "Ask the user" in out and "git clone" in out, out)

    release("9.1.0", inside="9.0.5")
    rc, out = run("update")
    check("update: tag and content differ: refused", rc == 1 and "doesn't contain version 9.1.0" in out and installed() == "9.0.11", out)
    release("9.2.0", self_test="raise SystemExit('no')")
    rc, out = run("update")
    check("update: self-test of the new version fails: old one stays, reason shown", rc == 1 and "self-test failed" in out
          and "version 9.0.11 is installed" in out and installed() == "9.0.11", out)
    release("9.2.1", self_test="import time; time.sleep(60)")
    p = subprocess.Popen([COMMAND, "update"], env=ENV, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         universal_newlines=True, start_new_session=True,
                         preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))  # ignored in a shell's background job
    for line in p.stdout:
        if "Installing" in line:
            time.sleep(1)
            os.killpg(p.pid, signal.SIGINT)
            break
    out = p.communicate(timeout=30)[0]
    check("update: Ctrl+C: says what is installed, nothing left behind", p.returncode == 1 and "version 9.0.11 is installed" in out
          and "Traceback" not in out and installed() == "9.0.11" and os.listdir(ENV["TMPDIR"]) == [], out)
    os.rename(remote, remote + ".away")
    rc, out = run("update")
    os.rename(remote + ".away", remote)
    check("update: offline", rc == 1 and "can't reach GitHub; nothing was changed" in out and "Traceback" not in out, out)

    rc, out = run("settings", terminal=True)
    check("settings: shows all with their bounds", rc == 0 and out.count("default") == 4 and "0 = never" in out, out)
    rc, out = run("settings", "max_hops", "20", terminal=True)
    rc2, out2 = run("settings", "reminder_minutes", "0", terminal=True)
    check("settings: changed and kept together", rc == rc2 == 0 and "Restart" in out
          and saved() == {"max_hops": 20, "reminder_minutes": 0}, out + out2)
    rc, out = run("settings", "max_hops", "default", terminal=True)
    check("settings: back to the default", rc == 0 and saved() == {"reminder_minutes": 0}, out)
    got = [run("settings", *x, terminal=True) for x in (("max_hops", "31"), ("max_hops", "-1"), ("max_hops", "x"), ("max_hops", "0"),
                                                        ("hops", "5"), ("messages_total", "1e3"))]
    check("settings: wrong names and values refused, file unchanged", all(rc == 1 for rc, _ in got) and "from 2 to 30" in got[0][1]
          and "There are: max_hops" in got[4][1] and saved() == {"reminder_minutes": 0}, got)
    got = [run("settings", "max_hops", "30"), run("settings", "max_hops", "30", terminal=True, as_agy=True),
           run("settings", as_agy=True)]
    check("settings: refused without a terminal and under agy", all(rc == 1 and "not for agents" in out for rc, out in got)
          and saved() == {"reminder_minutes": 0}, got)
    with open(os.path.join(PLUGIN, "agy_send_message.py")) as f:
        package = re.search(r'^PACKAGE = "(\w+)"$', f.read(), re.M).group(1)
    processes = os.path.join(PLUGIN, package, "processes.py")
    with open(processes) as f:
        real = f.read()
    write(processes, real + "\n\ndef process_info(pid):\n    raise PermissionError(13, 'not permitted')\n")
    rc, out = run("settings", "max_hops", "30", terminal=True)
    check("settings: refused when it can't tell whether an agent runs it", rc == 1 and "can't tell" in out and "Traceback" not in out
          and saved() == {"reminder_minutes": 0}, out)
    write(processes, real)
    write(os.path.join(CONFIG, "settings.json"), "{cut")
    rc, out = run("settings", "max_hops", "9", terminal=True)
    check("settings: a damaged file is replaced, and said so", rc == 0 and "was damaged" in out and saved() == {"max_hops": 9}, out)

    shutil.rmtree(PLUGIN)
    got = [run("version"), run("update"), run("settings", terminal=True)]
    check("plugin missing: says what to do, no traceback", all(
        rc == 1 and "install.sh" in out and "Traceback" not in out for rc, out in got), got)
    env = [sys.executable, "-I", os.path.join(work, "scripts/deploy.py"), "remove-command"]
    subprocess.run(env, env=ENV, check=True, timeout=30)
    gone = not os.path.exists(COMMAND)
    write(COMMAND, "#!/bin/sh\necho mine\n")
    subprocess.run(env, env=ENV, check=True, timeout=30)
    check("uninstall removes the command, but not another program", gone and os.path.exists(COMMAND))
finally:
    shutil.rmtree(tmp)
print("FAILED" if failed else "all passed")
sys.exit(bool(failed))
