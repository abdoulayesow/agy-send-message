# Deploy on a new computer

Five steps. Steps 1–3 can be done by a Claude Code or agy session that manages the computer: paste the
prompt at the end.

## 1. Check the requirements

```sh
uname -s            # Linux, or Darwin (macOS)
agy --version       # Antigravity CLI (tested: 1.6.1 to 1.6.4 on Linux, 1.6.4 on macOS)
python3 --version   # 3.8 or newer (or /usr/bin/python3 is)
```

**On a Mac** without a Python, the last command opens Apple's window that offers the command line tools: install them (also
`xcode-select --install`), or Homebrew's Python. The plugin's offline tests pass on macOS 26 (Apple chip) and 15 (Intel); live
agy sessions were tested on macOS 26 (Apple chip).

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
"command(/usr/bin/python3 -I /home/<you>/.gemini/config/plugins/agy-send-message/agy_send_message.py wait)"
```

The last one is the listener (the plugin's Python and your home folder are filled in). agy treats it as a prefix, so the
plugin also ships a guard hook that blocks commands that recognisably run its script with Python, other than the
exact listener command (tested on Linux and macOS: `… wait > some-file` is blocked). agy itself checks each part of a combined command (`… wait & other`)
and keeps asking about the other part. If the guard hook times out (10 s) or can't start, agy lets the command
through. On macOS the guard was tested only without these entries (`--no-allow-tools`).

The install writes one Python into the plugin and the entry, so that agy and the installer can't end up with different ones. It takes
the first of these that is 3.8 or newer:

| System | Order |
|---|---|
| Linux | `/usr/bin/python3`; the real file behind `python3` on your `PATH` (not a pyenv shim) |
| macOS | Apple's command line tools (`/Library/Developer/CommandLineTools/usr/bin/python3`); Homebrew (`/opt/homebrew/bin/python3`, then `/usr/local/bin/python3`); the real file behind `python3` on your `PATH`, if its path has no `@` (else `brew link python3`); the real file behind `/usr/bin/python3` (Xcode) |

On macOS the entry above therefore starts with another path, and your home folder is `/Users/<you>`.

After a Python upgrade: nothing to do with `/usr/bin/python3`, Apple's or Homebrew's path from the table. With another Python (the entry names a file such as
`…/python3.12`), if that file is gone, run `./scripts/install.sh` again.

Answering no also removes these entries if an earlier install added them. agy then asks before each tool the first time in each conversation, and before each start of the
listener when it can't use its sandbox (see below).

**Where agy's terminal sandbox is unavailable** (agy logs *"Terminal sandbox unavailable: AppArmor restricts
unprivileged user namespaces"*, the default on some Ubuntu versions), or outside agy's default auto mode, the
listener runs outside the sandbox. It only touches its own message folder in `/tmp`. Don't turn the AppArmor
protection off for this.

On such a computer, agent commands run as your user: any command you approve could read the plugin's signing key and
fake a sender. Rely on agy's approval questions there, not on the signatures. In auto mode on a computer where the sandbox works, the allowed listener still runs inside
it (tested on Linux).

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
| "Has agy-web read my message?" | Waiting (also for a closed session), read, expired, not read (session ended), read, then session ended, or unknown |

**Update**: `agy-send-message update`. It downloads the newest release from GitHub into a temporary folder, runs its self-test
and installs it. If something fails, it says so and which version is installed. It keeps the approval setting from step 3
(`./scripts/install.sh --allow-tools` or `--no-allow-tools` changes it). Without that command (0.8.0):
`git pull && ./scripts/install.sh`.

**agy sessions can stay open during an update** from 0.8.0 or newer. Each keeps its version of the message tools until you
restart it, and old and new sessions can message each other; the guard hook is the new one at once. From 0.7.2 or older, or for a
later version that changes the message format, the install lists the open sessions and stops: close them first.

**Settings**: `agy-send-message settings` ([list](../README.md#settings)), stored in `~/.config/agy-send-message/settings.json`.
A missing or wrong value in that file means the default.

If `~/.local/bin` is not on your `PATH`, the install says so: start the command as `~/.local/bin/agy-send-message`. If another
program of that name is already there, it is left alone and the command isn't installed.

**Upgrading from agy-mail (before 0.6.0)**: close your agy sessions and run `./scripts/install.sh`: it removes
the old plugin, its folders and (whether you answer yes or no) its old entries. If you had
chosen "always allow" in agy itself for a broader command, such as anything starting with `python3`, remove that by hand.

**Remove**: close your agy sessions, then `./scripts/uninstall.sh` (also removes the step 3 entries and the command; your
plugin settings and the backup `settings.json.before-agy-send-message` stay). Don't use only `agy plugin uninstall`: the listener entry would stay
without its guard.

## Prompt for the agent that manages the computer

```text
Install agy-send-message on this computer by following
https://github.com/abdoulayesow/agy-send-message/blob/main/AGENTS.md
Ask me the approval question it describes before running the install. Change no other agy setting.
```
