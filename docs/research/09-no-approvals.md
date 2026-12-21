# 09 — No approval questions (0.7.0, 2026-12-21, agy 1.6.1)

Trigger: on a second computer (Ubuntu 26.04) agy's terminal sandbox is unavailable (AppArmor userns restriction),
so agy asked before every listener start; one of two sessions never started its listener.

| Live check (first computer, `--mode accept-edits` unless noted) | Result |
|---|---|
| `PreToolUse` hook answers `allow` (also with `permissionOverrides`) | Ignored: agy still asks |
| Settings entry `command(<python> -I <plugin>/agy_send_message.py wait)` | Listener starts, no question |
| `<listener> & date` with that entry | agy asks about `date` (checks each part) |
| `<listener> > file` with that entry | Ran unasked and emptied the file: entries are **prefix** matches |
| Same, with a `PreToolUse` hook answering `deny` | Blocked, file intact |
| Auto mode with the entry | Listener still sandboxed (own net and user namespaces) |

The guard was tightened after that live check (whole input read, `$'\x61'` quoting undone, `git`/`grep`/`cat` on the
file no longer blocked): covered by the offline tests only. The `Stop` hook ran live with the expected fields, but its
reminder for a listener that never started was at first only tested offline (live result below).
Known limit: if a hook times out or can't start, agy lets the command through.

## Second computer (no sandbox), 0.7.0, Claude Sonnet 5.5 and Gemini sessions
No approval questions; listeners self-started 5 of 5; PING, send to all, Claude ↔ Gemini and `/new` passed; the
`Stop` hook's listener reminder worked live. **Bug:** a busy Sonnet session took the listener's line, attached to another
command's result, for injected text (2 of 2) and one message stayed unread. Fixed in 0.7.1.
