# 06 — Multi-session and edge-case tests, agy-mail 0.1.2 → 0.3.0 (2026-12-20/21)

> Historical log: counts and limits below are as of each version. Current behaviour: see the README and
> `tests/test_edge.py` (23 checks); v0.2.0 made sessions listed from their first prompt.

Live: 4 agy sessions (A in sandbox/a, B and C in sandbox/b, D in sandbox/a). Offline: `python3 -I tests/test_edge.py` (11/11).

| # | Case | How | Result |
|---|---|---|---|
| 1 | Round trip, both idle | A → B "KIWI" | PASS: B woke, replied; reply woke A |
| 2 | Two sessions in one folder | C started in sandbox/b, no name set | PASS: auto-named `agy-b-2` |
| 3 | Fan-out / fan-in | A → agy-b + agy-b-2 in one turn | PASS: both replied; A woke once per reply (2 wakes) |
| 4 | Receiver "busy" | B running `sleep 45` | PASS: agy moved the long command to the background itself (foreground cap ~10 s); B answered while it ran |
| 5 | Unknown name | A → agy-a-2 | PASS: clear error listing live agents |
| 6 | Session never used a mail tool | D before set_name | **Not listed**: a session registers on its first mail tool call (limit, see below) |
| 7 | Registered but not listening | A → agy-d before D's listener | PASS: send says "not listening"; D got it the moment it started the listener, replied |
| 8 | Closed session | C closed, A → agy-b-2 | PASS: dropped from list, clear error |
| 9 | Empty / >4 KB message, send to self, name taken, bad characters in name | offline | PASS |
| 10 | Rate limit | 11 sends to one agent | PASS: 11th refused with "stop and report to your user" |
| 11 | Burst | 10 queued messages | PASS: delivered in one wake, in order; inbox emptied |
| 12 | Listener outside agy | no conversation id | PASS: refuses |
| 13 | Dead agy process | registry with dead pid | PASS: pruned |
| 14 | Two listeners in one session | code review | FIXED: the one that loses the race keeps waiting instead of waking with an empty message |

Limits found (not bugs):
- A session is invisible until it makes one mail tool call, and can only be woken after it started its listener.
- Each reply is a separate wake (tokens ≈ one short turn per reply).
- Not covered: `/new` conversation inside the same agy (old listener stays bound to the old conversation);
  agy restart with `--continue` (registry re-created on next tool call — expected to work).

## v0.2.0 — auto-start and /new (2026-12-21) — PASS
- SessionStart hook (`hooks.json` → `agy_mail.py session-start`): registers the conversation (agy pid found by
  walking the parent chain) and injects one short system note asking the agent to start its listener.
  Test: B's first prompt was "What is 2+2?" → B started the listener silently and answered "Four"; listed at once.
- One registry entry per agy process: after `/new` the old conversation's entry is replaced and the name kept.
  Test: `/new` in B, then A → agy-b "reply LEMON" → reached the new conversation, reply came back.
- Known leftover: the old conversation's listener keeps sleeping (≈10 MB) until agy exits. It receives nothing
  (its entry is gone). Not killed on purpose: a finishing background task could wake the old conversation and
  spend tokens.
- Still needs one first prompt: a session that was opened but never prompted has no conversation yet.

## v0.3.0 — fixes from two adversarial reviews (2026-12-21) — PASS
| Finding | Fix |
|---|---|
| Two listeners could both print the same message | Each message is claimed by an atomic rename before reading |
| Old listener (after `/new`) never exits | Exits 60 s after its registry entry disappears, telling the agent not to restart it |
| Unlimited messages per wake (anyone can drop files) | Max 20 per wake; the rest are announced and delivered on the next run |
| Same-name race | `list_agents` shows a short id; `send_message` accepts the id |
| Home dir behind a symlink | Presence path resolved with `realpath` |
| pid reuse keeps dead sessions listed | Registry pid must belong to an `agy` process |
| Malformed MCP request could kill the server | Every request handled in a guard; JSON-RPC error instead |
| One unreadable presence lock hid the conversation | Per-lock error handling |
| Dead sessions' inboxes never removed | Pruned with their registry entry |
| Self-test could touch the real mailbox / leave temp dirs / write bytecode | Private temp mailbox, cleaned up, no bytecode |

Measured: MCP server 13 MB max RSS flat over 9,000 list+send calls (no heap growth, 4 fds); listener 11.5 MB,
0 % CPU, flat over 60 s. Token overhead: rule ~140 + tool definitions ~160 per session, start note ~60 per
conversation, ~70 per delivery plus the message and the agent's reply turn. Live: 0.3.0 round trip (PLUM) PASS.
Non-auto modes: `--mode accept-edits` asks before running the listener (no sandbox): choose "always allow"
for that command once.
## v0.3.1 — final review fixes (2026-12-21) — PASS
- Self-test was timing-dependent (could fail the installer): two-listener test made deterministic; 23/23 on 8 runs.
- `read_json` now treats any parse error (incl. RecursionError from `[[[[…`) as junk → one planted file can't
  break the tools or the listener.
- Damaged mailbox → listener prints one "do not restart" line instead of crashing (no restart loop).
- Name/id/file patterns end with `\Z` (a trailing newline matched `$`).
- MCP server started with `python3 -I`.
- Live: dev/tech-lead workflow — "agy-dev" wrote prime.py, asked "agy-tech-lead" for a review on its own,
  got it, applied it, added tests. `/new` in the tech-lead session: old listener gone within 80 s, the new
  conversation saw no stray message.
