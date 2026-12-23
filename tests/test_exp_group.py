"""No process a harness started outlives its `exp run`.

`exp run` scans and places the run folder once, when the run ends. A process the harness left running
used to write there afterwards, unscanned and into git. Now the run's process group (a job object on
Windows) is ended first, on every way a run ends.

Each test runs the real CLI in a throwaway git repo (`exp_repo.py`). The harness starts a **lingerer**:
detached from the run's stdout and stderr, so the wrapper does not wait on its pipes, it writes a
channel file into the run folder once the test, after `exp run` has returned, creates the file `go`.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from exp_repo import EXP, EXP_DIR, clean_env, exp, fake_gitleaks, git, make_repo, only_run

LINGERER = """import ctypes, os, pathlib, signal, sys, threading, time
base, kind = pathlib.Path(sys.argv[1]), sys.argv[2]
def linger():
    (base / "ready").write_text("", encoding="utf-8")
    for _ in range(1200):
        if (base / "go").exists():
            (pathlib.Path(os.environ["EXP_RUN_DIR"]) / "channels" / "late.csv").write_text("late", encoding="utf-8")
            (base / "wrote").write_text("", encoding="utf-8")
            break
        time.sleep(0.05)
if kind == "stubborn":
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if kind == "own-group-thread":  # its main thread ends, and the process reads as a zombie in /proc
    threading.Thread(target=linger).start()
    ctypes.CDLL(None).pthread_exit(None)
linger()
"""

# argv: the lingerer's two, then how the harness ends: an exit code, or "hang".
LEAVER = """import pathlib, subprocess, sys, time
quiet = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
group = {"process_group": 0} if sys.argv[2].startswith("own-group") else {}
subprocess.Popen([sys.executable, "lingerer.py", *sys.argv[1:3]], **quiet, **group)
while not (pathlib.Path(sys.argv[1]) / "ready").exists():
    time.sleep(0.02)
print("left", flush=True)
if sys.argv[3] == "hang":
    time.sleep(120)
sys.exit(int(sys.argv[3]))
"""

posix_only = pytest.mark.skipif(
    os.name == "nt", reason="POSIX signals and process groups; CI runs Linux"
)


def repo_with(tmp_path: Path, **files: str) -> Path:
    return make_repo(tmp_path, files={f"{name}.py": text for name, text in files.items()})


def command(*harness: str, options: tuple[str, ...] = ()) -> list[str]:
    return [
        "run",
        "--key",
        "q-key",
        "--class",
        "exploratory",
        "--input",
        "input.tsv",
        "--model",
        "none",
        "--material",
        "bench",
        *options,
        "--",
        sys.executable,
        *harness,
    ]


def leaver(tmp_path: Path, kind: str, ends: str) -> list[str]:
    return ["leaver.py", str(tmp_path), kind, ends]


def start(
    repo: Path, args: list[str], ignored: tuple[int, ...] = (), closed: tuple[int, ...] = ()
) -> subprocess.Popen:
    """`exp run` left running, for a test that signals it. It starts with the signals a terminal gives,
    whatever this process has: a shell's background job, say, has SIGINT ignored."""

    def signals() -> None:
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGCHLD):
            signal.signal(sig, signal.SIG_IGN if sig in ignored else signal.SIG_DFL)
        for fd in closed:
            os.close(fd)

    return subprocess.Popen(
        [sys.executable, str(EXP), *args],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env={**clean_env(), "EXP_GITLEAKS": str(fake_gitleaks())},
        preexec_fn=None if os.name == "nt" else signals,
    )


def wait_for(path: Path) -> None:
    deadline = time.monotonic() + 30
    while not path.exists():
        assert time.monotonic() < deadline, f"no {path.name} after 30 s"
        time.sleep(0.02)


def assert_nothing_is_written_late(tmp_path: Path, repo: Path) -> None:
    """Release the lingerer: were it alive it would write within 0.05 s."""
    assert (tmp_path / "ready").exists(), (
        "the lingerer never started, so its silence would prove nothing"
    )
    (tmp_path / "go").write_text("", encoding="utf-8")
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline and not (tmp_path / "wrote").exists():
        time.sleep(0.05)
    names = [
        n for n in git(repo, "ls-files", "--others", "--exclude-standard", "-z").split("\0") if n
    ]
    assert any(n.endswith("/record.json") for n in names), (
        names
    )  # the listing does see the run folder
    assert [n for n in names if n.endswith("late.csv")] == [], (
        "unscanned, and `git add` would take it"
    )
    assert not (tmp_path / "wrote").exists(), "the lingerer outlived the run"


