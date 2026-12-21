# 04 — Probes: how can an idle agy session be woken? (2026-12-20)

All in test session B (`sandbox/b`, auto mode, agy 1.6.1).

| # | Probe | Result |
|---|---|---|
| P1 | Detached `setsid nohup sh -c 'sleep; agentapi ...' &` from an agent command | Process killed when the command ends (not even its first `echo` ran) |
| P1b | Same as an **agy background command** | Survives. **When it finishes, agy wakes the idle agent by itself** (B reported the result unprompted) |
| — | `$ANTIGRAVITY_AGENTAPI_EXE` | Is the `agy` binary: call it as `"$ANTIGRAVITY_AGENTAPI_EXE" agentapi send-message ...` |
| P1c | Background command, `send-message` to own conversation | `dial tcp [::1]:<port>: connection refused` — `ANTIGRAVITY_LS_ADDRESS=localhost:<port>`, server listens on 127.0.0.1 only |
| P1d | Same with `127.0.0.1` | Still refused: agent commands run in agy's **terminal sandbox** (own network namespace, confirmed via `/proc/<pid>/ns/net`) — no network, so no local server |

## agy docs (sandbox.md, hooks.md, sidecars.md)
- Terminal sandbox is on in `auto` mode; Linux = kernel namespaces, networking cut off; user config folders hidden.
- Official way out: a command can run **outside the sandbox** — approved per request, or allowed by a
  `command(...)` allow rule in settings (auto mode lets "safe, reversible" ones through itself).
- "The Antigravity CLI doesn't run sidecars."
- Hooks: SessionStart / PreInvocation / Stop etc. can inject steps or keep the loop going, but only at
  those moments; they can't wake an idle session later. Default timeout 30 s.

## What this means for the design
Two workable wake paths, both official:
1. **Exit-to-wake** (no sandbox bypass): a background command that waits for mail and **exits** when a
   message arrives; agy wakes the agent with its output. Agent must re-start it after each message
   (1 extra tool call per message). Mailbox must be readable inside the sandbox → keep it inside the
   workspace or a path allowed by `read_file`/`write_file`.
2. **Long-running listener outside the sandbox**: one background command per session, started once,
   calls `agentapi send-message` to its own conversation per message (repeat wake, no re-arm).
   Needs one narrow `command(...)` allow rule or the user's approval each session.

Not yet verified: that `send-message` to own conversation wakes an idle session (path 2). The probe needs
the user to approve the sandbox bypass in the test session; Claude must not auto-approve it.

## P2 — shared folder visible from the sandbox
Sandboxed command read `/tmp/agy-mail-probe/host.txt` written by the host and wrote `sandbox.txt` that the
host sees: **`/tmp` is shared both ways**. `$XDG_RUNTIME_DIR` is not set inside the sandbox; `$HOME` is visible.

## Decision: path 1 (exit-to-wake), no sandbox bypass
- Mailbox: `/tmp/agy-mail-<uid>/` (0700), one folder per conversation id.
- Send/list: MCP server (runs outside the sandbox, started by agy).
- Wake: background `agy-mail wait` (sandboxed) polls its inbox, prints the messages and exits → agy wakes the agent.
- Re-arm (superseded: v0.2.0 uses a SessionStart hook + the plugin rule instead): plugin rule + Stop hook (`fullyIdle` = no background listener running) → `continue` once with "re-start the listener" (guard with `continuationActive`).
- Path 2 (`agentapi send-message` outside the sandbox) dropped: needs a sandbox bypass and is unverified.
