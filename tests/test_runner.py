"""Tests of the runner in test_edge.py, with made-up topic files.  Run: python3 -I tests/test_runner.py (a few seconds)"""
import contextlib, io, os, shutil, signal, subprocess, sys, tempfile, time
sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.append(HERE)
import test_edge  # noqa: E402

results = []


def check(label, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + label + (f"  ({detail})" if detail and not ok else ""))


def run(topics, expected, chosen=(), seconds=20):
    """The runner on these topic files ({name: code}): exit code, output."""
    with tempfile.TemporaryDirectory(prefix="agy-send-message-test-runner-") as edge:
        for name, code in topics.items():
            with open(os.path.join(edge, f"t_{name}.py"), "w", encoding="utf-8") as f:
                f.write(code)
        with open(os.path.join(edge, "checks.txt"), "w", encoding="utf-8") as f:
            f.write("".join(f"{x}\n" for x in expected))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = test_edge.main(list(chosen), edge, seconds)
        return code, out.getvalue()


def last(out):
    return out.splitlines()[-1]


def is_alive(pid):
    # `ps` rather than /proc, which not every system has. No line: no such process. Z: ended, only not yet reaped.
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=subprocess.PIPE, universal_newlines=True,
                           timeout=10).stdout.strip()
    return bool(state) and not state.startswith("Z")


ONE, TWO = "print('PASS one')\n", "print('PASS two')\n"

running, ended = subprocess.Popen(["sleep", "60"]), subprocess.Popen(["sleep", "0"])  # `ended` is not reaped: a zombie
limit = time.time() + 10
while is_alive(ended.pid) and time.time() < limit:
    time.sleep(0.05)
got = is_alive(running.pid), is_alive(ended.pid)
running.kill()
running.wait()
ended.wait()
check("alive: a running process yes, a zombie and a reaped one no",
      got == (True, False) and not is_alive(running.pid), got)

code, out = run({"a": "import time; time.sleep(0.5)\n" + ONE, "b": TWO}, ["one", "two"])
check("all as expected: exit 0, N/N passed, output in a fixed order",
      code == 0 and last(out) == "2/2 passed" and out.index("PASS one") < out.index("PASS two"), out)

broken = {
    "a failed check": ({"a": ONE, "b": "print('FAIL two  (why)')"}, ["one", "two"], "FAIL two  (why)"),
    "a missing check": ({"a": ONE}, ["one", "two"], "two"),
    "a new check that isn't in checks.txt": ({"a": ONE + TWO}, ["one"], "two"),
    "a name used twice": ({"a": ONE, "b": ONE}, ["one"], "one"),
    "a name listed twice in checks.txt": ({"a": ONE}, ["one", "one"], "one"),
    "a crash after the last check": ({"a": ONE + "raise ValueError('boom')"}, ["one"], "boom"),
    "a silent exit code": ({"a": ONE + "import os; os._exit(3)"}, ["one"], "exit code 3"),
    "a topic without checks": ({"a": ONE, "b": ""}, ["one"], "b"),
    "no topic files": ({}, [], "no topic"),
}
for what, (topics, expected, named) in broken.items():
    code, out = run(topics, expected)
    problem = "\n".join(x for x in out.splitlines() if not x.startswith("PASS "))
    check(f"{what}: fails and is named", code == 1 and named in problem
          and not test_edge.is_success_line(last(out)), out)

is_mac, both = test_edge.IS_MAC, ["one", "macOS: two"]
test_edge.IS_MAC = False
code, out = run({"a": ONE}, both)
check("a macOS check elsewhere: not expected, named as skipped, not counted as passed",
      code == 0 and last(out) == "1/1 passed" and "skipped, macOS only: macOS: two" in out.splitlines(), out)
code, out = run({"a": ONE + "print('PASS macOS: two')"}, both)
check("a macOS check that reports elsewhere fails the run", code == 1 and "not a Mac: macOS: two" in out, out)
test_edge.IS_MAC = True
code, out = run({"a": ONE}, both)
check("a macOS check missing on a Mac fails the run", code == 1 and "missing: macOS: two" in out, out)
ci = os.environ.pop("CI", None)
skips = {"a": ONE + "print('SKIPPED macOS: two')"}
code, out = run(skips, both)
check("a check skipped on a Mac without a compiler is named and not counted", code == 0 and last(out) == "1/1 passed"
      and "SKIPPED macOS: two" in out.splitlines(), out)
