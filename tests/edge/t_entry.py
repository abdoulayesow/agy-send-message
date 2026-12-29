"""The entry file agy starts, as real processes: every subcommand, where it loads code from, and a damaged plugin."""
import ast, glob, json, marshal, os, shutil, subprocess, sys, time

from common import ME, PLUGIN, check, m
from portable import has_agy, under_agy, unwritable

HOME = os.path.join(m.ROOT, "home")
FOLDER = os.path.join(HOME, "plugins", "agy-send-message")
ENTRY = os.path.join(os.path.realpath(FOLDER), "agy_send_message.py")
CODE = os.path.join(FOLDER, "msgcode")
MESSAGES = os.path.join(HOME, "messages")
WAIT = f"{os.path.realpath(sys.executable)} -I {ENTRY} wait"
HOOKS = ("session-start", "turn-start", "stop")


def fresh():
    """A new copy of the plugin whose message folder is private, too."""
    shutil.rmtree(FOLDER, ignore_errors=True)
    shutil.rmtree(CACHES, ignore_errors=True)  # they may be elsewhere, and would outlive the copy
    shutil.copytree(PLUGIN, FOLDER, ignore=shutil.ignore_patterns("__pycache__"))
    path, real = os.path.join(CODE, "base.py"), 'ROOT = f"/tmp/agy-send-message-{os.getuid()}"'
    with open(path) as f:
        text = f.read()
    if text.count(real) != 1:
        raise SystemExit("can't redirect the message folder")
    with open(path, "w") as f:
        f.write(text.replace(real, f"ROOT = {MESSAGES!r}"))


def run(*args, stdin="", entry=ENTRY, cwd="/", as_agy=False, options=(), **env):
    if entry == ENTRY and args and args[0] in ("mcp", "wait"):  # without a folder: install.sh would take it for a session
        entry, cwd = os.path.basename(ENTRY), FOLDER
    cmd = [sys.executable, *options, "-I", entry, *args]
    if as_agy:  # the hooks look for an agy among their parents
        cmd = under_agy(m.ROOT) + cmd
    env = dict({k: v for k, v in os.environ.items() if k != "ANTIGRAVITY_CONVERSATION_ID"}, HOME=HOME, **env)
    return subprocess.run(cmd, input=stdin, cwd=cwd, env=env, capture_output=True, text=True, timeout=20)


def request(command):
    return json.dumps({"conversationId": ME, "toolCall": {"name": "run_command", "args": {"CommandLine": command}}},
                      ensure_ascii=False)


def decision(stdin, **kw):
    p = run("guard", stdin=stdin, **kw)
    if p.returncode:  # agy would run the command
        return f"guard failed: {p.stderr}"
    return json.loads(p.stdout)["decision"] if p.stdout else ""


def server_info(**kw):
    p = run("mcp", stdin='{"jsonrpc": "2.0", "id": 1, "method": "initialize"}\n', **kw)
    return json.loads(p.stdout)["result"] if p.stdout else p.stderr


os.makedirs(os.path.join(HOME, ".config"))
os.makedirs(os.path.join(HOME, ".gemini", "antigravity-cli"))


def cache_folder(*options):
    """Where the Python that runs the entry keeps the package's caches: Apple's keeps them outside the plugin folder."""
    code = "import importlib.util, os, sys; print(os.path.dirname(importlib.util.cache_from_source(sys.argv[1])))"
    source = os.path.join(os.path.realpath(CODE), "__init__.py")
    return subprocess.run([sys.executable, *options, "-I", "-c", code, source], env=dict(os.environ, HOME=HOME),
                          capture_output=True, text=True, timeout=20, check=True).stdout.strip()


CACHES = cache_folder()
fresh()
HAS_AGY = has_agy(m.ROOT)


def check_hooks(name, ok, detail):
    """A check of hooks that look for an agy among their parents."""
    if HAS_AGY:
        check(name, ok, detail)
    else:
        print(f"SKIPPED {name}")


