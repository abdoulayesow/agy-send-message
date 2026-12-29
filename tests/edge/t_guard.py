"""Hooks before a session or command starts, and the listener's Python."""
import contextlib, json, os, shutil, subprocess, sys, time

from common import ME, PLUGIN, PRELUDE, check, child, m

# SessionStart hook outside agy: silent, no failure, message folder untouched.
p = child("m.session_start()", stdin=json.dumps({"conversationId": ME, "cwd": "/x"}))
check("hook is silent and safe outside agy", p.returncode == 0 and p.stdout == "", p.stdout + p.stderr)

# PreToolUse guard: the allow entry is a prefix match in agy, so anything else using the script is blocked.
def guard(cmd, name="run_command"):
    d = {"conversationId": ME, "toolCall": {"name": name, "args": {"CommandLine": cmd}}}
    out = child("m.guard_hook()", stdin=json.dumps(d)).stdout.strip()
    return json.loads(out).get("decision") if out else ""
W, F = m.WAIT_CMD, m.PLUGIN_FILE
renamed = guard(W + " > x", name="Bash")
blocked = [W + " > ~/.bashrc", W + ">x", W + " extra", W + "; rm x", W + " & date", "x=1 " + W,
           W.replace(" wait", " mcp"), W.replace("agy_send_message", "agy_send_\"\"message") + " >x",
           W.replace("agy_send_message", "agy_send_'m'essage") + " >x", "ls; " + W + " > x",
           W + " > f #" + "x" * 70000, W.replace("message", "mess$'\\x61'ge") + " > f",
           W.replace("message", "mess$'\\141'ge") + " > f", W.replace("message", "mess$@age") + " > f",
           W.replace("message.py", "messag?.py") + " > f", W.replace("python", "pyth$'\\x6f'n") + " > f",
           "python3 -I ~/.gemini/config/plugins/agy-send-message/agy_send_message.py wait"]
allowed = [guard(W), guard(" " + W + " "), guard("ls -la"), guard("npm test"), guard("grep -rn agy_send_message ."),
           guard("git -C ~/src/agy-send-message status"), guard(f"cat {F}"),
           guard("cd ~/agy-send-message && python3 -I tests/test_edge.py"), guard('python3 wait.py -i "$X"'),
           guard("for f in *; do python3 lint.py -i $f --wait; done"),
           guard('cd ~/agy-tools && python3 wait_for.py "$URL"')]
check("guard hook: blocks the script except the exact listener command",
      [guard(c) for c in blocked] == ["deny"] * len(blocked) and allowed == [""] * len(allowed) and renamed == "deny",
      f"{[guard(c) for c in blocked]} {allowed}")
# A session still on 0.8.0 names the interpreter it was started with: that whole command passes, nothing else.
other = f"/home/x/.pyenv/versions/3.12.1/bin/python3.12 -I {F} wait"
fine = [guard(other), guard(f"/usr/bin/python3 -I {F} wait")]
blocked = [other + " x", other + "\n", other + "\nrm x", "\n" + other + " ", other + "; rm x", other + " > f",
           "x=1 " + other, f"python3.12 -I {F} wait", f"./bin/python3 -I {F} wait", f"/a b/python3 -I {F} wait",
           f"/a$(id)/python3 -I {F} wait", f"/usr/bin/python3 -I /tmp/x/agy_send_message.py wait",
           f"/usr/bin/python3 -I {F} mcp", f"/usr/bin/python3 {F} wait", f"/usr/bin/env python3 -I {F} wait",
           f"/usr/bin/python3x/sh -I {F} wait"]
got = [guard(c) for c in blocked]
check("guard hook: another interpreter's listener command passes, only as a whole",
      fine == ["", ""] and got == ["deny"] * len(blocked), f"{fine} {got}")
bad = [child("m.guard_hook()", stdin=x).stdout.strip() for x in
       ("{bad json", '{"x": 1}', '{"toolCall": {"name": "run_command", "args": {"CommandLine": 5}}}')]
worse = [child("m.guard_hook()", stdin=x).stdout.strip() for x in
         ('{"toolCall": "' + W + ' > x', '{"toolCall": {"name": "run_command", "args": {"CommandLine": "'
          + W + ' >x"}}' + " " * 70000 + "!", '{"toolCall": {"args": {"CommandLine": "\\u0061gy"}}}x')]
raw = subprocess.run([sys.executable, "-I", "-c", PRELUDE + "m.guard_hook()"], capture_output=True, input=
                     json.dumps({"toolCall": {"args": {"CommandLine": W + " > f #@"}}}).encode().replace(b"@", b"\xff"))
