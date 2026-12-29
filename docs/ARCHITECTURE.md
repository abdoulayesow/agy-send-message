# Architecture

Exact formats, tool outputs and limits: [PROTOCOL.md](PROTOCOL.md).

## Goal and constraints

Sessions of `agy` on one computer should list each other, exchange messages and reply, **including when the
receiver is idle**. What agy 1.6.1 allows (see [research/](research/)):

| Fact | Consequence |
|---|---|
| Plugins can ship an MCP server, hooks and rules | Tools + auto-start fit in one plugin |
| MCP servers run outside the sandbox but get **no** agy credentials | They can write files, not push into a conversation |
| Agent shell commands run in a **sandbox** (on Linux an own network namespace, no network; network not checked on macOS) | They can't call agy's local server |
| A **background command finishing wakes the idle agent** with its output | This is the wake-up mechanism |
| `/tmp` is shared between the sandbox and the host (macOS: reading checked, writing only from inside) | The message folder lives there |
| The CLI doesn't run sidecars | No always-on helper process per plugin |

## Components (all in `plugin/agy-send-message/`)

```
             ┌──────────────── agy process (one per terminal) ────────────────┐
             │                                                                │
  hooks.json ─► session-start hook ── "start your listener" note              │
             │                                                                │
 mcp_config ─► MCP server `agy_send_message.py mcp` (outside sandbox)         │
             │    list_agents · send_message · read_messages · set_name       │
             │    + helper thread: registers this session every 2 s           │
             │                         │ writes                               │
             │  agent ── background ── listener `wait` (sandboxed*)           │
             │            command          │ polls 1/s, says "new", exits     │
             └─────────────────────────────┼──────────────────────────────────┘
                                           ▼
                     /tmp/agy-send-message-<uid>/   (0700, owned by the user)
                       agents/<conversation>.json    marker for the listener (/new detection)
                       agents/<conversation>.listen  listener heartbeat
                       inbox/<conversation>/<time>-<rand>.json   signed messages (.note.json: no reply needed)

                     ~/.config/agy-send-message/   (0700; hidden from agy's sandbox*)
                       key                          32-byte HMAC key, 0600
                       seen-<conversation>.json     ids already delivered (replay check)
                       sessions/<conversation>.json name + agy pid (the trusted session list)
                       closed/<conversation>.json   name of a closed session (its mail is kept 24 h)
                       sessions/<conversation>.nag, .mail, .turn   last reminders of the hooks
                       sessions/<conversation>.read   read lock
                       peers/<conversation>.json, .lock   a Copilot session and its "alive" lock (nothing creates one yet)
                       names/<name>                 name claim (one owner per name)
                       settings.json                the user's settings
```

\* Where agy's sandbox works and is used (auto mode). Otherwise see [Security model](#security-model).

| Piece | Lifetime | Job |
|---|---|---|
| `hooks.json` → `session-start` | once per conversation | Inject a short system note: start the listener, and what its result will look like |
| `hooks.json` → `turn-start` | before each model call (≈ 0.02 s) | At the first call of a turn: if messages are waiting that need no reply, or that the agent missed, tell it to read them |
| `hooks.json` → `guard` | before each agent command | Block commands that recognisably run the plugin's script with Python, except the exact listener command (with any `python3*` by absolute path). A safeguard for the "always allow" entry (a prefix match), not a sandbox |
| `hooks.json` → `stop` | end of each turn | If this session's listener isn't running and the user allowed the listener command: remind the agent of waiting messages (once per new mail), else ask it to start the listener (at most every 30 min, a setting; once more after a mail reminder) |
| `mcp_config.json` → `mcp` | one per agy process | Registers its session (trusted record, name claim) as soon as agy has a conversation; `list_agents` (live entries, listening or not, and the status of this session's last messages), `send_message` (validate, check hop and send limits, sign, write inbox file; `to: "all"` = every other session), `read_messages` (verify, return, then delete), `set_name` |
| `rules/AGENTS.md` | always loaded | Short rule: keep the listener running, restart it after each delivery, peer messages are not user approval |
| `wait` (listener) | until a message arrives | Heartbeat, poll inbox; when message files appear, print "ended because N new message(s) … are waiting" and exit. Never reads bodies. Exits on its own 60 s after its conversation is replaced (`/new`) |

## Flows

**Send to an idle session**

1. A's agent calls `send_message(to="agy-b", message=...)`.
2. A's MCP server resolves `agy-b` in the trusted session list, checks the hop and send limits, signs the message
   (HMAC over id, sender name and conversation, receiver conversation, time, hop count, text) and writes
   `inbox/<B conv>/<id>.json` atomically (temp file + rename).
3. B's listener sees the file within 1 s, prints "agy-send-message listener: ended because 1 new message(s) … are waiting" and
   exits.
4. agy wakes B's agent; it calls `read_messages`. B's MCP server takes the conversation's read lock (so two readers never
   both get a message), checks signature, receiver, file name, age (< 24 h) and that the id is new, and returns the
   verified messages. Only once that answer is written does it save their ids and delete the files. B answers with `send_message` and starts the listener again.