@pytest.mark.parametrize("ends, status", [("0", "finished"), ("3", "failed")])
def test_a_process_left_running_when_the_harness_exits_is_ended_before_exp_run_returns(
    tmp_path, ends, status
):
    repo = repo_with(tmp_path, leaver=LEAVER, lingerer=LINGERER)

    done = exp(repo, *command(*leaver(tmp_path, "plain", ends)))

    assert done.returncode == int(ends), done.stderr
    assert_nothing_is_written_late(tmp_path, repo)
    _, record, _, _ = only_run(repo)
    assert (record["status"], record["end"]["exit_code"]) == (status, int(ends))
    assert "exp run: ended 1 process(es) the harness left running" in done.stderr
    assert record["end"]["left_running"] == 1


@posix_only
@pytest.mark.parametrize("kind", ["own-group", "own-group-thread"])
def test_a_process_left_running_in_a_group_of_its_own_is_ended(tmp_path, kind):
    # As `timeout CMD &` or a shell with `set -m` leaves one: out of the harness's group, in its session.
    repo = repo_with(tmp_path, leaver=LEAVER, lingerer=LINGERER)

    done = exp(repo, *command(*leaver(tmp_path, kind, "0")))

    assert done.returncode == 0, done.stderr
    assert_nothing_is_written_late(tmp_path, repo)


def test_a_process_of_a_run_killed_at_its_time_limit_is_ended(tmp_path):
    # No agent here: a person's run with --time-limit takes the same path.
    repo = repo_with(tmp_path, leaver=LEAVER, lingerer=LINGERER)

    done = exp(repo, *command(*leaver(tmp_path, "plain", "hang"), options=("--time-limit", "4")))

    assert "killed at the wall-clock limit (4s)" in done.stderr
    assert_nothing_is_written_late(tmp_path, repo)
    _, record, _, _ = only_run(repo)
    assert record["status"] == "aborted"
    assert "left_running" not in record["end"], "the whole run was killed, not something it left"


@posix_only
@pytest.mark.parametrize(
    "name, kind",
    [
        ("SIGINT", "plain"),
        ("SIGTERM", "stubborn"),
        ("SIGHUP", "plain"),
        ("SIGQUIT", "plain"),
    ],
)
def test_an_interrupted_run_ends_its_processes_and_is_recorded(tmp_path, name, kind):
    # The stubborn one ignores SIGTERM: the kill after the grace time ends it.
    repo = repo_with(tmp_path, leaver=LEAVER, lingerer=LINGERER)

    proc = start(repo, command(*leaver(tmp_path, kind, "hang")))
    wait_for(tmp_path / "ready")
    proc.send_signal(getattr(signal, name))
    _, err = proc.communicate(timeout=30)

    assert_nothing_is_written_late(tmp_path, repo)
    _, record, _, index = only_run(repo)
    assert record["status"] == index["status"] == "aborted", err
    assert record["end"]["exit_code"] == -signal.SIGTERM  # asked to stop, and it did


@posix_only
def test_a_second_interrupt_ends_the_wait_for_a_process_that_does_not_stop(tmp_path):
    repo = repo_with(tmp_path, leaver=LEAVER, lingerer=LINGERER)

    proc = start(repo, command(*leaver(tmp_path, "stubborn", "hang")))
    wait_for(tmp_path / "ready")
    proc.send_signal(signal.SIGINT)
    time.sleep(1)
    proc.send_signal(signal.SIGINT)
    again = time.monotonic()
    _, err = proc.communicate(timeout=30)

    assert time.monotonic() - again < 3, "the rest of the 5 s was waited out"
    assert_nothing_is_written_late(tmp_path, repo)
    assert only_run(repo)[1]["status"] == "aborted", err


