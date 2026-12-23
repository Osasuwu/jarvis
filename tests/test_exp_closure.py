"""Verdict closure on the run record: timebox, one extension, timeout, overdue.

A run past its timebox gets a verdict, one extension with a reason, or a timeout; a timeout is a
status, not a verdict, and a later verdict supersedes it (D1). Every test drives the real
CLI (`skills/experiment/exp.py`) in a throwaway repo (`exp_repo.py`); a run is made past due by
editing its record on disk, since the CLI reads the real clock.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from exp_repo import (
    EXP,
    SETTINGS,
    clean_env,
    exp,
    fake_gitleaks,
    index_files,
    load,
    make_repo,
    only_run,
    run_args,
    run_dirs,
    save,
)


def when(text: str) -> datetime:
    return datetime.fromisoformat(text)


def stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def finished_run(repo: Path, *extra: str) -> tuple[Path, dict]:
    done = exp(repo, *run_args(*extra))
    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    return run_dir, record


def edit(run_dir: Path, change) -> dict:
    path = run_dir / "record.json"
    record = load(path)
    change(record)
    save(path, record)
    return record


def backdate(run_dir: Path, days: int) -> dict:
    """Move the run's start, timebox and extension `days` into the past."""

    def shift(record: dict) -> None:
        back = timedelta(days=days)
        record["start"]["at"] = stamp(when(record["start"]["at"]) - back)
        if record["start"].get("timebox"):
            record["start"]["timebox"]["due"] = stamp(
                when(record["start"]["timebox"]["due"]) - back
            )
        if record.get("extension"):
            record["extension"]["due"] = stamp(when(record["extension"]["due"]) - back)

    return edit(run_dir, shift)


def run_id_of(run_dir: Path) -> str:
    return run_dir.name


# --- the timebox written at run start --------------------------------------------------------


def test_run_writes_a_default_timebox_of_14_days(tmp_path):
    repo = make_repo(tmp_path)
    _, record = finished_run(repo)

    timebox = record["start"]["timebox"]
    assert timebox["days"] == 14
    assert when(timebox["due"]) == when(record["start"]["at"]) + timedelta(days=14)

    listed = exp(repo, "overdue")
    assert listed.returncode == 0, listed.stderr
    assert record["run_id"] not in listed.stdout, "a fresh run is not overdue"


def test_closure_setting_and_flag_set_the_timebox(tmp_path):
    repo = make_repo(tmp_path, SETTINGS + "\n[closure]\ntimebox_days = 3\n")
    _, record = finished_run(repo)
    assert record["start"]["timebox"]["days"] == 3
    assert when(record["start"]["timebox"]["due"]) == when(record["start"]["at"]) + timedelta(
        days=3
    )

    other = make_repo(tmp_path / "flag")
    _, flagged = finished_run(other, "--timebox", "5")
    assert flagged["start"]["timebox"]["days"] == 5


def test_a_timebox_setting_that_is_not_a_positive_int_stops_the_run(tmp_path):
    repo = make_repo(tmp_path, SETTINGS + "\n[closure]\ntimebox_days = 0\n")
    done = exp(repo, *run_args())
    assert done.returncode == 2
    assert "timebox_days" in done.stderr
    assert run_dirs(repo) == [], "nothing is written when the setting is wrong"


# --- one extension, with a reason ------------------------------------------------------------


def test_one_extension_moves_the_due_date_and_a_second_is_refused(tmp_path):
    repo = make_repo(tmp_path)
    run_dir, _ = finished_run(repo)
    run_id = run_id_of(run_dir)
    # A day back, still before due: "from the current due" and "from now" now differ by a day,
    # whatever second the extend lands in.
    record = backdate(run_dir, 1)
    before = when(record["start"]["timebox"]["due"])

    first = exp(repo, "extend", run_id, "--reason", "needs a second data set")
    assert first.returncode == 0, first.stderr
    extension = load(run_dir / "record.json")["extension"]
    assert extension["reason"] == "needs a second data set"
    assert extension["days"] == 14
    assert when(extension["due"]) == before + timedelta(days=14), (
        "due = max(current due, now) + days"
    )

    raw = (run_dir / "record.json").read_bytes()
    second = exp(repo, "extend", run_id, "--reason", "again")
    assert second.returncode == 3, second.stderr
    assert "already" in second.stderr
    assert (run_dir / "record.json").read_bytes() == raw, (
        "a refused extension leaves the record alone"
    )


