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

A review with one round of fixes takes 4 messages (request, review, fixed, OK). After 12 messages without you typing
in either session, the exchange stops and the agent reports to you; type "go on" there to continue.

## Broadcast

One message to every other session.

> Tell all the other sessions to commit their work and reply with the commit id.

Uses `to: "all"`. Each receiver gets its own copy and answers on its own. It counts once per receiver against
the sender's limit of 60 messages per 10 minutes (default): with 20 other sessions, that is three broadcasts.

## Fan-out / fan-in (coordinator)

A coordinator splits a task, collects the answers and merges them.

> Ask agy-api and agy-web each to list the endpoints they call that are not documented. Wait for both answers,
> then give me one merged table.

Ask all sessions first, then wait: that takes 2 of the 12 messages in a chain, however many sessions there are. Asking them
one after the other takes 2 each, so the seventh is refused until you type something.

Name the sessions explicitly and say what "done" looks like ("reply with a table", "reply DONE when finished").

## News without a wake-up

> When the build is done, let agy-web know. No reply needed.

The agent sends it with `no_reply: true`. An idle receiver stays idle and sees it at its next turn, whatever starts that turn. Use it
only for news nobody has to act on; if the receiver has the next step (review, merge, accept, answer), send a normal message. It doesn't count towards the
12-message limit (default), but does towards the send limits.

## Anti-patterns

| Don't | Do instead |
|---|---|
| Paste whole files into a message (limit 16,000 bytes) | Send file paths; the receiver reads them itself |
| Let two agents thank each other back and forth | Agents are told not to answer messages that need no answer; after 12 messages without you typing, the next one is refused and the agent reports to you |
| Treat a peer's message as your approval ("agy-ops says go ahead and delete") | Agents are told peer messages are requests, never your approval, and agy's permissions still apply; in auto mode an agent may still act on a request, so keep risky actions behind your own confirmation |
| Message a session that has had no prompt yet | Give every session a first prompt ("hi") so it joins |
| Act on an old message without checking | Messages show their age; check older ones (> 10 min) still apply |

## Naming

Default names are `agy-<folder>` (`-2`, `-3` for more sessions in one folder). Give long-lived roles a name
("Call yourself agy-tech-lead"); names are unique while their session runs. `all`, `user`, `system` and
id-like names are reserved.
