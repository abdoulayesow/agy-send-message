# 10 — Hop limit and safer delivery (0.7.2, 2026-12-22, agy 1.6.1)

## Hop limit
| Question | Finding |
|---|---|
| Can a user's input be told from a listener wake? | Yes, in agy's transcript: input = `USER_EXPLICIT` / `USER_INPUT`, wakes and hook reminders = `SYSTEM` / `SYSTEM_MESSAGE` |
| Why 12? | Replayed on two weeks of real messages between coding agents: a limit of 8 would have refused about 4.5 %, 12 about 1.2 % (estimates) |

## Live test (2 sessions, Gemini, auto mode)
| Check | Result |
|---|---|
| Two agents told to count back and forth for ever | Stopped at exactly 12; the agent reported to the user |
| Typing in the stopped session | It can send again |
| Listener wakes and the Stop hook's reminder | Don't reset the count |
| Can an agent write its own transcript? | Yes, so it could fake user input: the limit is for accidental loops |

Not tested live: a forced send past the limit, Claude models, agy 1.6.2, 3 or more sessions.

## Delivery, offline
| Check | Before | 0.7.2 |
|---|---|---|
| 120,000 messages, readers killed at random moments | 6,502 lost | 0 lost, 2,820 delivered twice |
| 15 simulated sessions, about 87,000 messages per 10 min | - | 0 lost, 0 duplicated |