@posix_only
@pytest.mark.parametrize("harness, code", [("import time; time.sleep(60)", -9), ("pass", 0)])
def test_an_interrupt_that_comes_while_the_harness_starts_is_not_lost(monkeypatch, harness, code):
    # Not even when the harness is gone by the time the wrapper looks: the run was interrupted.
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_group

    with exp_group.Interrupts() as interrupts:
        os.kill(os.getpid(), signal.SIGTERM)  # raised here, it would leave the harness to nobody
        group = exp_group.Group([sys.executable, "-c", harness], interrupts)
        time.sleep(1)
        exited = group.wait(None)
        exit_code, _, _ = group.end()

    assert (exited, exit_code) == (False, code)


@posix_only
def test_a_harness_that_moves_itself_to_another_group_of_an_outer_run_is_ended(monkeypatch):
    # Inside another run's harness the wrapper has no session to look in, only the group it made.
    monkeypatch.syspath_prepend(str(EXP_DIR))
    monkeypatch.setenv("EXP_RUN_ID", "outer")
    import exp_group

    moves = "import os, time; os.setpgid(0, os.getpgid(os.getppid())); time.sleep(60)"
    group = exp_group.Group([sys.executable, "-c", moves], exp_group.Interrupts())
    group.wait(1)

    assert group.end() == (-signal.SIGKILL, 0, 0)


@posix_only
def test_a_run_started_with_its_output_closed_is_recorded_and_leaves_nothing_running(tmp_path):
    # `exp run … >&- 2>&-`, or a launcher that gives it neither.
    repo = repo_with(tmp_path, leaver=LEAVER, lingerer=LINGERER)

    proc = start(repo, command(*leaver(tmp_path, "plain", "0")), closed=(1, 2))
    proc.communicate(timeout=30)

    assert_nothing_is_written_late(tmp_path, repo)
    run_dir, record, _, _ = only_run(repo)
    assert (record["status"], proc.returncode) == ("finished", 0)
    assert (run_dir / "channels" / "stdout.txt").read_text(encoding="utf-8") == "left\n"


@posix_only
def test_a_harness_the_kill_does_not_end_is_given_up_on(monkeypatch):
    # As one running as another user, whom the wrapper may not signal.
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_group

    monkeypatch.setattr(exp_group, "DEATH_SECONDS", 0.5)
    harness = "import subprocess, time; subprocess.Popen(['sleep', '60']); time.sleep(60)"
    group = exp_group.Group([sys.executable, "-c", harness], exp_group.Interrupts())
    while len(group._running()) < 2:
        time.sleep(0.02)
    with monkeypatch.context() as patch:
        patch.setattr(exp_group.Group, "_kill", lambda self: None)
        ended = group.end()
    group.end()

    assert ended == (None, 0, 2)  # none counted as left running and ended


HOLDER = """import subprocess
print("left", flush=True)
subprocess.Popen(["sleep", "30"])
"""


@posix_only
def test_a_process_the_kill_does_not_end_is_named_in_the_record_and_not_waited_for(
    tmp_path, monkeypatch, capsys
):
    # It holds the run's stdout, and the wrapper may not signal it: the record must not wait for it.
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp as cli
    import exp_group

    repo = repo_with(tmp_path, holder=HOLDER)
    for name in set(os.environ) - set(clean_env()):
        monkeypatch.delenv(name)
    monkeypatch.setenv("EXP_GITLEAKS", str(fake_gitleaks()))
    monkeypatch.chdir(repo)
    monkeypatch.setattr(exp_group, "DEATH_SECONDS", 0.5)
    groups, make = [], exp_group.Group.__init__
    monkeypatch.setattr(
        exp_group.Group,
        "__init__",
        lambda self, *a, **k: (groups.append(self), make(self, *a, **k))[1],
    )

    with monkeypatch.context() as patch:
        patch.setattr(exp_group.Group, "_kill", lambda self: None)
        began = time.monotonic()
        code = cli.main(command("holder.py"))
        took = time.monotonic() - began
    os.killpg(
        groups[0].child.pid, signal.SIGKILL
    )  # the sleep still in that group keeps the id taken

    _, record, _, _ = only_run(repo)
    assert took < 15, "it waited for the 30 s sleep"
    assert (code, record["status"], record["end"]["not_ended"]) == (0, "finished", 1)
    assert "left_running" not in record["end"]
    assert "1 of the harness's processes did not end when killed" in capsys.readouterr().err


