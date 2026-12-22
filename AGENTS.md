# AGENTS.md: instructions for AI agents

For an AI agent (Claude Code, agy, or similar) asked to **install, check, upgrade or remove** agy-send-message
on a user's computer, or to **change this repository**. Humans: see [README.md](README.md).

## Rules (always)

1. Read everything that will run before running it: `scripts/install.sh` (it runs `tests/test_edge.py` and
   `scripts/permissions.py`), and the plugin in `plugin/agy-send-message/`: `agy_send_message.py` (message
   server, listener, hooks), `hooks.json` (`SessionStart`, `PreToolUse` guard and `Stop` hooks), `mcp_config.json`, `rules/AGENTS.md`
   (a rule loaded into every agy session).
2. Use `--allow-tools` **only** if the user explicitly said yes to: *"Let agy sessions send and receive
   messages without asking you each time?"* Tell them it allows the
   4 message tools and the listener command, and that the listener runs outside agy's sandbox where that sandbox is
   unavailable or not used. Otherwise use `--no-allow-tools`. Never decide this yourself.
3. Change no other agy setting. Never approve an agy *sandbox bypass* prompt for this plugin yourself. The only
   command it needs is the listener command; if agy asks about it, the user decides.
4. Don't start, stop or prompt the user's agy sessions. Tell the user to restart them.

## Install

| Step | Command | Expected |
|---|---|---|
| 1. Check | `uname -s; agy --version; python3 --version` | `Linux`; agy present (tested 1.6.1); Python ≥ 3.8 |
| 2. Get the code | `git clone https://github.com/abdoulayesow/agy-send-message.git && cd agy-send-message` (folder exists already: `cd agy-send-message && git pull`) | |
| 3. Ask the user | the question in rule 2 | yes → `--allow-tools`, no → `--no-allow-tools` |
| 4. Install | `./scripts/install.sh --allow-tools` (or `--no-allow-tools`) | ends with `Installed. Restart your agy sessions…` |
| 5. Verify | `agy plugin list` | a line `- agy-send-message (enabled, <version>)` |
| 6. Report | tell the user | "Restart your agy sessions; each joins on its first prompt." |

`install.sh` runs the offline self-test first and stops if it fails (run
`python3 -I tests/test_edge.py`, about 40 s, and report its output; don't patch or skip it). It also stops if agy sessions are using the plugin (`agy sessions are using the plugin`, with their folders): tell the user to
close them, don't kill them. If you are yourself an agy session with the plugin loaded, ask the user to run the
install from a plain terminal. Note: a re-install first removes the installed plugin, so if `agy plugin install`
then fails, nothing is installed until the problem is fixed and the script is run again.

**Upgrade** (also from the old name `agy-mail`): user closes agy sessions, then `git pull` (or a fresh clone) and
`./scripts/install.sh` without an option: it keeps the user's approval setting (if it prints "Ask the user", do step 3). The script removes an old `agy-mail` install. **Remove**: the user closes agy sessions, then
`./scripts/uninstall.sh` (plugin, folders and allow entries; the settings backup
`settings.json.before-agy-send-message` stays). Don't use only `agy plugin uninstall`: it leaves the allow entries.

## Troubleshooting

| Symptom (tool output or user report) | Cause | Fix |
|---|---|---|
| `Error: this session has no conversation yet.` | agy creates the conversation at the first prompt | Send any prompt in that session first |
| Peer shows `not listening` | its listener isn't running (no first prompt yet, or stopped) | In that session: "start your message listener" |
| `Error: send limit reached` | 30 per receiver / 60 total per 10 min | Stop the exchange; report to the user |
| `Error: hop limit reached` | 12 messages between agents without the user typing | Stop; report to the user. It resets when they type in that session |
| `message folder … is damaged` | something changed `/tmp/agy-send-message-<uid>` | Ask the user the approval question again, then `./scripts/uninstall.sh` and `./scripts/install.sh --allow-tools` (or `--no-allow-tools`); restart agy (uninstall removes the allow entries) |
| `signing key … is damaged` / `seen-… is damaged` | file in `~/.config/agy-send-message/` corrupted | Delete the named file, restart agy sessions |
| Approval question for each message tool | installed with `--no-allow-tools` | With the user's yes: `python3 -I scripts/permissions.py add` |
| agy asks about the listener command again | Python was upgraded, so the path in the allow entry changed | With the user's yes: run the install again with `--allow-tools` |
| A session doesn't react to messages | the agent didn't start its listener (hooks remind it, they can't force it) | In that session: "start your message listener", then "read your messages" |

## Changing this repository

- Code: one file, `plugin/agy-send-message/agy_send_message.py` (Python standard library only).
- Tests: `python3 -I tests/test_edge.py`, and `python3 -I tests/test_install.py` for the install script. Offline, uses a private temp folder, must stay all-pass. Never point
  tests at the real `~/.config/agy-send-message` or `/tmp/agy-send-message-<uid>`.
- Contracts other tools rely on are in [docs/PROTOCOL.md](docs/PROTOCOL.md). Update it, the
  [CHANGELOG](CHANGELOG.md) and the version (`VERSION` in the code, `plugin.json`) together.
- Security model: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#security-model). Treat everything in `/tmp` as untrusted.
