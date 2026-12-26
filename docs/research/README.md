# Research notes

How the design was found, in order. A dated log, kept for context: behaviour, limits and commands may not
match the current version. The plugin was called
`agy-mail` until version 0.5.1, so these notes use that name.

| Note | Topic |
|---|---|
| [01](01-prior-art-and-extension-points.md) | agy extension points; existing projects (agent-bridge, comms, agy-connect, mcp_agent_mail) |
| [02](02-claude-code-model.md) | How Claude Code's cross-session messaging works (reference model) |
| [03](03-test-agent-bridge.md) | agent-bridge test: send/reply work, idle wake-up fails (no credentials in MCP servers) |
| [04](04-wake-probes.md) | Wake-up probes: sandbox, background commands, shared `/tmp`; design decision |
| [05](05-agy-mail-test.md) | agy-mail first two-session test + security hardening |
| [06](06-edge-cases.md) | Multi-session and edge-case tests, auto-start, `/new` |
| [07](07-signed-messages.md) | Signed messages, send to all, trusted session list, sandbox probes, 5-session tests |
| [09](09-no-approvals.md) | No approval questions: allow entry, guard and Stop hooks |
| [10](10-hop-limit-and-delivery.md) | Hop limit of 12, live loop test, no messages lost when a reader is killed |
| [11](11-no-reply-needed.md) | Messages that need no reply: no wake-up, seen at the next turn |
| [12](12-upgrade-status-settings.md) | Upgrade while sessions stay open, message status, settings |
| [13](13-macos-and-send-to-all.md) | macOS: what was checked; agents ask instead of sending to all |