FLOOD = """import os, pathlib, subprocess, sys
pathlib.Path(os.environ["EXP_RUN_DIR"], "notes.txt").write_text("a stray file: one more notice", encoding="utf-8")
subprocess.Popen([sys.executable, "leaver.py", sys.argv[1], "plain", "hang"], stdout=subprocess.DEVNULL)
while True:
    sys.stderr.write("\\n" * 500)  # one byte a line, so that the pipe fills to its last byte
"""


@posix_only
def test_an_interrupt_ends_a_run_whose_console_nobody_reads(tmp_path):
    repo = repo_with(tmp_path, flood=FLOOD, leaver=LEAVER, lingerer=LINGERER)

    proc = start(repo, command("flood.py", str(tmp_path)))
    wait_for(tmp_path / "ready")
    time.sleep(1)  # by now the pipe behind the wrapper's stderr is full
    proc.send_signal(signal.SIGTERM)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and only_run(repo)[1]["status"] == "in-flight":
        time.sleep(0.2)
    proc.send_signal(signal.SIGTERM)  # it may still wait to say how the run ended: not for ever
    proc.wait(timeout=5)
    proc.stdout.close()
    proc.stderr.close()

    assert only_run(repo)[1]["status"] == "aborted"
    assert_nothing_is_written_late(tmp_path, repo)


@posix_only
def test_a_run_inside_another_run_ends_with_it(tmp_path):
    repo = repo_with(tmp_path, leaver=LEAVER, lingerer=LINGERER)
    inner = [sys.executable, str(EXP), *command(*leaver(tmp_path, "plain", "hang"))]
    outer = command("x", options=("--time-limit", "5"))

    done = exp(repo, *outer[: outer.index("--") + 1], *inner)

    assert "killed at the wall-clock limit (5s)" in done.stderr
    assert "warning: this run is inside the harness of" in done.stderr
    assert_nothing_is_written_late(tmp_path, repo)


# Exits at once, leaving a process in a session of its own that holds the run's stdout.
ESCAPE = """import pathlib, subprocess, sys
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(25)"], start_new_session=True)
pathlib.Path(sys.argv[1], "ready").write_text("", encoding="utf-8")
print("harness ran", flush=True)
"""


@posix_only
def test_an_interrupt_ends_the_wait_for_output_held_by_a_process_that_left_the_run(tmp_path):
    repo = repo_with(tmp_path, escape=ESCAPE)

    proc = start(repo, command("escape.py", str(tmp_path)))
    wait_for(tmp_path / "ready")
    time.sleep(1)  # the harness is gone, and only its output is waited for
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(timeout=15) == 0

    run_dir, record, _, _ = only_run(repo)
    assert record["status"] == "finished"
    assert (run_dir / "channels" / "stdout.txt").read_text(encoding="utf-8") == "harness ran\n"
    proc.stdout.close()
    proc.stderr.close()


@posix_only
def test_the_exit_code_is_the_harness_s_own_when_the_caller_ignores_sigchld(tmp_path):
    # The kernel reaps such a caller's children itself: the exit code is lost, and the pid is free again.
    repo = make_repo(tmp_path)

    proc = start(repo, command("harness.py", "fail"), ignored=(signal.SIGCHLD,))
    _, err = proc.communicate(timeout=30)

    assert proc.returncode == 3, err
    assert only_run(repo)[1]["end"]["exit_code"] == 3


def test_a_run_whose_terminal_went_away_is_still_recorded(tmp_path):
    repo = make_repo(tmp_path)
    read, write = os.pipe()
    os.close(read)

    subprocess.run(
        [sys.executable, str(EXP), *command("harness.py")],
        cwd=repo,
        stdout=write,
        stderr=write,
        env={**clean_env(), "EXP_GITLEAKS": str(fake_gitleaks())},
        timeout=30,
    )
    os.close(write)

    run_dir, record, _, _ = only_run(repo)
    assert (record["status"], record["end"]["exit_code"]) == ("finished", 0)
    assert (run_dir / "channels" / "stdout.txt").read_text(encoding="utf-8") == "harness ran\n"


