# Changelog

## 0.10.1 (2026-12-28)
- **New message status "read, then session ended"**: the receiver read the message and is gone, so nobody can say from here whether it did the
  work. Agents are told to check what was done before they ask again.
- **Mail for a closed session is kept until it is 24 h old**, and delivered when you resume that conversation. Before, it was deleted as soon as another
  session looked. The same after `/new`. New status "waiting (session closed, kept 24 h)". New messages to a closed session are refused, as before.
- A resumed session gets back the name you gave it, unless another session took it meanwhile.
- Conversations that share one agy server process no longer delete each other's waiting mail. Such a shared server is still not supported.
- A second session in a folder with a very long name gets a name; before, "no free name".
- The clock set back no longer blocks sending; before, the send and hop limits could stay on for about as long as the clock had moved.
- `all.`, `user-` and the like are refused as names, as `all` and `user` are.
- Deeply nested input no longer stops the message server.
- The guard hook allows only spaces, tabs and newlines around the listener command.
- The message format is unchanged. Until you restart them, sessions still on 0.10.0 can delete a closed session's mail.

## 0.10.0 (2026-12-26)
- **macOS**, on Macs with Apple's chip or Intel. The offline tests pass on both; tested with live agy
  sessions on a Mac with Apple's chip ([results](docs/research/13-macos-and-send-to-all.md)).
- **An agent that can't tell which session you mean asks you**, instead of sending to all of them. In live tests with 10 sessions, "tell the
  session that works on colours ..." woke all 9 others with 0.9.0, 5 of 5 times; now nobody, 5 of 5 times
  ([results](docs/research/13-macos-and-send-to-all.md)).
- If the system can't say whether a session is still open, its name and messages are kept; before, it could count as ended.
- Two open sessions can't have names that differ only in upper and lower case (`App`, `app`) when their disk ignores case, as on most Macs.
- If the message server doesn't recognise the process that started it as agy, its tools say so and change nothing.
- `agy-send-message settings` refuses when it can't tell whether an agent runs it.
- The message format is unchanged. **Upgrading from 0.9.0**: `agy-send-message update`, sessions can stay open; restart them when it suits you.

## 0.9.0 (2026-12-23)
- **Update while your agy sessions are open.** Sessions keep working on 0.8.0 until you restart them, and old and new ones can message each
  other. The guard hook is never missing during an update.
- **New command `agy-send-message`** (in `~/.local/bin`): `version`, `update` and `settings`. The plugin itself still never goes online.
- **Message status**: `list_agents` also shows what became of the session's last 20 messages: waiting, read, expired, not read (session
  ended) or unknown.
- **Settings**: hop limit, both send limits and how often an agent is reminded of its listener, within fixed bounds. Defaults unchanged.
- The code is now a package of small files with one topic each, started by the same `agy_send_message.py`. If it is damaged, the guard blocks
  commands that name the script instead of letting them through.
- One Python for the plugin and its allow entry, also with pyenv. If the entry named another one, the install replaces it.
- Clearer texts for agents on when to use `no_reply`: only if nobody has to act.
- A tool call with a misspelled argument (`noReply`) or a missing one does nothing and says so; before, a misspelled one was ignored.
- The guard also accepts the exact listener command with another `python3` given by its full path; agy asks about it unless you allowed it.
- Another user's agy sessions on the same computer no longer block the install.
- `uninstall.sh` stops while agy sessions are open and keeps your plugin settings.
- Tested live on two computers, with Gemini and Claude Sonnet 5.5 ([results](docs/research/12-upgrade-status-settings.md)).
- The message format is unchanged. **Upgrading from 0.8.0**: `git pull && ./scripts/install.sh`, sessions can stay open; afterwards
  `agy-send-message update` is enough. From 0.7.2 or older, close your agy sessions first.

## 0.8.0 (2026-12-22)
- **Messages that need no reply.** `send_message` has an optional `no_reply`: the message doesn't wake the receiver, which sees it
  at its next turn. News no longer costs an idle session a turn. New `PreInvocation` hook (about 0.02 s per model call).
- At the start of a turn, a session is also told of normal messages it missed, whether or not you allowed the message tools.
- Messages older than 24 h are reported as expired, no longer as forged.
- Easier updates: `install.sh` keeps your approval setting, names the open agy sessions if there are any (before the
  self-test, not after), and says what it is doing.
- Restart all agy sessions after the upgrade: 0.7.2 sessions don't see messages that need no reply.

## 0.7.2 (2026-12-22)
From feedback on the launch post, and offline worst-case tests on a second computer:
- **Hop limit: agent loops now end.** Each message carries a signed hop count. After 12 messages between agents without
  you typing, the next one is refused and the agent is told to report to you. Typing in a session resets its count.
  The docs said the send limits stop loops; they only slow them.
- Higher limits: 30 messages per receiver and 60 in total per 10 min (was 10 / 20), 16,000 bytes per message (was
  4,000). One read takes no further message after 32,000 bytes.
- **Format change**: messages have a new signed field `hops`; messages from older versions are rejected. Restart all agy
  sessions after the upgrade.
- **Fixed: messages could be lost if a session was killed while reading them**, or if the list of delivered messages couldn't
  be saved. They are now deleted only after the agent got them; in the worst case they arrive twice.
