"""This agy session, as its message server sees it: conversation, name, hop counts."""
import os, threading, time

from .base import CLOCK_SLACK, HOP_TTL, PRESENCE, ROOT, clean_name
from .files import key_dir
from .signing import load_key
from .processes import open_locks, working_folder
from .agy import last_user_input, pid_alive
from .registry import claim_name, closed_records, drop_closed, name_owner, records, retire, write_record
from .trusted import registry_lock


class Session:
    """This agy session, seen from its MCP server (a child of the agy process)."""

    def __init__(self):
        self.agy_pid = os.getppid()
        self.name = None
        self.sent = []  # (time.monotonic(), target conv)
        self.outbox = []  # this session's last messages, for their status: from_conv, to_conv, to, id, time, text
        self.seen = {}  # message id -> time, for replay checks
        self.unconfirmed = None  # messages read but not yet confirmed: (conv, inbox fd, lock fd, messages)
        self.conv = None
        self.lock = threading.RLock()
        self.clear_hops()

    def has_agy_parent(self):
        """False also if that can't be told: then nothing is registered or deleted."""
        return pid_alive(self.agy_pid) is True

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
        # A read far in the future means the clock moved back: the user's typing could never be newer than it. Forgotten,
        # not only skipped: it would count again once the clock has caught up.
        self.hops = {c: h for c, h in self.hops.items() if now - h[2] > -CLOCK_SLACK}
        count = {c: h for c, (h, sent, read) in self.hops.items() if min(sent, read) >= typed and now - read < HOP_TTL}
        latest = max([count.get(c, 0) for c in self.batch] or [0])  # also covers A -> B -> C -> A
        return {t: 1 + (count[t] if t in self.batch and t in count else max(count.get(t, 0), latest)) for t in targets}

    def signing_key(self):
        return load_key()  # not cached: if the key file is replaced, all sessions switch to the new key at once

    def conversation(self):
        """Active conversation id: the presence lock the agy process holds open. None also if that can't be told
        for every one of its files: a newer lock could be among the unread ones."""
        found = []
        try:
            for conv in open_locks(self.agy_pid):
                try:
                    found.append((os.stat(os.path.join(PRESENCE, f"{conv}.lock")).st_mtime, conv))
                except FileNotFoundError:
                    continue
        except OSError:
            return None
        return max(found)[1] if found else None

    def cwd(self):
        try:
            return working_folder(self.agy_pid)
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
                name = self.take_name(conv)
                write_record(conv, name, self.agy_pid)
                drop_closed(conv)  # after the record: killed in between, the name is in one of the two
                self.conv, self.name = conv, name
            elif not os.path.exists(f"{ROOT}/agents/{conv}.json"):
                write_record(conv, self.name, self.agy_pid)  # marker deleted from /tmp: put it back
            for old, rec in records().items():  # after /new: our older conversations end here (each time: it may have failed)
                if old != conv and rec["pid"] == self.agy_pid:
                    retire(old, rec, replaced=True)
            return conv

    def take_name(self, conv):
        """Claim a name for conv: our own (kept across /new), else the one this conversation had (a resume), else one
        made from the folder. A name made from the folder gives way to one that was given."""
        try:
            folder = os.path.basename(self.cwd().rstrip("/"))
        except OSError:  # deleted: a name we already have must not depend on it
            folder = ""
        base = clean_name("agy-" + folder)
        # 37: leaves room for "-99" within the 40 characters of a name
        defaults = [base] + [f"{base[:37]}-{i}" for i in range(2, 100)]
        had = records().get(conv, {}).get("name") or closed_records().get(conv)
        known = [had, self.name] if self.name in defaults and had not in defaults else [self.name, had]
        name = next((n for n in known + defaults if n and claim_name(n, conv, self.agy_pid)), None)
        if not name:
            raise SystemExit("agy-send-message: no free name")
        return name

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
