# 13 — macOS, and agents that sent to all (0.10.0, 2026-12-24 to 2026-12-26)

## Sent to all by mistake
Why: a request that describes a session instead of naming it reached every session.

Live on Linux, 10 sessions, agy 1.6.4, Gemini. Counted from message files and listeners:

| Request | 0.9.0 woke | Build before 0.10.0 woke |
|---|---|---|
| Receiver described, not named ("the session that works on colours"), 5 times | all 9, 5 of 5 times | nobody, 5 of 5 times: the agent showed the list and asked |
| The user then answers with the name (once) | not tried | only that session |
| Question to one named session | that one | that one |
| "Tell all the other sessions that lunch is at noon." | nobody (no reply needed) | nobody (no reply needed); all 9 got it |
| "Ask all the other sessions which folder they work in." | all 9 once, 9 answers | all 9 once, 9 answers |

Cause: `list_agents` shows name, folder and state, not what a session works on. The agent couldn't match the description and used `"all"`.
Only texts changed: the rule and the description of `send_message`.

Not tested: other models, long sessions, several sessions asking at once.

## macOS
Checked on a Mac (macOS 26, Apple chip, agy 1.6.4), with another build of this plugin installed, not this version:

| Check | Result |
|---|---|
| A finished background command wakes the idle agent | Yes |
| `/tmp` in agy's sandbox | Readable; a write reported success |
| `~/.config` in the sandbox | Refused, as wanted: the signing key is there |
| `ps` in the sandbox | Refused, so the plugin doesn't use it |
| The system calls the plugin uses, on 7 open agy processes | Each holds exactly 1 presence lock; under 1 ms per process |
| Disk | Ignores upper and lower case |

The offline tests, installer included, pass on GitHub's Macs with Apple's Python 3.9: macOS 26 (Apple chip) and 15 (Intel).

Not tested: this version in live agy sessions on a Mac, its hooks and approval entries there, and Apple's Python inside agy's sandbox.
