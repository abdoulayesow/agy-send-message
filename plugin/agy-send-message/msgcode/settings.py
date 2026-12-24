"""The user's settings in ~/.config/agy-send-message/settings.json, read once when a process starts. Agents can't be stopped
from asking for more by a setting alone: the bounds here always apply."""
import os

from .base import KEY_DIR
from .files import DIR_FLAGS, read_json

FILE = "settings.json"
NEVER = 0
# name: (default, lowest, highest)
BOUNDS = {
    "max_hops": (12, 2, 30),               # messages between agents in one chain without the user typing: ends loops
    "messages_per_session": (30, 1, 60),   # to one session per WINDOW
    "messages_total": (60, 1, 120),        # to all sessions per WINDOW
    "reminder_minutes": (30, 5, 1440),     # Stop hook: ask to start the listener at most this often; 0 = never
}


def is_allowed(name, value):
    _, lowest, highest = BOUNDS[name]
    return type(value) is int and (lowest <= value <= highest or (name == "reminder_minutes" and value == NEVER))


def read_settings(folder=KEY_DIR):
    """Every setting; the default for one that is missing or not allowed. Never raises: the hooks need an answer."""
    try:
        dfd = os.open(folder, DIR_FLAGS)
    except OSError:
        saved = {}
    else:
        try:
            saved = read_json(dfd, FILE) or {}
        finally:
            os.close(dfd)
    return {name: saved[name] if is_allowed(name, saved.get(name)) else bounds[0] for name, bounds in BOUNDS.items()}


_now = read_settings()
MAX_HOPS = _now["max_hops"]
PAIR_LIMIT = _now["messages_per_session"]
TOTAL_LIMIT = _now["messages_total"]
NAG_EVERY = _now["reminder_minutes"] * 60  # seconds

# Last on purpose: see app.py.
SETTINGS_COMPLETE = True