os.environ["CI"] = "true"
code, out = run(skips, both)
check("a check skipped on GitHub fails the run", code == 1 and "skipped: macOS: two" in out, out)
del os.environ["CI"]
test_edge.IS_MAC = False
code, out = run({"a": ONE + "print('SKIPPED two')"}, ["one", "two"])
check("a check skipped on another system fails the run", code == 1 and "skipped: two" in out, out)
if ci is not None:
    os.environ["CI"] = ci
test_edge.IS_MAC = is_mac

start = time.time()
hang = ("import subprocess, time\np = subprocess.Popen(['sleep', '60'])\nprint('PASS one', flush=True)\n"
        "print('pid', p.pid, flush=True)\ntime.sleep(60)")
code, out = run({"a": hang}, ["one"], seconds=1)
pid = next(x.split()[1] for x in out.splitlines() if x.startswith("pid "))
check("a hanging topic is stopped, with its child processes", code == 1 and "stopped after 1 s" in out
      and time.time() - start < 15 and not is_alive(pid), out)

code, out = run({"a": ONE, "b": TWO}, ["one", "two"], chosen=["b"])
check("one topic alone: only its checks, nothing reported as missing", code == 0 and last(out) == "1/1 passed", out)
code, out = run({"a": ONE}, ["one"], chosen=["nope"])
check("an unknown topic is refused, the known ones are named", code == 1 and "nope" in out and "a" in last(out), out)

code, out = run({"a": "import tempfile\nprint('folder', tempfile.mkdtemp())\n" + ONE}, ["one"])
folder = next(x.split()[1] for x in out.splitlines() if x.startswith("folder "))
check("temporary folders are removed", code == 0 and not os.path.exists(folder), folder)

p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "test_edge.py"), "nope"], stdout=subprocess.PIPE,
                   stderr=subprocess.PIPE, universal_newlines=True, timeout=30)
check("the command's exit code is the runner's", p.returncode == 1 and "nope" in p.stdout, p.stdout + p.stderr)



def stopped_by(signum):
    """A copy of the runner with one endless topic, stopped by this signal: exit code, topic still alive, folders left."""
    with tempfile.TemporaryDirectory(prefix="agy-send-message-test-runner-") as base:
        os.makedirs(os.path.join(base, "edge"))
        os.mkdir(os.path.join(base, "tmp"))
        shutil.copy(os.path.join(HERE, "test_edge.py"), base)
        open(os.path.join(base, "edge", "checks.txt"), "w").close()
        pid_file = os.path.join(base, "pid")
        with open(os.path.join(base, "edge", "t_a.py"), "w", encoding="utf-8") as f:
            f.write(f"import os, time\nwith open({pid_file + '.new'!r}, 'w') as f:\n    f.write(str(os.getpid()))\n"
                    f"os.rename({pid_file + '.new'!r}, {pid_file!r})\ntime.sleep(60)")
        p = subprocess.Popen([sys.executable, "-I", os.path.join(base, "test_edge.py")], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, env=dict(os.environ, TMPDIR=os.path.join(base, "tmp")),
                             # a shell starts background jobs with Ctrl-C ignored, and children inherit that
                             preexec_fn=lambda: signal.signal(signum, signal.SIG_DFL))
        limit = time.time() + 20
        while not os.path.exists(pid_file) and time.time() < limit:
            time.sleep(0.05)
        p.send_signal(signum)
        code = p.wait(timeout=20)
        with open(pid_file, encoding="utf-8") as f:
            pid = int(f.read())
        left = is_alive(pid)
        if left:
            os.kill(pid, signal.SIGKILL)
        return code, left, os.listdir(os.path.join(base, "tmp"))


for signum in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
    code, left, folders = stopped_by(signum)
    check(f"{signum.name}: the runner ends its topics and removes its folder", code != 0 and not left and not folders,
          f"{code} {left} {folders}")

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