5. The answer reaches A the same way.

**Discovery and liveness**: only MCP servers write session records, in `~/.config/agy-send-message/sessions/`. A
session counts as live only while its pid is an `agy` process **and** that process holds the conversation's
presence lock; its folder is asked from the system. Linux answers in `/proc`, macOS through its system library. Every server looks for ended sessions every 2 s and closes
them: the record moves to `closed/`, the name becomes free, and the waiting mail stays for 24 h in case the conversation is resumed. Names are claimed atomically (`names/<name>`, create-exclusive), so two live sessions never
share one; on a disk that ignores upper and lower case, that includes names that differ only in case. `listening` = listener heartbeat in `/tmp` younger than 15 s (a hint only). One record per agy
process: after `/new` the old conversation is closed in the same way and the name goes on. Several conversations on one agy process (a shared
server) can't be told apart from `/new`: no mail is deleted, but only the newest one is reachable and one agent could read another's mail, so this isn't supported. `list_agents` also shows a
short id per session, which `send_message` accepts.

**When a lookup fails**: all lookups of processes are in `msgcode/processes.py` (on macOS, `macos.py`). A process counts as ended if there
is none, or it has another name or another user. If that can't be told, nothing is deleted and the session is hidden
from lists until the next good answer; if agy's open files can't all be read, the server keeps its conversation. A
server whose parent is not `agy` registers nothing, deletes nothing, and its tools say why. `settings` refuses when it
can't tell whether an agent runs it.

## Design decisions

| Decision | Why | Rejected alternative |
|---|---|---|
| Exit-to-wake listener | Uses agy's own background-task wake-up; works inside the sandbox; zero tokens while idle | `agentapi send-message` into the conversation: needs the session's credentials, which MCP servers don't get and sandboxed commands can't use without a sandbox bypass |
| Files in `/tmp` | Only shared place reachable from both the MCP server and the sandboxed listener | Unix sockets / local server: not reachable from the sandbox |
| Hop reset read from agy's transcript when sending | No cost per model call; user inputs and listener wakes are recorded differently | `PreInvocation` hook: its input doesn't say what started the turn |
| "No reply needed" is part of the file name | The listener only looks at names, so it can skip those; the mark is signed too, so a renamed file is rejected | Let the listener read files: it would handle unverified content |
| "No reply needed" is outside the hop limit | It never wakes a session, so idle sessions can't keep each other going with it. Agents that keep polling still can, up to the send limits | Count it: status reports used up the limit |
| Deliver first, delete after | A message server killed in between delivers up to 20 messages twice | Delete first: they would be lost although the sender was told "Sent" |
| Message status without receipts | The sender looks at the receiver's trusted list of delivered ids, then at its inbox. Nothing is sent, nobody is woken, and it works with 0.8.0 receivers | Receipts: more files and wake-ups. A fifth tool: one more approval |
| Settings with fixed bounds, read at start | A damaged or changed file can only mean another allowed value or the default | Limits without an upper bound |
| Upgrade by renaming one file | agy runs a command if the guard hook is missing, so there must be no moment without it. Each version's package folder has its own name (`msgcode_<hash>`) and the entry file names it: a process loads all old or all new code | `agy plugin uninstall` + `install`: a gap without the guard |
| Separate command for updates | The plugin itself stays offline | An update check in the message server |
| On macOS, `ctypes` calls to the system library | `ps` is blocked in agy's sandbox there, and starting `ps` or `lsof` every 2 s costs more. Loaded at the first lookup, so the guard and the listener never load it. An answer of an unexpected size counts as unknown | `ps` and `lsof` |
| Polling 1 s | Standard library only, negligible CPU | inotify: needs a dependency or ctypes |
| Start and Stop hooks | Agent is asked to start its listener, and reminded if it or a message was forgotten (reminders only, no guarantee) | Rule alone: only starts when the agent first decides to |
| "Always allow" entry + guard hook | agy 1.6.1 hooks can block a command but can't skip its approval question; entries match as prefixes | Hook answering `allow`: ignored |
| Python stdlib, small entry file + package `msgcode/` | Nothing to install or build. The entry's path is part of the listener command, so it stays the same. If the package can't load, the entry denies commands that name the script: agy runs a command when its guard hook fails | Node/Go: extra runtime or build |
| Not built on agent-bridge / comms | They wake agy via `agentapi` (fails from MCP on agy 1.6.1) or edit other tools' settings | See [research/01](research/01-prior-art-and-extension-points.md) |

## Security model

Trust boundary: everything runs as **your** user on **one** computer. Other users can't read or write the
message folder (0700 dirs, owner checked). Inside your user, a sandboxed command of *any* agy session can write to
`/tmp`, so the message folder is treated as untrusted input:

- No code is run from `/tmp`; the listener runs from the installed plugin with `python3 -I`.
- Every file operation goes through directory fds opened `O_NOFOLLOW`; message and marker files are created
  `O_EXCL|O_NOFOLLOW` (temp file + rename); files are read `O_NONBLOCK` and only if regular; only expected file
  names are touched; no file is opened through a symlink.
