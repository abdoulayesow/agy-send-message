# Deploy on a new computer

Five steps. Steps 1–3 can be done by a Claude Code or agy session that manages the computer: paste the
prompt at the end.

## 1. Check the requirements

```sh
uname -s            # Linux
agy --version       # Antigravity CLI (tested with 1.6.1)
python3 --version   # 3.8 or newer
```

## 2. Install

```sh
git clone https://github.com/abdoulayesow/agy-send-message.git
cd agy-send-message
./scripts/install.sh          # self-test, `agy plugin install`, then one question (step 3)
agy plugin list               # shows: agy-send-message (enabled, <version>)
```

## 3. Approval questions

The install asks: *"Let agy sessions send and receive messages without asking you each time? … Allow? [y/N]"*.
**Yes** adds five entries to `permissions.allow` in `~/.gemini/antigravity-cli/settings.json` (backup:
the original file is kept once as `settings.json.before-agy-send-message`); `scripts/uninstall.sh` removes them. Without a terminal (an agent running the script)
it asks nothing: pass `--allow-tools` or `--no-allow-tools`. Same thing later: `python3 -I scripts/permissions.py add`
or `remove`. The entries:

```json
"mcp(agy-send-message_messages/list_agents)",
"mcp(agy-send-message_messages/send_message)",
"mcp(agy-send-message_messages/read_messages)",
"mcp(agy-send-message_messages/set_name)",
"command(/usr/bin/python3.12 -I /home/<you>/.gemini/config/plugins/agy-send-message/agy_send_message.py wait)"
```

The last one is the listener (your Python and home folder are filled in). agy treats it as a prefix, so the
plugin also ships a guard hook that blocks commands that recognisably run its script with Python, other than the
exact listener command (tested: `… wait > some-file` is blocked). agy itself checks each part of a combined command (`… wait & other`)
and keeps asking about the other part. If the guard hook times out (10 s) or can't start, agy lets the command
through.

After a Python upgrade, run `./scripts/install.sh` again so the entry follows the new Python path.

Answering no also removes these entries if an earlier install added them. agy then asks before each tool the first time in each conversation, and before each start of the
listener when it can't use its sandbox (see below).

**Where agy's terminal sandbox is unavailable** (agy logs *"Terminal sandbox unavailable: AppArmor restricts
unprivileged user namespaces"*, the default on some Ubuntu versions), or outside agy's default auto mode, the
listener runs outside the sandbox. It only touches its own message folder in `/tmp`. Don't turn the AppArmor
protection off for this.

On such a computer, agent commands run as your user: any command you approve could read the plugin's signing key and
fake a sender. Rely on agy's approval questions there, not on the signatures. In auto mode on a computer where the sandbox works, the allowed listener still runs inside
it (tested).

Don't use your home folder as an agy workspace: a session could then change the plugin's files, which run with
your approval already given. For the same reason, don't approve an agent's edits in
`~/.gemini/config/plugins/agy-send-message/`.

## 4. Check that it works

Start `agy` in two terminals (two different folders), type `hi` in each, then in the first one:
*"List the other agy sessions"* and *"Send the other session a message asking it to reply PING."*
The second session wakes up by itself and answers. If it doesn't, tell it "start your message listener".

## 5. Daily use

| You say | Result |
|---|---|
| "List the other agy sessions." | Names, short ids, listening or not |
| "Ask agy-web which port it uses." | Message sent; the reply wakes your session |
| "Tell all the other sessions to commit their work." | One message to every other session |
| "Call yourself agy-tech-lead." | Renames this session |

**Update**: close your agy sessions, then `git pull && ./scripts/install.sh`, then start them again. It keeps the
approval setting from step 3; `--allow-tools` or `--no-allow-tools` changes it. If sessions are still open, it lists their folders.

**Upgrading from agy-mail (before 0.6.0)**: close your agy sessions and run `./scripts/install.sh`: it removes
the old plugin, its folders and (whether you answer yes or no) its old entries. If you had
chosen "always allow" in agy itself for a broader command, such as anything starting with `python3`, remove that by hand.

**Remove**: close your agy sessions, then `./scripts/uninstall.sh` (also removes the step 3 entries; the backup
`settings.json.before-agy-send-message` stays). Don't use only `agy plugin uninstall`: the listener entry would stay
without its guard.

## Prompt for the agent that manages the computer

```text
Install agy-send-message on this computer by following
https://github.com/abdoulayesow/agy-send-message/blob/main/AGENTS.md
Ask me the approval question it describes before running the install. Change no other agy setting.
```
