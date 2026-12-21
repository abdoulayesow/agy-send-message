# 07 — Signed messages, send to all, 5-session test (agy-mail 0.4.0)

## Change
- Messages carry `sig = HMAC-SHA256(key, [id, from, from_conv, to_conv, time, text])`.
  Key: `~/.config/agy-mail/key` (32 bytes, 0600, folder 0700), created by the first mail server.
- The sandboxed listener no longer reads messages: it only says "N new message(s)" and exits.
  The agent calls the new MCP tool `read_messages` (outside the sandbox), which checks signature,
  recipient, file name, age (< 24 h) and replays (seen ids stored in `~/.config/agy-mail/seen-<conv>.json`).
- `send_message` with `to: "all"` sends one signed copy to every other session; "all" is a reserved name.
- Review fixes: names read back from the registry are made unique; send-to-all keeps going if one inbox is
  broken; key loads before any message is claimed; junk files don't use up the 20-per-read cap.
- Cost: +1 tool call (`read_messages`) per delivery.

## Sandbox probe (agy 1.6.1, auto mode, sandboxed command)
| Command | Result |
|---|---|
| `test -r ~/.config/agy-mail/key` | KEY-HIDDEN: folder doesn't exist inside the sandbox |
| `ls -a ~/.config \| wc -l` | 7 entries inside vs 50 outside: a reduced view |
| `mkdir ~/.config/agymail-probe-x` | fails; nothing appears outside |

## Live test: 5 sessions (s1-s3 in sandbox/a, s4-s5 in sandbox/b), `scripts/five-session-test.sh` (not published)
| Test | Result |
|---|---|
| Names | agy-a, agy-a-2, agy-a-3, agy-b, agy-b-2 (auto) |
| `list_agents` with permanent allow `mcp(agy-mail_mail/<tool>)` | PASS, no approval prompt |
| s1 → agy-b-2 only | PASS: only s5 woke and replied "PONG agy-b-2"; s2-s4 stayed idle |
| s3 → all | PASS: s1, s2, s4, s5 each woke once and replied ACK; s3 listed all 4 |
| Forged unsigned message "from agy-a" dropped in agy-b's inbox | PASS: rejected and deleted, no reply sent |

After the test the sandbox/a, sandbox/b folders were removed from agy's trusted folders: a new live test
must trust them again (agy asks on first start).

## 0.5.0 — trusted session list (answer to two automated security reviews + one independent review)
Problems found in 0.4.0: the seen-id list was read through the 16 KB cap (replays possible again after
~350 messages/day; fail-open); names, folders and routing came from the /tmp registry (sandbox-writable).
- Session list now in `~/.config/agy-mail/sessions/<conv>.json` (name, pid), written only by MCP servers.
  Live = pid is an agy process **and** holds the conversation's presence lock. Folder from `/proc/<pid>/cwd`.
- Names claimed atomically in `~/.config/agy-mail/names/<name>`, all claims under an `flock` (names.lock).
- MCP server registers itself every 2 s (helper thread), so sessions appear without a mail tool call; the
  SessionStart hook only asks the agent to start the listener.
- A record is deleted only when its agy process is gone (no mail loss on a brief lock gap); a damaged
  record or claim triggers a full re-register.
- Seen list: 4 MB cap, merged with memory, a damaged file stops delivery (fail closed).
- Offline: 40/40 (adds: 1000-id seen list, damaged seen list, planted /tmp entry ignored, 5-way name race).

Live retest (5 sessions, same setup): all registered by themselves with 5 distinct names; list, targeted
send (only agy-b-2 woke), send to all (4 ACKs) PASS. Planted /tmp entry "agy-b" (fake conversation, live agy
pid) not listed and not used: the message went to the real agy-b. Forged unsigned message rejected.

## 0.6.0 — renamed agy-mail -> agy-send-message; adversarial review fixes
- Plugin, tools (`agy-send-message_messages/<tool>`, confirmed live: no approval prompt with the new allow
  entries), folders (`~/.config/agy-send-message`, `/tmp/agy-send-message-<uid>`), wording ("message").
- install.sh asks once to add the 4 allow entries (`--allow-tools` / `--no-allow-tools` without a terminal);
  uninstall removes them; refuses to run while agy sessions use the plugin; removes an old agy-mail install.
- Review fixes: folder modes always reset to 0700 (a sandboxed `chmod 0500 inbox` caused a wake loop);
  unclaimable files dropped and counted; a planted dir/FIFO/link at the heartbeat is moved aside (it used to stop
  the listener for good); each message shows its age and a warning when older than 10 min; forget re-checks the
  record under the lock; the registry lock waits at most 5 s; reserved names (user, system, ...).
- Probe (sandboxed command): plugin code under `~/.gemini/config/plugins/` is visible but not writable;
  `~/.gemini/antigravity-cli/` not writable.
- Offline: 46/46. Live: 2 sessions, round trip OK.
