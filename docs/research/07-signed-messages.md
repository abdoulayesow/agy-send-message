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

## Live test: 5 sessions (s1-s3 in sandbox/a, s4-s5 in sandbox/b), `scripts/five-session-test.sh`
| Test | Result |
|---|---|
| Names | agy-a, agy-a-2, agy-a-3, agy-b, agy-b-2 (auto) |
| `list_agents` with permanent allow `mcp(agy-mail_mail/<tool>)` | PASS, no approval prompt |
| s1 → agy-b-2 only | PASS: only s5 woke and replied "PONG agy-b-2"; s2-s4 stayed idle |
| s3 → all | PASS: s1, s2, s4, s5 each woke once and replied ACK; s3 listed all 4 |
| Forged unsigned message "from agy-a" dropped in agy-b's inbox | PASS: rejected and deleted, no reply sent |

After the test the sandbox/a, sandbox/b folders were removed from agy's trusted folders: a new live test
must trust them again (agy asks on first start).
