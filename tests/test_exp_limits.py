"""Limits on agent-started runs of `exp run` (D14).

An agent-started run is killed at the cheap wall-clock limit (1 h), refused when it
would exceed the daily or per-key compute budget read from the index, and refused when it is
marked as using a paid API or the cluster without a recorded owner yes.

Each test runs the real CLI in a throwaway git repo (`exp_repo.py`). "Agent-started" is the
`CLAUDECODE` variable Claude Code sets in its shells; `clean_env()` strips it, and each test sets
it where it means an agent. The limits are injected through the repo's `[limits]` table, and prior
runs are index files written here with times relative to now, so no test waits out a real limit.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from exp_repo import (
    SETTINGS,
    UNUSABLE,
    exp,
    index_files,
    load,
    make_repo,
    only_run,
    run_args,
    run_dirs,
    save,
    set_fields,
)

AGENT = {"CLAUDECODE": "1"}
HOUR = 3600

LIMITS = (
    SETTINGS
    + """
[limits]
wall_clock_seconds = 3600
daily_seconds = 14400
per_key_seconds = 28800
"""
)

# A command that outlives any limit a test sets, and leaves a grandchild holding the run's stdout:
# a kill that stops only the direct child leaves the wrapper waiting on that pipe.
SPAWNER = """import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
print("spawned", flush=True)
time.sleep(120)
"""
NAP = """import time
time.sleep(2)
print("woke", flush=True)
"""


def stamp(at: datetime) -> str:
    return at.isoformat(timespec="seconds")


def prior(
    repo: Path,
    n: int,
    key: str,
    start_ago: float,
    end_ago: float | None,
    by: str = "agent",
    limit=HOUR,
):
    """An index file for a past run: started `start_ago` hours ago, ended `end_ago` hours ago or in flight."""
    now = datetime.now(timezone.utc)
    run_id = f"20260101T00000{n}Z-00000{n}"
    entry = {
        "schema_version": 1,
        "run_id": run_id,
        "question_key": key,
        "class": "exploratory",
        "status": "in-flight" if end_ago is None else "finished",
        "started_at": stamp(now - timedelta(hours=start_ago)),
        "ended_at": None if end_ago is None else stamp(now - timedelta(hours=end_ago)),
        "record": f"experiments/runs/{run_id}/record.json",
        "criterion_sha256": None,
        "verdict": None,
        "limits": {"started_by": by, "wall_clock_seconds": limit, "uses": [], "approval": None},
    }
    index = repo / "experiments" / "index"
    index.mkdir(parents=True, exist_ok=True)
    save(index / f"{run_id}.json", entry)


def assert_not_started(repo: Path, done, before: int = 0) -> None:
    assert done.returncode == 3, done.stderr
    assert "harness ran" not in done.stdout, "the command must not run"
    assert run_dirs(repo) == [], "a refused run leaves no run folder"
    assert len(index_files(repo)) == before, "a refused run leaves no index file"


# --- who started it, and the limits recorded -------------------------------------------------


def test_an_agent_run_records_the_cheap_limit_and_a_human_run_none(tmp_path):
    repo = make_repo(tmp_path)  # no [limits] table: the defaults

    done = exp(repo, *run_args(), env=AGENT)

    assert done.returncode == 0, done.stderr
    _, record, _, index = only_run(repo)
    expected = {"started_by": "agent", "wall_clock_seconds": 3600, "uses": [], "approval": None}
    assert record["start"]["limits"] == expected
    assert index["limits"] == expected, "the budget is read from the index, so the index carries it"

    human_repo = make_repo(tmp_path / "human")
    done = exp(human_repo, *run_args())

    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(human_repo)
    assert record["start"]["limits"] == {
        "started_by": "human",
        "wall_clock_seconds": None,
        "uses": [],
        "approval": None,
    }


# --- killed at the wall-clock limit, and the record says so -------------------------------


def test_an_agent_run_past_the_wall_clock_limit_is_killed_and_recorded_as_killed(tmp_path):
    # 3 s: room for the spawner to start and print on a loaded runner, far below its 120 s sleep.
    settings = LIMITS.replace("wall_clock_seconds = 3600", "wall_clock_seconds = 3")
    repo = make_repo(tmp_path, settings, files={"spawner.py": SPAWNER})
    args = run_args()
    args = args[: args.index("--") + 1] + [sys.executable, "spawner.py"]

    began = time.monotonic()
    done = exp(repo, *args, env=AGENT, timeout=40)
    took = time.monotonic() - began

    assert took < 30, f"the run took {took:.0f}s: the kill did not end it (its sleep is 120 s)"
    assert done.returncode != 0
    assert "killed at the wall-clock limit (3s)" in done.stderr
    _, record, _, index = only_run(repo)
    assert record["status"] == index["status"] == "aborted"
    assert record["end"]["killed"] == {"reason": "wall-clock limit", "limit_seconds": 3}
    assert record["end"]["exit_code"] not in (
        0,
        None,
    )  # SIGKILL on POSIX (-9), the job kill (1) on Windows
    stdout = (run_dirs(repo)[0] / "channels" / "stdout.txt").read_text(encoding="utf-8")
    assert stdout.splitlines() == ["spawned"], "what the run wrote before the kill is kept"

    lookup = exp(repo, "lookup", "q-key")  # the killed run has no complete result
    assert lookup.returncode == 0, lookup.stdout + lookup.stderr
    assert [
        line.split()[:3] if line.startswith("20") else line for line in lookup.stdout.splitlines()
    ] == [
        "aborted (no complete result):",
        [record["run_id"], "exploratory", "aborted"],
        "exp lookup: q-key: 0 runs, 0 problems, 1 aborted",
    ]


# Python block-buffers a piped stdout: without the wrapper's PYTHONUNBUFFERED the row never leaves
# the process, and the kill loses it.
PRINTS = """import time
print("row 1")
time.sleep(120)
"""


def test_what_a_python_harness_printed_without_a_flush_survives_the_kill(tmp_path):
    settings = LIMITS.replace("wall_clock_seconds = 3600", "wall_clock_seconds = 3")
    repo = make_repo(tmp_path, settings, files={"prints.py": PRINTS})
    args = run_args()
    args = args[: args.index("--") + 1] + [sys.executable, "prints.py"]

    exp(repo, *args, env=AGENT, timeout=40)

    _, record, _, _ = only_run(repo)
    assert record["end"]["killed"] == {"reason": "wall-clock limit", "limit_seconds": 3}
    stdout = run_dirs(repo)[0] / "channels" / "stdout.txt"
    assert stdout.read_text(encoding="utf-8").splitlines() == ["row 1"]


def test_a_set_and_empty_variable_keeps_python_buffered(tmp_path):
    """The way out RUN.md gives a harness whose threads or processes print at once."""
    show = 'import os; print(repr(os.environ["PYTHONUNBUFFERED"]))\n'
    repo = make_repo(tmp_path, files={"show.py": show})
    args = run_args()
    args = args[: args.index("--") + 1] + [sys.executable, "show.py"]

    assert exp(repo, *args).stdout.splitlines()[-1] == "'1'"
    assert exp(repo, *args, env={"PYTHONUNBUFFERED": ""}).stdout.splitlines()[-1] == "''"


# A harness that does what SKILL.md step 6 asks: each row is flushed as it is written,
# then it hangs past any limit a test sets.
TRIALS = """import os, pathlib, time
channels = pathlib.Path(os.environ["EXP_CHANNELS_DIR"])
with (channels / "trials.csv").open("w", encoding="utf-8", newline="\\n") as out:
    for row in ("0,a", "1,b", "2,c"):
        out.write(row + "\\n")
        out.flush()
    print("rows written", flush=True)
    time.sleep(120)
