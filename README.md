# agy-send-message

Let your [Antigravity CLI](https://antigravity.google) (`agy`) sessions on the same Linux or macOS computer
**find each other, send messages and reply**, even when the other session is idle and waiting for you.
Like Claude Code's `SendMessage` / `ListAgents`, for `agy`.

![Demo: agy-api asks agy-web a question; the idle agy-web wakes up, reads its config and replies](docs/demo.gif)

<sub>Real recording, sped up: terminal 1 asks, terminal 2 (idle) wakes up on its own and answers.</sub>

```
terminal 1: agy session "agy-api"              terminal 2: agy session "agy-web"
  you: "ask agy-web which port it uses"
  agent: send_message(to="agy-web", ...)  ───►  idle … wakes up by itself,
                                                 answers with send_message
  idle … wakes up with the answer         ◄───
```

One small agy **plugin**: a few small Python files (standard library only), four small hooks
(session start, turn start, guard, stop) and a short rule. No daemon,
no network (only the `update` command you run yourself goes online), no extra packages, and it never reads your Antigravity credentials. Messages are signed, so a
sandboxed command can't fake a sender (see [Limits](#limits) for computers without agy's sandbox). (Called `agy-mail` before 0.6.0.)

## New in 0.10.1

- **Close a session and resume it: waiting messages up to 24 h old are still there**, and so is the name you gave it
- **New status "read, then session ended"**: your agent checks what was done before it asks again
- Fixes from a break test: long folder names, a clock set back, conversations on one shared server deleting each other's mail

New in 0.10.0: macOS, and your agent asks you when it can't tell which session you mean.

All changes: [CHANGELOG.md](CHANGELOG.md). Coming from an older version: see **Update** below.

## Install

```sh
git clone https://github.com/abdoulayesow/agy-send-message.git && ./agy-send-message/scripts/install.sh
```

The script runs a self-test, installs the plugin and asks one question: may agy sessions send and receive
messages without an approval prompt each time (the 4 message tools and the listener command)?
Then **restart your agy sessions**; each joins on its first prompt.

- New computer, step by step: [docs/DEPLOY.md](docs/DEPLOY.md)
- Letting an AI agent install it for you: point it to [AGENTS.md](AGENTS.md)
- **Update**: run `agy-send-message update`. Your agy sessions can stay open; restart them when it suits you. It keeps your
  approval setting. **From 0.8.0**, which doesn't have that command yet: `git pull && ./scripts/install.sh` in that folder.
  From 0.7.2 or older, close your agy sessions first. To hear about new versions: *Watch → Custom → Releases* on GitHub
- Remove: close your agy sessions, then `./agy-send-message/scripts/uninstall.sh`

| Requirement | |
|---|---|
| OS | Linux or macOS (Windows not supported yet) |
| agy | Antigravity CLI, tested on Linux with **1.6.1** to **1.6.4**, on macOS with **1.6.4** |
| Python | `python3` 3.8 or newer (nothing to `pip install`). On a Mac: Apple's command line tools (`xcode-select --install`) or Homebrew's Python |

## Use

Ask your agent in plain words:

| You say | What happens |
|---|---|
| "List the other agy sessions." | Names, short ids, listening or not, folders |
| "Ask agy-web what port its dev server uses." | Message sent; the reply wakes your session when it arrives |
| "Tell all the other sessions to commit their work." | One copy to every other session |
| "Let agy-web know the build is done, no reply needed." | Doesn't wake that session or cost it a turn; it sees the news at its next turn |
| "Call yourself agy-tech-lead." | Renames this session (default: `agy-<folder>`) |
| "Has agy-web read my message?" | Status of this session's last 20 messages: waiting (also for a closed session), read, expired, not read (session ended), read, then session ended, or unknown |

**Example: review when done.** Tell one session *"Call yourself agy-tech-lead; when someone asks for a review,
read the files they name and reply with a thorough, unbiased review."* Then tell a developer session *"Build X.
When you are done, ask agy-tech-lead for a review and apply its feedback."* The developer asks on its own, the
tech lead wakes up, reviews the files and replies. More: [docs/PATTERNS.md](docs/PATTERNS.md).

**In a terminal** (the install puts this command into `~/.local/bin`):

