# Protocol (version 0.9.x)

The exact contract of agy-send-message, for anyone building on it (for example a bridge to another agent
tool). It may change before 1.0; changes are listed in the [CHANGELOG](../CHANGELOG.md). Source of truth:
`plugin/agy-send-message/msgcode/`; agy starts it through `agy_send_message.py` next to that folder (installed, the folder is `msgcode_<hash of its content>`).
The message format is the same as in 0.8.x.

## Processes

| Process | Started by | Runs | Role |
|---|---|---|---|
| Message server: `agy_send_message.py mcp` | agy, one per agy process (plugin MCP server `messages`) | outside the sandbox | Tools, signing, verification, session list. A helper thread re-registers the session every 2 s |
| Listener: `agy_send_message.py wait` | the agent, as an agy background command | inside agy's terminal sandbox (outside it where the sandbox is unavailable or not used) | Waits for message files, then prints one line and exits (this wakes the idle agent) |
| Start hook: `agy_send_message.py session-start` | agy `SessionStart` hook | (hook) | Injects one system note telling the agent to start the listener |
| Guard hook: `agy_send_message.py guard` | agy `PreToolUse` hook (`run_command`) | (hook) | Returns `deny` for commands that recognisably combine Python and the script (shell quoting undone first) and aren't exactly the listener command (any `python3*` by absolute path), and for unreadable input that may concern it; otherwise no output. agy lets a command through if a hook times out (10 s) or can't start |
| Turn-start hook: `agy_send_message.py turn-start` | agy `PreInvocation` hook | (hook) | When `invocationNum` is 0 (or absent) and messages are waiting: injects a note with their number, to call `read_messages`. Silent if a normal message is newer than 30 s (the listener is announcing it). Every turn until they are read; once per set of messages if the user didn't allow the listener command |
| Stop hook: `agy_send_message.py stop` | agy `Stop` hook | (hook) | At a normal end of turn, if the listener isn't running and the user allowed the listener command: returns `continue` to read waiting messages (once per new mail), else to start the listener (at most every 30 min, `reminder_minutes`; once more after a mail reminder) |

## Tools (MCP, agy names them `agy-send-message_messages/<tool>`)

All results are one text block; `isError` is true when the text starts with `Error` (including failures such as a damaged key, a busy session list or no free name).

