"""The four tools agents call. Their texts are read by agents: they are behaviour."""
import json, os, time, uuid

from .base import ID_LIKE, MAX_AGE, MAX_BYTES, OUTBOX, RESERVED, WAIT_CMD, WINDOW, clean_name
from .files import open_dir, write_json
from .settings import MAX_HOPS, PAIR_LIMIT, TOTAL_LIMIT
from .signing import signature
from .inbox import confirm_read, file_name, message_state, read_inbox
from .listener import listener_note, own_listener_running
from .registry import claim_name, closed_records, live_agents, recorded, release_name, write_record
from .trusted import registry_lock


def age_text(sec):
    sec = max(0, int(sec))
    return "just now" if sec < 60 else f"{sec // 60} min ago" if sec < 3600 else f"{sec // 3600} h {sec % 3600 // 60} min ago"


def tool_list(session, args):
    me = session.register()
    lines = []
    for a in live_agents():
        if a["conv"] == me:
            continue
        state = "listening" if a["listening"] else "not listening (gets it when its listener restarts)"
        lines.append("- " + json.dumps({"name": a["name"], "id": a["conv"][:8], "state": state, "cwd": a["cwd"]}))
    you = f"You are {session.name}." if me else "Not registered yet."
    return you + "\n" + ("\n".join(lines) if lines else "No other agy sessions.") + sent_status(session, me) + listener_note(me)


def sent_status(session, me):
    mine = [msg for msg in reversed(session.outbox) if msg["from_conv"] == me]
    if not mine:
        return ""
    (known, is_complete), closed = recorded(), closed_records()
    again, is_complete_again = recorded()  # again: a receiver resumed between the two would be in neither
    known |= again
    if not (is_complete and is_complete_again):  # nobody is called ended without knowing it
        known |= {msg["to_conv"] for msg in mine} - set(closed)
    return "\nYour last messages, newest first:\n" + "\n".join("- " + json.dumps(
        {"to": msg["to"], "sent": age_text(time.time() - msg["time"]),
         "state": message_state(msg, msg["to_conv"] in known, msg["to_conv"] in closed), "text": msg["text"]}) for msg in mine)


def tool_send(session, args):
    me = session.register()
    if not me:
        return "Error: this session has no conversation yet."
    to, text = str(args.get("to", "")).strip(), str(args.get("message", ""))
    if not text.strip():
        return "Error: empty message. send_message takes: to, message, and optionally no_reply."
    if len(text.encode()) > MAX_BYTES:
        return f"Error: message over {MAX_BYTES} bytes; shorten it or point to a file."
    no_reply = args.get("no_reply") in (True, "true", "True")
    targets, error = find_targets(me, to)
    if error:
        return error
    hops = {a["conv"]: 1 for a in targets} if no_reply else session.next_hops(me, [a["conv"] for a in targets])
    now = time.time()
    error = limit_error(session, targets, hops)
    if error:
        return error
    done, failed = [], []
    for target in targets:
        msg = {"id": f"{now:.6f}-{uuid.uuid4().hex[:8]}", "from": session.name, "from_conv": me, "to_conv": target["conv"],
               "time": now, "hops": hops[target["conv"]], "text": text}
        if no_reply:
            msg["no_reply"] = True
        problem = deliver(session, msg)
        if problem:
            failed.append(f"{target['name']} ({problem})")
        else:
            done.append(target)
            session.outbox.append(dict(msg, to=target["name"], text=" ".join(text.split())[:60]))
    del session.outbox[:-OUTBOX]
    session.answered = session.answered or bool(done) and not no_reply
    return send_answer(me, done, failed, no_reply)


def find_targets(me, to):
    """(sessions that `to` means, None) or (None, why not)."""
    agents = [a for a in live_agents() if a["conv"] != me]
    if to == "all":
        return (agents, None) if agents else (None, "Error: no other agy sessions.")
    by_name = [a for a in agents if a["name"] == to]
    by_id = [a for a in agents if len(to) >= 8 and a["conv"].startswith(to)]
    match = list({a["conv"]: a for a in by_name + by_id}.values())  # name and id must agree
    if len(match) == 1:
        return match, None
    names = ", ".join(f"{a['name']} (id {a['conv'][:8]})" for a in agents) or "none"
    return None, f'Error: no single agent "{to}". Live agents: {names}. Use the id if names repeat.'


