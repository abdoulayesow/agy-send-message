# 03 — Test: agent-bridge 0.4.0 with two agy 1.6.1 sessions (2026-12-20)

Setup: `agy plugin install ./vendor/agent-bridge/plugins/agent-bridge` (copied to
`~/.gemini/config/plugins/agent-bridge`; remove with `agy plugin uninstall agent-bridge`).
Sessions: tmux server `-L agytest`, sessions `a` and `b`, cwd `sandbox/a`, `sandbox/b`, plain `agy`.
Bridge tool calls approved with "allow in this conversation" (nothing persisted to permissions).

## Results
| Check | Result |
|---|---|
| `set_agent_name` agy-a / agy-b | OK |
| `list_agents include_peers` from A | OK: shows agy-b **and all the user's live Claude Code sessions** (names, cwd, pid) |
| A `send_to_agent agy-b` | "Delivered" to B's bridge inbox |
| B wakes up while idle | **NO**. B stayed idle |
| B reads with `read_agent_messages` when prompted, replies with `send_to_agent` | OK (got "PINEAPPLE" request, replied, "delivered") |
| A wakes up with B's reply while idle | **NO** (same cause) |

## Why the wake-up fails
- The bridge pushes with `agentapi send-message <conv> <text>`. agentapi needs `ANTIGRAVITY_LS_ADDRESS`
  and `ANTIGRAVITY_CSRF_TOKEN`.
- agy 1.6.1 does **not** give these to MCP server processes (bridge env has only `CLAUDE_BRIDGE_HOST`).
- agy **does** give them to shell commands the agent runs (`env` in B's shell showed
  `ANTIGRAVITY_LS_ADDRESS`, `ANTIGRAVITY_CSRF_TOKEN`, `ANTIGRAVITY_CONVERSATION_ID`, `ANTIGRAVITY_AGENTAPI_EXE`, ...),
  and to sidecars (`--as-user` is "only available to sidecars").
- Calling agentapi from outside: without address → "ANTIGRAVITY_LS_ADDRESS is not set"; with only the port →
  "Unauthenticated: missing CSRF token". Not going to extract the token from the agy process (bypassing auth).
- Each session runs its own local server on a 127.0.0.1 port (`ss -ltnp`), `agy server status` = inactive.

## Fix direction (to test next)
A listener the session starts itself, so it has the session's own env legitimately:
the agent runs a background shell command (e.g. `inbox-wait`) at session start; it blocks until the bridge
inbox has a message, then either (a) exits so agy's background-task completion wakes the agent (comms'
approach), or (b) calls `agentapi send-message $ANTIGRAVITY_CONVERSATION_ID ...` (self-send is documented:
"Send to yourself (useful for async notifications)"). A rule/skill tells the agent to re-arm it.
Alternative: a plugin sidecar (gets agentapi rights by design).

## Side effects to tell the user
- Trusting the two test folders added `sandbox/a` and `sandbox/b` to `trustedWorkspaces` in
  `~/.gemini/antigravity-cli/settings.json`.
- Risk: list_agents exposes every live Claude Code session; a test agent could message the user's real
  sessions. Test prompts must only target agy-a / agy-b.
