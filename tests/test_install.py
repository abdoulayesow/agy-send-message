"""Install script test with a stand-in `agy` and a temporary home folder. Run: python3 -I tests/test_install.py (a few seconds).
Needs all agy sessions that use the plugin closed (the script looks at running processes)."""
import json, os, re, shutil, subprocess, sys, tempfile, time
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path += [HERE, os.path.join(HERE, "edge")]
from install_systems import UNREADABLE, mac_checks, unreadable_checks  # noqa: E402
from portable import under_agy, under_name  # noqa: E402

REPO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
tmp = tempfile.mkdtemp(prefix="agy-install-test-")
home, code = os.path.join(tmp, "home"), os.path.join(tmp, "code")
settings = os.path.join(home, ".gemini/antigravity-cli/settings.json")
failed = 0

PLUGINS = os.path.join(home, ".gemini/config/plugins")
INSTALLED = os.path.join(PLUGINS, "agy-send-message")
stages = os.path.join(tmp, "stage dir")  # TMPDIR with a space: where the installer puts its staged copy

# It leaves out subfolders with code: the installer must not depend on what agy copies.
AGY = """#!/bin/sh
[ "$2" = list ] && [ -e "$HOME/list-fails" ] && exit 1
[ "$2" = list ] && { [ -e "$HOME/installed" ] && echo "- agy-send-message (enabled, 0)"; exit 0; }
P="$HOME/.gemini/config/plugins"
[ "$2" = install ] && { echo x >> "$HOME/agy-installs"; touch "$HOME/installed"; mkdir -p "$P"; rm -rf "$P/agy-send-message"
  cp -R "$3" "$P/"; rm -rf "$P/agy-send-message/msgcode"*; }
[ "$2" = uninstall ] && { cp "$HOME/.gemini/antigravity-cli/settings.json" "$HOME/at-uninstall"
  rm -f "$HOME/installed"; rm -rf "$P/agy-send-message"; }
exit 0
"""


def install(*args, path=()):
    env = dict(os.environ, HOME=home, TMPDIR=stages,
               PATH=":".join([*path, os.path.join(tmp, "bin"), os.environ["PATH"]]))
    p = subprocess.run(["sh", os.path.join(code, "scripts/install.sh"), *args], env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=30)
    return p.returncode, p.stdout + p.stderr


def allow():
    try:
        with open(settings) as f:
            return json.load(f)["permissions"]["allow"]
    except FileNotFoundError:
        return []


