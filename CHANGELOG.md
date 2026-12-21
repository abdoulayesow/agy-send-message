# Changelog

## 0.7.0 (2026-12-21)
From a test on a second computer where agy's terminal sandbox is unavailable (Ubuntu AppArmor default):
- **No approval questions**: the install question now also allows the listener command
  (`command(<python> -I <plugin>/agy_send_message.py wait)`). agy treats that entry as a prefix, so a new
  `PreToolUse` guard hook blocks any other command that runs the script (tested: `… wait > file` is blocked; agy
  itself still asks about the other parts of a combined command). The listener command now uses the full Python
  path. `uninstall.sh` removes the entry, also older listener entries. Install prints the entry.
- **Listener always starts**: a `Stop` hook asks the agent to start its listener at the end of a turn if it isn't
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