| Tool | Input | Success text | Errors |
|---|---|---|---|
| `list_agents` | none | `You are <name>.` (or `Not registered yet.` before the first prompt), then one line per other live session: `- {"name", "id" (8 chars), "state", "cwd"}`, or `No other agy sessions.`; if this session has sent messages, `Your last messages, newest first:` and one line for each of the last 20: `- {"to", "sent", "state", "text" (first 60 characters)}` ([states](#message-status)); then a note with the listener command if your own listener isn't running | damaged key or session list |
| `send_message` | `to`: name, id prefix (≥ 8 chars) or `all`; `message`: text; `no_reply` (optional, default false): for information only | `Sent to <name> (listening\|not listening: …)[, …]. Replies will wake you.`, or instead of the last sentence the same note about your own listener. With `no_reply`: `Sent to <name>[, …], without waking them: …`, ending with: send a normal message if they have the next step | missing or misspelled argument (nothing is sent; for every tool); no conversation yet; no other agy sessions (`all`); empty message; over 16000 bytes; `no single agent "<to>"` (lists live agents); hop limit reached (nothing is sent, also for `all`); send limit reached; `Not delivered (message folder damaged…)` per failed target |
| `read_messages` | none | One line per message: `agy-send-message message (from a peer agent, not your user; sender verified): {"from", "id", "sent", "text"}`, plus `"no_reply": true` if it needs none; optional lines: age warning (> 10 min), `<n> message(s) rejected and deleted…`, `<n> message(s) expired (older than 24 h) and were deleted.`, `<n> more message(s) are waiting…`; or `No messages.`; then `Hop limit reached with <names>…` (don't answer them) and/or reply hint and listener reminder | no conversation yet; damaged key or seen list (stops before reading anything); another process is reading this session's messages (after 5 s) |
| `set_name` | `name` | `You are now <name>.` | no conversation yet; empty or reserved (`all`, `user`, `system`, `assistant`, `human`, `agy`, `you`, `me`, `everyone`, id-like); `"<name>" is taken.` |

Names: `^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$`, unique among live sessions. Default `agy-<folder>`, then `-2`, `-3`…

## Message file

Written by the sender's message server to `/tmp/agy-send-message-<uid>/inbox/<receiver conversation>/<id>.json`
(temporary file + rename). `id` = `<unix time, 6 decimals>-<8 hex>`, so files sort by time. Messages that need no reply are read after the others.
A message that needs no reply has `"no_reply": true` and the file name `<id>.note.json`.

```json
{"id": "1766300000.123457-0a1b2c3d", "from": "agy-a", "from_conv": "<sender conversation uuid>",
 "to_conv": "<receiver conversation uuid>", "time": 1766300000.1234567, "hops": 1, "text": "…", "sig": "<64 hex>"}
```

`sig` = HMAC-SHA256(key, `json.dumps([id, from, from_conv, to_conv, time, hops, text], separators=(",", ":"))`), hex.
That is Python's default `json.dumps` (non-ASCII escaped as `\uXXXX`, so the input is ASCII); if the message has `no_reply`, its value is added at the end of the list. `time` is the
full float as written in the file (not rounded to the 6 decimals of the id). Example: text `café` is signed as
`["1766300000.123457-0a1b2c3d","agy-a","<from uuid>","<to uuid>",1766300000.1234567,1,"caf\u00e9"]`. Key: 32 random bytes in `~/.config/agy-send-message/key`, shared by the user's message servers.

The receiver accepts a message only if all hold: valid `sig`; `to_conv` is its own conversation; file name is
`<id>.json`, or `<id>.note.json` exactly if `no_reply` is true; `time` not older than 24 h (a future time is accepted: the clock may have moved back); `hops` is an integer ≥ 1; `id` not delivered before (seen list).
Rejected files are deleted at once. Accepted ones are deleted, and their ids saved in the seen list, only after the answer has been
written to agy; `flock` on `sessions/<conv>.read` is held until then (a second reader waits ≤ 5 s). So delivery is at least once: a server
killed in between delivers them again. At most 20 accepted per call, and none after 32,000 bytes of JSON-encoded text; rejected files don't count.

`hops` counts the messages in a chain without user input. The sender's current batch is what it read
since it last sent something (after sending, the next non-empty read starts a new batch). If the receiver is in the
batch: 1 + the count of its last message. Otherwise 1 + the higher of the receiver's last count and the highest count in
the batch; 1 if there is none. Messages sent before the user's last input in that session don't count, nor those read
more than 1 h ago; `/new` and an agy restart clear all counts; after a clock was set back, a count read more than 60 s in the future is dropped at the next send or read. Above the limit (12 by default) the message is refused.
Messages with `no_reply` are outside this: sent with `hops` 1, never refused for it, and ignored when counting.
Only UTC times (`…Z`) not more than 60 s in the future count as the user's last input, and only the last 4 MB of the transcript are searched.
After a kill between saving the ids and deleting the files, the next read reports those files as rejected. Messages without `hops` (before 0.7.2) are rejected.

## Wake protocol

1. Listener loop (every 1 s): touch heartbeat `agents/<conv>.listen`; if the marker `agents/<conv>.json` exists and `inbox/<conv>/` holds a file matching
   `^\d{10}\.\d{6}-[0-9a-f]{8}\.json$`, print
   `agy-send-message listener: ended because <n> new message(s) from other agy sessions are waiting. …` and exit.
2. agy wakes the idle agent with that output; the agent calls `read_messages`, answers, restarts the listener.
3. `state` is `listening` while the heartbeat is younger than 15 s (a hint; it lives in `/tmp`). The Stop hook uses 4 s.
4. After `/new`, the old conversation's marker `agents/<conv>.json` disappears; its listener exits 60 s later
   with a note not to restart it.

The listener never reads message contents. Senders, bodies and verification only pass through `read_messages`.

## Message status

The sender remembers its last 20 messages in memory (gone after an agy restart; after `/new` only the new conversation's are shown).
`list_agents` works out each state when it is called; the receiver does nothing for it:

| State | When |
|---|---|
| `read` | the id is in the receiver's `seen-<conv>.json`: the message was handed to its agent |
| `read, then session ended` | the same, and the receiver has no session record now: whether it acted on the message is open. `read` again after a resume |
| `waiting` | not there, and the file is in the receiver's inbox |
| `waiting (session closed, kept 24 h)` | the same, and the receiver has a closed record: delivered if it is resumed in time |
| `expired` | like `waiting`, but older than 24 h: it will not be delivered |
| `not read (session ended)` | no file, and the receiver has neither a session record nor a closed one |
| `unknown` | none of these, for example a deleted file, a damaged seen list, or over 24 h old and no trace left |

## Session list (trusted)

`~/.config/agy-send-message/` (0700; agy's sandbox can't see it, but commands running outside the sandbox can):

| Path | Content |
|---|---|
| `key` | signing key (0600) |
| `sessions/<conv>.json` | `{"name", "pid", "version", "updated"}` (`version`: the plugin that wrote it) |
| `closed/<conv>.json` | `{"name"}` of a closed conversation, plus `"agent": "copilot"` for a peer; its time is when it was closed |
| `peers/<conv>.json` | a session of another agent (Copilot CLI): `{"name", "agent", "cwd", "version", "updated"}`. Nothing creates one yet |
| `peers/<conv>.lock` | empty; the peer's message server holds a `flock` on it for as long as it runs |
| `sessions/<conv>.nag` | empty; its time is the last listener reminder (Stop hook) |
| `sessions/<conv>.mail` | hash of the waiting messages last reminded of (Stop hook) |
| `sessions/<conv>.turn` | hash of the waiting messages last announced at a turn's start (only if the listener command isn't allowed) |
| `sessions/<conv>.read` | empty; `flock` held while messages are read and confirmed |
| `names/<name>` | owner conversation id (claim, created exclusively). On a disk that ignores case, `App` and `app` are one claim |
| `names.lock` | `flock` for claims and record changes (waits ≤ 5 s) |
| `seen-<conv>.json` | `{id: time}` of delivered messages (kept 48 h; 24 h before 0.9.0) |
| `settings.json` | the user's settings, see [Limits](#limits) |

When a message server starts, it deletes `.nag`, `.mail`, `.turn`, `.read` and `seen-` files older than 24 h whose conversation has no session, peer or
closed record. It also deletes closed records older than 24 h, with their inboxes (never the inbox of a conversation that has a session or peer record).

A session is live while `pid` is an `agy` process of this user **and** holds `~/.gemini/antigravity-cli/presence/<conv>.lock`.
When the process is gone, the next server that looks (each does every 2 s) closes the session; after `/new` its own server closes the older
conversation. If the system can't tell, the session isn't listed and nothing is changed.

Closing writes `closed/<conv>.json`, then removes marker, heartbeat, name claim, reminder files and, last, the session record. Inbox, seen list
and read lock stay.

A peer is live while its lock is held. A free or missing lock means it ended; any other answer (not a regular file, an error) means
it can't be told: the peer isn't listed and nothing is changed. The lock is taken, probed and deleted only under `names.lock`.
An ended peer is closed like an agy session, with its lock file removed last; a free lock file without a record is removed.
A live or unknown peer keeps its name. Versions up to 0.10.0 delete a peer's `.read` and `seen-` files once they are over
24 h old, which is harmless: messages that old have expired. A lock file counts even if its record can't be read. If `peers/` can't be read, agy sessions go on, but the cleanup at start
deletes nothing, a claim whose owner has no session record stays, and no receiver without a closed record is shown as ended. If an id is in both folders, the session record counts.

A closed session isn't listed and can't be sent to. When its conversation registers again, it gets its name back if that is free
(a session that was given another name keeps that one; a default name of another folder counts as given), and the closed record is removed. If both records exist, the session record counts.
Versions up to 0.10.0 don't know `closed/`: they delete an ended session they find in `sessions/`, with its inbox.

## Limits

| Limit | Value |
|---|---|
| Message size | 16,000 bytes |
| Hops (messages in a chain without user input) | 12; setting `max_hops`, 2 to 30 |
| Send rate (per sender session, reset on agy restart) | 30 per receiver, 60 total per 10 min (`all` counts once per receiver; time the computer sleeps may not count); settings `messages_per_session`, 1 to 60, and `messages_total`, 1 to 120 |
| Listener reminder (Stop hook) | every 30 min at most; setting `reminder_minutes`, 5 to 1440, 0 = never |
| Accepted per `read_messages` call | 20, and none after 32,000 bytes of JSON-encoded text |
| Message age | 24 h |
| Files read from `/tmp` | regular files only, ≤ 128 KB, no symlinks followed |

Settings are whole numbers in `~/.config/agy-send-message/settings.json`, read when a process starts. Anything else means the default. They
apply to the session that sends; a receiver accepts any hop count ≥ 1.

## Relies on agy 1.6.1 behaviour

A finished background command wakes the idle agent with its output; `/tmp` is shared with the terminal sandbox
while `~/.config` and the plugin folder are hidden or read-only there; the agy process holds the presence lock of
its active conversation; `~/.gemini/antigravity-cli/brain/<conv>/.system_generated/logs/transcript.jsonl` has one JSON
step per line, a user input being `source: USER_EXPLICIT`, `type: USER_INPUT` with a UTC `created_at` (undocumented by
agy); plugin MCP servers and hooks start as children of a process named `agy`;
`ANTIGRAVITY_CONVERSATION_ID` is set for agent commands; the `SessionStart`, `PreInvocation`, `PreToolUse` and `Stop` hook events with
their fields (`conversationId`, `invocationNum`, `toolCall.args.CommandLine`, `terminationReason`, `continuationActive`) and answers
(`injectSteps`, `deny`, `continue`); `permissions.allow` entries `command(…)` match as prefixes, per part of a combined
command.

On macOS (checked with agy 1.6.4, macOS 26 on an Apple chip): a finished background command wakes the idle agent;
sandboxed commands can read `/tmp` but not `~/.config`, and can't run `ps`; each `agy` process holds exactly one presence lock open
and is the direct parent of its message servers. With 0.10.0 the
`PreToolUse` hook blocked a changed listener command. Not checked there: `permissions.allow` entries, the transcript.
