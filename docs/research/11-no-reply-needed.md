# 11 — Messages that need no reply (0.8.0, 2026-12-22, agy 1.6.1)

Why: with many sessions, news that needs no answer still woke idle sessions and cost each a turn.

Live test (2 sessions, Gemini, auto mode):

| Check | Result |
|---|---|
| "Tell agy-test-B that the build has finished." | The agent chose `no_reply` by itself |
| The idle receiver | Stayed idle, listener kept running |
| Its next, unrelated question ("What is 3 + 3?") | The hook's note came first; the agent read the news, answered, and mentioned it. No reply sent |
| A question to that session | Sent as a normal message, woke it, answered |

Not tested live: Claude models, more than 2 sessions, news to all sessions.
