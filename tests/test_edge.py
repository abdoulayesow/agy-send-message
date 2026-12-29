"""Edge cases for agy_send_message.py that don't need live agy sessions.  Run: python3 -I tests/test_edge.py [topic ...]

The checks are in edge/t_<topic>.py. Each topic runs in its own process with its own temporary folder (never
/tmp/agy-send-message-<uid>). A check that is missing, new or double compared with edge/checks.txt fails the run.
"macOS: " checks run on a Mac only. A Mac without a C compiler may skip checks that need one ("SKIPPED ..."), GitHub may not.
"""
import os, re, shutil, signal, subprocess, sys, tempfile, time
from collections import Counter

EDGE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "edge")
AT_ONCE = 4
TOPIC_SECONDS = 300  # a topic that takes longer is stopped; "entry" took over 120 s on an Intel Mac
POLL_SECONDS = 0.05
# The topic's own folder is the only one added to the path: -I leaves it out.
START = "import runpy, sys; sys.path.insert(0, sys.argv[1]); runpy.run_path(sys.argv[2], run_name='__main__')"
IS_MAC = sys.platform == "darwin"
MAC_ONLY = "macOS: "  # a check name that starts so is run, and expected, on a Mac only
SKIP_LINE = re.compile(r"^SKIPPED (.*)$", re.M)
CHECK_LINE = re.compile(r"^(PASS|FAIL) (.*?)(?:  \(.*)?$")


class Topic:
    """One topic file, running in its own process group."""

    def __init__(self, edge, name, work, seconds):
        self.name, self.seconds, self.problem = name, seconds, None
        folder = os.path.join(work, name)
        os.mkdir(folder)
        self.log = os.path.join(work, name + ".log")
        with open(self.log, "wb") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-I", "-B", "-c", START, edge, os.path.join(edge, f"t_{name}.py")],
                stdin=subprocess.DEVNULL, stdout=log, stderr=log, env=dict(os.environ, TMPDIR=folder), start_new_session=True)
        self.deadline = time.monotonic() + seconds

    def is_done(self):
        code = self.process.poll()
        if code is None and time.monotonic() < self.deadline:
            return False
        self.stop()
        if code is None:
            self.problem = f"stopped after {self.seconds} s"
        elif code:
            self.problem = f"exit code {code}"
        return True

    def stop(self):
        """End the topic and whatever it started."""
        try:
            os.killpg(self.process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        self.process.wait()

    def output(self):
        with open(self.log, encoding="utf-8", errors="replace") as f:
            return f.read()


def run_topics(edge, names, work, seconds):
    """[(topic name, output, problem or None)], in the order of `names`."""
    waiting, running, done = list(names), [], {}
    try:
        while waiting or running:
            while waiting and len(running) < AT_ONCE:
                running.append(Topic(edge, waiting.pop(0), work, seconds))
            for topic in [t for t in running if t.is_done()]:
                running.remove(topic)
                done[topic.name] = (topic.name, topic.output(), topic.problem)
            time.sleep(POLL_SECONDS)
    finally:  # also after Ctrl-C
        for topic in running:
            topic.stop()
    return [done[name] for name in names]


def find_problems(outcomes, seen, expected, is_complete):
    problems = [f"topic {name}: {problem}" for name, _, problem in outcomes if problem]
    problems += [f"topic {name}: no checks" for name, output, _ in outcomes if not read_checks(output)]
    problems += [f"used twice: {name}" for name, count in seen.items() if count > 1]
    problems += [f"twice in checks.txt: {name}" for name, count in expected.items() if count > 1]
    problems += [f"not in checks.txt: {name}" for name in seen if name not in expected]
    if not IS_MAC:
        problems += [f"not a Mac: {name}" for name in seen if name.startswith(MAC_ONLY)]
    left_out = [name for _, output, _ in outcomes for name in SKIP_LINE.findall(output)]
    if not IS_MAC or os.environ.get("CI"):
        problems += [f"skipped: {name}" for name in left_out]
    if is_complete:
        left_out += skipped(expected)
        problems += [f"missing: {name}" for name in expected if name not in seen and name not in left_out]
    return problems


def skipped(expected):
    """The check names this system doesn't run."""
    return [] if IS_MAC else [name for name in expected if name.startswith(MAC_ONLY)]


def read_checks(output):
    """[(PASS or FAIL, check name)]"""
    return [match.groups() for match in map(CHECK_LINE.match, output.splitlines()) if match]


def is_success_line(line):
    return re.match(r"([1-9][0-9]*)/\1 passed\Z", line) is not None


def main(chosen, edge=EDGE, seconds=TOPIC_SECONDS):
    known = sorted(f[2:-3] for f in os.listdir(edge) if f.startswith("t_") and f.endswith(".py"))
    unknown = [name for name in chosen if name not in known]
    if unknown or not known:
        print(f"no topic {', '.join(unknown) or 'files'}. Topics: {', '.join(known)}")
        return 1
    with open(os.path.join(edge, "checks.txt"), encoding="utf-8") as f:
        expected = Counter(f.read().splitlines())
    names = sorted(set(chosen)) or known
    work = tempfile.mkdtemp(prefix="agy-send-message-test-")
    try:
        outcomes = run_topics(edge, names, work, seconds)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    checks = []
    for _, output, _ in outcomes:
        print(output, end="")
        checks += read_checks(output)
    problems = find_problems(outcomes, Counter(name for _, name in checks), expected, names == known)
    for name in skipped(expected) if names == known else []:
        print(f"skipped, macOS only: {name}")  # not "NOT RUN": check.sh would call a failed run incomplete
    for problem in problems:
        print(f"PROBLEM {problem}")
    passed = sum(result == "PASS" for result, _ in checks)
    print(f"\n{passed}/{len(checks)} passed" + (f", {len(problems)} problem(s), see above" if problems else ""))
    return 0 if passed == len(checks) and not problems else 1


if __name__ == "__main__":
    for stop_signal in (signal.SIGTERM, signal.SIGHUP):  # like Ctrl-C: end the topics, remove the folder
        if signal.getsignal(stop_signal) != signal.SIG_IGN:  # ignored under nohup: stays so
            signal.signal(stop_signal, lambda signum, frame: sys.exit(128 + signum))
    sys.exit(main(sys.argv[1:]))
