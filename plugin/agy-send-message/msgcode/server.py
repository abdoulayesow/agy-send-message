"""The message server (MCP over stdio) that agy starts for each session, outside its sandbox."""
import contextlib, json, os, re, sys, threading, time

from .base import CONV_RE, MAX_AGE, VERSION, WAIT_CMD
from .files import key_dir, open_dir, remove
from .agy import pid_alive
from .inbox import confirm_read, drop_inbox
from .registry import recorded, records, retire, retire_ended_peers
from .trusted import registry_lock
from .session import Session
from .tools import TOOLS, argument_error


NOT_AGY = ("Error: agy-send-message does not recognise the process that started its server as agy, so this session is not "
           "registered and nothing was changed. Try once more; if it stays, tell your user (fix: restart agy).")


def is_expired(dfd, name, now):
    """Older than any message still accepted, going by the file's time. False if it can't be told."""
    try:
        return now - os.stat(name, dir_fd=dfd, follow_symlinks=False).st_mtime > MAX_AGE + 120
    except OSError:
        return False


def drop_expired_closed(recorded, now):
    """Delete closed records after 24 h, with their inboxes (never that of a conversation with a session record);
    returns the conversations still closed."""
    kept = set()
    dfd = key_dir("closed")
    try:
        for f in os.listdir(dfd):
            conv = f[:-5]
            if not f.endswith(".json") or not CONV_RE.match(conv):
                continue
            if not is_expired(dfd, f, now):
                kept.add(conv)
                continue
            if conv not in recorded:
                drop_inbox(conv)  # before the record: killed in between, the next start does it again
            remove(dfd, f)
    finally:
        os.close(dfd)
    return kept


def clean_leftovers():
    """Delete what was kept for closed conversations after 24 h, and reminder and lock files and expired seen lists of
    conversations that are neither recorded nor closed (a resume must not deliver a message twice)."""
    with registry_lock():
        retire_ended_peers()  # else a free lock file left by a closed one counts as recorded
        known, is_complete = recorded()
        if not is_complete:  # a peer's files would pass for those of an unknown conversation
            return
        now = time.time()
        known |= drop_expired_closed(known, now)
        for sub, pattern in (("sessions", r"(.{36})\.(?:nag|mail|read|turn)\Z"), (None, r"seen-(.{36})\.json\Z")):
            dfd = key_dir(sub)
            try:
                for f in os.listdir(dfd):
                    found = re.match(pattern, f)
                    if not found or not CONV_RE.match(found.group(1)) or found.group(1) in known:
                        continue
                    if is_expired(dfd, f, now):
                        remove(dfd, f)
            finally:
                os.close(dfd)


def retire_ended():
    """Close the sessions that ended without waiting for somebody to list them: a session still on 0.10.0 deletes the
    mail of an ended record it finds. The lock is taken only if there is one, or if there are Copilot sessions."""
    for conv, rec in records().items():
        if pid_alive(rec["pid"]) is False:
            retire(conv, rec)
    retire_ended_peers()


def keep_registered(session):
    is_cleaned = False
    while True:
        try:
            if session.has_agy_parent():
                if not is_cleaned:
                    is_cleaned = True
                    with contextlib.suppress(Exception, SystemExit):
                        clean_leftovers()
                with contextlib.suppress(Exception, SystemExit):
                    retire_ended()
                session.register()
        except BaseException:  # never let the helper thread take the server down
            pass
        time.sleep(2)


def serve_mcp():
    os.close(open_dir("agents"))
    session = Session()
    threading.Thread(target=keep_registered, args=(session,), daemon=True).start()
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except (ValueError, RecursionError):  # RecursionError: deeply nested JSON
            continue
        if not isinstance(req, dict) or req.get("id") is None:
            continue  # notification
        rid = req["id"]
        try:
            with session.lock:
                result = handle(session, req)
        except BaseException as e:  # incl. SystemExit from the mailbox owner check
            if isinstance(e, KeyboardInterrupt):
                raise
            result = None
            err = {"code": -32603, "message": f"agy-send-message: {e}"}
        else:
            err = None if result is not None else {"code": -32601, "message": "method not found"}
        reply = {"jsonrpc": "2.0", "id": rid}
        reply.update({"error": err} if err else {"result": result})
        print(json.dumps(reply), flush=True)
        with session.lock:
            confirm_read(session)


def handle(session, req):
    method, params = req.get("method"), req.get("params")
    params = params if isinstance(params, dict) else {}
    if method == "initialize":
        result = {"protocolVersion": str(params.get("protocolVersion", "2025-06-18")),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "agy-send-message", "version": VERSION},
                  "instructions": f"Message listener command (run in background): {WAIT_CMD}"}
    elif method == "tools/list":
        result = {"tools": [{"name": n, "description": d,
                             "inputSchema": {"type": "object", "properties": p,
                                             "required": [k for k in p if "default" not in p[k]]}}
                            for n, (_, d, p) in TOOLS.items()]}
    elif method == "tools/call":
        name, args = params.get("name"), params.get("arguments")
        fn, _, props = TOOLS.get(name, (None, None, None)) if isinstance(name, str) else (None, None, None)
        args = args if isinstance(args, dict) else {}
        try:
            if not fn:
                text = "Error: unknown tool."
            elif not session.has_agy_parent():
                text = NOT_AGY
            else:
                text = argument_error(name, props, args) or fn(session, args)
        except (Exception, SystemExit) as e:  # report as a tool error, don't crash the server
            text = f"Error: {e}"
        result = {"content": [{"type": "text", "text": text}], "isError": text.startswith("Error")}
    elif method == "ping":
        result = {}
    else:
        result = None
    return result


# Last on purpose: see app.py.
SERVER_COMPLETE = True
