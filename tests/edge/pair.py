"""Two test sessions: `me` (agy-a) and `peer` (agy-b, registered, with its inbox folder)."""
import os

from common import ME, PEER, Fake, m

me, peer = Fake(ME, "agy-a"), Fake(PEER, "agy-b")
peer.agy_pid = os.getppid()  # a different live process: one registry entry per agy process
peer.register()
inbox = os.path.join(m.ROOT, "inbox", PEER)