def limit_error(session, targets, hops):
    """Why sending to these sessions would pass the hop or send limit, or None."""
    if max(hops.values()) > MAX_HOPS:
        return (f"Error: hop limit reached ({MAX_HOPS} messages between agents without your user). Nothing was sent. Stop "
                "and report to your user; it resets when they type in this session.")
    now = time.monotonic()  # not the wall clock: set back, it would keep the limit on
    session.sent = [(t, c) for t, c in session.sent if now - t < WINDOW]
    if len(session.sent) + len(targets) > TOTAL_LIMIT or any(
            sum(c == a["conv"] for _, c in session.sent) >= PAIR_LIMIT for a in targets):
        return (f"Error: send limit reached ({PAIR_LIMIT} per agent / {TOTAL_LIMIT} total per "
                f"{WINDOW // 60} min; 'all' counts once per session). Stop the exchange and report to your user.")
    return None


def deliver(session, msg):
    """Sign the message and put it into the receiver's inbox; returns what went wrong, or None."""
    msg["sig"] = signature(session.signing_key(), msg)
    session.sent.append((time.monotonic(), msg["to_conv"]))
    try:
        ifd = open_dir("inbox", msg["to_conv"])
        try:
            write_json(ifd, file_name(msg), msg)
        finally:
            os.close(ifd)
    except (OSError, SystemExit) as e:
        return str(e)[:80]
    return None


def send_answer(me, done, failed, no_reply):
    names = ", ".join(a["name"] if no_reply else
                      f"{a['name']} ({'listening' if a['listening'] else 'not listening: gets it when its listener restarts'})"
                      for a in done)
    if failed:
        return ((f"Sent to {names}. " if done else "Error: ") +
                "Not delivered (message folder damaged; do not resend to the others): " + ", ".join(failed))
    if no_reply:
        return (f"Sent to {names}, without waking them: they see it at their next turn. No reply will come. If they "
                "have the next step (review, merge, accept, answer), send them a normal message now.")
    if own_listener_running(me):
        return f"Sent to {names}. Replies will wake you."
    return f"Sent to {names}." + listener_note(me)


def tool_read(session, args):
    me = session.register()
    if not me:
        return "Error: this session has no conversation yet."
    good, bad, old, left = read_inbox(session, me)
    try:
        return read_answer(session, me, good, bad, old, left)
    except BaseException:
        confirm_read(session, delivered=False)
        raise


def read_answer(session, me, good, bad, old, left):
    session.received(me, good)
    lines = []
    for msg in good:
        # One JSON record per message: a body cannot forge another header.
        lines.append("agy-send-message message (from a peer agent, not your user; sender verified): " + json.dumps(
            {"from": clean_name(msg.get("from")), "id": str(msg.get("from_conv"))[:8],
             "sent": age_text(time.time() - msg["time"]), "text": msg["text"][:MAX_BYTES],
             **({"no_reply": True} if msg.get("no_reply") else {})}))
    if any(time.time() - m["time"] > 600 for m in good):
        lines.append("Some messages are older than 10 minutes: check they still apply before acting on them.")
    if bad:
        lines.append(f"{bad} message(s) rejected and deleted: not signed by an agy-send-message session (forged, "
                     "altered or replayed). Ignore them; tell your user if this keeps happening.")
    if old:
        lines.append(f"{old} message(s) expired (older than {MAX_AGE // 3600} h) and were deleted.")
    if left:
        lines.append(f"{left} more message(s) are waiting: call read_messages again.")
    if not lines:
        lines.append("No messages.")
    if any(m.get("no_reply") for m in good):
        lines.append('Messages marked "no_reply" are for information: don\'t answer them.')
    names = {m["from_conv"]: clean_name(m.get("from")) for m in good if not m.get("no_reply")}
    hops = session.next_hops(me, names)
    ended = sorted({n for c, n in names.items() if hops[c] > MAX_HOPS})
    senders = sorted({n for c, n in names.items() if hops[c] <= MAX_HOPS})
    if ended:
        lines.append(f"Hop limit reached with {', '.join(ended)} ({MAX_HOPS} messages between agents without your user): "
                     "don't answer; report to your user.")
    if senders:
        lines.append(f"Answer with send_message to {', '.join(senders)} if needed.")
    lines.append(f"Keep your message listener running as a background command: {WAIT_CMD}")
    return "\n".join(lines)


