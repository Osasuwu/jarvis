"""The harness and every process it started, ended together when the run ends.

`exp run` scans and places the run folder once, after the harness exits. A process the harness left
running could write there after that walk, and those bytes would reach git unscanned. So the harness
starts in a group of its own, and `Group.end` kills whatever is left of the group before the walk,
on every way a run ends: a normal exit, an error, the wall-clock limit, an interrupt. After an exit
of the harness's own, what it started gets `SETTLE_SECONDS` first: a `tee` still draining its pipe,
Python's resource tracker freeing shared memory.

- **Linux**: a new session, whose id is the harness's pid. `end` signals every process of the session:
  the harness's own process group, and any other group in it (`timeout` and a shell with `set -m` each
  make one). The harness is still an unreaped zombie then (`os.waitid` with `WNOWAIT` sees the exit
  and leaves it), so its pid, and with it the session's id, cannot have passed to another process.
- **Windows**: a job object. The harness starts suspended, joins the job, then runs, so no child of
  it can start outside the job. `taskkill /T` is no substitute: it follows parent links, which are
  gone once the harness has exited. The job is also killed when its last handle closes, so a wrapper
  that is itself killed takes the run with it.

Only processes of that session or job are signalled: nothing is looked up by name or by parent.

The harness has no controlling terminal on Linux, so Ctrl-C and a closing terminal reach the wrapper
alone. While `Interrupts` is active, those and SIGTERM raise nothing: they are recorded, and every wait
here looks at the record, so no signal can land between two steps and skip the kill. The wrapper
then calls `Group.interrupt`: SIGTERM to the whole session, `GRACE_SECONDS` to finish, then the kill.

**Not covered.** On Linux, a process that starts a session of its own (`setsid`, a daemon,
`start_new_session=True`), and a wrapper killed with SIGKILL, which can end nothing. On either
system, work the harness asked another service to do (a container, a scheduled task, a remote host):
that service started it, not the harness. An `exp run` inside another run's harness is warned about:
it takes only a process group of its own, in the outer session, so that the outer run's end reaches
it. It then misses a process its harness put in another group, and when the outer run is killed first,
its own record stays `in-flight`. Also a process in a group of its own that keeps forking and exiting
faster than /proc can be read, one the wrapper may not kill (it runs as another user, as after `sudo`;
the record counts it in `end.not_ended`), and on Windows, when the system refuses the job, whatever
outlives the harness (a warning says so).
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import time
from pathlib import Path

import exp_record as rec

SETTLE_SECONDS = 2  # after the harness exits, for what it started to finish on its own
GRACE_SECONDS = 5  # the same after an interrupt
BURST_SECONDS = 0.5  # signals this close together are one interrupt
DEATH_SECONDS = 5  # after the kill, for the killed processes to be gone
POLL_SECONDS = 0.05


class Interrupts:
    """While active, a signal that asks the wrapper to stop is recorded and does nothing else. One the
    caller ignores stays ignored: under `nohup` a closing terminal must not stop the run."""

    NAMES = ("SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT", "SIGBREAK")

    def __init__(self) -> None:
        self.first: float | None = None  # when the first came
        self.again = (
            False  # another came later, not in the same burst (a service manager sends two)
        )
        self.previous = {}

    def __enter__(self) -> Interrupts:
        for name in self.NAMES:
            sig = getattr(signal, name, None)
            if sig is not None and signal.getsignal(sig) in (
                signal.SIG_DFL,
                signal.default_int_handler,
            ):
                self.previous[sig] = signal.signal(sig, self._record)
        return self

    def __exit__(self, *exc) -> None:
        for sig, handler in self.previous.items():
            signal.signal(sig, handler)

    def _record(self, signum, frame) -> None:
        now = time.monotonic()
        if self.first is None:
            self.first = now
        elif now - self.first > BURST_SECONDS:
            self.again = True


class Group:
    """A started harness and the processes it started."""

    def __init__(self, command: list[str], interrupts: Interrupts, **popen) -> None:
        self.interrupts, self.job = interrupts, None
        if os.name == "nt":
            self.child, self.job = _start_in_job(command, popen)
        else:
            if (
                signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN
            ):  # else the kernel reaps the harness itself
                signal.signal(signal.SIGCHLD, signal.SIG_DFL)
            own = {"process_group": 0} if outer_run() else {"start_new_session": True}
            self.child = subprocess.Popen(command, **own, **popen)
        self.stdout, self.stderr = self.child.stdout, self.child.stderr

    def wait(self, seconds: float | None) -> bool:
        """Wait for the harness itself to exit; False when `seconds` ran out or an interrupt came, also
        when the harness is gone already: Ctrl-C on Windows makes it exit too."""
        return (
            _until(self._exited, seconds, lambda: self.interrupts.first is not None)
            and self.interrupts.first is None
        )

    def settle(self) -> None:
        """Give what the harness started `SETTLE_SECONDS` to finish on its own."""
        _until(self._gone, SETTLE_SECONDS, lambda: self.interrupts.first is not None)

    def interrupt(self) -> None:
        """Ask all of them to stop, and give them `GRACE_SECONDS`; a second interrupt ends the wait."""
        if os.name != "nt":  # there the console already sent Ctrl-C to every process in it
            self._signal(signal.SIGTERM)
        _until(self._gone, GRACE_SECONDS, lambda: self.interrupts.again)

    def end(self) -> tuple[int | None, int, int]:
        """Kill what is left and wait until it is gone: (the harness's exit code, None when even the
        kill did not end it; how many other processes were still running; how many of them all are
        alive after `DEATH_SECONDS` all the same)."""
        left = set(self._running()) - {self.child.pid}
        deadline = time.monotonic() + DEATH_SECONDS
        self._kill()
        while not (gone := _until(self._gone, 0.2)) and time.monotonic() < deadline:
            self._kill()  # one forked while the others were being killed
        alive = set() if gone else set(self._running()) or {self.child.pid}
        exit_code = self.child.wait() if gone else self.child.poll()
        if self.job:
            self.job.close()
        return exit_code, len(left - alive), len(alive)

    def _exited(self) -> bool:
        """Whether the harness itself has exited, leaving it unreaped on Linux."""
        if os.name == "nt":
            return self.child.poll() is not None
        return os.waitid(os.P_PID, self.child.pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is not None

    def _gone(self) -> bool:
        return self._exited() and not self._running()

    def _running(self) -> list[int]:
        """The pids that still run, the harness included."""
        if self.job:
            return self.job.pids()
        if os.name == "nt":
            return [] if self._exited() else [self.child.pid]
        return [pid for pid, _ in _members(self.child.pid)]

    def _kill(self) -> None:
        if self.job:
            self.job.kill()
        elif os.name == "nt":  # no job (see `_start_in_job`): the tree as far as parent links reach
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(self.child.pid)], capture_output=True
            )
        else:
            self._signal(signal.SIGKILL)
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(
                    self.child.pid, signal.SIGKILL
                )  # wherever it moved itself; unreaped, so its pid is its own

    def _signal(self, sig: int) -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self.child.pid, sig)  # in one step, so none of these can fork past it
        for pid, pgrp in _members(self.child.pid):
            if pgrp == self.child.pid:
                continue
            with contextlib.suppress(OSError):
                pidfd = os.pidfd_open(pid)
                try:  # the pidfd pins the process, so the second look and the signal are about one process
                    if _stat(pid)[2] == self.child.pid:
                        signal.pidfd_send_signal(pidfd, sig)
                finally:
                    os.close(pidfd)


def outer_run() -> str | None:
    """The run whose harness this wrapper runs in, if any."""
    return os.environ.get("EXP_RUN_ID")


def drain(tees: list, seconds: float | None, interrupts: Interrupts) -> bool:
    """Wait for the harness's last output to be copied, then stop the copying; False when it was not
    read to its end: a process that left the session, or that the kill did not end, holds the output, or
    nothing reads this wrapper's own. Given `seconds` (None: as long as it takes),
    or until an interrupt."""

    def copied() -> bool:
        return not any(tee.is_alive() for tee in tees)

    _until(copied, seconds, lambda: interrupts.first is not None)
    done = _until(copied, DEATH_SECONDS)
    for tee in tees:
        tee.close()
    return done


def _until(done, seconds: float | None, stop=lambda: False) -> bool:
    """Poll `done` until it holds; False when `seconds` ran out or `stop` held first. Polled, not
    blocked on: a blocking wait misses the recorded interrupts, and cannot leave the child unreaped."""
    deadline = None if seconds is None else time.monotonic() + seconds
    while not done():
        if stop() or (deadline is not None and time.monotonic() >= deadline):
            return False
        time.sleep(POLL_SECONDS)
    return True


def _stat(pid: int | str, task: str = "") -> tuple[str, int, int]:
    """(state, process group, session) of a process or one thread of it, from /proc."""
    text = Path(f"/proc/{pid}{task}/stat").read_text(encoding="utf-8", errors="replace")
    # `pid (name) state ppid pgrp session …`; the name may hold spaces and parentheses.
    state, _, pgrp, session = text.rpartition(")")[2].split()[:4]
    return state, int(pgrp), int(session)


def _runs(pid: str, state: str) -> bool:
    """Whether a process still runs. One whose main thread has ended reads as a zombie while its other
    threads go on."""
    if state in "ZX":
        return any(
            _stat(pid, f"/task/{task}")[0] not in "ZX" for task in os.listdir(f"/proc/{pid}/task")
        )
    return True


def _members(leader: int) -> list[tuple[int, int]]:
    """(pid, process group) of each process in the leader's group or session that still runs."""
    members = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            state, pgrp, session = _stat(name)
            if leader in (pgrp, session) and _runs(name, state):
                members.append((int(name), pgrp))
        except (OSError, ValueError):  # it ended meanwhile
            continue
    return members


# --- Windows ---------------------------------------------------------------------------------


def _start_in_job(command: list[str], popen: dict):
    """(the harness, its job), or (the harness, None) with a warning when Windows refuses the job."""
    import exp_winjob

    child = subprocess.Popen(command, creationflags=exp_winjob.CREATE_SUSPENDED, **popen)
    job = None
    try:
        try:
            job = exp_winjob.Job()
            job.add(child)
        except OSError as exc:
            rec.stderr_print(
                f"exp run: warning: no job object for the harness ({exc}); a process it leaves running "
                "is not ended, and what that writes to the run folder after the run is not scanned"
            )
            if job:
                job.close()
            job = None
        exp_winjob.resume(child)
    except BaseException:
        child.kill()
        raise
    return child, job
