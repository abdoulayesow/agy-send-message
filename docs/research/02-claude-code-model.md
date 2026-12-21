# 02 — Claude Code cross-session messaging (reference model, 2026-12-20)

Source: https://code.claude.com/docs/en/cross-session-messaging.md (+ channels, hooks, headless pages)

| Topic | How Claude Code does it |
|---|---|
| Discovery | Each session binds an inbox Unix socket (path in `/status` "Peer address", env `CLAUDE_CODE_MESSAGING_SOCKET`); registry records in `~/.claude/sessions/<pid>.json`. On this machine sockets are in `/run/user/<uid>/cc-socks/`; docs mention fallback `/tmp/cc-socks-<uid>`. `/list-agents` (alias `/peers`) |
| Names | `/rename` or `--name`, else auto; duplicates disambiguated by cwd / short id |
| Idle target | "Claude Code starts a new turn with the message" |
| Busy target | Read between tool calls; otherwise held ("Waiting to be delivered") |
| Gate | `crossSessionInbound` = accept / hold / refuse |
| Outside programs | Channels (MCP push, research preview), or posting to the socket with `CLAUDE_CODE_MESSAGING_TOKEN` (meant for the session's own hooks/children). `claude -p --resume` runs a separate headless turn, not into the live session |

Implication: agent-bridge / comms implement this socket protocol (undocumented wire format) so agy sessions
look like Claude peers. Check: agent-bridge defaults to `/tmp/cc-socks`, this machine uses
`/run/user/<uid>/cc-socks` — may need its socket-dir setting for Claude ↔ agy.
