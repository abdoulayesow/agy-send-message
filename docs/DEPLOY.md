# Deploy on a new computer

Five steps. Steps 1–4 can be done by a Claude Code or agy session that manages the computer: paste the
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
./scripts/install.sh          # runs the self-test, then `agy plugin install ./plugin/agy-mail`
agy plugin list               # shows: agy-mail (enabled, 0.5.1)
```

## 3. Stop the approval questions (optional)

Add these four lines to the `permissions.allow` list in `~/.gemini/antigravity-cli/settings.json`
(create `"permissions": {"allow": [...]}` if it isn't there):

```json
"mcp(agy-mail_mail/list_agents)",
"mcp(agy-mail_mail/send_message)",
"mcp(agy-mail_mail/read_messages)",
"mcp(agy-mail_mail/set_name)"
```

Or choose "always allow" the first time agy asks for each tool.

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

**Update**: `git pull && ./scripts/install.sh`, then restart agy sessions.
**Remove**: `./scripts/uninstall.sh`, then remove the four lines from step 3 if you added them.

## Prompt for the agent that manages the computer

```text
Install the agy-mail plugin from https://github.com/abdoulayesow/agy-send-message on this computer.
1. Clone it, read scripts/install.sh and plugin/agy-mail/agy_mail.py before running anything.
2. Run ./scripts/install.sh and show me the output of `agy plugin list`.
3. Ask me before adding the four mcp(agy-mail_mail/...) entries from docs/DEPLOY.md step 3 to
   ~/.gemini/antigravity-cli/settings.json; change no other agy setting.
4. Tell me to restart my agy sessions.
```
