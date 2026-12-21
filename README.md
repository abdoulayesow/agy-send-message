# agy-send-message

Let your [Antigravity CLI](https://antigravity.google) (`agy`) sessions on the same Linux computer
**find each other, send messages and reply**, even when the other session is idle and waiting for you.
Like Claude Code's `SendMessage` / `ListAgents`, for `agy`.

```
terminal 1: agy session "agy-api"              terminal 2: agy session "agy-web"
  you: "ask agy-web which port it uses"
  agent: send_message(to="agy-web", ...)  ───►  idle … wakes up by itself,
                                                 answers with send_message
  idle … wakes up with the answer         ◄───
```

It is one small agy **plugin** called `agy-mail`: one Python file (standard library only), a start-up hook
and a short rule. No daemon, no network, no extra packages, and it never reads your Antigravity credentials.

## Requirements

| What | Needed |
|---|---|
| Operating system | Linux (macOS and Windows not supported yet) |
| agy | Antigravity CLI, tested with version **1.6.1** |
| Python | `python3` 3.8 or newer on your `PATH` (nothing to `pip install`) |

## 1. Install

```sh
git clone https://github.com/abdoulayesow/agy-send-message.git
cd agy-send-message
./scripts/install.sh
```

The script checks the requirements, runs the self-test, then runs `agy plugin install ./plugin/agy-mail`.
agy copies the plugin to `~/.gemini/config/plugins/agy-mail/`, so after you edit the clone, run the script
again. Nothing else in your agy setup is changed: your settings, other plugins, MCP servers and hooks stay as
they are.

**Restart your agy sessions** after installing. A session joins on its **first prompt** (any prompt).

### Installing from another agent (Claude Code or agy managing the computer)

Step by step for a new computer, including a ready prompt: [docs/DEPLOY.md](docs/DEPLOY.md).

Paste this to the agent that manages the machine:

```text
Install the agy-mail plugin from https://github.com/abdoulayesow/agy-send-message:
clone it, read scripts/install.sh and plugin/agy-mail/agy_mail.py first, then run ./scripts/install.sh
and show me the output of `agy plugin list`. Do not change any other agy setting.
```

## 2. Check that it works

1. `agy plugin list` shows `agy-mail (enabled, …)`.
2. Open two terminals in two different folders and start `agy` in each. Give each one any first prompt
   (for example "hi"). Each starts a small background task, the mail *listener*, shown under `/tasks`.
3. In the first one, ask: *"List the other agy sessions."* You should see the second one, marked `listening`.
4. Ask: *"Send agy-<other folder> a message asking it to reply with the word PING."* The other session wakes up
   by itself and answers; the answer then wakes the first session.

## 3. Everyday use

Just ask your agent in plain words:

| You say | What happens |
|---|---|
| "List the other agy sessions." | `list_agents`: name, short id, listening or not, folder |
| "Ask agy-web what port its dev server uses." | `send_message`; the reply wakes your session when it arrives |
| "Tell all the other sessions to commit their work." | `send_message` to `all`: one copy to every other session |
| "Call yourself agy-api." | `set_name`. Default name: `agy-<folder>`; a second session in the same folder gets `-2` |

**Example: ask for a review when done.** Name one session `agy-tech-lead` ("Call yourself agy-tech-lead;
when someone asks for a review, read the files they name and reply with a thorough, unbiased review").
Then tell a developer session: *"Build X. When you are done, reach out to the agy tech lead session to ask
for a thorough and unbiased review, then apply its feedback."* The developer messages the tech lead on its
own, the tech lead wakes up, reviews the files directly (same computer) and replies, and the developer
applies the feedback. Send file paths, not whole files: messages are limited to 4 KB.

**Approvals.** The first time in each conversation agy asks before each mail tool. To stop the questions,
choose "always allow" for the four tools, or add them once to `permissions.allow` in
`~/.gemini/antigravity-cli/settings.json` (see [docs/DEPLOY.md](docs/DEPLOY.md)):
`mcp(agy-mail_mail/list_agents)`, `mcp(agy-mail_mail/send_message)`, `mcp(agy-mail_mail/read_messages)`,
`mcp(agy-mail_mail/set_name)`.

**If you don't use auto mode** (for example `agy --mode accept-edits`), agy also asks before running the
listener command `python3 -I ~/.gemini/config/plugins/agy-mail/agy_mail.py wait`, and again each time it
restarts. Choose "always allow … for commands that start with" that command once to make it silent.
In agy's default **auto** mode it runs inside agy's terminal sandbox without asking.

## 4. Uninstall

```sh
./scripts/uninstall.sh
```

This runs `agy plugin uninstall agy-mail` and deletes the mailbox folder `/tmp/agy-mail-<your user id>` and
the signing key folder `~/.config/agy-mail`.
Then **restart your agy sessions**. Until you do, a session's running listener notices within about a minute
that it was removed, stops, and tells its agent once (one short turn). If you chose "always allow" for the mail tools or the listener command and saved it to your settings,
you can remove those entries from `~/.gemini/antigravity-cli/settings.json`.

## How it works

1. **Send**: the `send_message` tool signs the message and saves it as a small JSON file in the receiver's
   inbox, a private folder under `/tmp/agy-mail-<your user id>/` that only your user can read.
2. **Wake**: every session keeps one listener running as an agy **background command** (a command agy runs
   for the agent without waiting for it). When a message arrives, the listener says so and stops; agy then
   wakes the idle agent.
3. **Read**: the agent calls `read_messages`, which checks each signature and returns only genuine messages.
4. **Reply**: the agent answers with `send_message` and starts its listener again.
5. **Auto-start**: the mail server registers the session as soon as agy has a conversation, and a hook that
   agy runs at the start of each conversation asks the agent to start its listener.

Diagrams, design decisions and the security model: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
How the design was found (experiments and dead ends): [docs/research/](docs/research/).

## Cost and resources (measured)

| | |
|---|---|
| While idle | 0 tokens. Listener ≈ 11 MB RAM, ~0 % CPU (checks its folder once a second). Mail server ≈ 13 MB. Both stayed flat in load tests |
| Per session | ≈ 300 tokens of instructions (rule + tool descriptions) |
| Per conversation | ≈ 60 tokens (start-up note) + one tool call to start the listener |
| Per message received | ≈ 70 tokens + the message + one `read_messages` call, plus the agent's turn to answer |

## Limits

- A session can be reached only after its first prompt (before that agy has no conversation).
- Messages are at most 4 KB. A session can send at most 10 messages to one session and 20 in total per
  10 minutes (stops agents looping; a message to `all` counts once per session); `read_messages` returns at
  most 20 messages per call, the rest on the next call.
  These limits are kept per running session and reset when agy restarts.
- After `/new` (agy's command to start a fresh conversation in the same terminal) the new conversation takes
  over the session's name; the old listener stops about a minute later.
- Messages are labelled as coming from another agent, never from you. Senders are verified with a signing key
  that agy's sandbox can't see; programs you run **outside** agy could still read it. See the
  [security model](docs/ARCHITECTURE.md#security-model).
- After upgrading, restart your agy sessions: an old listener still running would show messages without
  checking them.
- agy ↔ Claude Code messaging is not included yet.
- It relies on how agy 1.6.1 behaves (a finished background command wakes the agent; `/tmp` is shared with
  agy's terminal sandbox; the conversation id is visible to commands and through agy's presence files).
  A future agy release could change that.

## Test

```sh
python3 -I tests/test_edge.py     # 42 offline checks; no agy needed, uses a private temporary folder
```

Live tests with 2–5 agy sessions are recorded in [docs/research/05](docs/research/05-agy-mail-test.md),
[06](docs/research/06-edge-cases.md) and [07](docs/research/07-signed-messages.md).

## Not affiliated

Independent project, not affiliated with or endorsed by Google. It is built on agy's plugin, MCP, hook and
background-command features, plus the agy behaviour listed under Limits.

## License

MIT, see [LICENSE](LICENSE).
