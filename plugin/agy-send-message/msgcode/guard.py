"""The approval guard: blocks commands that run this plugin's script, except the exact listener command."""
import json, re, sys

from .base import OTHER_WAIT_CMD, WAIT_CMD


def plain(text):
    """The command with shell quoting undone, lowercased, without whitespace (only for matching, never run)."""
    def ansi_c(m):  # $'\x61' -> a
        try:
            return m.group(1).encode("latin-1", "replace").decode("unicode_escape")
        except UnicodeDecodeError:
            return m.group(1)
    text = re.sub(r"\$'((?:[^'\\]|\\.)*)'", ansi_c, text, flags=re.S)
    text = re.sub(r"\$[@*]|\$\{[@*]\}", "", text)  # empty expansions
    return re.sub(r"[\"'\\$`{}()\s]", "", text).lower()


def runs_plugin(cmd):
    """Could this command, or any part of it, run the plugin's script with Python? Reading or searching the file
    (git, grep, cat) is not our business: agy's allow entry can't match those."""
    bare = plain(cmd)
    if "python" not in bare:
        return False
    # second part: the script's name partly hidden behind a wildcard or variable (agy_send_messag?.py)
    return "agy_send_message" in bare or (("agy_send" in bare or "send_mess" in bare) and "wait" in bare
                                          and re.search(r"\$|[*?\[]", cmd) is not None)


def changes_settings(cmd):
    """Does this command start `agy-send-message settings`? Only for plainly written commands, and never for one that just
    mentions it in quotes or in a text: the command itself refuses to run under agy, too."""
    if "agy-send-message" not in cmd:
        return False
    bare = re.sub(r"""'[^']*'?|"(?:\\.|[^"\\])*"?""", "''", cmd, flags=re.S)
    return re.search(r"(?:\A\s*|(?:;|&&|\|\|)[ \t]*)(?:[^\s;&|]*/)?agy-send-message[ \t]+settings(?![\w-])", bare) is not None


def guard_hook():
    """PreToolUse hook (run_command): the "always allow" entry for the listener is a prefix match in agy, so it
    would also let `<listener> > some-file` run unasked. Block every command that recognisably runs this plugin's
    script with Python unless it is exactly the listener command (with any python3 by absolute path: agy still asks
    unless that one is allowed). A safeguard for that entry, not a sandbox. Other commands: no output, agy decides as usual.
    Fails closed: if the input can't be read as expected, anything that may mention the plugin is blocked."""
    deny = {"decision": "deny", "reason": "agy-send-message: run the message listener exactly as given, with "
                                          "nothing added: " + WAIT_CMD}
    raw = ""
    try:
        raw = sys.stdin.buffer.read().decode("utf-8", "replace")
        data = json.loads(raw)
        call = data["toolCall"]
        cmd = call["args"]["CommandLine"]
        if not isinstance(cmd, str):
            raise ValueError("unexpected tool call shape")
        if cmd.strip(" \t\n") != WAIT_CMD and not OTHER_WAIT_CMD.match(cmd) and runs_plugin(cmd):
            print(json.dumps(deny))
        elif changes_settings(cmd):
            print(json.dumps({"decision": "deny", "reason": "agy-send-message: its settings are for your user only."}))
    except Exception as e:
        if "agy_send_message" in plain(raw) or "\\u" in raw:  # unreadable input: block if it may concern the plugin
            print(json.dumps(deny))
        print(f"agy-send-message hook: {e}", file=sys.stderr)


# Last on purpose: see app.py.
GUARD_COMPLETE = True
