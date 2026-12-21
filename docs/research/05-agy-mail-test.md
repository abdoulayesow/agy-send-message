# 05 — agy-mail v0.1.0: two-session test (2026-12-20) — PASS

Plugin: `plugin/agy-mail/` (one Python stdlib file, MCP server + listener, a rule). Installed with
`agy plugin install ./plugin/agy-mail`; remove with `agy plugin uninstall agy-mail`. agent-bridge uninstalled.

| Check | Result |
|---|---|
| B: `set_name agy-b`, starts listener in background, goes idle | OK |
| A: `set_name`, listener, `list_agents` shows agy-b "listening" (no Claude sessions listed) | OK |
| A sends to idle B → B wakes by itself, replies PINEAPPLE, restarts listener | OK (seconds) |
| B's reply wakes idle A, A reports it, restarts listener | OK |
| Close B → gone from list; no leftover processes after closing both | OK |

How it works: send = MCP tool writes a JSON file into `/tmp/agy-mail-<uid>/inbox/<conversation>/`;
the receiver's background `wait` command (inside agy's sandbox; /tmp is shared) prints it and exits;
agy wakes the agent on background-command completion. No sandbox bypass, no Antigravity token used.

Costs: zero tokens while idle; per message ≈ the message + one restart call. ~10 MB per listener/server.
Safety: messages labelled as peer messages (not user); 4 KB cap; 10 per agent / 20 total per 10 min;
0700 dirs owned by the user, refuses dirs owned by others.

Known limits / next:
- Each session must make one first turn (to start the listener) before it can be woken.
- MCP tool prompts: the user approves the 3 mail tools once per conversation (or persists them).
- If an agent forgets to restart the listener, messages wait in its inbox until the next start.
- Not tested: message to a busy session; the send limit; two sessions in the same folder (names get -2).
- Claude Code ↔ agy: later step.

## v0.1.1 — security fixes after review (retested: PASS, "MANGO" round trip)
Threat: any sandboxed agy command can write `/tmp`, so the shared dir is untrusted.
| Finding | Fix |
|---|---|
| Listener ran a script copied into `/tmp` (could be swapped) | Listener runs from the installed plugin dir with `python3 -I`; no code in `/tmp` |
| Copy/write/unlink could follow planted symlinks from the unsandboxed MCP server | All ops via dir fds opened `O_NOFOLLOW`, files created `O_EXCL|O_NOFOLLOW`, user check, only names matching the expected pattern; tested: planted link removed, target untouched; dir swapped for a link refused |
| Message body could forge a header | Listener prints one JSON record per message; size/type limits in `wait` |
| Sender can be faked by a sandboxed process writing into an inbox | **Open**: needs signed messages verified outside the sandbox (costs one extra tool call per message). Mitigation now: messages are labelled as peer content, never user approval |

## v0.1.2 — second review
Fixed: sender/agent names limited to `[A-Za-z0-9._-]{1,40}` everywhere (listener, list, defaults); cwd
control chars stripped; list output JSON-encoded; files opened `O_NONBLOCK` and only if regular (a FIFO
can't hang the server/listener); pid bounded; one bad registry record is skipped/removed instead of breaking
the list. Tested offline (FIFO, huge pid, newline name, forged sender).