worse.append(raw.stdout.decode().strip())
check("guard hook: fails closed only for input that may concern the plugin", bad == ["", "", ""]
      and all(json.loads(o or "{}").get("decision") == "deny" for o in worse), f"{bad} {worse}")

def decision(command):
    out = child("m.guard_hook()", stdin=json.dumps({"toolCall": {"args": {"CommandLine": command}}})).stdout
    return "user only" in out

denied = ["agy-send-message settings max_hops 30", "cd /x && ~/.local/bin/agy-send-message  settings", "true; agy-send-message settings"]
passed = ["agy-send-message version", "agy-send-message settings_page", "cat ~/.config/agy-send-message/settings.json",
          "git commit -m 'agy-send-message settings'", 'git commit -m "docs\n\nagy-send-message settings: new"',
          'git commit -m "the command (agy-send-message settings)"', "grep '`agy-send-message settings' README.md",
          "rg 'agy-send-message version|agy-send-message settings' docs", "cat > x.md <<'E'\nagy-send-message settings\nE\n"]
got = [decision(x) for x in denied], [decision(x) for x in passed]
check("guard hook: agents can't change the settings with the command", got == ([True] * 3, [False] * 9), got)
start = time.time()
for text in ("\n" * 100000, "agy-send-message" + "\n" * 100000, "agy-send-message \"" + "\\\"" * 50000, "agy-send-message" + "; " * 50000,
             "agy-send-message" + "'" * 99999, "agy-send-message;" + " " * 100000, "a/" * 50000 + "agy-send-message"):
    m.changes_settings(text)
check("guard hook: a long command doesn't slow the settings rule down", time.time() - start < 2, time.time() - start)

# One Python for everything (team test): the one the installer wrote into mcp_config.json, whoever runs the script.
copy = os.path.join(m.ROOT, "installed", "agy-send-message")
shutil.copytree(PLUGIN, copy, ignore=shutil.ignore_patterns("__pycache__"))
config, script = os.path.join(copy, "mcp_config.json"), os.path.realpath(os.path.join(copy, "agy_send_message.py"))
allow_file = os.path.join(m.ROOT, "allow.json")

def installed(text, code="print(m.WAIT_CMD)"):
    if text is None:
        with contextlib.suppress(FileNotFoundError):
            os.remove(config)
    else:
        with open(config, "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode())
    p = subprocess.run([sys.executable, "-I", "-c", PRELUDE.replace(repr(PLUGIN), repr(copy)) + code],
                       capture_output=True, text=True, timeout=10)
    return p.stdout.strip() or p.stderr

def configured(command):
    return json.dumps({"mcpServers": {"messages": {"command": command}}})

own = f"{os.path.realpath(sys.executable)} -I {script} wait"
cmd = f"/opt/other/bin/python3 -I {script} wait"
got = installed(configured("/opt/other/bin/python3"))
check("listener command names the Python in mcp_config.json", got == cmd, got)
with open(allow_file, "w") as f:
    json.dump({"permissions": {"allow": [f"command({cmd})"]}}, f)
got = installed(configured("/opt/other/bin/python3"), f"m.SETTINGS = {allow_file!r}; print(m.listener_allowed())")
check("stop hook: that entry counts as allowed", got == "True", got)
odd = [None, "", "{bad", b"\xff\xfe", "[]", "null", "{}", '{"mcpServers": []}', configured(5), configured(None),
       configured("python3"), configured("bin/python3"), "[" * 100000]
got = [installed(x) for x in odd]
check("missing, damaged or odd mcp_config.json: this Python, no error", got == [own] * len(odd),
      [g[-200:] for g in got if g != own])

# Which processes count as the user's open sessions (install, uninstall, version).
SESSIONS = """
p = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(20)", "/x/agy_send_message.py", "mcp"])
try:
    time.sleep(0.3)
    os_getuid = os.getuid
    os.getuid = lambda: -5
    other = m.open_sessions()
    os.getuid = os_getuid
    print(json.dumps([len(m.open_sessions()) > 0, other]))
finally:
    p.kill()
"""
got = child("import json, os, subprocess, sys, time\n" + SESSIONS)
check("another user's agy sessions don't count", got.stdout.strip() == "[true, []]", got.stdout + got.stderr)

# Characters Python strips but a shell takes as part of the last word.
odd_ends = [guard(W + end) for end in ("\v", "\f", "\r", "\xa0")]
plain_ends = [guard(W + end) for end in (" ", "\t", "\n")]
check("guard hook: only spaces, tabs and newlines may surround the listener command",
      odd_ends == ["deny"] * 4 and plain_ends == [""] * 3, f"{odd_ends} {plain_ends}")
