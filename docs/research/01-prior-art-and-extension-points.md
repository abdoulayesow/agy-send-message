# 01 — Prior art and agy extension points (2026-12-20)

## agy has no built-in messaging between independent sessions
- agy's own `send_message` / `/swarm` only work inside one conversation tree (coordinator + workers it spawned).
- Open feature requests: google-antigravity/antigravity-cli #1419 (cross-session agent-to-agent messaging),
  #1712 (opt-in peer messaging across CLI, Desktop, IDE).

## Built-in pieces others use (found locally, agy 1.6.1)
| Piece | What it does |
|---|---|
| `~/.gemini/antigravity-cli/bin/agentapi send-message [--as-user] <conversation_id> <text>` | Posts a message into a conversation; **wakes an idle session** (per agent-bridge and agy-connect) |
| `agentapi new-conversation`, `get-conversation-metadata` | Start a conversation, read its title |
| `~/.gemini/antigravity-cli/presence/<conversation_id>.lock` | Held open by the running agy process: tells which conversation a session is on |
| `~/.gemini/antigravity-cli/cache/last_conversations.json` | Fallback to find the active conversation |
| Plugins: `plugin.json` + `skills/`, `agents/`, `rules/AGENTS.md`, `mcp_config.json`, `hooks.json`, sidecars | Install with `agy plugin install <dir>`, remove with `agy plugin uninstall <name>` |
| Hooks (`hooks.json`): SessionStart, PreInvocation, PreToolUse, Stop, ... command-only | Used to drain an inbox into the agent's context |
| `agy mcp add <name> <cmd>` | Plain stdio/http MCP server, remove with `agy mcp remove <name>` |

## Existing projects
| Project | Approach | agy ↔ agy | agy ↔ Claude Code | Idle wake in agy | Notes |
|---|---|---|---|---|---|
| [SnakeO/agent-bridge](https://github.com/SnakeO/agent-bridge) (MIT, Node, updated 2026-12-19) | agy plugin (MCP + skill); speaks Claude Code's local socket protocol | Yes (`include_peers`) | Yes: agy shows up in Claude's `ListAgents` as `agy-<folder>`, Claude `SendMessage` reaches it | `agentapi send-message` | Closest to our goal |
| [mbriggs/comms](https://github.com/mbriggs/comms) (Go, no license) | agy plugin: MCP + hooks + rule; Claude socket protocol; maildir `~/.comms/inbox/` | Yes | Yes | Background `comms watch --once --agy` command whose completion wakes agy | Installer also edits `~/.claude/settings.json`, `~/.codex/*`; warns about Antigravity ToS |
| [OnlyTerp/agy-connect](https://github.com/OnlyTerp/agy-connect) (MIT, Python) | CLI + MCP to talk to Antigravity **desktop app** agents | — | Claude → agy only | Yes | Targets the desktop app's language server, not the CLI |
| [mcp_agent_mail](https://github.com/Dicklesworthstone/mcp_agent_mail) | Mailbox MCP server (inbox, threads, file reservations) | Yes (pull) | Yes (pull) | No: agent must check inbox | Heavier; good for coordination, not wake-up |

## Risk to keep in mind
comms' README warns that Google's Antigravity Additional Terms forbid accessing Antigravity through
third-party tools; local plugins/MCP/hooks are probably low risk, but driving agy in automated loops is the
risky case. Both comms and agent-bridge rely on non-public pieces (`agentapi`, Claude Code's socket protocol)
that can change.

## Conclusion so far
Idle delivery for agy = `agentapi send-message` into the conversation found from the presence lock.
agent-bridge already does AGY↔AGY and AGY↔Claude Code with that. Next: evaluate agent-bridge locally
(read its code, then install as a plugin in a test) before writing our own.