# ---- healthy
info = server_info()
check("entry: the listener command names the entry file, not the package", WAIT in str(info), info)
check("entry: guard allows the listener command and denies additions",
      [decision(request(c)) for c in (WAIT, WAIT + " > f", "ls")] == ["", "deny", ""])

os.makedirs(os.path.join(MESSAGES, "inbox", ME), mode=0o700)
open(os.path.join(MESSAGES, "inbox", ME, f"{time.time() - 300:.6f}-0000000a.json"), "w").close()
os.makedirs(os.path.join(MESSAGES, "agents"), mode=0o700, exist_ok=True)
open(os.path.join(MESSAGES, "agents", f"{ME}.json"), "w").close()  # registered: else the listener doesn't report mail
with open(os.path.join(HOME, ".gemini", "antigravity-cli", "settings.json"), "w") as f:
    json.dump({"permissions": {"allow": [f"command({WAIT})"]}}, f)
event = json.dumps({"conversationId": ME, "invocationNum": 0, "terminationReason": "NO_TOOL_CALL"})
got = [run(hook, stdin=event, as_agy=True).stdout for hook in HOOKS] if HAS_AGY else [""] * 3
check_hooks("entry: the start, turn and stop hooks answer", WAIT in got[0] and "1 message(s)" in got[1] and WAIT in got[2], got)
p = run("wait", ANTIGRAVITY_CONVERSATION_ID=ME)
check("entry: the listener announces a waiting message", "1 new message(s)" in p.stdout and p.returncode == 0, p)
got = [run(*args) for args in ((), ("nonsense",))]
check("entry: no or an unknown subcommand prints the usage", all("session-start" in p.stdout and p.returncode == 0 for p in got), got)

# ---- where the code comes from
link = os.path.join(m.ROOT, "link.py")
os.symlink(ENTRY, link)
check("entry: started through a link, same listener command", WAIT in str(server_info(entry=link)), server_info(entry=link))
planted = os.path.join(m.ROOT, "planted")
os.makedirs(os.path.join(planted, "msgcode"))
for name in ("json.py", "re.py", "msgcode/__init__.py", "msgcode/app.py"):
    with open(os.path.join(planted, name), "w") as f:
        f.write("print('PLANTED')\n")
p = run("guard", stdin=request(WAIT + " > f"), cwd=planted, PYTHONPATH=planted)
check("entry: ignores modules in the current folder and PYTHONPATH", "PLANTED" not in p.stdout + p.stderr
      and json.loads(p.stdout)["decision"] == "deny", p)
for name in ("json.py", "hmac.py"):  # the entry file imports the first, the package the second
    shutil.copy(os.path.join(planted, "json.py"), os.path.join(FOLDER, name))
p = run("guard", stdin=request(WAIT + " > f"))
check("entry: a file in the plugin folder can't replace the standard library", "PLANTED" not in p.stdout + p.stderr, p)

fresh()
other = os.path.join(m.ROOT, "other")  # a Python whose own packages include one called like ours
subprocess.run([sys.executable, "-I", "-m", "venv", "--without-pip", other], check=True, timeout=60)
packages = glob.glob(os.path.join(other, "lib", "python3*", "site-packages"))[0]
shutil.copytree(os.path.join(planted, "msgcode"), os.path.join(packages, "msgcode"))
p = subprocess.run([os.path.join(other, "bin", "python3"), "-I", ENTRY, "guard"], input=request(WAIT + " > f"),
                   capture_output=True, text=True, timeout=20, env=dict(os.environ, HOME=HOME))
check("entry: loads its own package, not an installed one of that name", "PLANTED" not in p.stdout and '"deny"' in p.stdout, p)

# A full disk can leave Python's cache of the compiled code cut short.
MODULES = sorted(name[:-3] for name in os.listdir(os.path.join(PLUGIN, "msgcode")) if name.endswith(".py") and name != "__init__.py")