"""


def test_a_channel_the_harness_flushed_before_the_wall_clock_kill_is_placed_in_the_record(tmp_path):
    # The kill gives the harness no chance to flush, and what it already flushed is kept.
    settings = LIMITS.replace("wall_clock_seconds = 3600", "wall_clock_seconds = 3")
    repo = make_repo(tmp_path, settings, files={"trials.py": TRIALS})
    args = run_args()
    args = args[: args.index("--") + 1] + [sys.executable, "trials.py"]

    done = exp(repo, *args, env=AGENT, timeout=40)

    assert "killed at the wall-clock limit (3s)" in done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert record["status"] == "aborted"
    assert (run_dir / "channels" / "stdout.txt").read_text(encoding="utf-8") == "rows written\n"
    assert sorted(record["end"]["channels"]) == ["stderr", "stdout", "trials"]
    trials = record["end"]["channels"]["trials"]
    assert (run_dir / trials["path"]).read_bytes() == b"0,a\n1,b\n2,c\n"
    assert trials["bytes"] == len(b"0,a\n1,b\n2,c\n")


def test_a_human_run_is_not_killed_at_the_agent_limit(tmp_path):
    settings = LIMITS.replace("wall_clock_seconds = 3600", "wall_clock_seconds = 1")
    repo = make_repo(tmp_path, settings, files={"nap.py": NAP})
    args = run_args()
    args = args[: args.index("--") + 1] + [sys.executable, "nap.py"]

    done = exp(repo, *args)

    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    assert record["status"] == "finished"
    assert "killed" not in record["end"]


def test_an_agent_run_asking_for_more_than_the_cheap_limit_is_refused(tmp_path):
    repo = make_repo(tmp_path, LIMITS)

    done = exp(repo, *run_args("--time-limit", "3601"), env=AGENT)

    assert_not_started(repo, done)
    assert "refused: --time-limit 3601s is above the cheap limit of 1h00m" in done.stderr


# --- not started over the daily or per-key budget, and the message names it ---------------


def test_an_agent_run_that_would_exceed_the_daily_budget_is_not_started(tmp_path):
    repo = make_repo(tmp_path, LIMITS)
    prior(repo, 1, "other-key", start_ago=3.5, end_ago=0.25)  # 3h15m today, on another key
    prior(repo, 2, "q-key", start_ago=30, end_ago=29, by="human")  # a human's run counts nowhere
    prior(repo, 3, "other-key", start_ago=10, end_ago=9.9, by="human")

    done = exp(repo, *run_args(), env=AGENT)

    assert_not_started(repo, done, before=3)
    assert (
        "refused: the daily budget would be exceeded: agent-started runs used 3h15m of 4h00m "
        "in the last 24 h, and this run may take up to 1h00m" in done.stderr
    )
    assert "per-key" not in done.stderr


def test_a_shorter_time_limit_fits_the_daily_budget_the_full_limit_does_not(tmp_path):
    repo = make_repo(tmp_path, LIMITS)
    prior(repo, 1, "other-key", start_ago=3.5, end_ago=0.25)  # 3h15m: 45 min left today

    done = exp(repo, *run_args("--time-limit", "2400"), env=AGENT)

    assert done.returncode == 0, done.stderr
    record = load(run_dirs(repo)[0] / "record.json")
    assert record["start"]["limits"]["wall_clock_seconds"] == 2400


def test_a_run_in_flight_counts_its_limit_against_the_daily_budget_no_more(tmp_path):
    repo = make_repo(tmp_path, LIMITS)
    prior(repo, 1, "other-key", start_ago=5, end_ago=None)  # a crashed run, still "in flight"
    prior(repo, 2, "other-key", start_ago=3, end_ago=1)  # 2h
    # Counted at its 1 h limit: 1h + 2h used, plus this run's 1 h, is exactly the 4 h budget.

    done = exp(repo, *run_args(), env=AGENT)

    assert done.returncode == 0, done.stderr

    # The same crashed run does count: one more minute of use and the next run is over budget.
    full = make_repo(tmp_path / "full", LIMITS)
    prior(full, 1, "other-key", start_ago=5, end_ago=None)
    prior(full, 2, "other-key", start_ago=3, end_ago=1)
    prior(full, 3, "other-key", start_ago=0.5, end_ago=0.5 - 1 / 60)

    done = exp(full, *run_args(), env=AGENT)

    assert_not_started(full, done, before=3)
    assert "agent-started runs used 3h01m of 4h00m in the last 24 h" in done.stderr


def test_an_index_file_the_index_reader_skips_uses_no_budget(tmp_path):
    # One reader of the index: a file `exp lookup` leaves out is not counted here either.
    repo = make_repo(tmp_path, LIMITS)
    prior(repo, 1, "other-key", start_ago=3.5, end_ago=0.25)  # 3h15m: counted, the run is refused
    (path,) = index_files(repo)
    entry = load(path)
    del entry["run_id"]
    save(path, entry)

    done = exp(repo, *run_args(), env=AGENT)

    assert done.returncode == 0, done.stderr
    assert (
        f"exp run: warning: skipped index file experiments/index/{path.name}: no run_id"
        in done.stderr
    )


@pytest.mark.parametrize(("end_ago", "fields", "reason"), UNUSABLE, ids=[r for _, _, r in UNUSABLE])
def test_an_index_entry_the_budget_cannot_read_is_skipped_and_named_with_its_reason(
    tmp_path, end_ago, fields, reason
):
    # The reader keeps it (it has a run_id), but the budget cannot read its span: the run is not
    # stopped by a crash, and the warning says which field.
    repo = make_repo(tmp_path, LIMITS)
    prior(repo, 1, "other-key", start_ago=3.5, end_ago=end_ago)
    (path,) = index_files(repo)
    entry = load(path)
    set_fields(entry, fields)
    save(path, entry)

    done = exp(repo, *run_args(), env=AGENT)

    assert done.returncode == 0, done.stderr
    assert (
        f"exp run: warning: index entry {entry['run_id']} not counted against the limits: {reason}\n"
        in done.stderr
    )


def test_an_agent_run_that_would_exceed_the_per_key_budget_is_not_started(tmp_path):
    repo = make_repo(tmp_path, LIMITS)
    prior(repo, 1, "q-key", start_ago=100, end_ago=96)  # 4h, days ago: outside the daily window
    prior(repo, 2, "q-key", start_ago=60, end_ago=56.5)  # 3h30m
    prior(repo, 3, "other-key", start_ago=50, end_ago=40)  # another key's 10 h count nowhere here

    done = exp(repo, *run_args(), env=AGENT)

    assert_not_started(repo, done, before=3)
    assert (
        "refused: the per-key budget of q-key would be exceeded: agent-started runs of this key "
        "used 7h30m of 8h00m, and this run may take up to 1h00m" in done.stderr
    )
    assert "daily budget" not in done.stderr


def test_an_aborted_run_counts_against_the_per_key_budget(tmp_path):
    # Lookup lists an aborted run apart, but it used compute: the budget still counts it.
    repo = make_repo(tmp_path, LIMITS)
    prior(
        repo, 1, "q-key", start_ago=100, end_ago=92.5
    )  # 7h30m, days ago: outside the daily window
    (path,) = index_files(repo)
    entry = load(path)
    entry["status"] = "aborted"
    save(path, entry)

    done = exp(repo, *run_args(), env=AGENT)

    assert_not_started(repo, done, before=1)
    assert (
        "refused: the per-key budget of q-key would be exceeded: agent-started runs of this key "
        "used 7h30m of 8h00m, and this run may take up to 1h00m" in done.stderr
    )


def test_a_human_run_is_not_held_to_the_budgets(tmp_path):
    repo = make_repo(tmp_path, LIMITS)
    prior(repo, 1, "q-key", start_ago=3.9, end_ago=0.1)  # 3h48m today, on this key

    done = exp(repo, *run_args())

    assert done.returncode == 0, done.stderr


# --- a paid-API or cluster run needs a recorded owner yes ---------------------------------


def test_an_agent_run_using_the_cluster_without_an_owner_yes_is_not_started(tmp_path):
    repo = make_repo(tmp_path, LIMITS)

    done = exp(repo, *run_args("--uses", "cluster"), env=AGENT)

    assert_not_started(repo, done)
    assert (
        "refused: a run using cluster needs the owner's yes, and none is recorded for q-key"
        in done.stderr
    )
    assert "approve --key q-key --uses cluster" in done.stderr


def test_an_agent_cannot_record_the_owner_yes(tmp_path):
    repo = make_repo(tmp_path, LIMITS)

    done = exp(
        repo, "approve", "--key", "q-key", "--uses", "cluster", "--note", "self-approved", env=AGENT
    )

    assert done.returncode == 3, done.stderr
    assert (
        "refused: the owner's yes is recorded by the owner, outside an agent session" in done.stderr
    )
    assert not (repo / "experiments" / "approvals").exists()


def test_an_owner_yes_lets_the_agent_run_that_use_on_that_key_only(tmp_path):
    repo = make_repo(tmp_path, LIMITS)

    approved = exp(
        repo, "approve", "--key", "q-key", "--uses", "cluster", "--note", "cluster ok, one sweep"
    )

    assert approved.returncode == 0, approved.stderr
    files = sorted((repo / "experiments" / "approvals").glob("*.json"))
    assert len(files) == 1
    approval = load(files[0])
    assert approval["question_key"] == "q-key"
    assert approval["uses"] == ["cluster"]
    assert approval["note"] == "cluster ok, one sweep"
    at = datetime.fromisoformat(approval["at"])
    assert datetime.fromisoformat(approval["expires"]) - at == timedelta(hours=24)

    paid = exp(repo, *run_args("--uses", "cluster", "--uses", "paid-api"), env=AGENT)
    assert_not_started(repo, paid)
    assert "a run using cluster, paid-api needs the owner's yes" in paid.stderr

    done = exp(repo, *run_args("--uses", "cluster"), env=AGENT)
    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    assert record["start"]["limits"]["uses"] == ["cluster"]
    assert record["start"]["limits"]["approval"] == approval["id"]

    other = exp(
        repo,
        *[a if a != "q-key" else "other-key" for a in run_args("--uses", "cluster")],
        env=AGENT,
    )
    assert other.returncode == 3
    assert "none is recorded for other-key" in other.stderr


def test_an_expired_owner_yes_does_not_count(tmp_path):
    repo = make_repo(tmp_path, LIMITS)
    approved = exp(repo, "approve", "--key", "q-key", "--uses", "paid-api", "--note", "ok")
    assert approved.returncode == 0, approved.stderr
    path = next((repo / "experiments" / "approvals").glob("*.json"))
    approval = load(path)
    approval["expires"] = stamp(datetime.now(timezone.utc) - timedelta(minutes=1))
    path.write_text(json.dumps(approval), encoding="utf-8")

    done = exp(repo, *run_args("--uses", "paid-api"), env=AGENT)

    assert_not_started(repo, done)
    assert "needs the owner's yes, and none is recorded for q-key" in done.stderr


def test_a_human_run_using_the_cluster_starts_without_an_approval(tmp_path):
    # A script a person launched calls `exp run` itself and is never refused (D4).
    repo = make_repo(tmp_path, LIMITS)

    done = exp(repo, *run_args("--uses", "cluster"))

    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    assert record["start"]["limits"]["uses"] == ["cluster"]
    assert record["start"]["limits"]["approval"] is None
