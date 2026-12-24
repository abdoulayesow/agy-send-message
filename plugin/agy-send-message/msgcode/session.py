"""This agy session, as its message server sees it: conversation, name, hop counts."""
import os, threading, time

from .base import CONV_RE, HOP_TTL, PRESENCE, ROOT, clean_name
from .files import key_dir
from .signing import load_key
from .agy import last_user_input
from .registry import claim_name, forget, name_owner, records, registry_lock, write_record


class Session:
    """This agy session, seen from its MCP server (a child of the agy process)."""

    def __init__(self):
        self.agy_pid = os.getppid()
        self.name = None
        self.sent = []  # (time, target conv)
        self.outbox = []  # this session's last messages, for their status: from_conv, to_conv, to, id, time, text
        self.seen = {}  # message id -> time, for replay checks
        self.unconfirmed = None  # messages read but not yet confirmed: (conv, inbox fd, lock fd, messages)
        self.conv = None
        self.lock = threading.RLock()
        self.clear_hops()

    def clear_hops(self, conv=None):
        self.hop_conv = conv  # conversation these counts belong to
        self.hops = {}        # sender conv -> (hop count, time sent, time read) of its last message
        self.batch = set()    # senders read since this session last sent something (plus the read before that)
        self.answered = False # sent something since the last read that returned messages

    def received(self, conv, msgs):
        """Remember the hop counts of messages just handed to the agent. Those that need no reply don't count: they
        never wake a session, so they can't keep idle sessions going (an agent that keeps polling can)."""
        if self.hop_conv != conv:
            self.clear_hops(conv)
        msgs = [msg for msg in msgs if not msg.get("no_reply")]
        if msgs:
            if self.answered:  # else keep the earlier senders: the next message may follow from any of them
                self.batch, self.answered = set(), False
            now = time.time()
            for msg in msgs:  # in time order: each sender's last message counts
                self.hops[msg["from_conv"]] = (msg["hops"], msg["time"], now)
                self.batch.add(msg["from_conv"])

    def next_hops(self, conv, targets):
        """Hop count for a message to each target: one more than the message it (probably) follows from. Messages sent
        before the user's last input here, or read over HOP_TTL ago, no longer count."""
        if self.hop_conv != conv:
            self.clear_hops(conv)
        now, typed = time.time(), last_user_input(conv) if self.hops else 0
        count = {c: h for c, (h, sent, read) in self.hops.items() if min(sent, read) >= typed and now - read < HOP_TTL}
        latest = max([count.get(c, 0) for c in self.batch] or [0])  # also covers A -> B -> C -> A
        return {t: 1 + (count[t] if t in self.batch and t in count else max(count.get(t, 0), latest)) for t in targets}

    def signing_key(self):
        return load_key()  # not cached: if the key file is replaced, all sessions switch to the new key at once

    def conversation(self):
        """Active conversation id: the presence lock the agy process holds open."""
        found = []
        try:
            for fd in os.listdir(f"/proc/{self.agy_pid}/fd"):
                try:
                    target = os.readlink(f"/proc/{self.agy_pid}/fd/{fd}")
                except OSError:
                    continue
                if os.path.dirname(target) == PRESENCE and target.endswith(".lock"):
                    conv = os.path.basename(target)[:-5]
                    if CONV_RE.match(conv):
                        try:
                            found.append((os.stat(target).st_mtime, conv))
                        except OSError:
                            continue
        except OSError:
            pass
        return max(found)[1] if found else None

    def cwd(self):
        try:
            return os.readlink(f"/proc/{self.agy_pid}/cwd")
        except OSError:
            return os.getcwd()

    def register(self):
        """Refresh this session's trusted record and /tmp marker; returns the conversation id (None before
        the first prompt). Called on every tool call and every 2 s by a thread (so new sessions show up)."""
        with self.lock, registry_lock():
            conv = self.conversation()
            if not conv:
                return None
            if conv != self.conv or not self.name or not self.intact(conv):
                if self.name and claim_name(self.name, conv, self.agy_pid):
                    name = self.name  # kept across /new
                else:
                    base = clean_name("agy-" + os.path.basename(self.cwd().rstrip("/")))
                    name = next((n for n in [base] + [f"{base}-{i}" for i in range(2, 100)]
                                 if claim_name(n, conv, self.agy_pid)), None)
                    if not name:
                        raise SystemExit("agy-send-message: no free name")
                write_record(conv, name, self.agy_pid)
                for old, rec in records().items():  # after /new: our older conversations end here
                    if old != conv and rec["pid"] == self.agy_pid:
                        forget(old, rec, dead_only=False)
                self.conv, self.name = conv, name
            elif not os.path.exists(f"{ROOT}/agents/{conv}.json"):
                write_record(conv, self.name, self.agy_pid)  # marker deleted from /tmp: put it back
            return conv

    def intact(self, conv):
        """Our trusted record and name claim are still there (else re-register fully)."""
        if records().get(conv) != {"name": self.name, "pid": self.agy_pid}:
            return False
        ndfd = key_dir("names")
        try:
            return name_owner(ndfd, self.name) == conv
        finally:
            os.close(ndfd)


# Last on purpose: see app.py.
SESSION_COMPLETE = True