def test_extension_of_a_run_already_past_due_counts_from_now(tmp_path):
    repo = make_repo(tmp_path)
    run_dir, _ = finished_run(repo)
    backdate(run_dir, 30)
    start = datetime.now(timezone.utc)

    done = exp(repo, "extend", run_id_of(run_dir), "--reason", "late data", "--days", "2")
    assert done.returncode == 0, done.stderr
    due = when(load(run_dir / "record.json")["extension"]["due"])
    assert (
        start + timedelta(days=2) - timedelta(seconds=5)
        <= due
        <= datetime.now(timezone.utc) + timedelta(days=2)
    )


def test_extension_is_refused_after_a_verdict_and_needs_a_reason(tmp_path):
    repo = make_repo(tmp_path)
    run_dir, _ = finished_run(repo)
    run_id = run_id_of(run_dir)

    empty = exp(repo, "extend", run_id, "--reason", "  ")
    assert empty.returncode == 2, empty.stderr
    assert "reason" in empty.stderr

    assert exp(repo, "verdict", run_id, "rejected").returncode == 0
    raw = (run_dir / "record.json").read_bytes()
    late = exp(repo, "extend", run_id, "--reason", "more time")
    assert late.returncode == 3, late.stderr
    assert (run_dir / "record.json").read_bytes() == raw


# --- timeout: a status, not a verdict --------------------------------------------------------


def test_timeout_is_refused_before_the_due_date(tmp_path):
    repo = make_repo(tmp_path)
    run_dir, _ = finished_run(repo)
    raw = (run_dir / "record.json").read_bytes()

    done = exp(repo, "timeout", run_id_of(run_dir), "--reason", "gave up")
    assert done.returncode == 3, done.stderr
    assert "not past" in done.stderr
    assert (run_dir / "record.json").read_bytes() == raw


def test_timeout_after_the_due_date_is_recorded_apart_from_the_verdict(tmp_path):
    repo = make_repo(tmp_path)
    run_dir, _ = finished_run(repo)
    run_id = run_id_of(run_dir)
    backdated = backdate(run_dir, 20)
    assert run_id in exp(repo, "overdue").stdout, (
        "a run 20 days old with a 14-day timebox is overdue"
    )

    done = exp(repo, "timeout", run_id, "--reason", "no time to analyse")
    assert done.returncode == 0, done.stderr
    record = load(run_dir / "record.json")
    assert record["timeout"]["reason"] == "no time to analyse"
    assert record["timeout"]["due"] == backdated["start"]["timebox"]["due"]
    assert record["verdict"] is None, "a timeout is not a verdict"
    assert load(index_files(repo)[0])["verdict"] is None
    assert run_id not in exp(repo, "overdue").stdout, (
        "a timed-out run is closed for the overdue list"
    )

    raw = (run_dir / "record.json").read_bytes()
    again = exp(repo, "timeout", run_id, "--reason", "twice")
    assert again.returncode == 3, again.stderr
    assert (run_dir / "record.json").read_bytes() == raw


def test_a_verdict_supersedes_a_timeout_and_keeps_it_as_history(tmp_path):
    repo = make_repo(tmp_path)
    run_dir, _ = finished_run(repo)
    run_id = run_id_of(run_dir)
    backdate(run_dir, 20)
    assert exp(repo, "timeout", run_id, "--reason", "parked").returncode == 0
    timeout = load(run_dir / "record.json")["timeout"]

    done = exp(repo, "verdict", run_id, "inconclusive")
    assert done.returncode == 0, done.stderr
    assert "supersedes the timeout" in done.stdout
    record = load(run_dir / "record.json")
    assert record["verdict"]["value"] == "inconclusive"
    assert record["timeout"] == timeout
    assert load(index_files(repo)[0])["verdict"] == "inconclusive"


def test_lookup_shows_a_timed_out_run_as_timed_out(tmp_path):
    # `exp lookup` is the one prior-runs listing: a timeout is a status beside the verdict.
    repo = make_repo(tmp_path)
    run_dir, _ = finished_run(repo)
    run_id = run_id_of(run_dir)
    backdate(run_dir, 20)
    assert exp(repo, "timeout", run_id, "--reason", "parked").returncode == 0
    day = load(run_dir / "record.json")["timeout"]["at"][:10]

    done = exp(repo, "lookup", "q-key")

    assert done.returncode == 0, done.stdout + done.stderr
    (line,) = [line for line in done.stdout.splitlines() if line.startswith(run_id)]
    assert line.split()[1:5] == ["exploratory", "finished", "verdict=none", f"timeout={day}"]