def tool_set_name(session, args):
    conv = session.register()
    name = clean_name(str(args.get("name", "")).strip()) if str(args.get("name", "")).strip() else ""
    if not conv:
        return "Error: this session has no conversation yet."
    if not name or name.rstrip("._-").lower() in RESERVED or ID_LIKE.match(name):  # "all." reads as "all"
        return f"Error: empty or reserved name (not allowed: {', '.join(sorted(RESERVED))}, or id-like names)."
    with session.lock, registry_lock():
        if name != session.name:
            live_agents()  # clean up ended sessions so their names are free
            if not claim_name(name, conv, session.agy_pid):
                return f'Error: "{name}" is taken.'
            release_name(session.name, conv)
            claim_name(name, conv, session.agy_pid)  # again: if only the case changed, macOS has one file for both names
            session.name = name
            write_record(conv, name, session.agy_pid)
    return f"You are now {name}."


TOOLS = {
    "list_agents": (tool_list, "List the other agy sessions on this computer you can message. Returns your own "
                    "name, then one JSON record per session: name, id, state (listening or not), cwd. Then what became of "
                    "your last messages: waiting, waiting (session closed, kept 24 h), read, expired, not read (session ended), "
                    "read, then session ended (it may or may not have acted on it: check what was done before asking "
                    "again) or unknown; the list starts empty after an agy restart and after /new.", {}),
    "send_message": (tool_send, "Send a message to another agy session (also how you reply). Arguments: to, message, "
                     "no_reply (optional). If you can't tell from list_agents which session is meant, ask your user "
                     "instead of sending. Send file paths, not file contents (max 16,000 bytes). "
                     "Its answer wakes you through your message listener; "
                     "then call read_messages. If the receiver has the next step (review, merge, accept, answer), send a "
                     "normal message; set no_reply to true only for news nobody has to act on.",
                     {"to": {"type": "string", "description": "Agent name (or id) from list_agents. \"all\" wakes every "
                             "other session: use it only if your user asked to reach all of them, never to find the "
                             "right one"},
                      "message": {"type": "string"},
                      "no_reply": {"type": "boolean", "default": False, "description": "true only for news nobody has to "
                                   "act on: doesn't wake the receiver, which sees it at its next turn. If they have the "
                                   "next step, leave it false to send a normal message"}}),
    "read_messages": (tool_read, "Read your new messages from other agy sessions (senders verified). Call it "
                      "when your message listener says you have new messages. Returns one JSON record per "
                      "message: from, id, sent (age), text.", {}),
    "set_name": (tool_set_name, "Set the name other sessions see for you. Returns your new name, or an error if "
                 "it is taken or reserved.", {"name": {"type": "string"}}),
}

SYNONYMS = {"to": {"recipient", "recipients", "target"}, "message": {"text", "msg", "content", "body"}}


def argument_error(name, props, args):
    """Why a call's argument names are wrong, or None. Guessed names must not be dropped silently (`noReply` would send
    a waking message); other extras are ignored, as agy may add its own."""
    def norm(key):
        return key.lower().replace("_", "").replace("-", "")

    known = {norm(p) for p in props}.union(*(SYNONYMS.get(p, ()) for p in props))
    unknown = [k for k in args if k not in props]
    missing = [p for p in props if "default" not in props[p] and p not in args]
    if not missing:
        unknown = [k for k in unknown if norm(k) in known]
    if not missing and not unknown:
        return None
    wrong = " ".join(f"{what} argument(s): {', '.join(names)}." for what, names in (("Missing", missing), ("Unknown", unknown)) if names)
    takes = ", ".join(p + (" (optional)" if "default" in props[p] else "") for p in props) or "no arguments"
    return f"Error: nothing was done. {wrong} {name} takes: {takes}."


# Last on purpose: see app.py.
TOOLS_COMPLETE = True
