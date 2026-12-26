"""Helper for install.sh and uninstall.sh: one Python for the installer and agy, and upgrades while sessions are open.

  python3 -I deploy.py pick                  print the interpreter agy will start the plugin with (Linux: the system's
                                             python3, else the one behind `python3`; macOS: see MAC_PYTHONS)
  python3 -I deploy.py stage <interpreter>   copy the plugin into a temporary folder, with that interpreter written in,
                                             and print the copy's path (the caller deletes its parent folder)
  python3 -I deploy.py switch <staged copy> [--sessions-open]
                                             put that copy in place of the installed plugin, without a moment in which
                                             agy finds no plugin or a mixed one
  python3 -I deploy.py sessions              print the open agy sessions that use the plugin; exit code 3 if none
  python3 -I deploy.py command <interpreter> install the agy-send-message command (remove-command: delete it)
  python3 -I deploy.py keeps-sessions        exit code 0 if this version can be installed while sessions are open

agy's "always allow" entry names the listener's interpreter exactly, and `python3` may mean another one for agy than
for the shell that installed (pyenv). `pick` runs on whatever python3 the shell has, so keep it old-Python friendly.

agy starts hooks and listeners from the installed folder at any time, and runs a command if the guard hook is missing or
fails. So the package folder of each version has its own name (a hash of its content), and renaming the entry file, which
names that folder, is the one switch: a process loads all old or all new code.
"""
import fcntl, hashlib, json, os, re, shlex, shutil, subprocess, sys, tempfile, time

SYSTEM = "/usr/bin/python3"  # not resolved: the link survives operating system Python upgrades
MACOS = sys.platform == "darwin"
# macOS: Apple's command line tools first (the system's Python), then Homebrew's links. Written in unresolved: Homebrew's
# real paths hold an "@" and change with updates. SYSTEM there is a stub: see opens_apples_window.
MAC_PYTHONS = ("/Library/Developer/CommandLineTools/usr/bin/python3", "/opt/homebrew/bin/python3", "/usr/local/bin/python3")
SCRIPTS = os.path.dirname(os.path.realpath(__file__))
PLUGIN = os.path.join(SCRIPTS, "..", "plugin", "agy-send-message")
COMMAND = os.path.expanduser("~/.local/bin/agy-send-message")
OUR_COMMAND = "agy-send-message command, installed by scripts/install.sh"  # in the first lines of cli.py
INSTALLED = os.path.expanduser("~/.gemini/config/plugins/agy-send-message")
SAME_FORMAT_SINCE = "0.8.0"  # oldest version whose open sessions understand this one; raise it with every format change
MAC_SINCE = "0.10.0"  # first version of ours on macOS: an older one installed there is another build
ENTRY = "agy_send_message.py"
PACKAGE = "msgcode"
NEW = ".new"  # written, not yet renamed into place
OLDEST = "oldest-session-version"  # file in the installed folder: sessions of this version may still be open
KEEP_SECONDS = 60  # a process that read the old entry just before the switch still loads the old package
# Usable in the listener command without quoting; "python3" because the guard hook only watches Python commands.
PLAIN = re.compile(r"/(?:[A-Za-z0-9._+-]+/)*python3[A-Za-z0-9._+-]*\Z")
PROBE = "import os, sys; sys.version_info >= (3, 8) or sys.exit(1); print(os.path.realpath(sys.executable))"


def probe(python):
    """The real path of this interpreter if it runs and is 3.8+, else None."""
    try:
        p = subprocess.run([python, "-I", "-c", PROBE], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, universal_newlines=True, timeout=30)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return (p.stdout.rstrip("\n") or None) if p.returncode == 0 else None


def pick(system=None, path=None):
    system = system or SYSTEM
    refused = None
    for python in usable_pythons(system, path):
        if PLAIN.match(python):
            return python
        refused = refused or python
    if refused:
        hint = " On macOS: run `brew link python3` or `xcode-select --install`." if MACOS else ""
        raise SystemExit(f"agy-send-message: can't use the Python interpreter {refused!r}: its path must be a python3* "
                         "file, without spaces, @ or shell characters." + hint)
    hint = " On macOS: run `xcode-select --install`, or install Homebrew's python." if MACOS else ""
    raise SystemExit("agy-send-message: needs Python 3.8+." + hint)


def usable_pythons(system, path):
    """What could be written into the plugin, best first."""
    for python in MAC_PYTHONS if MACOS else (system,):
        if not (MACOS and opens_apples_window(python, system)) and probe(python):
            yield python
    found = shutil.which("python3", path=path)  # asked for its own path, so that a pyenv shim is never written in
    if found and not (MACOS and opens_apples_window(found, system)):
        real = probe(found)
        if real and not (MACOS and real == system):
            yield real
    if MACOS and not opens_apples_window(system, system):  # last in find-python.sh, too: Xcode's Python
        real = probe(system)
        if real and real != system:
            yield real