@pytest.mark.skipif(
    os.name != "nt", reason="Windows ends a job with its last handle; POSIX has no such thing"
)
def test_a_killed_wrapper_takes_the_run_with_it_on_windows(tmp_path):
    repo = repo_with(tmp_path, leaver=LEAVER, lingerer=LINGERER)

    proc = start(repo, command(*leaver(tmp_path, "plain", "hang")))
    wait_for(tmp_path / "ready")
    proc.kill()
    proc.communicate(timeout=30)

    assert_nothing_is_written_late(tmp_path, repo)


# A grandchild that stops cleanly when asked: one more row, then exit.
TIDY = """import os, pathlib, signal, sys, time
rows = (pathlib.Path(os.environ["EXP_CHANNELS_DIR"]) / "rows.csv").open("w", encoding="utf-8")
def stop(signum, frame):
    time.sleep(0.5)
    rows.write("last\\n")
    rows.close()
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
rows.write("first\\n")
rows.flush()
pathlib.Path(sys.argv[1], "ready").write_text("", encoding="utf-8")
time.sleep(120)
"""
PARENT = """import signal, subprocess, sys
signal.signal(signal.SIGTERM, lambda *_: None)
subprocess.run([sys.executable, "tidy.py", sys.argv[1]])
"""


@posix_only
def test_an_interrupted_run_gives_its_processes_time_to_finish_what_they_write(tmp_path):
    repo = repo_with(tmp_path, parent=PARENT, tidy=TIDY)

    proc = start(repo, command("parent.py", str(tmp_path)))
    wait_for(tmp_path / "ready")
    proc.send_signal(signal.SIGTERM)
    proc.send_signal(signal.SIGHUP)  # a service manager may send both: one interrupt, not two
    _, err = proc.communicate(timeout=30)

    run_dir, record, _, _ = only_run(repo)
    assert record["status"] == "aborted", err
    assert (record["end"]["exit_code"], proc.returncode) == (
        0,
        130,
    )  # `exp run … && next` must stop here
    assert (run_dir / record["end"]["channels"]["rows"]["path"]).read_text(
        encoding="utf-8"
    ) == "first\nlast\n"


@posix_only
def test_a_hangup_the_caller_ignores_does_not_stop_the_run(tmp_path):
    # `nohup exp run …`: the terminal closes, the run goes on.
    repo = make_repo(tmp_path)

    proc = start(
        repo, command("harness.py", "wait", str(tmp_path / "go")), ignored=(signal.SIGHUP,)
    )
    assert proc.stdout.readline() == "harness ran\n"
    proc.send_signal(signal.SIGHUP)
    time.sleep(0.3)
    (tmp_path / "go").write_text("", encoding="utf-8")
    _, err = proc.communicate(timeout=30)

    assert proc.returncode == 0, err
    _, record, _, _ = only_run(repo)
    assert record["status"] == "finished"


# Exits at once; its child, holding the run's stdout as a `tee` does, needs another half second.
HANDOFF = """import subprocess, sys
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5); print('drained')"])
"""


def test_a_process_that_finishes_just_after_the_harness_is_waited_for(tmp_path):
    repo = repo_with(tmp_path, handoff=HANDOFF)

    done = exp(repo, *command("handoff.py"))

    assert done.returncode == 0, done.stderr
    assert done.stdout == "drained\n"
    assert "left running" not in done.stderr
    assert "left_running" not in only_run(repo)[1]["end"]


# Starts a process of its own beside `exp run`, in the same session, and says whether it is still there.
CALLER = """import subprocess, sys
beside = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
done = subprocess.run([sys.executable, *sys.argv[1:]], capture_output=True, text=True)
print("run", done.returncode, "beside", beside.poll())
beside.kill()
"""


def test_a_process_the_caller_started_beside_the_run_is_left_alone(tmp_path):
    repo = repo_with(tmp_path, leaver=LEAVER, lingerer=LINGERER, caller=CALLER)
    args = command(*leaver(tmp_path, "plain", "0"))

    done = subprocess.run(
        [sys.executable, "caller.py", str(EXP), *args],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=50,
        env={**clean_env(), "EXP_GITLEAKS": str(fake_gitleaks())},
        start_new_session=True,
    )

    assert done.stdout == "run 0 beside None\n", done.stderr