def saves_caches(*options):
    """Apple's Python doesn't save compiled code by itself, but it uses what is there."""
    code = "import sys; print(sys.dont_write_bytecode)"
    return subprocess.run([sys.executable, *options, "-I", "-c", code], capture_output=True, text=True, timeout=20,
                          check=True).stdout.strip() == "False"


def make_caches(options=()):
    fresh()
    subprocess.run([sys.executable, *options, "-I", "-m", "compileall", "-q", os.path.realpath(CODE)], timeout=60, check=True,
                   env=dict(os.environ, HOME=HOME))


def cache_of(module, folder=CACHES):
    return glob.glob(os.path.join(folder, module + ".*.pyc"))


def cut_off_caches(modules, folder=CACHES, **how):
    """{module: after its cache was cut in half, the guard still answers right and the cache is whole again (or gone, if
    this Python doesn't save any)}."""
    options, got = how.get("options", ()), {}
    make_caches(options)
    is_saving = saves_caches(*options)
    for module in modules:
        if not is_saving:
            make_caches(options)
        [cache] = cache_of(module, folder)
        size = os.path.getsize(cache)
        os.truncate(cache, size // 2)
        answers = [decision(request(c), **how) for c in (WAIT, WAIT + " > f")]
        got[module] = answers == ["", "deny"] and [os.path.getsize(path) for path in cache_of(module, folder)] == [size] * is_saving
    return got


got = cut_off_caches(MODULES)
check("entry: a cut-off cache file is replaced, the plugin goes on working", got and all(got.values()), got)
elsewhere = ("-X", "pycache_prefix=" + os.path.join(m.ROOT, "caches"))
got = cut_off_caches(["base"], cache_folder(*elsewhere), options=elsewhere)
check("entry: a cut-off cache outside the plugin folder is replaced too", got == {"base": True}, got)

without = ("-B",)  # like Apple's Python: saves no caches
got = cut_off_caches(["base"], options=without)
check("entry: a cut-off cache is removed by a Python that saves none", got == {"base": True}, got)

make_caches()
[cache] = cache_of("base")
with open(os.path.join(CODE, "base.py")) as f:
    tree = ast.parse(f.read())
tree.body.pop()
with open(cache, "r+b") as f:  # valid for Python, but not what the source says
    f.seek(16)
    f.write(marshal.dumps(compile(tree, "base.py", "exec")))
    f.truncate()
got = [decision(request(c)) for c in (WAIT, WAIT + " > f")]
check("entry: a cache that doesn't match its source is replaced at once", got == ["", "deny"], got)

make_caches()
if os.getuid():  # root may write anyway
    folders = (CACHES, CODE)
    for module in MODULES:
        os.truncate(cache_of(module)[0], 100)
    for folder in folders:
        os.chmod(folder, 0o555)
    got = [decision(request(c)) for c in (WAIT, WAIT + " > f")]
    for folder in folders:
        os.chmod(folder, 0o755)
check("entry: the same in a plugin folder that can't be written", got == ["", "deny"], got)


# ---- damaged: the package can't be loaded
def write_app(text):
    with open(os.path.join(CODE, "app.py"), "w") as f:
        f.write(text)


def cut_short():
    with open(os.path.join(CODE, "app.py")) as f:
        lines = f.read().split("\nCOMMANDS")[0]
    write_app(lines)


def without_last_definition(module):
    """Cut short before its last line, a plain assignment: a cut inside a function there could go unnoticed."""
    path = os.path.join(CODE, module + ".py")
    with open(path) as f:
        text = f.read()
    last = ast.parse(text).body[-1]
    if not isinstance(last, ast.Assign):
        raise SystemExit(f"{module}.py must end with an assignment that another module imports")
    with open(path, "w") as f:
        f.writelines(text.splitlines(keepends=True)[:last.lineno - 1])


DAMAGE = {
    "missing": lambda: shutil.rmtree(CODE),
    "empty": lambda: (shutil.rmtree(CODE), os.mkdir(CODE)),
    "syntax error": lambda: write_app("def broken(:\n"),
    "error at import": lambda: write_app("1 / 0\n"),
    "exit at import": lambda: write_app("raise SystemExit(0)\n"),
    "cut short": cut_short,
}
DENIED = [request(c) for c in (
    WAIT, WAIT + " > ~/.bashrc", WAIT + "; date", WAIT.replace("send_message", 'se""nd_mess""age') + " > f",
    WAIT.replace("send_message", "se\\\nnd_me\\\nssage") + " > f", WAIT.replace("send_message", "send_messag?") + " > f",
    WAIT.replace("agy_send", "?gy_send") + " > f", WAIT.replace("message", "?essage") + " > f", WAIT + " > é")]
DENIED += [request(WAIT + " > f").replace("agy_send", "\\u0061gy_send"), '{"toolCall": "' + WAIT + " > f",
           '{"toolCall": {"args": {"CommandLine": "\\u0061gy"}}}x', json.dumps({"toolCall": {"args": {"CommandLine": [WAIT]}}})]
PASSED = [request("ls -la"), request("git -C ~/src/agy-send-message status"), request("echo é > f"), "{bad json", "", '{"x": 1}']
guards, listeners, hooks, servers = {}, {}, {}, {}
for kind, damage in DAMAGE.items():
    fresh()
    damage()
    denied, passed = (DENIED, PASSED) if kind == "missing" else (DENIED[:2], PASSED[:1])
    guards[kind] = [decision(x) for x in denied] == ["deny"] * len(denied) and [decision(x) for x in passed] == [""] * len(passed)
    p = run("wait", ANTIGRAVITY_CONVERSATION_ID=ME)
    listeners[kind] = p.returncode == 0 and p.stdout.count("\n") == 1 and "Do not restart the listener" in p.stdout \
        and "Traceback" not in p.stderr
    answers = [run(hook, stdin=event, as_agy=HAS_AGY) for hook in HOOKS]
    hooks[kind] = all(p.returncode == 0 and not p.stdout and "damaged" in p.stderr for p in answers)
    p = run("mcp")
    servers[kind] = p.returncode == 1 and not p.stdout and "damaged" in p.stderr
check("damaged plugin: the guard denies what names the script, and nothing else", all(guards.values()), guards)
check("damaged plugin: the listener says so in one line and must not be restarted", all(listeners.values()), listeners)
check("damaged plugin: the other hooks stay silent", all(hooks.values()), hooks)
check("damaged plugin: the message server ends with the reason", all(servers.values()), servers)

got = {}
for module in MODULES:
    for kind, damage in (("missing", lambda: os.remove(os.path.join(CODE, module + ".py"))),
                         ("cut short", lambda: without_last_definition(module))):
        fresh()
        damage()
        answers = [decision(x) for x in (DENIED[0], DENIED[1], PASSED[0])]
        p = run("wait", ANTIGRAVITY_CONVERSATION_ID=ME)
        got[f"{module} {kind}"] = answers == ["deny", "deny", ""] and p.stdout.count("\n") == 1 and "Do not restart" in p.stdout
check("damaged plugin: the same if any one module is missing or cut short", got and all(got.values()), got)

fresh()
write_app("def broken(:\n")
got, full = [], unwritable()
for redirect, stderr in (("", full), ("2>&-", None)):
    got.append(subprocess.run(["sh", "-c", f'"$0" -I "$1" guard {redirect}', sys.executable, ENTRY], input=DENIED[1],
                              stdout=subprocess.PIPE, stderr=stderr, text=True, timeout=20, env=dict(os.environ, HOME=HOME)))
os.close(full)
check("damaged plugin: the guard denies even if the reason can't be logged",
      all(p.returncode == 0 and p.stdout.startswith('{"decision": "deny"') for p in got), got)
