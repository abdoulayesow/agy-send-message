"""Add or remove agy's "always allow" entries for the agy-send-message tools.

  python3 -I permissions.py add      add the 4 entries to ~/.gemini/antigravity-cli/settings.json
  python3 -I permissions.py remove   remove them (and entries left by the old agy-mail plugin)

Only `permissions.allow` is touched; the original file is kept once as settings.json.before-agy-send-message.
"""
import json, os, sys

SETTINGS = os.path.expanduser("~/.gemini/antigravity-cli/settings.json")
TOOLS = ("list_agents", "send_message", "read_messages", "set_name")
ENTRIES = [f"mcp(agy-send-message_messages/{t})" for t in TOOLS]
OLD = [f"mcp(agy-mail_mail/{t})" for t in ("list_agents", "send_message", "set_name", "read_messages")]


def main(action):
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
    before = list(allow)
    allow[:] = [e for e in allow if e not in OLD and (action == "add" or e not in ENTRIES)]
    if action == "add":
        allow.extend(e for e in ENTRIES if e not in allow)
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
    print(f"agy permissions: {'added' if action == 'add' else 'removed'} the message tools "
          f"({SETTINGS}; original kept as settings.json.before-agy-send-message)")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("add", "remove"):
        raise SystemExit(__doc__)
    main(sys.argv[1])