def script(name, body):
    """A stand-in program in the temporary folder."""
    path = os.path.join(tmp, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("#!/bin/sh\n" + body + "\n")
    os.chmod(path, 0o755)
    return path


def commands():
    """Every place the installed plugin and agy's allow list name the interpreter."""
    with open(os.path.join(INSTALLED, "mcp_config.json")) as f:
        mcp = json.load(f)["mcpServers"]["messages"]["command"]
    with open(os.path.join(INSTALLED, "hooks.json")) as f:
        hooks = [h["command"] for events in json.load(f).values() for entries in events.values()
                 for e in entries for h in e.get("hooks", [e])]
    listeners = [e for e in allow() if e.startswith("command(") and e.endswith(" wait)")]
    # The installed guard, run by this test's Python (as if agy found another one): its reason ends with the command.
    call = json.dumps({"toolCall": {"args": {"CommandLine": "python3 agy_send_message.py"}}})
    p = subprocess.run([sys.executable, "-I", os.path.join(INSTALLED, "agy_send_message.py"), "guard"], input=call,
                       env=dict(os.environ, HOME=home), capture_output=True, text=True, timeout=10)
    wait = json.loads(p.stdout or '{"reason": ""}')["reason"].split("nothing added: ")[-1] or p.stderr
    return mcp, hooks, listeners, wait


def all_name(python):
    mcp, hooks, listeners, wait = commands()
    target = os.path.realpath(os.path.join(INSTALLED, "agy_send_message.py"))
    return (mcp == python and len(hooks) == 4 and all(h.startswith(python + " -I ./agy_send_message.py ") for h in hooks)
            and wait == f"{python} -I {target} wait" and listeners == [f"command({wait})"])


def installed_version(text):
    with open(os.path.join(INSTALLED, "plugin.json"), "w") as f:
        json.dump({"name": "agy-send-message", "version": text}, f)


def installed_files():
    return {os.path.join(where, name): open(os.path.join(where, name), "rb").read()
            for where, _, names in os.walk(INSTALLED) for name in names if not name.endswith(".pyc")}


def open_session(program=(sys.executable, "-c", "import time; time.sleep(30)", "/x/agy_send_message.py", "mcp")):
    process = subprocess.Popen(program)
    time.sleep(.5)
    return process


def close(process):
    process.kill()
    process.wait()


def uninstall(path=()):
    env = dict(os.environ, HOME=home, PATH=":".join([*path, os.path.join(tmp, "bin"), os.environ["PATH"]]))
    p = subprocess.run(["sh", os.path.join(code, "scripts/uninstall.sh")], env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, text=True, timeout=30)
    return p.returncode, p.stdout + p.stderr


def configure(**values):
    """Change constants of the copied installer (only the copy: a real install has no such switch)."""
    with open(os.path.join(REPO, "scripts/deploy.py")) as f:
        text = f.read()
    for name, value in values.items():
        text, found = re.subn(rf"^{name} = .*$", lambda _: f"{name} = {value!r}", text, flags=re.M)
        if found != 1:
            raise SystemExit(f"can't set {name} in deploy.py")
    with open(os.path.join(code, "scripts/deploy.py"), "w") as f:
        f.write(text)


def system_python(path):
    """Point the copied installer at another "/usr/bin/python3" (and, on a Mac, at no other system Python)."""
    configure(SYSTEM=path, MAC_PYTHONS=(path,))


def refused(deploy, **kw):
    try:
        deploy.pick(**kw)
    except SystemExit as e:
        return str(e)
    return ""


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  ({detail})"))


try:
    for sub in ("plugin", "scripts"):
        shutil.copytree(os.path.join(REPO, sub), os.path.join(code, sub))
    with open(os.path.join(code, "plugin/agy-send-message/msgcode/processes.py"), "a") as f:
        f.write(UNREADABLE)
    configure(MAC_SINCE="0.0.0")  # on a Mac too: the checks up to the macOS ones are about the other rules
    script_path = os.path.join(code, "scripts/uninstall.sh")  # the real message folder doesn't depend on HOME
    with open(script_path) as f:
        text = f.read()
    messages = os.path.join(tmp, "messages")
    if text.count('"/tmp/agy-send-message-$(id -u)"') != 1:
        raise SystemExit("can't redirect the message folder in uninstall.sh")
    with open(script_path, "w") as f:
        f.write(text.replace('"/tmp/agy-send-message-$(id -u)"', f'"{messages}"'))
    script_path = os.path.join(code, "scripts/install.sh")
    with open(script_path) as f:
        text = f.read()
    with open(script_path, "w") as f:
        f.write(text.replace("/tmp/agy-mail-", os.path.join(tmp, "agy-mail-")))
    os.makedirs(os.path.join(code, "tests"))
    open(os.path.join(code, "tests/test_edge.py"), "w").close()  # the real self-test has its own run
    os.makedirs(home)
    os.makedirs(os.path.join(tmp, "bin"))
    with open(os.path.join(tmp, "bin/agy"), "w") as f:
        f.write(AGY)
    os.chmod(os.path.join(tmp, "bin/agy"), 0o755)

    os.makedirs(stages)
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
    # Open sessions: allowed only if the installed version understands this one.
    rc, out = install("--allow-tools")
    data["permissions"]["allow"] = [e.replace("/python3", "/old-python3") for e in allow()]
    with open(settings, "w") as f:
        json.dump(data, f)
    os.makedirs(os.path.join(home, ".config/agy-send-message"))
    for name in ("key", "settings.json", "seen-x.json"):
        with open(os.path.join(home, ".config/agy-send-message", name), "w") as f:
            f.write(name)
    busy, got = open_session(), []
    for old_version in ("0.7.2", "99.0.0", "?"):
        installed_version(old_version)
        before = installed_files(), allow()
        rc, out = install()
        got.append(rc == 1 and f"process {busy.pid}" in out and before == (installed_files(), allow()))
    installed_version("0.8.0")
    os.remove(os.path.join(home, "installed"))
    rc, out = install()
    got.append(rc == 1 and not os.path.exists(os.path.join(home, "installed")))
    check("sessions open, installed version older than 0.8.0, newer, unreadable or not listed: refused, nothing changed", all(got), got)
    open(os.path.join(home, "installed"), "w").close()
    open(os.path.join(home, "list-fails"), "w").close()
    before = installed_files(), allow()
    rc, out = install()
    os.remove(os.path.join(home, "list-fails"))
    check("agy can't list its plugins: stops, nothing changed", rc == 1 and "plugin list" in out
          and before == (installed_files(), allow()), out)
    installs = os.path.getsize(os.path.join(home, "agy-installs"))
    rc, out = install()
    close(busy)
    check("sessions open: agy never replaces the folder itself", installs == os.path.getsize(os.path.join(home, "agy-installs")))
    listeners = [e for e in allow() if e.endswith(" wait)")]
    check("sessions open, 0.8.0 installed: upgraded, names them, both listener entries allowed", rc == 0
          and f"until you restart them:\n  process {busy.pid}" in out and len(listeners) == 2 and "old-python3" in str(listeners)
          and commands()[3].endswith(" wait"), f"{out} {listeners}")
    rc, out = install()
    check("next install without sessions: only the current listener entry, key and lists kept", rc == 0
          and [e for e in allow() if e.endswith(" wait)")] == [f"command({commands()[3]})"] and "command(ls)" in allow()
          and sorted(os.listdir(os.path.join(home, ".config/agy-send-message"))) == ["key", "seen-x.json", "settings.json"], allow())
    installed_version("0.7.2")
    # Started by a process whose name isn't valid text, in a folder whose name holds a line break.
    odd = os.path.join(tmp, "odd\n  all closed")
    os.mkdir(odd)
    start = ("import subprocess, sys; "
             "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(8)', '/x/agy_send_message.py', 'mcp']); "
             "print(p.pid, flush=True); p.wait()")
    cases = [(b"agy", under_agy(tmp), "odd\\n  all closed (process")]
    if sys.platform == "linux":  # only there can a process take a name that isn't text
        cases.insert(0, (b"caf\xc3", under_name(b"caf\xc3"), "process {}"))
    for name, prefix, want in cases:
        parent = subprocess.Popen([*prefix, sys.executable, "-c", start], cwd=odd, stdout=subprocess.PIPE, text=True)
        pid = parent.stdout.readline().strip()
        time.sleep(.3)
        rc, out = install()
        os.kill(int(pid), 9)
        parent.wait()
        check(f"in use, started by {name!r}: refused, one line per session", rc == 1 and want.format(pid) in out
              and "\n  all closed" not in out, out)
    self_test = os.path.join(code, "tests/test_edge.py")
    with open(self_test, "w") as f:  # a session starts during the self-test
        f.write("import subprocess, sys, time\np = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(4)', "
                "'/x/agy_send_message.py', 'mcp'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\ntime.sleep(.5)\n")
    before = installed_files()
    rc, out = install()
    check("a session started during the self-test counts", rc == 1 and "self-test" in out and before == installed_files(), out)
    open(self_test, "w").close()
    time.sleep(4)
    rc, out = install()
    check("sessions closed: any version is replaced", rc == 0 and commands()[3].endswith(" wait"), out)

    shutil.rmtree(INSTALLED)
    rc, out = install()
    check("listed but the folder is gone: installed again", rc == 0 and commands()[3].endswith(" wait"), out)

    unreadable_checks(sys.modules[__name__])
    os.makedirs(messages)
    busy = open_session()
    before = installed_files(), allow()
    rc, out = uninstall()
    close(busy)
    check("uninstall with sessions open: refused, nothing changed", rc == 1 and f"process {busy.pid}" in out
          and before == (installed_files(), allow()) and os.path.isdir(messages), out)
    rc, out = uninstall()
    config = os.path.join(home, ".config/agy-send-message")
    check("uninstall: everything gone except the user's settings", rc == 0 and allow() == ["command(ls)"]
          and not os.path.exists(INSTALLED) and not os.path.exists(messages) and os.listdir(config) == ["settings.json"]
          and "Kept your settings" in out, out)
    with open(os.path.join(home, "at-uninstall")) as f:
        check("uninstall: the allow entries go before the plugin", json.load(f)["permissions"]["allow"] == ["command(ls)"])
    os.remove(os.path.join(config, "settings.json"))
    rc, out = uninstall()
    check("uninstall again: nothing left, no error", rc == 0 and not os.path.exists(config) and "nothing to uninstall" in out, out)
    # One Python for the installer and agy.
    sys.path.insert(0, os.path.join(REPO, "scripts"))
    import deploy
    deploy.MACOS = False  # these are about the choice on Linux; test_deploy.py has the one on macOS
    real = os.path.realpath(sys.executable)
    os.makedirs(os.path.join(tmp, "system"))
    system = os.path.join(tmp, "system/python3")
    os.symlink(real, system)
    shim = os.path.dirname(script("shims/python3", f'exec "{real}" "$@"'))
    old = script("old/python3", "exit 1")
    broken = script("broken/python3", "exit 127")
    got = deploy.pick(system=system, path=shim)
    check("system Python wins and stays unresolved", got == system, got)
    got = [deploy.pick(system=x, path=shim) for x in (old, broken, os.path.join(tmp, "none"))]
    check("system Python too old, broken or missing: the real one behind a pyenv-like shim", got == [real] * 3, got)
    got = [refused(deploy, system=old, path=os.path.dirname(x)) for x in (old, broken)] + \
        [refused(deploy, system=old, path=os.path.join(tmp, "none"))]
    check("neither usable: stops and says what is needed", all("3.8" in x for x in got), got)
    got = [refused(deploy, system=old, path=os.path.dirname(script(f"odd{i}/python3", f"echo '{x}'")))
           for i, x in enumerate(("/a b/python3", "/a$(id)/python3", "/opt/pypy/bin/pypy3"))]
    check("interpreter that the listener command can't name plainly is refused", all("interpreter" in x for x in got), got)

    system_python(system)
    rc, out = install("--allow-tools")
    check("installer and agy on different Pythons: same command in mcp config, hooks, permissions and listener",
          rc == 0 and all_name(system), f"{out} {commands()}")
    check("staged copy is cleaned up, source files keep plain python3", os.listdir(stages) == []
          and all("python3 -I" in open(os.path.join(code, "plugin/agy-send-message", x)).read() for x in ["hooks.json"])
          and '"python3"' in open(os.path.join(code, "plugin/agy-send-message/mcp_config.json")).read(), os.listdir(stages))
    system_python(old)
    rc, out = install(path=[shim])
    check("no usable system Python: everything names the real one behind python3", rc == 0 and all_name(real),
          f"{out} {commands()}")
    before, entries = commands(), allow()
    rc, out = install(path=[os.path.dirname(old)])
    check("no usable Python at all: stops, keeps the installed plugin", rc == 1 and "3.8" in out
          and commands() == before and allow() == entries, out)
    shutil.copy(os.path.join(REPO, "scripts/deploy.py"), os.path.join(code, "scripts/deploy.py"))
    rc, out = install("--maybe")
    check("unknown option refused", rc == 2 and "usage" in out, out)
    rc, out = uninstall()
    mac_checks(sys.modules[__name__])
finally:
    shutil.rmtree(tmp)
print("FAILED" if failed else "all passed")
sys.exit(bool(failed))
