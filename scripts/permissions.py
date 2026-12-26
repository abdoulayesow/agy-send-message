"""Add or remove agy's "always allow" entries for agy-send-message.

  python3 -I permissions.py add      add 5 entries to ~/.gemini/antigravity-cli/settings.json: the 4 message tools and
                                     the listener command (agy matches it as a prefix; the plugin's guard hook blocks
                                     variations of it, tested on Linux)
  python3 -I permissions.py add --keep-old   the same, but keep the listener entry of an older version, which open agy
                                     sessions still use
  python3 -I permissions.py remove   remove them (and entries left by older versions and the old agy-mail plugin)
  python3 -I permissions.py status   print yes (all present), no (none) or partly

Only `permissions.allow` is touched; the original file is kept once as settings.json.before-agy-send-message.
"""
import json, os, re, sys

SETTINGS = os.path.expanduser("~/.gemini/antigravity-cli/settings.json")
TOOLS = ("list_agents", "send_message", "read_messages", "set_name")
ENTRIES = [f"mcp(agy-send-message_messages/{t})" for t in TOOLS]
OLD = [f"mcp(agy-mail_mail/{t})" for t in ("list_agents", "send_message", "set_name", "read_messages")]
PLUGIN_FILE = os.path.realpath(os.path.expanduser("~/.gemini/config/plugins/agy-send-message/agy_send_message.py"))


def interpreter():
    """As in agy_send_message.py: `command` in the installed plugin's mcp_config.json if it is an absolute path, else
    this Python."""
    try:
        with open(os.path.join(os.path.dirname(PLUGIN_FILE), "mcp_config.json")) as f:
            command = json.load(f)["mcpServers"]["messages"]["command"]
        if os.path.isabs(command):
            return command
    except Exception:
        pass
    return os.path.realpath(sys.executable)


# Must equal WAIT_CMD in agy_send_message.py, whichever Python runs this script.
LISTENER = f"command({interpreter()} -I {PLUGIN_FILE} wait)"
ANY_LISTENER = re.compile(r"^command\(\S+ -I .*/agy-(send-message|mail)/agy_(send_message|mail)\.py wait\)\Z")


def main(action, keep_old=False):
    try:
        with open(SETTINGS) as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    if not isinstance(data, dict):
        raise SystemExit(f"{SETTINGS}: not a JSON object; not changed")
    perms = data.setdefault("permissions", {})
    if not isinstance(perms, dict) or not isinstance(perms.setdefault("allow", []), list):
        raise SystemExit(f"{SETTINGS}: unexpected 'permissions' format; not changed")
    allow = perms["allow"]
    if action == "status":
        found = [e in allow for e in ENTRIES] + [any(isinstance(e, str) and ANY_LISTENER.match(e) for e in allow)]
        print("yes" if all(found) else "partly" if any(found) else "no")
        return
    before = list(allow)
    keep = ENTRIES + [LISTENER] if action == "add" else []
    allow[:] = [e for e in allow if e in keep or not (e in OLD or e in ENTRIES or
                                                      (isinstance(e, str) and ANY_LISTENER.match(e) and not keep_old))]
    if action == "add":
        allow.extend(e for e in keep if e not in allow)
    if action == "add":
        print(f"agy permissions: listener entry {LISTENER}\n  (the Python written into the installed plugin; if agy "
              "still asks before starting the listener, see docs/DEPLOY.md step 3)")
    if allow == before:
        print("agy permissions: nothing to change")
        return
    os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
    backup = SETTINGS + ".before-agy-send-message"
    if os.path.exists(SETTINGS) and not os.path.exists(backup):  # keep the very first original
        with open(SETTINGS) as f, open(backup, "w") as b:
            b.write(f.read())
    tmp = SETTINGS + ".agy-send-message.tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    if os.path.exists(SETTINGS):
        os.chmod(tmp, os.stat(SETTINGS).st_mode & 0o777)
    os.replace(tmp, SETTINGS)
    print(f"agy permissions: {'added' if action == 'add' else 'removed'} the message tools and listener "
          f"({SETTINGS}; original kept as settings.json.before-agy-send-message)")


if __name__ == "__main__":
    if sys.argv[1:] == ["add", "--keep-old"]:
        main("add", keep_old=True)
    elif sys.argv[1:] in (["add"], ["remove"], ["status"]):
        main(sys.argv[1])
    else:
        raise SystemExit(__doc__)
