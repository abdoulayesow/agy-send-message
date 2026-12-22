"""Add or remove agy's "always allow" entries for agy-send-message.

  python3 -I permissions.py add      add 5 entries to ~/.gemini/antigravity-cli/settings.json: the 4 message tools and
                                     the listener command (agy matches it as a prefix; the plugin's guard hook blocks
                                     variations of it)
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
# Must equal WAIT_CMD in agy_send_message.py: same interpreter (python3 on PATH, links resolved) and file.
LISTENER = f"command({os.path.realpath(sys.executable)} -I {PLUGIN_FILE} wait)"
ANY_LISTENER = re.compile(r"^command\(\S+ -I \S*/agy-(send-message|mail)/agy_(send_message|mail)\.py wait\)\Z")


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
    if action == "status":
        found = [e in allow for e in ENTRIES] + [any(isinstance(e, str) and ANY_LISTENER.match(e) for e in allow)]
        print("yes" if all(found) else "partly" if any(found) else "no")
        return
    before = list(allow)
    keep = ENTRIES + [LISTENER] if action == "add" else []
    allow[:] = [e for e in allow if e in keep or not (e in OLD or e in ENTRIES or
                                                      (isinstance(e, str) and ANY_LISTENER.match(e)))]
    if action == "add":
        allow.extend(e for e in keep if e not in allow)
    if action == "add":
        print(f"agy permissions: listener entry {LISTENER}\n  (it matches only if agy finds this same python3 on its "
              "PATH; if agy still asks before starting the listener, see docs/DEPLOY.md step 3)")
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
    if len(sys.argv) != 2 or sys.argv[1] not in ("add", "remove", "status"):
        raise SystemExit(__doc__)
    main(sys.argv[1])
