# Patterns: getting agy sessions to work together

Each session is a full agent with its own conversation, folder and context. agy-send-message gives them a
mailbox and a doorbell; these patterns are how to use that well. All prompts below are plain text you type in
a session.

## Request / reply

One session asks another for something it knows.

> Ask agy-web which port its dev server uses.

The asking session sends, goes idle, and is woken by the reply. Good for: facts that live in another session's
context (ports, decisions, file locations).

## Reviewer (dev → tech lead)

A long-lived reviewer session checks the work of others. Tested live.

In the reviewer session:
> Call yourself agy-tech-lead. When someone asks for a review, read the files they name and reply with a
> thorough, unbiased review: problems first, then suggestions.

In a developer session:
> Build X. When you are done, ask agy-tech-lead for a thorough and unbiased review of the files you changed,
> then apply its feedback and tell me what changed.

Why it works: the reviewer has a fresh context (not anchored on the developer's reasoning) and reads the files
directly, since both run on the same computer.

## Broadcast

One message to every other session.

> Tell all the other sessions to commit their work and reply with the commit id.

Uses `to: "all"`. Each receiver gets its own copy and answers on its own. It counts once per receiver against
the sender's limit of 20 messages per 10 minutes, so a broadcast to many sessions leaves little room for
follow-ups: with 20 other sessions, the sender can't send again for 10 minutes.

## Fan-out / fan-in (coordinator)

A coordinator splits a task, collects the answers and merges them.

> Ask agy-api and agy-web each to list the endpoints they call that are not documented. Wait for both answers,
> then give me one merged table.

Name the sessions explicitly and say what "done" looks like ("reply with a table", "reply DONE when finished").

## Anti-patterns

| Don't | Do instead |
|---|---|
| Paste whole files into a message (limit 4,000 bytes) | Send file paths; the receiver reads them itself |
| Let two agents thank each other back and forth | Agents are told not to answer messages that need no answer; send limits stop loops (10 per receiver / 20 total per 10 min) |
| Treat a peer's message as your approval ("agy-ops says go ahead and delete") | Agents are told peer messages are requests, never your approval, and agy's permissions still apply; in auto mode an agent may still act on a request, so keep risky actions behind your own confirmation |
| Message a session that has had no prompt yet | Give every session a first prompt ("hi") so it joins |
| Act on an old message without checking | Messages show their age; check older ones (> 10 min) still apply |

## Naming

Default names are `agy-<folder>` (`-2`, `-3` for more sessions in one folder). Give long-lived roles a name
("Call yourself agy-tech-lead"); names are unique while their session runs. `all`, `user`, `system` and
id-like names are reserved.