def test_a_dead_wrapper_run_takes_a_timeout_then_a_verdict(tmp_path):
    repo = make_repo(tmp_path)
    run_dir, _ = finished_run(repo)
    run_id = run_id_of(run_dir)

    def die(record: dict) -> None:  # the wrapper was killed before it could finalise
        record["status"] = "in-flight"
        record["end"] = None

    edit(run_dir, die)
    backdate(run_dir, 20)
    early = exp(repo, "verdict", run_id, "rejected")
    assert early.returncode == 2 and "in flight" in early.stderr, (
        "no verdict on a live-looking run without a timeout"
    )

    assert exp(repo, "timeout", run_id, "--reason", "wrapper died").returncode == 0
    done = exp(repo, "verdict", run_id, "rejected")
    assert done.returncode == 0, done.stderr
    record = load(run_dir / "record.json")
    assert record["verdict"]["value"] == "rejected"
    assert record["status"] == "in-flight", "the run keeps its own status"


def test_keys_written_while_the_run_is_in_flight_survive_its_end(tmp_path):
    repo = make_repo(tmp_path)
    sentinel = tmp_path / "release"
    proc = subprocess.Popen(
        [sys.executable, str(EXP), *run_args(harness=("wait", str(sentinel)))],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**clean_env(), "EXP_GITLEAKS": str(fake_gitleaks())},
    )
    try:
        deadline = time.monotonic() + 30
        while not index_files(repo) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert index_files(repo), "the run started"
        run_dir = run_dirs(repo)[0]
        run_id = run_id_of(run_dir)

        extended = exp(repo, "extend", run_id, "--reason", "long run")
        assert extended.returncode == 0, extended.stderr
        backdate(run_dir, 40)  # past even the extended due date
        timed = exp(repo, "timeout", run_id, "--reason", "parked while running")
        assert timed.returncode == 0, timed.stderr
        judged = exp(repo, "verdict", run_id, "inconclusive")
        assert judged.returncode == 0, judged.stderr
    finally:
        sentinel.write_text("go", encoding="utf-8")
        _, err = proc.communicate(timeout=60)
    assert proc.returncode == 0, err

    record = load(run_dir / "record.json")
    assert record["status"] == "finished"
    assert record["extension"]["reason"] == "long run"
    assert record["timeout"]["reason"] == "parked while running"
    assert record["verdict"]["value"] == "inconclusive"
    assert load(index_files(repo)[0])["verdict"] == "inconclusive"


# --- the overdue list ------------------------------------------------------------------------


def clone(repo: Path, source: Path, run_id: str, change) -> None:
    """A copy of a run under another id, its record changed on disk."""
    target = source.parent / run_id
    shutil.copytree(source, target)
    record = load(target / "record.json")
    record["run_id"] = run_id
    change(record)
    save(target / "record.json", record)


def due_on(text: str):
    def change(record: dict) -> None:
        record["start"]["timebox"]["due"] = text

    return change


def test_overdue_lists_open_runs_past_due_oldest_first(tmp_path):
    repo = make_repo(tmp_path)
    source, _ = finished_run(repo)

    def day_before(record: dict) -> None:
        due_on("2027-01-09T00:00:00+00:00")(record)
        record["status"] = "in-flight"
        record["end"] = None

    def no_timebox(record: dict) -> None:  # a record written before the timebox existed
        del record["start"]["timebox"]
        record["start"]["at"] = "2026-12-20T00:00:00+00:00"

    def timed_out(record: dict) -> None:
        due_on("2027-01-01T00:00:00+00:00")(record)
        record["timeout"] = {
            "at": "2027-01-02T00:00:00+00:00",
            "reason": "x",
            "due": "2027-01-01T00:00:00+00:00",
        }

    def judged(record: dict) -> None:
        due_on("2027-01-01T00:00:00+00:00")(record)
        record["verdict"] = {"value": "rejected", "at": "2027-01-02T00:00:00+00:00"}

    clone(repo, source, "20270101T000000Z-aaaaa1", day_before)
    clone(repo, source, "20270101T000000Z-aaaaa2", due_on("2027-01-10T00:00:00+00:00"))
    clone(repo, source, "20270101T000000Z-aaaaa3", no_timebox)
    clone(repo, source, "20270101T000000Z-aaaaa4", timed_out)
    clone(repo, source, "20270101T000000Z-aaaaa5", judged)
    edit(source, due_on("2027-02-01T00:00:00+00:00"))  # the source run itself stays out of the list

    done = exp(repo, "overdue", "--as-of", "2027-01-10")
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    runs = [line.split()[0] for line in lines[:-1]]
    assert runs == ["20270101T000000Z-aaaaa3", "20270101T000000Z-aaaaa1"], done.stdout
    assert "2027-01-03" in lines[0], "a record without a timebox is due start.at + 14 days"
    assert lines[1].endswith("in-flight")
    assert "2 runs" in lines[-1]

    later = exp(repo, "overdue", "--as-of", "2027-01-11")
    assert "20270101T000000Z-aaaaa2" in later.stdout, (
        "due exactly at the as-of moment is not yet overdue"
    )
