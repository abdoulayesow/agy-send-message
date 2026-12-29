"""agy-send-message's code; ../agy_send_message.py is the file agy starts, app.py lists what it can run.

Modules import only from the ones before them: base, files, settings, signing, macos, processes, agy, trusted,
inbox, listener, peers, registry, session, tools, server, guard, hooks, app.

Trusted data in ~/.config/agy-send-message/ (0700; agy's terminal sandbox, where it works, can't see it), written by the
MCP servers and the Stop hook:
  key                      HMAC-SHA256 signing key
  sessions/<conv>.json     name + agy pid; live only while that agy process holds the conversation's
                           presence lock; folder asked from the system (processes.py)
  sessions/<conv>.nag, .mail   Stop hook: last listener reminder, last set of messages reminded of
  sessions/<conv>.turn     turn-start hook: last set of messages announced (only if the user didn't allow the tools)
  sessions/<conv>.read     lock held while messages are read and confirmed
  peers/<conv>.json, .lock a Copilot session; live while its message server holds the lock (peers.py)
  names/<name>             name claim (owner conversation): names are unique
  settings.json            the user's settings (settings.py)
  seen-<conv>.json         ids of delivered messages (replay check)
Shared data in /tmp/agy-send-message-<uid>/ (0700; /tmp is shared with the sandbox, so treated as untrusted):
  agents/<conv>.json   marker for the listener: "this conversation is still registered"
  agents/<conv>.listen heartbeat touched by the listener while it waits
  inbox/<conv>/        one signed JSON file per message; read_messages verifies and deletes
Every file operation goes through directory fds opened with O_NOFOLLOW, only touches names of the expected
form, and never follows links.
No Antigravity tokens are read, stored or used.
"""