def opens_apples_window(python, stub):
    """True if running `python` would only ask to install Apple's developer tools: it is the stub, and they're missing."""
    try:
        if not (os.path.exists(python) and os.path.exists(stub) and os.path.samefile(python, stub)):
            return False
        return subprocess.run(["xcode-select", "-p"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=30).returncode != 0
    except (OSError, subprocess.SubprocessError):
        return True  # can't tell: better not run it


def rewrite(path, old, new):
    with open(path) as f:
        text = f.read()
    if old not in text:
        raise SystemExit(f"agy-send-message: {path}: expected {old!r}")
    with open(path, "w") as f:
        f.write(text.replace(old, new))


def stage(python, plugin=PLUGIN):
    """A copy of the plugin folder that names `python`; its last path part stays the plugin's name."""
    copy = os.path.join(tempfile.mkdtemp(prefix="agy-send-message-stage-"), "agy-send-message")
    shutil.copytree(plugin, copy, ignore=shutil.ignore_patterns("__pycache__"))
    quoted = json.dumps(shlex.quote(python))[1:-1]  # hooks run in a shell
    rewrite(os.path.join(copy, "mcp_config.json"), '"command": "python3"', f'"command": {json.dumps(python)}')
    rewrite(os.path.join(copy, "hooks.json"), '"python3 -I ./agy_send_message.py ', f'"{quoted} -I ./agy_send_message.py ')
    package = os.path.join(copy, PACKAGE)
    named = f"{PACKAGE}_{content_hash(package)}"
    os.rename(package, os.path.join(copy, named))
    rewrite(os.path.join(copy, ENTRY), f'PACKAGE = "{PACKAGE}"', f'PACKAGE = "{named}"')
    return copy


def content_hash(folder):
    digest = hashlib.sha256()
    for path in files_in(folder):
        with open(os.path.join(folder, path), "rb") as f:
            content = f.read()
        digest.update(f"{path} {len(content)}\n".encode() + content)
    return digest.hexdigest()[:12]


def files_in(folder):
    """Paths of all files below folder, relative to it."""
    return sorted(os.path.relpath(os.path.join(where, name), folder) for where, _, names in os.walk(folder)
                  for name in names if not name.endswith(".pyc"))


def check_guard(staged):
    """Stop unless the staged guard works: it allows its listener command and denies the same with an addition."""
    entry = os.path.join(os.path.realpath(staged), ENTRY)
    with open(os.path.join(staged, "mcp_config.json")) as f:
        python = json.load(f)["mcpServers"]["messages"]["command"]
    answers = []
    for command in (f"{python} -I {entry} wait", f"{python} -I {entry} wait > x"):
        call = json.dumps({"toolCall": {"args": {"CommandLine": command}}})
        p = subprocess.run([python, "-I", entry, "guard"], input=call, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, timeout=30)
        answers.append(p.stdout if p.returncode == 0 else p.stderr)
    if answers[0] or '"deny"' not in answers[1] or "damaged" in answers[1]:
        raise SystemExit(f"agy-send-message: not installed: the new version doesn't work here: {answers}")


def switch(staged, installed=INSTALLED, sessions_open=False):
    """Replace the installed plugin file by file. Until the entry file is renamed the old version is complete, from then
    on the new one: if this stops halfway, running it again finishes it."""
    check_guard(staged)
    if os.path.islink(installed):
        raise SystemExit(f"agy-send-message: not installed: {installed} is a link; remove it, then run this again")
    if not os.path.isdir(installed):
        raise SystemExit(f"agy-send-message: not installed: {installed} doesn't exist (did `agy plugin install` fail?)")
    lock = os.open(installed, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        remove_leftovers(installed)
        if sessions_open:
            remember_oldest(installed)
        paths = sorted(files_in(staged), key=switch_order)
        changed = [path for path in paths if not same_file(os.path.join(staged, path), os.path.join(installed, path))]
        for path in changed:
            write_new(os.path.join(staged, path), os.path.join(installed, path))
        for path in changed:
            target = os.path.join(installed, path)
            if path == ENTRY:
                used = package_in_use(installed)
                if used:
                    os.utime(os.path.join(installed, used))  # replaced now: see remove_leftovers
                os.sync()  # a power cut must not leave the new entry without its package
            os.replace(target + NEW, target)
        if not sessions_open and os.path.exists(os.path.join(installed, OLDEST)):
            os.remove(os.path.join(installed, OLDEST))
        os.sync()
    finally:
        os.close(lock)


def switch_order(path):
    """The package, then the entry that names it, then the settings of agy; the version last."""
    return (0 if path.startswith(PACKAGE + "_") else 1 if path == ENTRY else 3 if path == "plugin.json" else 2, path)


def remove_leftovers(installed):
    """Files of an install that stopped halfway, and packages of earlier versions that nobody can be loading any more."""
    for path in files_in(installed):
        if path.endswith(NEW):
            os.remove(os.path.join(installed, path))
    used = package_in_use(installed)
    for name in os.listdir(installed):
        path = os.path.join(installed, name)
        if re.match(PACKAGE + r"(_\w+)?\Z", name) and name != used and time.time() - os.stat(path).st_mtime > KEEP_SECONDS:
            shutil.rmtree(path, ignore_errors=True)  # what can't be deleted now goes with a later install


def package_in_use(installed):
    """Name of the package folder that the installed entry loads; None if there is none (0.8.0 was one file)."""
    try:
        with open(os.path.join(installed, ENTRY), encoding="utf-8") as f:
            found = re.search(rf'^PACKAGE = "({PACKAGE}\w*)"$', f.read(), re.M)
    except (OSError, ValueError):
        return None
    return found.group(1) if found and os.path.isdir(os.path.join(installed, found.group(1))) else None


def same_file(a, b):
    try:
        with open(a, "rb") as f, open(b, "rb") as g:
            return f.read() == g.read()
    except OSError:
        return False


def write_new(source, target):
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(source, "rb") as f, open(target + NEW, "wb") as g:
        shutil.copyfileobj(f, g)
        g.flush()
        os.fsync(g.fileno())
    shutil.copymode(source, target + NEW)


def remember_oldest(installed):
    """Open sessions keep their version through several upgrades: a later one must still fit the oldest of them."""
    known = [found for found in installed_versions(installed) if found]
    if known:
        path = os.path.join(installed, OLDEST)
        with open(path + NEW, "w") as f:
            f.write(".".join(map(str, min(known))))
            f.flush()
            os.fsync(f.fileno())
        os.replace(path + NEW, path)


def installed_versions(installed):
    """Versions that may be running: of plugin.json, of the code (newer if an upgrade stopped halfway) and of the oldest
    open session. None for one that can't be read."""
    found, places = [version(installed)], []
    package = package_in_use(installed)
    if package:
        places.append((os.path.join(installed, package, "base.py"), r'^VERSION = "(.*)"$'))
    if os.path.exists(os.path.join(installed, OLDEST)):
        places.append((os.path.join(installed, OLDEST), r"(.*)"))
    for path, pattern in places:
        try:
            with open(path, encoding="utf-8") as f:
                match = re.search(pattern, f.read(), re.M)
            found.append(numbers(match.group(1)) if match else None)
        except (OSError, ValueError):
            found.append(None)
    return found


def version(folder):
    """The plugin version in this folder as numbers, or None."""
    try:
        with open(os.path.join(folder, "plugin.json"), encoding="utf-8") as f:
            return numbers(json.load(f)["version"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def numbers(text):
    found = re.match(r"(\d+)\.(\d+)\.(\d+)\Z", text)
    return tuple(int(n) for n in found.groups()) if found else None


def keeps_sessions(plugin=PLUGIN, installed=INSTALLED):
    """Sessions opened with the installed version go on working with this one: same message format, no downgrade."""
    found = installed_versions(installed)
    since = numbers(SAME_FORMAT_SINCE)
    if MACOS:
        since = max(since, numbers(MAC_SINCE))
    return None not in found and since <= min(found) and max(found) <= version(plugin)


def sessions():
    """Open agy sessions that use the plugin, found the way the plugin itself does."""
    sys.dont_write_bytecode = True
    sys.path.append(PLUGIN)
    from msgcode.agy import open_sessions
    return open_sessions()


def install_command(python, target=COMMAND):
    """Put the `agy-send-message` command into the user's folder for programs. Problems go to stderr: `update` shows those."""
    if os.path.lexists(target) and not is_our_command(target):
        print(f"{target} is another program: the agy-send-message command was not installed.", file=sys.stderr)
        return
    with open(os.path.join(SCRIPTS, "cli.py"), encoding="utf-8") as f:
        text = f.read()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target + NEW, "w", encoding="utf-8") as f:
        f.write(text.replace("#!/usr/bin/env python3", f"#!{python} -I", 1))
    os.chmod(target + NEW, 0o755)
    os.replace(target + NEW, target)
    if os.path.dirname(target) not in os.environ.get("PATH", "").split(":"):
        print(f"The agy-send-message command is {target}; that folder is not on your PATH.", file=sys.stderr)
    else:
        print("Command: agy-send-message version | update | settings")


def remove_command(target=COMMAND):
    if is_our_command(target):
        os.remove(target)


def is_our_command(path):
    try:
        with open(path, encoding="utf-8") as f:
            return OUR_COMMAND in f.read(500)
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    if sys.argv[1:] == ["pick"]:
        print(pick())
    elif len(sys.argv) == 3 and sys.argv[1] == "stage":
        print(stage(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "switch":
        switch(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == "switch" and sys.argv[3] == "--sessions-open":
        switch(sys.argv[2], sessions_open=True)
    elif sys.argv[1:] == ["sessions"]:
        using = sessions()
        print("\n".join(using))
        sys.exit(0 if using else 3)
    elif len(sys.argv) == 3 and sys.argv[1] == "command":
        install_command(sys.argv[2])
    elif sys.argv[1:] == ["remove-command"]:
        remove_command()
    elif sys.argv[1:] == ["keeps-sessions"]:
        sys.exit(0 if keeps_sessions() else 1)
    else:
        raise SystemExit(__doc__)
