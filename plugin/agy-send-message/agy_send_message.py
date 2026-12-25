#!/usr/bin/env python3
"""agy-send-message: messages between Antigravity CLI (agy) sessions on one computer.

  agy_send_message.py mcp    MCP server (stdio), started by agy per session: list_agents, send_message, read_messages,
                     set_name
  agy_send_message.py wait   Listener the agent runs as a background command. Blocks until a message arrives, says so and
                     exits; agy then wakes the idle agent, which reads it with read_messages (exit-to-wake).
  agy_send_message.py session-start | turn-start | stop | guard   agy hooks: ask the agent to start the listener at the
                     start, and again at the end of a turn if it isn't running (at most every 30 min); point it to
                     waiting messages; block commands that recognisably run this script with Python, except the exact
                     listener command.

The code is in the package next to this file. This file only starts it, and answers safely if it can't be loaded.
"""
import importlib, importlib.util, json, os, re, shutil, sys

PACKAGE = "msgcode"
DAMAGED = "agy-send-message: the plugin is damaged"
REPAIR = "tell your user (fix: run scripts/install.sh again, then restart agy)."


def load_commands():
    """{subcommand: function}. Loaded by its path: sys.path could lead to another package of that name."""
    folder = os.path.join(os.path.dirname(os.path.realpath(__file__)), PACKAGE)
    try:
        return import_from(folder)
    except (Exception, SystemExit):  # maybe only Python's cache of the compiled code: a full disk can cut it short
        cached = importlib.util.cache_from_source(os.path.join(folder, "__init__.py"))  # Apple's Python keeps it elsewhere
        shutil.rmtree(os.path.dirname(cached), ignore_errors=True)
        for name in [name for name in sys.modules if name.split(".")[0] == PACKAGE]:
            del sys.modules[name]  # a module that did load may come from the same bad cache
        sys.pycache_prefix, sys.dont_write_bytecode = os.devnull, True  # read the source, also if that wasn't allowed
        return import_from(folder)


def import_from(folder):
    spec = importlib.util.spec_from_file_location(PACKAGE, os.path.join(folder, "__init__.py"),
                                                  submodule_search_locations=[folder])
    package = sys.modules[PACKAGE] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(package)
    return importlib.import_module(PACKAGE + ".app").COMMANDS


def may_name_script(raw):
    """Could this guard input be a command that names this script? Shell quoting is undone; when in doubt, yes."""
    try:
        command = json.loads(raw)["toolCall"]["args"]["CommandLine"]
        if not isinstance(command, str):
            raise ValueError("unexpected tool call shape")
    except Exception:
        if "\\u" in raw:
            return True
        command = raw
    return re.search("agy_send|send_mess", re.sub(r"[\"'\\\s]", "", command)) is not None


def answer_damaged(name, error):
    """The code can't be loaded. agy runs a command when its guard hook fails, so the guard still has to deny."""
    if name == "guard":
        if may_name_script(sys.stdin.buffer.read().decode("utf-8", "replace")):
            print(json.dumps({"decision": "deny", "reason": f"{DAMAGED}, its listener can't run. Do not try again; {REPAIR}"}),
                  flush=True)
    elif name == "wait":  # one line instead of a traceback: no restart loop
        print(f"{DAMAGED}. Do not restart the listener; {REPAIR}")
    if sys.stderr:  # after the answer and unbuffered: a log that can't be written must not cost the answer
        try:
            os.write(sys.stderr.fileno(), f"{DAMAGED}: {error!r}\n".encode("utf-8", "replace"))
        except OSError:
            pass
    if name == "mcp":
        sys.exit(1)


def main(name):
    try:
        commands = load_commands()
    except (Exception, SystemExit) as error:
        answer_damaged(name, error)
        return
    commands.get(name, lambda: print(__doc__))()


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
