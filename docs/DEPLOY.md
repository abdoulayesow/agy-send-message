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

The install asks: *"Let agy sessions use the message tools without asking each time? [y/N]"*.
**Yes** adds four entries to `permissions.allow` in `~/.gemini/antigravity-cli/settings.json` (backup:
the original file is kept once as `settings.json.before-agy-send-message`); `scripts/uninstall.sh` removes them. Without a terminal (an agent running the script)
it asks nothing: pass `--allow-tools` or `--no-allow-tools`. Same thing later: `python3 -I scripts/permissions.py add`
or `remove`. The entries:

```json
"mcp(agy-send-message_messages/list_agents)",
"mcp(agy-send-message_messages/send_message)",
"mcp(agy-send-message_messages/read_messages)",
"mcp(agy-send-message_messages/set_name)"
```

If you said no, agy asks before each tool the first time in each conversation; "always allow" works too.

**Not in agy's default auto mode** (for example `agy --mode accept-edits`): agy also asks before every start of
the listener (`python3 -I ~/.gemini/config/plugins/agy-send-message/agy_send_message.py wait`), and in that mode
the listener runs outside agy's sandbox. Choosing "always allow … for commands that start with" that command
stops the questions; it's your call. In auto mode the listener runs inside the sandbox without asking.

## 4. Check that it works

Start `agy` in two terminals (two different folders), type `hi` in each, then in the first one:
*"List the other agy sessions"* and *"Send the other session a message asking it to reply PING."*
The second session wakes up by itself and answers.

## 5. Daily use

| You say | Result |
|---|---|
| "List the other agy sessions." | Names, short ids, listening or not |
| "Ask agy-web which port it uses." | Message sent; the reply wakes your session |
| "Tell all the other sessions to commit their work." | One message to every other session |
| "Call yourself agy-tech-lead." | Renames this session |

**Update**: close your agy sessions, then `git pull && ./scripts/install.sh`, then start them again.

**Upgrading from agy-mail (before 0.6.0)**: close your agy sessions and run `./scripts/install.sh`: it removes
the old plugin, its folders and (when you answer yes) its old `mcp(agy-mail_mail/...)` entries. If you had
"always allow" for the old listener command (`.../agy-mail/agy_mail.py wait`), remove that entry by hand.
**Remove**: `./scripts/uninstall.sh` (also removes the step 3 entries).

## Prompt for the agent that manages the computer

```text
Install agy-send-message on this computer by following
https://github.com/abdoulayesow/agy-send-message/blob/main/AGENTS.md
Ask me the approval question it describes before running the install. Change no other agy setting.
```