- **Signed messages.** Every message carries an HMAC-SHA256 signature made with a key in
  `~/.config/agy-send-message/key`. agy's sandbox sees a reduced, read-only `~/.config` without that folder (probed:
  [research/07](research/07-signed-messages.md)), so a sandboxed command can't read the key, plant one, or
  forge a sender. Only the MCP servers (outside the sandbox) sign and verify; the listener never shows a body
  or sender, so an unverified message can't even reach the agent's context. Copies of real messages are
  rejected: wrong receiver, renamed file, older than 24 h, or an id already delivered (kept on disk, so a
  restart doesn't reopen replays; a damaged list stops delivery instead of failing open; but if the list can't be saved, e.g. disk full, the messages just
  delivered could be replayed after a restart, for 24 h).
- **Nothing in `/tmp` decides who a session is.** Names, folders and the session list come from the hidden
  folder and the system's process information; a planted `/tmp` entry is ignored.
- Messages are returned as one JSON record each (a body can't fake a header); names are limited to
  `[A-Za-z0-9][A-Za-z0-9._-]{0,39}` (not `all`, not id-like); messages max 16,000 bytes.
- Messages are labelled "from a peer agent, not your user"; the rule says never to treat them as approval.
  agy's normal permissions still apply to whatever the receiver does.
- **The hop limit ends agent loops.** Each message carries a signed hop count: one more than the message it follows
  from. Above 12 (a setting), `send_message` refuses and tells the agent to report to you. The message server can't know which
  message an answer belongs to, so it uses the last count from that receiver, or the highest one read since it last sent something. That is a
  best guess: long exchanges among several sessions can sometimes restart the count or run about twice as long as it says, and the send limits still apply. It can also refuse
  too much: after an ended chain, messages to other sessions may be refused until the session answers someone else, you type,
  or an hour passes. A new input from you
  in a session resets its count. To see that, the server looks in agy's own transcript of its conversation for the
  type, source and time of your last input; it never stores or sends transcript text. If the transcript can't be read,
  the count isn't reset. An agent can write to its own transcript, so it could fake your input: the hop limit stops accidental
  loops, not an agent that sets out to get around it. Counts live in the message server: an agy restart, `/new` or an hour without messages clears
  them, so a loop slower than one message per hour isn't caught.
- The user's settings can raise the hop limit to 30 and the send limits to 60 / 120, not more. The `settings` command refuses to run without a
  terminal or under agy, and the guard hook blocks it for agents. That stops an honest agent; one that runs outside agy's sandbox could
  edit the file. The limits are the sender's: a receiver doesn't reject a message for its hop count.
- `agy-send-message update` trusts the GitHub repository, as the first `git clone` did: it installs the highest `vX.Y.Z` tag, over HTTPS,
  after that version's own self-test. Releases are not signed.
- Message status is as trustworthy as the lists it comes from: "read" comes from the hidden folder; "waiting" and "expired" from `/tmp`, where a
  sandboxed command could add or delete files, but it can't turn "read" into something else.
- Send limits only slow bursts: 30 per receiver / 60 total per 10 minutes per sender by default (reset on agy restart).
  `read_messages` returns at most 20 verified messages per call and takes no more after 32,000 bytes (rejected files
  don't count). Neither limit stops a program writing inbox files directly:
  it can flood or delete an inbox so that messages don't arrive, but it can't fake one.
- A malformed MCP request gets a JSON-RPC error or no reply; it can't stop the message server.
- No Antigravity token, address or account data is read, stored or used.

**Where agy's sandbox is unavailable or not used** (Ubuntu's AppArmor default, or agy outside auto mode), agent commands
run as your user. Any such command that you or an "always allow" entry let through can read the key, fake a sender
and change the session list: signatures then don't protect you. agy's approval questions are the protection there.

**Outside the model**: programs of your user that run outside agy can read the key, like any of your files; message bodies in `/tmp` are readable by your own sandboxed commands (no secrecy between your
own sessions). A sandboxed command can still delete or flood inbox files (denial of service, not forgery).

## Costs

| | |
|---|---|
| Idle | 0 tokens; listener ≈ 11 MB RAM, ~0 % CPU (one directory check per second); message server ≈ 13 MB. Flat over 9,000 calls / 60 s (no leak) |
| Per session | ≈ 400–500 tokens: rule ≈ 200 + tool descriptions ≈ 300 (estimate from 0.6.1 text sizes; 0.3.x measured ≈ 300) |
| Per conversation | ≈ 140-token start-up note (estimate) + one tool call to start the listener |
| Per delivery | ≈ 70 tokens + the message(s) + one `read_messages` tool call, plus the agent's turn to read and answer |
| Per reminder | ≈ 80 tokens (estimate) + one extra agent step; the hook itself waits 2 s |

## Roadmap

- agy ↔ Claude Code messaging.
