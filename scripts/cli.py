#!/usr/bin/env python3
"""agy-send-message command, installed by scripts/install.sh.

  agy-send-message version                   installed version, and the open agy sessions that use the plugin
  agy-send-message update                    install the newest version from GitHub; agy sessions can stay open
  agy-send-message settings                  show your settings
  agy-send-message settings NAME VALUE       change one ("default" as VALUE: back to the default)
"""
import importlib, json, os, re, shutil, subprocess, sys, tempfile

REPO = "https://github.com/abdoulayesow/agy-send-message.git"
PLUGIN = os.path.expanduser("~/.gemini/config/plugins/agy-send-message")
VERSION = re.compile(r"v?(\d+)\.(\d+)\.(\d+)\Z")
NETWORK_SECONDS, INSTALL_SECONDS = 60, 600


def fail(text):
    raise SystemExit(f"agy-send-message: {text}")


def numbers(text):
    found = VERSION.match(text)
    return tuple(map(int, found.groups())) if found else None


def version_in(folder):
    try:
        with open(os.path.join(folder, "plugin.json"), encoding="utf-8") as f:
            text = json.load(f)["version"]
        return text if numbers(text) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def installed_version():
    return version_in(PLUGIN) or fail("the plugin is not installed, or damaged: run scripts/install.sh of a fresh download.")


def plugin_module(name):
    """A module of the installed plugin, so that this command and the plugin always agree."""
    try:
        with open(os.path.join(PLUGIN, "agy_send_message.py"), encoding="utf-8") as f:
            package = re.search(r'^PACKAGE = "(\w+)"$', f.read(), re.M).group(1)
        sys.dont_write_bytecode = True
        if PLUGIN not in sys.path:
            sys.path.append(PLUGIN)
        return importlib.import_module(f"{package}.{name}")
    except Exception as error:
        fail(f"the installed plugin is damaged ({error!r}): run scripts/install.sh of a fresh download.")


def show_version():
    print(f"agy-send-message {installed_version()}")
    using = plugin_module("agy").open_sessions()
    if using:
        print("Open agy sessions that use it (each keeps the version it was started with):\n" + "\n".join(using))


def run(command, seconds, **options):
    """(its output, its warnings) of a command; (None, everything it said) if it failed."""
    try:
        p = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, errors="replace", timeout=seconds,
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), **options)
    except (OSError, subprocess.SubprocessError) as error:
        return None, str(error)
    return (p.stdout, p.stderr.strip()) if p.returncode == 0 else (None, (p.stdout + p.stderr).strip())


def explained(text):
    """The installer's text; it may name scripts of the download, which is deleted afterwards."""
    if "scripts/" in text or "tests/" in text:
        text += f"\n(scripts/ and tests/ are in the repository: git clone {REPO}, or git pull in your copy)"
    return text


def opens_apples_window(git):
    """True if this git only asks to install Apple's developer tools: it is Apple's, and they are missing."""
    return sys.platform == "darwin" and git == "/usr/bin/git" and run(["xcode-select", "-p"], NETWORK_SECONDS)[0] is None


def newest_tag():
    out, error = run(["git", "ls-remote", "--tags", "--refs", REPO, "v*"], NETWORK_SECONDS)
    if out is None:
        fail(f"can't reach GitHub; nothing was changed.\n{error}")
    tags = [line.rsplit("/", 1)[-1] for line in out.splitlines() if "refs/tags/" in line]
    tags = [tag for tag in tags if numbers(tag)]
    return max(tags, key=numbers) if tags else fail("found no released version; nothing was changed.")


def update():
    current = installed_version()
    print(f"Current version: {current}\nChecking for updates...", flush=True)
    git = shutil.which("git")
    if not git or opens_apples_window(git):
        fail("needs git (on macOS: xcode-select --install); nothing was changed.")
    tag = newest_tag()
    new = tag.lstrip("v")
    if numbers(new) <= numbers(current):
        print(f"agy-send-message is up to date ({current}).")
        return
    print(f"Installing {new} (about a minute) ...", flush=True)
    folder = tempfile.mkdtemp(prefix="agy-send-message-update-")
    try:
        code = os.path.join(folder, "code")
        out, error = run(["git", "clone", "--quiet", "--depth", "1", "--branch", tag, REPO, code], NETWORK_SECONDS * 5)
        if out is None:
            fail(f"download failed; nothing was changed.\n{error}")
        if version_in(os.path.join(code, "plugin", "agy-send-message")) != new:
            fail(f"the download doesn't contain version {new}; nothing was changed.")
        out, warnings = run(["sh", os.path.join(code, "scripts", "install.sh")], INSTALL_SECONDS)
        if out is None:
            fail(f"not updated; version {version_in(PLUGIN)} is installed. The installer said:\n{explained(warnings)}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    print(f"Updated from {current} to {new}.")
    if warnings:
        print(explained(warnings))
    using = plugin_module("agy").open_sessions()
    if using:
        print("Restart these agy sessions to use it:\n" + "\n".join(using))


def settings(name=None, value=None):
    try:
        is_agent = plugin_module("agy").agy_ancestor() is not None
    except OSError as problem:
        fail(f"can't tell whether an agent runs this ({problem}), so nothing was changed; settings are for you, not for agents.")
    if is_agent or not sys.stdin.isatty():
        fail("settings are for you, not for agents: run this yourself in a terminal.")
    module = plugin_module("settings")
    if name is not None:
        change(module, name, value)
    now = module.read_settings()
    for key, (default, lowest, highest) in module.BOUNDS.items():
        never = ", 0 = never" if module.is_allowed(key, 0) else ""
        print(f"{key:22}{now[key]:6}   (default {default}, {lowest} to {highest}{never})")
    if name is not None:
        print("Restart your agy sessions to use it.")


def change(module, name, value):
    if name not in module.BOUNDS:
        fail(f"no setting {name!r}. There are: {', '.join(module.BOUNDS)}.")
    _, lowest, highest = module.BOUNDS[name]
    number = int(value) if re.match(r"\d{1,6}\Z", value) else None
    if value != "default" and not module.is_allowed(name, number):
        fail(f"{name} must be a whole number from {lowest} to {highest}, or default.")
    files = plugin_module("files")
    dfd = files.key_dir()
    try:
        saved = files.read_json(dfd, module.FILE)
        if saved is None:
            if os.path.lexists(os.path.join(files.KEY_DIR, module.FILE)):
                print(f"{files.KEY_DIR}/{module.FILE} was damaged: the other settings start again from their defaults.")
            saved = {}
        saved.pop(name, None)
        if value != "default":
            saved[name] = number
        files.write_json(dfd, module.FILE, saved)
    finally:
        os.close(dfd)


def main(args):
    if args == ["version"]:
        show_version()
    elif args == ["update"]:
        update()
    elif args[:1] == ["settings"] and len(args) in (1, 3):
        settings(*args[1:])
    else:
        print(__doc__.strip())
        sys.exit(0 if args in ([], ["help"], ["--help"], ["-h"]) else 2)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        fail(f"stopped; version {version_in(PLUGIN)} is installed.")
    except OSError as problem:
        fail(f"{problem}; version {version_in(PLUGIN)} is installed.")
