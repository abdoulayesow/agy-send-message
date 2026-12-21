# Protocol (version 0.7.x)

The exact contract of agy-send-message, for anyone building on it (for example a bridge to another agent
tool). It may change before 1.0; changes are listed in the [CHANGELOG](../CHANGELOG.md). Source of truth:
`plugin/agy-send-message/agy_send_message.py`.

## Processes

| Process | Started by | Runs | Role |
|---|---|---|---|
| Message server: `agy_send_message.py mcp` | agy, one per agy process (plugin MCP server `messages`) | outside the sandbox | Tools, signing, verification, session list. A helper thread re-registers the session every 2 s |
| Listener: `agy_send_message.py wait` | the agent, as an agy background command | inside agy's terminal sandbox (outside it where the sandbox is unavailable or not used) | Waits for message files, then prints one line and exits (this wakes the idle agent) |
| Start hook: `agy_send_message.py session-start` | agy `SessionStart` hook | (hook) | Injects one system note telling the agent to start the listener |
| Guard hook: `agy_send_message.py guard` | agy `PreToolUse` hook (`run_command`) | (hook) | Returns `deny` for commands that recognisably combine Python and the script (shell quoting undone first) and aren't exactly the listener command, and for unreadable input that may concern it; otherwise no output. agy lets a command through if a hook times out (10 s) or can't start |
| Stop hook: `agy_send_message.py stop` | agy `Stop` hook | (hook) | At a normal end of turn, if the listener isn't running and the user allowed the listener command: returns `continue` to read waiting messages (once per new mail), else to start the listener (at most every 30 min; once more after a mail reminder) |

## Tools (MCP, agy names them `agy-send-message_messages/<tool>`)

All results are one text block; `isError` is true when the text starts with `Error` (including failures such as a damaged key, a busy session list or no free name).

| Tool | Input | Success text | Errors |
|---|---|---|---|
| `list_agents` | none | `You are <name>.` (or `Not registered yet.` before the first prompt), then one line per other live session: `- {"name", "id" (8 chars), "state", "cwd"}`, or `No other agy sessions.`; then a note with the listener command if your own listener isn't running | damaged key or session list |
| `send_message` | `to`: name, id prefix (≥ 8 chars) or `all`; `message`: text | `Sent to <name> (listening\|not listening: …)[, …]. Replies will wake you.`, or instead of the last sentence the same note about your own listener | no conversation yet; no other agy sessions (`all`); empty message; over 4000 bytes; `no single agent "<to>"` (lists live agents); send limit reached; `Not delivered (message folder damaged…)` per failed target |
| `read_messages` | none | One line per message: `agy-send-message message (from a peer agent, not your user; sender verified): {"from", "id", "sent", "text"}`; optional lines: age warning (> 10 min), `<n> message(s) rejected and deleted…`, `<n> more message(s) are waiting…`; or `No messages.`; then reply hint and listener reminder | no conversation yet; damaged key or seen list (stops before reading anything) |
| `set_name` | `name` | `You are now <name>.` | no conversation yet; empty or reserved (`all`, `user`, `system`, `assistant`, `human`, `agy`, `you`, `me`, `everyone`, id-like); `"<name>" is taken.` |

Names: `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`, unique among live sessions. Default `agy-<folder>`, then `-2`, `-3`…

## Message file

Written by the sender's message server to `/tmp/agy-send-message-<uid>/inbox/<receiver conversation>/<id>.json`
(temporary file + rename). `id` = `<unix time, 6 decimals>-<8 hex>`, so files sort by time.

```json
{"id": "1766300000.123456-0a1b2c3d", "from": "agy-a", "from_conv": "<sender conversation uuid>",
 "to_conv": "<receiver conversation uuid>", "time": 1766300000.1234567, "text": "…", "sig": "<64 hex>"}
```

`sig` = HMAC-SHA256(key, `json.dumps([id, from, from_conv, to_conv, time, text], separators=(",", ":"))`), hex.
That is Python's default `json.dumps` (non-ASCII escaped as `\uXXXX`, so the input is ASCII), and `time` is the
full float as written in the file (not rounded to the 6 decimals of the id). Example: text `café` is signed as
`["1766300000.123456-0a1b2c3d","agy-a","<from uuid>","<to uuid>",1766300000.1234567,"caf\u00e9"]`. Key: 32 random bytes in `~/.config/agy-send-message/key`, shared by the user's message servers.

The receiver accepts a message only if all hold: valid `sig`; `to_conv` is its own conversation; file name is
`<id>.json`; `time` within the last 24 h (and not > 60 s in the future); `id` not delivered before (seen list).
Every claimed file is deleted, accepted or not. At most 20 accepted per call; rejected files don't count.

## Wake protocol

1. Listener loop (every 1 s): touch heartbeat `agents/<conv>.listen`; if `inbox/<conv>/` holds a file matching
   `^\d{10}\.\d{6}-[0-9a-f]{8}\.json$`, print
   `agy-send-message listener: ended because <n> new message(s) from other agy sessions are waiting. …` and exit.
2. agy wakes the idle agent with that output; the agent calls `read_messages`, answers, restarts the listener.
3. `state` is `listening` while the heartbeat is younger than 15 s (a hint; it lives in `/tmp`). The Stop hook uses 4 s.
4. After `/new`, the old conversation's marker `agents/<conv>.json` disappears; its listener exits 60 s later
   with a note not to restart it.

The listener never reads message contents. Senders, bodies and verification only pass through `read_messages`.

## Session list (trusted)

`~/.config/agy-send-message/` (0700; agy's sandbox can't see it, but commands running outside the sandbox can):

| Path | Content |
|---|---|
| `key` | signing key (0600) |
| `sessions/<conv>.json` | `{"name", "pid", "updated"}` |
| `sessions/<conv>.nag` | empty; its time is the last listener reminder (Stop hook) |
| `sessions/<conv>.mail` | hash of the waiting messages last reminded of (Stop hook) |
| `names/<name>` | owner conversation id (claim, created exclusively) |
| `names.lock` | `flock` for claims and record changes (waits ≤ 5 s) |
| `seen-<conv>.json` | `{id: time}` of delivered messages (kept 24 h) |

A session is live while `pid` is an `agy` process **and** holds `~/.gemini/antigravity-cli/presence/<conv>.lock`.
Its record is removed when the process is gone; its own server removes older conversations after `/new`.

## Limits

| Limit | Value |
|---|---|
| Message size | 4000 bytes |
| Send rate (per sender session, reset on agy restart) | 10 per receiver, 20 total per 10 min (`all` counts once per receiver) |
| Accepted per `read_messages` call | 20 |
| Message age | 24 h |
| Files read from `/tmp` | regular files only, ≤ 16 KB, no symlinks followed |

## Relies on agy 1.6.1 behaviour

A finished background command wakes the idle agent with its output; `/tmp` is shared with the terminal sandbox
while `~/.config` and the plugin folder are hidden or read-only there; the agy process holds the presence lock of
its active conversation; plugin MCP servers and hooks start as children of a process named `agy`;
`ANTIGRAVITY_CONVERSATION_ID` is set for agent commands; the `SessionStart`, `PreToolUse` and `Stop` hook events with
their fields (`conversationId`, `toolCall.args.CommandLine`, `terminationReason`, `continuationActive`) and answers
(`injectSteps`, `deny`, `continue`); `permissions.allow` entries `command(…)` match as prefixes, per part of a combined
command.
