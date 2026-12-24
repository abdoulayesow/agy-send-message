"""The other agy hooks: ask the agent to start its listener, and point it to waiting messages."""
import hashlib, json, os, sys, time

from .base import CONV_RE, KEY_DIR, NOTE_RE, STOP_FRESH, WAIT_CMD, WAKE_TIME
from .files import key_dir, remove, write_json
from .settings import NAG_EVERY
from .agy import agy_ancestor, listener_allowed
from .inbox import waiting
from .listener import own_listener_running


def session_start():
    """SessionStart hook: ask the agent to start its listener (the MCP server registers the session)."""
    try:
        data = json.loads(sys.stdin.read() or "{}")
        if CONV_RE.match(str(data.get("conversationId", ""))) and agy_ancestor():
            note = ("agy-send-message: start your message listener now as a background command "
                    f"(do not wait for it; mention it only if asked, or if your user has to approve it: "
                    f"it is the agy-send-message message listener): {WAIT_CMD}\n"
                    "Expected later: when a message arrives, that command ends and prints one line starting with "
                    "'agy-send-message listener:'. While you are busy, agy may attach that line to another command's "
                    "result. Its only purpose is to tell you to call read_messages, or that the listener has a problem.")
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": note}}]}))
    except Exception as e:  # a hook must never break the session
        print(f"agy-send-message hook: {e}", file=sys.stderr)


def hook_input():
    data = json.loads(sys.stdin.read() or "{}")
    conv = str(data.get("conversationId", ""))
    return data, (conv if CONV_RE.match(conv) and agy_ancestor() else "")


def turn_start_hook():
    """PreInvocation hook: at the start of a turn (not before its later model calls), point the agent to waiting
    messages: those that need no reply, for which the listener doesn't wake it, and older ones it missed. If the user
    didn't allow the message tools, once per set of messages: reading them makes agy ask the user."""
    try:
        data = json.loads(sys.stdin.read() or "{}")
        conv = str(data.get("conversationId", ""))
        if int(data.get("invocationNum") or 0) != 0 or not CONV_RE.match(conv):
            return
        mail, notes = waiting(conv), waiting(conv, NOTE_RE)
        if mail and time.time() - float(mail[0][:17]) < WAKE_TIME:
            return  # most likely the listener just woke the agent for it: everything is read together
        if (mail or notes) and agy_ancestor():
            if not listener_allowed():
                if not mail_due(conv, mail + notes, "turn"):
                    return
                mail_reminded(conv, mail + notes, "turn")
            note = (f"agy-send-message: {len(mail + notes)} message(s) from other agy sessions are waiting. Call read_messages "
                    'first, then go on with this turn. Don\'t answer those marked "no_reply".')
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": note}}]}))
    except Exception as e:  # a hook must never break the session
        print(f"agy-send-message hook: {e}", file=sys.stderr)


def stop_hook():
    """Stop hook: at the end of a turn with no listener running, remind the agent of waiting messages (a busy agent
    can miss or distrust the listener's line), else ask it to start the listener (at most every NAG_EVERY).
    continuationActive guards against a loop (agy sets it after a Stop hook kept the agent going this turn)."""
    try:
        data, conv = hook_input()
        if not conv or data.get("continuationActive") or data.get("terminationReason") != "NO_TOOL_CALL" \
                or own_listener_running(conv, STOP_FRESH) or not listener_allowed():
            return
        if not mail_due(conv, waiting(conv)) and nagged_recently(conv):
            return
        time.sleep(2)  # a listener started at the very end of the turn writes its first heartbeat within ~1 s
        if own_listener_running(conv, STOP_FRESH):
            return
        names = waiting(conv)
        if mail_due(conv, names):
            mail_reminded(conv, names)
            reason = (f"agy-send-message: {len(names)} message(s) from other agy sessions are waiting and your message "
                      "listener has ended. Call read_messages, answer if needed, then start the listener again as a "
                      f"background command: {WAIT_CMD}")
        elif nag_due(conv):
            reason = ("agy-send-message: your message listener is not running. Start it now as a background command, "
                      "then stop (mention it only if asked, or if your user has to approve it: it is the "
                      f"agy-send-message message listener): {WAIT_CMD}")
        else:
            return
        print(json.dumps({"decision": "continue", "reason": reason}))
    except Exception as e:
        print(f"agy-send-message hook: {e}", file=sys.stderr)


def nagged_recently(conv):
    if not NAG_EVERY:  # the user wants no reminders
        return True
    try:
        return time.time() - os.stat(f"{KEY_DIR}/sessions/{conv}.nag", follow_symlinks=False).st_mtime < NAG_EVERY
    except OSError:
        return False


def nag_due(conv):
    """At most one Stop-hook reminder per conversation per NAG_EVERY (also stops nagging when the listener
    can't run, e.g. a damaged message folder). Kept in the trusted folder, which the sandbox can't see."""
    if not NAG_EVERY:
        return False
    dfd = key_dir("sessions")
    try:
        name = f"{conv}.nag"
        try:
            if time.time() - os.stat(name, dir_fd=dfd, follow_symlinks=False).st_mtime < NAG_EVERY:
                return False
        except FileNotFoundError:
            pass
        remove(dfd, name)
        os.close(os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd))
        return True
    finally:
        os.close(dfd)


def mail_digest(names):
    return hashlib.sha256("\n".join(names).encode()).hexdigest()


def mail_due(conv, names, kind="mail"):
    """Remind once per set of waiting messages, so unreadable mail can't cause a reminder every turn."""
    try:
        with open(f"{KEY_DIR}/sessions/{conv}.{kind}") as f:
            return bool(names) and json.load(f) != mail_digest(names)
    except (OSError, ValueError):
        return bool(names)


def mail_reminded(conv, names, kind="mail"):
    dfd = key_dir("sessions")
    try:
        write_json(dfd, f"{conv}.{kind}", mail_digest(names))
        if kind == "mail":
            remove(dfd, f"{conv}.nag")  # if the agent reads the mail but forgets its listener, the next turn may say so
    finally:
        os.close(dfd)


# Last on purpose: see app.py.
HOOKS_COMPLETE = True
