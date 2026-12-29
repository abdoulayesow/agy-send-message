"""The background command that waits for messages (inside agy's sandbox, if there is one) and whether it is running."""
import os, stat, time

from .base import CONV_RE, GONE_AFTER, LISTEN_FRESH, MSG_RE, ROOT, WAIT_CMD, is_fresh
from .files import open_dir, remove, touch


def own_listener_running(conv, fresh=None):
    """True if this conversation's listener heartbeat is fresh (read-only; /tmp is untrusted, so this is only a hint)."""
    try:
        st = os.stat(f"{ROOT}/agents/{conv}.listen", follow_symlinks=False)
        return stat.S_ISREG(st.st_mode) and is_fresh(time.time() - st.st_mtime, fresh or LISTEN_FRESH)
    except OSError:
        return False


def listener_note(conv):
    if not conv or own_listener_running(conv):
        return ""
    return ("\nNote: your own message listener is not running, so replies will not wake you. Start it now as a "
            f"background command (mention it only if asked, or if your user has to approve it: "
            f"it is the agy-send-message message listener): {WAIT_CMD}")


BROKEN = ("agy-send-message: the message folder /tmp/agy-send-message-<uid> is damaged ({}). Do not restart the listener; "
          "tell your user (fix: close all agy sessions, then run scripts/uninstall.sh and scripts/install.sh).")


def wait():
    conv = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")
    if not CONV_RE.match(conv):
        raise SystemExit("agy-send-message: run this as an agy background command (no conversation id).")
    try:
        listen(conv)
    except (OSError, SystemExit) as e:  # print one line instead of a traceback: no restart loop
        print(BROKEN.format(str(e)[:120]))


def listen(conv):
    """Wait until message files are in this registered conversation's inbox, then say so and exit (agy wakes the agent).
    Never reads them: bodies and senders are only shown, verified, by read_messages."""
    afd, ifd = open_dir("agents"), open_dir("inbox", conv)
    beat = f"{conv}.listen"
    pending, seen, gone_since = [], False, None
    while not pending:
        registered = os.path.exists(f"{ROOT}/agents/{conv}.json")
        seen = seen or registered
        if registered:  # the folders may have been replaced: watch the ones senders use now
            os.close(afd)
            os.close(ifd)
            afd, ifd = open_dir("agents"), open_dir("inbox", conv)
        if seen and not registered:  # this conversation was replaced (/new) or its agy exited
            gone_since = gone_since or time.time()
            if time.time() - gone_since > GONE_AFTER:
                print(f"agy-send-message: the message listener of an earlier conversation ({conv[:8]}) has stopped; it was "
                      "replaced by a newer conversation or agy-send-message was uninstalled. No action needed: do not "
                      "restart it for that conversation. If this conversation has its own listener running, "
                      "keep it.")
                return
        else:
            gone_since = None
            touch(afd, beat)
        # Mail is kept for closed conversations too: waking one that isn't registered would repeat without end.
        pending = [f for f in os.listdir(ifd) if MSG_RE.match(f)] if registered else []
        if not pending:
            time.sleep(1)
    remove(afd, beat)
    print(f"agy-send-message listener: ended because {len(pending)} new message(s) from other agy sessions are waiting. "
          "This is the background listener you started. Next: read_messages (it verifies the senders and repeats "
          "the command to start the listener again).")


# Last on purpose: see app.py.
LISTENER_COMPLETE = True
