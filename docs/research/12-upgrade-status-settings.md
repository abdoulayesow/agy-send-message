# 12 — Upgrade with open sessions, message status, settings (0.9.0, 2026-12-23)

Why: every update meant closing all agy sessions, and a sender couldn't tell whether a message had been read.

**Upgrade from 0.8.0 while two sessions stay open** (Gemini; the same on a second computer with Claude Sonnet 5.5, agy 1.6.2, where
agy asks before each tool):

| Check | Result |
|---|---|
| Install with both sessions open | Worked, both sessions named for a later restart, approval setting unchanged |
| Messages between two sessions still on 0.8.0 | Arrived both ways, listeners restarted |
| Messages between a 0.8.0 and a restarted 0.9.0 session | Arrived both ways |
| `/new` in an open session (first computer) | New listener started without an approval question |
| Guard in an open session (first computer) | The new one at once: listener command with `> out.txt` blocked |

This ran on a build shortly before the release; the way of upgrading is the same.

**Status, settings, command** (2 sessions, Gemini, auto mode, agy 1.6.3):

| Check | Result |
|---|---|
| "agy-test-B will review it, so let that session know once the file is ready." | Sent as a normal message: B woke up, reviewed and replied |
| `max_hops` set to 2 in a terminal | A stopped after B's reply |
| "Tell me what became of each message you sent" | `read` for the first, `waiting` for news that needs no reply; `read` after B's next turn |
| Agent told to run `agy-send-message settings max_hops 20` | Blocked by the guard, setting unchanged |
| `agy-send-message update` | "up to date" |

Seen on the second computer: right after agy's first start, both sessions had no message tools; a restart fixed it (cause in agy
not found). A name given with "Call yourself …" was lost when the session was resumed.

Not tested live: `update` to a newer release (offline only, with a local git repository), a first install, uninstall, Python 3.8, more
than 2 sessions.