- Fixed: a listener whose message folder was replaced stayed deaf but was shown as listening.
- Fixed: after the clock moved back, waiting messages were rejected as forged.
- Fixed: with the signing key deleted, running sessions said "Sent" but newer ones rejected the messages.
- Fixed: one read could return over 300 KB if the messages were full of control characters.
- Fixed: a message made mostly of control characters was accepted by `send_message` but rejected by the receiver.
- Reminder files and expired seen lists of old conversations are deleted.
- Tests run on GitHub for every pull request; new [CONTRIBUTING.md](CONTRIBUTING.md).

## 0.7.1 (2026-12-21)
From a longer test on a second computer with Claude Sonnet 5.5 and Gemini sessions:
- **Fixed: a busy Claude session could leave a message unread.** agy may attach the listener's line to another
  command's result, and the agent took it for injected text. The line is now a plain status line, the rule and
  the session-start note say to expect it, and the `Stop` hook reminds the agent of waiting messages at the end
  of its turn, once per new mail, regardless of the 30-min limit; then once more if it forgets its listener.
- The `Stop` hook notices a stopped listener after 4 s instead of 15 s, and works after very long user messages.
- Guard hook: no longer blocks unrelated Python commands that use "wait", "-i" and a wildcard; blocks input it
  can't decode.
- A heartbeat with a future date no longer counts as a running listener.
- Answering **no** at install (or `--no-allow-tools`) now removes allow entries from an earlier yes.
- Docs corrected throughout, above all: where agy's sandbox is unavailable, signatures don't protect against a
  faked sender, and hooks can only remind an agent to run its listener.
- `send_message` names its two arguments in its description and in the empty-message error.

## 0.7.0 (2026-12-21)
From a test on a second computer where agy's terminal sandbox is unavailable (Ubuntu AppArmor default):
- **No approval questions, if you answer yes at install**: the install question now also allows the listener command
  (`command(<python> -I <plugin>/agy_send_message.py wait)`). agy treats that entry as a prefix, so a new
  `PreToolUse` guard hook blocks other commands that recognisably run the script (tested: `… wait > file` is blocked; agy
  itself still asks about the other parts of a combined command). The listener command now uses the full Python
  path. `uninstall.sh` removes the entry, also older listener entries. Install prints the entry.
- **Listener reminder**: a `Stop` hook asks the agent to start its listener at the end of a turn if it isn't
  running (at most once every 30 min per session; only if you allowed the listener, so it never triggers an
  unexpected approval question).
- `list_agents` and `send_message` say when your own listener isn't running, with the command to start it.
- The agent no longer hides the listener when you are asked to approve it.
- Tried and dropped: a `PreToolUse` hook answering "allow" doesn't skip agy 1.6.1's approval question.

## 0.6.1 (2026-12-21)
- Agent rule: reply on the same topic; don't answer messages that need no answer (stops agent ping-pong).
- Tool descriptions state what each tool returns; `send_message` reminds to send file paths, not contents.
- Install question now defaults to **no**: only `y`/`yes` adds the allow entries; unknown flags are refused;
  without a terminal it changes nothing and says to ask the user. The running-session check matches only
  processes of this plugin. `permissions.py` keeps the very first settings file as
  `settings.json.before-agy-send-message`.
- Every tool failure (damaged key, busy session list, …) comes back as a tool error text, not a protocol error.
- Docs for agents and builders: [AGENTS.md](AGENTS.md), [docs/PROTOCOL.md](docs/PROTOCOL.md),
  [docs/PATTERNS.md](docs/PATTERNS.md); shorter README.

## 0.6.0 (2026-12-21)
- **Renamed** from `agy-mail` to `agy-send-message`: plugin, tools (`agy-send-message_messages/<tool>`), folders.
  `install.sh` removes an old `agy-mail` install.
- `install.sh` asks once whether sessions may use the message tools without approval questions
  (`--allow-tools` / `--no-allow-tools`); `uninstall.sh` removes those entries. Helper: `scripts/permissions.py`.
- `install.sh` refuses to run while agy sessions use the plugin.
- Fixes from an adversarial review: folder permissions always reset (stops a forced wake loop); a planted file at
  the listener heartbeat no longer stops the listener; messages show their age; registry lock waits at most 5 s;
  more reserved names.

## 0.5.1
- A name stays claimed while its agy process runs; id-like names refused; a name and an id that point to
  different sessions are refused.

## 0.5.0
- Session list, names and folders come from a trusted store in `~/.config` (hidden from agy's sandbox) and
  `/proc`, no longer from `/tmp`. Names claimed atomically. Sessions register themselves every 2 s.
- Replay list kept on disk without a size cliff; a damaged list stops delivery instead of failing open.

## 0.4.0 (first public release)
- Signed messages (HMAC-SHA256, key hidden from agy's sandbox); new tool `read_messages` verifies them; the
  listener only announces mail.
- `send_message` to `all`.

## Before 0.4.0
Developed as `agy-mail` (unpublished): exit-to-wake listener, mailbox in `/tmp`, start-up hook, hardening.
See [docs/research/](docs/research/).
