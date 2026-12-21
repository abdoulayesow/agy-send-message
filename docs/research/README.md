# Research notes

How the design was found, in order. Written during the experiment; kept for context. The plugin was called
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