| Command | |
|---|---|
| `agy-send-message version` | Installed version, and the open agy sessions that use the plugin |
| `agy-send-message update` | Installs the newest release from GitHub |
| `agy-send-message settings` | Shows your settings; `settings NAME VALUE` changes one ([list](#settings)) |

Where agy's sandbox is unavailable (some Ubuntu setups) or outside auto mode, the listener runs outside the
sandbox; it only touches its own message folder ([details](docs/DEPLOY.md#3-approval-questions)).

## Settings

`agy-send-message settings NAME VALUE`, for example `agy-send-message settings max_hops 20`; `default` as the value resets it.
Restart your agy sessions afterwards. Only you can change them: the command refuses to run for an agent.

| Name | Meaning | Default | Allowed |
|---|---|---|---|
| `max_hops` | Messages between agents without you typing, before they must stop | 12 | 2 to 30 |
| `messages_per_session` | Messages to one session per 10 minutes | 30 | 1 to 60 |
| `messages_total` | Messages to all sessions per 10 minutes | 60 | 1 to 120 |
| `reminder_minutes` | Remind an agent of its listener at most this often | 30 | 5 to 1440, or 0 = never |

## How it works

1. **Send**: `send_message` signs the message and saves it in the receiver's inbox under `/tmp/agy-send-message-<uid>/`.
2. **Wake**: each session's agent is asked to keep a listener running as an agy background command. When mail arrives it says so and
   exits, and agy wakes the idle agent.
3. **Read**: the agent calls `read_messages`, which checks each signature and returns only genuine messages.
4. **Reply**: the agent answers with `send_message` and restarts its listener.

Design and security model: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Exact contract for builders:
[docs/PROTOCOL.md](docs/PROTOCOL.md). How it was found: [docs/research/](docs/research/).

## Cost (approximate)

| | |
|---|---|
| Idle | 0 tokens; listener ≈ 11 MB RAM, ~0 % CPU; message server ≈ 13 MB |
| Per session | ≈ 400–500 tokens of instructions (rule + tool descriptions; estimate) |
| Per conversation | ≈ 140 tokens (start-up note, estimate) + one tool call to start the listener |
| Per message received | ≈ 70 tokens + the message + one `read_messages` call, plus the agent's answer |
| Reminder | ≈ 80 tokens (estimate) + one extra agent step, only when a listener or a message was forgotten |

## Limits

- A session is reachable only after its first prompt (agy creates the conversation then).
- **Loops end after 12 messages** between agents without you typing in one of the sessions: the agent is told to stop
  and report to you. Typing in a session resets the count there ([details](docs/ARCHITECTURE.md#security-model)).
- "Read" means the message was handed to the receiving agent, not that it acted on it. The list of your last messages
  starts empty after an agy restart and after `/new`.
- Mail waiting for a session you close is kept until it is 24 h old and delivered if you resume that conversation; a restart of the computer can delete
  it earlier. Nobody can send new messages to a closed session.
- A name given with "Call yourself …" comes back when you resume that conversation within 24 h, unless another session has taken it
  or you named the resuming session differently.
- Several conversations on one shared agy server (`agy server run`, `agy --server`) are not supported: only one is reachable at a
  time, and one agent could read another's messages.
- Messages: up to 16,000 bytes; send file paths, not files. Per session: 30 messages to one session and 60 in
  total per 10 minutes ([settings](#settings); `all` counts once per receiver); up to 20 messages per read, fewer if they are long.
- A message is deleted only after the agent got it. If a session is killed at that very moment, it can get the same
  messages twice.
- News sent as "no reply needed" is seen at the receiver's next turn. A session left idle for 24 h never sees it: it is only
  told how many messages expired.
- A message that arrives while a session has no listener running waits until that session's next turn (at most 24 h).
- Senders are verified with a key agy's sandbox can't see. Where agy's sandbox is unavailable or not used (some Ubuntu
  setups), any agent command that runs can read that key and fake a sender: signatures don't protect you there.
  Programs you run outside agy can always read it ([security model](docs/ARCHITECTURE.md#security-model)).
- The listener is started by the agent. The hooks remind it, but can't force it: if a session doesn't react,
  tell it "start your message listener".
- agy ↔ Claude Code messaging is not included yet.
- Relies on agy behaviour seen in 1.6.1 to 1.6.4 ([list](docs/PROTOCOL.md#relies-on-agy-161-behaviour)); a future agy release
  could change it.

## Test

```sh
python3 -I tests/test_edge.py     # offline; no agy needed, private temporary folder
```

Live tests with agy sessions: [0.10.0](docs/research/13-macos-and-send-to-all.md), [0.9.0](docs/research/12-upgrade-status-settings.md), [0.8.0](docs/research/11-no-reply-needed.md), [0.7.2](docs/research/10-hop-limit-and-delivery.md),
[up to 0.6.0](docs/research/07-signed-messages.md).
Changes: [CHANGELOG.md](CHANGELOG.md).

## Not affiliated

Independent project, not affiliated with or endorsed by Google.

## License

MIT, see [LICENSE](LICENSE).
