# AGENTS.md: instructions for AI agents

For an AI agent (Claude Code, agy, or similar) asked to **install, check, upgrade or remove** agy-send-message
on a user's computer, or to **change this repository**. Humans: see [README.md](README.md).

## Rules (always)

1. Read everything that will run before running it: `scripts/install.sh` (it reads `scripts/find-python.sh`, runs `tests/test_edge.py`,
   `scripts/deploy.py` and `scripts/permissions.py`, and installs `scripts/cli.py` as the command `agy-send-message`), and the plugin in `plugin/agy-send-message/`: `agy_send_message.py` (starts the
   code) and `msgcode/` (message server, listener, hooks), `hooks.json` (`SessionStart`, `PreInvocation`, `PreToolUse` guard and `Stop` hooks), `mcp_config.json`, `rules/AGENTS.md`
   (a rule loaded into every agy session).
2. Use `--allow-tools` **only** if the user explicitly said yes to: *"Let agy sessions send and receive
   messages without asking you each time?"* Tell them it allows the
   4 message tools and the listener command, and that the listener runs outside agy's sandbox where that sandbox is
   unavailable or not used. Otherwise use `--no-allow-tools`. Never decide this yourself.
   On macOS also tell them: it is not yet tested there whether the guard blocks variations of the listener command, so no is safer for now.
3. Change no other agy setting. Never approve an agy *sandbox bypass* prompt for this plugin yourself. The only
   command it needs is the listener command; if agy asks about it, the user decides.
4. Don't start, stop or prompt the user's agy sessions. Tell the user to restart them.
5. The plugin's settings (`agy-send-message settings`) are the user's: don't change them or their file, tell the user the command.

## Install

| Step | Command | Expected |
|---|---|---|
| 1. Check | `uname -s; agy --version; python3 --version` | `Linux` or `Darwin` (macOS); agy present (tested on Linux: 1.6.1 to 1.6.4); Python ≥ 3.8. On a Mac without developer tools, `python3` opens a window that asks to install them: the user decides |
| 2. Get the code | `git clone https://github.com/abdoulayesow/agy-send-message.git && cd agy-send-message` (folder exists already: `cd agy-send-message && git pull`) | |
| 3. Ask the user | the question in rule 2 | yes → `--allow-tools`, no → `--no-allow-tools` |
| 4. Install | `./scripts/install.sh --allow-tools` (or `--no-allow-tools`) | ends with `Installed agy-send-message <version>. …` |
| 5. Verify | `agy plugin list` | a line `- agy-send-message (enabled, <version>)` |
| 6. Report | tell the user | "Restart your agy sessions; each joins on its first prompt." |

`install.sh` runs the offline self-test first and stops if it fails (run
`python3 -I tests/test_edge.py`, about half a minute, and report its output; don't patch or skip it). With agy sessions open it upgrades 0.8.0 or newer and lists the sessions to restart. If it stops with
`this version can't be installed while they are open`, tell the user to close the listed sessions, don't kill them. If you are
yourself one of them, ask the user to run the install from a plain terminal. If an upgrade is interrupted, run
`git pull && ./scripts/install.sh` in the clone, or use a fresh clone (`update` may already see the new version and do nothing; an
old clone would install the old version).

**Upgrade**: `agy-send-message update`. If that command doesn't exist (0.8.0 or older): `git pull` (or a fresh clone) and
`./scripts/install.sh` without an option. Both keep the user's approval setting (if it prints "Ask the user", do step 3). Sessions may
stay open from 0.8.0 on; from an older version (also the old name `agy-mail`, which is removed) the user closes them first. **Remove**: the user closes agy sessions, then
`./scripts/uninstall.sh` (plugin, command, folders and allow entries; the user's plugin settings and the backup
`settings.json.before-agy-send-message` stay). Don't use only `agy plugin uninstall`: it leaves the allow entries.

## Troubleshooting

| Symptom (tool output or user report) | Cause | Fix |
|---|---|---|
| `Error: this session has no conversation yet.` | agy creates the conversation at the first prompt | Send any prompt in that session first |
| Peer shows `not listening` | its listener isn't running (no first prompt yet, or stopped) | In that session: "start your message listener" |
| `Error: send limit reached` | 30 per receiver / 60 total per 10 min, unless the user set other limits | Stop the exchange; report to the user |
| `Error: hop limit reached` | 12 messages between agents without the user typing, unless the user set another limit | Stop; report to the user. It resets when they type in that session |
| `message folder … is damaged` | something changed `/tmp/agy-send-message-<uid>` | Ask the user the approval question again, then `./scripts/uninstall.sh` and `./scripts/install.sh --allow-tools` (or `--no-allow-tools`); restart agy (uninstall removes the allow entries) |
| `signing key … is damaged` / `seen-… is damaged` | file in `~/.config/agy-send-message/` corrupted | Delete the named file, restart agy sessions |
| Approval question for each message tool | installed with `--no-allow-tools` | With the user's yes: `python3 -I scripts/permissions.py add` |
| agy asks about the listener command again | The allow entry and the plugin name different Pythons (session started before an upgrade, or an install from an older version) | Restart the session; if it still asks, with the user's yes: run the install again with `--allow-tools` |
| `agy-send-message: … is damaged` from the command, or a plugin that can't load | incomplete or changed plugin files | Fresh clone, then `./scripts/install.sh` |
| `does not recognise the process that started its server as agy` | the message server wasn't started by a process called `agy`, or the system didn't say | Restart that agy session; if it stays, report it with the agy version and the system |
| `needs a working Python 3.8+` on a Mac | neither Apple's command line tools nor another Python was found | The user runs `xcode-select --install` or installs Homebrew's Python, then the install again |
| `can't use the Python interpreter …` on a Mac | Homebrew's Python isn't linked: its real path has an `@` | The user runs `brew link python3` or `xcode-select --install`, then the install again |
| `settings are for you, not for agents` | an agent ran `agy-send-message settings` | The user runs it in a terminal |
| A session has no message tools at all, although `agy plugin list` shows the plugin | agy sometimes doesn't start plugin servers right after its own start (seen once with agy 1.6.2) | Restart that session |
| A session doesn't react to messages | the agent didn't start its listener (hooks remind it, they can't force it) | In that session: "start your message listener", then "read your messages" |

## Changing this repository

- Code: `plugin/agy-send-message/msgcode/`: one topic per file, `__init__.py` explains the data (Python standard library only), started by `agy_send_message.py`, which also answers
  safely if the package can't be loaded.
- Tests: `python3 -I tests/test_edge.py`, and for the scripts `tests/test_install.py`, `tests/test_deploy.py` (upgrade) and
  `tests/test_cli.py` (command), started the same way. Offline, uses a private temp folder, must stay all-pass. Never point
  tests at the real `~/.config/agy-send-message` or `/tmp/agy-send-message-<uid>`.
- The checks are in `tests/edge/t_<topic>.py`; run one topic with `python3 -I tests/test_edge.py <topic>`. A new check also needs its
  name in `tests/edge/checks.txt`. Changes to the runner: `python3 -I tests/test_runner.py`.
- Contracts other tools rely on are in [docs/PROTOCOL.md](docs/PROTOCOL.md). Update it, the
  [CHANGELOG](CHANGELOG.md) and the version (`VERSION` in `msgcode/base.py`, `plugin.json`) together.
- Every change of the message format, or of a file two sessions share: raise `SAME_FORMAT_SINCE` in `scripts/deploy.py`, so that it isn't
  installed under open sessions that don't understand it.
- Security model: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#security-model). Treat everything in `/tmp` as untrusted.
