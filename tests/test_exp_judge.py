"""The `experiment` skill's judgement tool, `exp_judge.py`.

Prior-run lookup and key registry (D9), class floor (D10), record fields and the press (D7), and the
threshold rows R1–R7 of SKILL.md step 4. Every test drives the real CLIs as
subprocesses in a throwaway repo (`exp_repo.py`), the way the skill calls them.
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

import pytest
from exp_repo import EXP_DIR, clean_env, exp, load, make_repo, run_args, run_dirs, save

JUDGE = EXP_DIR / "exp_judge.py"
REGISTRY = ("experiments", "keys.json")


def judge(repo, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(JUDGE), *args],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        env=clean_env(),
    )


def run_with_key(repo, key: str, cls: str = "exploratory", *extra: str) -> str:
    """One finished `exp run` under `key`; returns its run id."""
    before = {p.name for p in run_dirs(repo)}
    argv = run_args(*extra, cls=cls)
    argv[argv.index("q-key")] = key
    done = exp(repo, *argv)
    assert done.returncode == 0, done.stderr
    (new,) = {p.name for p in run_dirs(repo)} - before
    return new


def write_registry(repo, keys: dict[str, str]) -> None:
    data = {
        "schema_version": 1,
        "keys": {k: {"question": q, "added": "2026-12-01"} for k, q in keys.items()},
    }
    repo.joinpath(*REGISTRY).write_text(json.dumps(data, indent=2), encoding="utf-8")


# --- the run/no-run step shows prior runs for the question key ------------------------------


# One command lists a key's prior runs, `exp lookup KEY`; its channel re-verification is
# tested in test_exp_storage.py, its timeout display in test_exp_closure.py.


def test_lookup_lists_every_run_of_the_key_with_class_status_and_verdict(tmp_path):
    repo = make_repo(tmp_path)
    first = run_with_key(repo, "q-key")
    other = run_with_key(repo, "other-key")
    second = run_with_key(repo, "q-key", "confirmatory", "--criterion", "criterion.md")
    assert (
        exp(
            repo,
            "verdict",
            second,
            "rejected",
            "--no-analysis",
            "the analysis is not under test here: test_exp_analysis.py",
        ).returncode
        == 0
    )
    # Runs started in the same second have no defined order (`prior_runs`), and these two often
    # land in one, where the random id suffix decides. Pin the run with the larger id to
    # start a minute before the other, so the listed order can only come from the start times.
    low, high = sorted([first, second])
    low_at = datetime.fromisoformat(
        load(repo / "experiments" / "runs" / low / "record.json")["start"]["at"]
    )
    set_started(repo, high, (low_at - timedelta(minutes=1)).isoformat(timespec="seconds"))
    shown = {
        first: ["exploratory", "finished", "verdict=none"],
        second: ["confirmatory", "finished", "verdict=rejected"],
    }

    done = exp(repo, "lookup", "q-key")

    assert done.returncode == 0, done.stdout + done.stderr
    rows = [line.split() for line in done.stdout.splitlines() if line.startswith("20")]
    assert [row[0] for row in rows] == [high, low], (
        "oldest start first, the other key's run left out"
    )
    assert [row[1:4] for row in rows] == [shown[high], shown[low]]
    assert [row[-1] for row in rows] == [
        f"record=experiments/runs/{high}/record.json",
        f"record=experiments/runs/{low}/record.json",
    ]
    assert other not in done.stdout
    assert done.stdout.splitlines()[-1] == "exp lookup: q-key: 2 runs, 0 problems"


def test_lookup_of_a_key_with_no_runs_lists_none(tmp_path):
    repo = make_repo(tmp_path)
    run_with_key(repo, "q-key")

    done = exp(repo, "lookup", "never-run")

    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == ["exp lookup: never-run: 0 runs, 0 problems"]


# Aborted runs (killed, interrupted, or left in flight past their wall-clock limit) have no
# complete result: lookup lists them apart, while the rerun check still counts them.

ABORTED_HEADING = "aborted (no complete result):"


def mark_aborted(repo, run_id: str) -> None:
    """The status a wall-clock kill or a Ctrl-C leaves, in the record and the index file."""
    for path in (
        repo / "experiments" / "runs" / run_id / "record.json",
        repo / "experiments" / "index" / f"{run_id}.json",
    ):
        data = load(path)
        data["status"] = "aborted"
        save(path, data)


def started_at(repo, run_id: str) -> datetime:
    return datetime.fromisoformat(
        load(repo / "experiments" / "runs" / run_id / "record.json")["start"]["at"]
    )


def test_lookup_lists_aborted_runs_apart_after_the_runs_with_a_result(tmp_path):
    repo = make_repo(tmp_path)
    aborted = run_with_key(repo, "q-key")
    finished = run_with_key(repo, "q-key")
    mark_aborted(repo, aborted)
    # The aborted run starts a minute earlier, so oldest-first order alone would list it first.
    set_started(
        repo,
        aborted,
        (started_at(repo, finished) - timedelta(minutes=1)).isoformat(timespec="seconds"),
    )

    done = exp(repo, "lookup", "q-key")

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert [line.split()[:3] if line.startswith("20") else line for line in lines] == [
        [finished, "exploratory", "finished"],
        ABORTED_HEADING,
        [aborted, "exploratory", "aborted"],
        "exp lookup: q-key: 1 run, 0 problems, 1 aborted",
    ]


def test_an_aborted_prior_run_still_needs_a_rerun_reason(tmp_path):
    # A Ctrl-C on a bad-looking confirmatory run must not let the next run skip the re-run reason.
    repo = make_repo(tmp_path)
    aborted = run_with_key(repo, "q-key")
    second = run_with_key(repo, "q-key")
    mark_aborted(repo, aborted)
    set_started(
        repo,
        aborted,
        (started_at(repo, second) - timedelta(minutes=1)).isoformat(timespec="seconds"),
    )

    done = write_judgement(repo, second)

    assert done.returncode == 0, done.stdout + done.stderr
    assert check_findings(repo) == [
        f"{second}: rerun-without-reason: 1 earlier run(s) of q-key (first {aborted})"
    ]


def killed_wrapper_run(repo, tmp_path) -> str:
    """An agent-started run whose wrapper died mid-run: its index file stays `in-flight`, with the
    agent wall-clock limit (1 h) in its limits (the fixture of test_exp_check.py)."""
    sentinel = tmp_path / "release"
    proc = subprocess.Popen(
        [sys.executable, str(EXP_DIR / "exp.py"), *run_args(harness=("wait", str(sentinel)))],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env={**clean_env(), "CLAUDECODE": "1"},
    )
    try:
        stdout_file = None
        for _ in range(600):
            dirs = run_dirs(repo)
            stdout_file = dirs[0] / "channels" / "stdout.txt" if dirs else None
            if stdout_file and stdout_file.is_file() and stdout_file.stat().st_size > 0:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("timed out waiting for the harness's first line")
        proc.kill()  # the wrapper dies mid-run, with no chance to finalise
        proc.wait(timeout=30)
    finally:
        sentinel.write_text("go", encoding="utf-8")  # lets the orphaned harness exit
        proc.communicate(timeout=30)
    (run_dir,) = run_dirs(repo)
    entry = load(repo / "experiments" / "index" / f"{run_dir.name}.json")
    assert entry["status"] == "in-flight"
    assert entry["limits"]["wall_clock_seconds"] == 3600
    return run_dir.name


def test_an_in_flight_run_past_its_wall_clock_limit_is_listed_as_aborted(tmp_path):
    repo = make_repo(tmp_path)
    run_id = killed_wrapper_run(repo, tmp_path)
    now = datetime.now(timezone.utc)

    # Inside the limit plus the 60 s grace (30 s short of it): it may still be going.
    set_started(repo, run_id, (now - timedelta(seconds=3600 + 30)).isoformat(timespec="seconds"))
    inside = exp(repo, "lookup", "q-key")
    # Past it (30 s beyond): the wrapper died before its final save.
    set_started(repo, run_id, (now - timedelta(seconds=3600 + 90)).isoformat(timespec="seconds"))
    past = exp(repo, "lookup", "q-key")

    assert inside.returncode == 0, inside.stdout + inside.stderr
    assert [
        line.split()[:3] if line.startswith("20") else line for line in inside.stdout.splitlines()
    ] == [
        [run_id, "exploratory", "in-flight"],
        "exp lookup: q-key: 1 run, 0 problems",
    ]
    assert past.returncode == 0, past.stdout + past.stderr
    assert [
        line.split()[:3] if line.startswith("20") else line for line in past.stdout.splitlines()
    ] == [
        ABORTED_HEADING,
        [run_id, "exploratory", "in-flight"],
        "exp lookup: q-key: 0 runs, 0 problems, 1 aborted",
    ]


def test_an_in_flight_run_with_no_wall_clock_limit_is_never_listed_as_aborted(tmp_path):
    """A human-started run with no --time-limit stores `wall_clock_seconds: null`. Left `in-flight`,
    it cannot be told apart from one still going, however long ago it started: no default limit
    (the agent's 1 h, or any other) may stand in for the missing one."""
    repo = make_repo(tmp_path)
    run_id = killed_wrapper_run(repo, tmp_path)
    for path in (
        repo / "experiments" / "runs" / run_id / "record.json",
        repo / "experiments" / "index" / f"{run_id}.json",
    ):
        data = load(path)
        limits = data["start"]["limits"] if "start" in data else data["limits"]
        limits["started_by"] = "human"
        limits["wall_clock_seconds"] = None
        save(path, data)
    long_ago = datetime.now(timezone.utc) - timedelta(days=30)
    set_started(repo, run_id, long_ago.isoformat(timespec="seconds"))

    done = exp(repo, "lookup", "q-key")

    assert done.returncode == 0, done.stdout + done.stderr
    assert ABORTED_HEADING not in done.stdout
    assert [
        line.split()[:3] if line.startswith("20") else line for line in done.stdout.splitlines()
    ] == [
        [run_id, "exploratory", "in-flight"],
        "exp lookup: q-key: 1 run, 0 problems",
    ]


def test_an_in_flight_run_past_its_limit_that_got_a_verdict_is_listed_with_the_complete_runs(
    tmp_path,
):
    """A run whose wrapper died is timed out and then judged: its verdict makes it complete, though
    its status stays `in-flight` past its wall-clock limit in both its record and its index file."""
    repo = make_repo(tmp_path)
    run_id = killed_wrapper_run(repo, tmp_path)
    long_ago = datetime.now(timezone.utc) - timedelta(days=30)
    set_started(repo, run_id, long_ago.isoformat(timespec="seconds"))
    record_path = repo / "experiments" / "runs" / run_id / "record.json"
    record = load(record_path)
    record["start"]["timebox"]["due"] = (long_ago + timedelta(days=1)).isoformat(timespec="seconds")
    save(record_path, record)
    assert exp(repo, "timeout", run_id, "--reason", "the wrapper died").returncode == 0
    assert exp(repo, "verdict", run_id, "rejected").returncode == 0
    entry = load(repo / "experiments" / "index" / f"{run_id}.json")
    assert (entry["status"], entry["verdict"]) == ("in-flight", "rejected")

    done = exp(repo, "lookup", "q-key")

    assert done.returncode == 0, done.stdout + done.stderr
    assert ABORTED_HEADING not in done.stdout
    assert [
        line.split()[:4] if line.startswith("20") else line for line in done.stdout.splitlines()
    ] == [
        [run_id, "exploratory", "in-flight", "verdict=rejected"],
        "exp lookup: q-key: 1 run, 0 problems",
    ]


def test_lookup_decides_aborted_from_the_record_not_a_stale_index_file(tmp_path):
    """The record reads finished; its index file still reads `in-flight` past a wall-clock limit (a
    crash between the record's save and the index file's). The record is the run: not aborted."""
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key")
    index = repo / "experiments" / "index" / f"{run_id}.json"
    entry = load(index)
    entry["status"] = "in-flight"
    entry["limits"] = {**(entry.get("limits") or {}), "wall_clock_seconds": 3600}
    entry["started_at"] = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(
        timespec="seconds"
    )
    save(index, entry)

    done = exp(repo, "lookup", "q-key")

    assert done.returncode == 0, done.stdout + done.stderr
    assert ABORTED_HEADING not in done.stdout
    assert [
        line.split()[:3] if line.startswith("20") else line for line in done.stdout.splitlines()
    ] == [
        [run_id, "exploratory", "finished"],
        "exp lookup: q-key: 1 run, 0 problems",
    ]


# --- a new key lists the nearest existing keys before it is added ----------------------------


def test_new_key_lists_the_nearest_keys_and_is_not_added(tmp_path):
    repo = make_repo(tmp_path)
    write_registry(
        repo,
        {
            "research-status-checks": "Does /research tell answered from open rows?",
            "grill-question-count": "How many questions does /grill ask?",
            "plan-review-latency": "How long does the plan stage take?",
        },
    )
    registry_before = repo.joinpath(*REGISTRY).read_bytes()

    done = judge(repo, "key", "research-status-checker")

    assert done.returncode == 1, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert (
        lines[0]
        == "exp_judge key: research-status-checker is not in the registry; nearest existing keys:"
    )
    assert lines[1].split()[0] == "research-status-checks", "the closest key comes first"
    listed = [line.split()[0] for line in lines[1:4]]
    assert sorted(listed) == [
        "grill-question-count",
        "plan-review-latency",
        "research-status-checks",
    ]
    assert repo.joinpath(*REGISTRY).read_bytes() == registry_before, "listing never registers"


def test_add_registers_the_key_after_listing_the_nearest(tmp_path):
    repo = make_repo(tmp_path)
    write_registry(repo, {"grill-question-count": "How many questions does /grill ask?"})

    done = judge(
        repo, "key", "grill-question-depth", "--add", "--question", "How deep does /grill dig?"
    )

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert lines[1].split()[0] == "grill-question-count"
    assert lines[-1] == "exp_judge key: added grill-question-depth to experiments/keys.json"
    keys = load(repo.joinpath(*REGISTRY))["keys"]
    assert sorted(keys) == ["grill-question-count", "grill-question-depth"]
    assert keys["grill-question-depth"]["question"] == "How deep does /grill dig?"


def test_nearest_keys_include_keys_runs_used_but_the_registry_lacks(tmp_path):
    repo = make_repo(tmp_path)
    run_with_key(repo, "status-discrimination")

    done = judge(repo, "key", "status-discriminator")

    assert done.returncode == 1
    assert done.stdout.splitlines()[1].split()[:2] == ["status-discrimination", "(unregistered;"]


def test_a_registered_key_is_accepted_as_is(tmp_path):
    repo = make_repo(tmp_path)
    write_registry(repo, {"grill-question-count": "How many questions does /grill ask?"})

    done = judge(repo, "key", "grill-question-count")

    assert done.returncode == 0
    assert done.stdout.splitlines() == [
        "exp_judge key: grill-question-count is registered: How many questions does /grill ask?"
    ]


# --- the per-class threshold rule (rows R1–R5) ----------------------------------------


def threshold(repo, *args: str) -> dict:
    done = judge(repo, "threshold", *args)
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout.splitlines()[-1])


@pytest.mark.parametrize(
    ("args", "n"),
    [
        # R1: smoke claims only that the path runs.
        (("existence",), 1),
        # R2: ceil(ln 0.05 / ln 0.9) = ceil(28.43) and ceil(ln 0.05 / ln 0.95) = ceil(58.40).
        (("zero-failure", "--p", "0.1"), 29),
        (("zero-failure", "--p", "0.05"), 59),
        # R3, the worked example of BASIS.md: 16·4/2.25 = 28.4 → 29, plus one → 30 per arm.
        (("two-sample-16", "--sigma", "2", "--delta", "1.5"), 30),
        # R3 paired: 8·4/2.25 = 14.2 → 15, plus two → 17 pairs.
        (("two-sample-16", "--sigma", "2", "--delta", "1.5", "--paired"), 17),
        # R4: 16·0.7·0.3/0.2² = 84.
        (("two-proportion-16", "--p1", "0.6", "--p2", "0.8"), 84),
        # R4: 16·0.25·0.75/0.2² = 75 exactly, which floating point computes as 75.00000000000001;
        # rounding up must not turn it into 76.
        (("two-proportion-16", "--p1", "0.15", "--p2", "0.35"), 75),
        # R5, pass/fail with unknown rates: plan at p̄ = 0.5, 4/δ² = 4/0.04 = 100.
        (("unknown-inputs", "--delta", "0.2"), 100),
    ],
    ids=["R1", "R2-p0.1", "R2-p0.05", "R3", "R3-paired", "R4", "R4-exact", "R5"],
)
def test_threshold_computes_each_rule(tmp_path, args, n):
    repo = make_repo(tmp_path)

    out = threshold(repo, *args)

    assert out["rule"] == args[0]
    assert out["n"] == n


def test_threshold_records_its_inputs(tmp_path):
    repo = make_repo(tmp_path)

    out = threshold(repo, "two-sample-16", "--sigma", "2", "--delta", "1.5")

    assert out == {
        "rule": "two-sample-16",
        "inputs": {"sigma": 2.0, "delta": 1.5, "paired": False},
        "n": 30,
    }


def test_threshold_says_compute_exactly_outside_the_rules_range(tmp_path):
    repo = make_repo(tmp_path)

    # R4 at p1 = 0.1, p2 = 0.9: 16·0.25/0.64 = 6.25 → 7 per arm, below the rule's range of 10–100.
    small = judge(repo, "threshold", "two-proportion-16", "--p1", "0.1", "--p2", "0.9")
    # R3 at σ = 1, δ = 2: 16/4 = 4, plus one → 5 per arm, below 6.
    tiny = judge(repo, "threshold", "two-sample-16", "--sigma", "1", "--delta", "2")
    inside = judge(repo, "threshold", "two-sample-16", "--sigma", "2", "--delta", "1.5")

    assert "compute exactly" in small.stdout and json.loads(small.stdout.splitlines()[-1])["n"] == 7
    assert "compute exactly" in tiny.stdout and json.loads(tiny.stdout.splitlines()[-1])["n"] == 5
    assert "compute exactly" not in inside.stdout


@pytest.mark.parametrize(
    "args",
    [
        # The floor is on the rule's own value, before the added run: 16/3.24 = 4.94 → 5 per arm (n = 6).
        ("--sigma", "1", "--delta", "1.8"),
        # Paired: 8/1.44 = 5.56 → 6 pairs (n = 8), below 7.
        ("--sigma", "1", "--delta", "1.2", "--paired"),
    ],
    ids=["5-per-arm", "6-pairs"],
)
def test_threshold_floor_is_read_before_the_added_runs(tmp_path, args):
    repo = make_repo(tmp_path)

    done = judge(repo, "threshold", "two-sample-16", *args)

    assert done.returncode == 0, done.stderr
    assert "compute exactly" in done.stdout


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("two-sample-16", "--sigma", "2", "--delta", "0"), "--delta is a difference above 0"),
        (("unknown-inputs", "--delta", "0"), "--delta is a difference above 0"),
        (("two-sample-16", "--sigma", "0", "--delta", "1"), "--sigma is a spread above 0"),
        (
            ("two-proportion-16", "--p1", "0.5", "--p2", "1.2"),
            "--p1 and --p2 are pass rates between 0 and 1",
        ),
    ],
    ids=["R3-delta-0", "R5-delta-0", "R3-sigma-0", "R4-p2-above-1"],
)
def test_threshold_refuses_an_input_out_of_range(tmp_path, args, message):
    repo = make_repo(tmp_path)

    done = judge(repo, "threshold", *args)

    assert done.returncode == 2
    assert message in done.stderr
    assert "Traceback" not in done.stderr


def test_threshold_refuses_a_rule_with_a_missing_input(tmp_path):
    repo = make_repo(tmp_path)

    done = judge(repo, "threshold", "two-sample-16", "--sigma", "2")

    assert done.returncode == 2
    assert "two-sample-16 needs --delta" in done.stderr


# --- record fields: the judgement, written by `judge` ---------------------------------------------


def judgement(**over) -> dict:
    base = {
        "axes": {"fixed": ["model", "prompt"], "varied": ["temperature"]},
        "cost": {"robot": False, "compute_hours": 0.1, "usd": 0.5, "external_action": False},
        "threshold": {"rule": "existence", "inputs": {}, "n": 1},
        "rerun_reason": None,
        "unexplained": "run 2 took twice as long as run 1",
    }
    for key, value in over.items():
        if key in ("robot", "compute_hours", "usd", "external_action"):
            base["cost"][key] = value
        else:
            base[key] = value
    return base


def write_judgement(repo, run_id: str, **over) -> subprocess.CompletedProcess:
    path = repo / f"judgement-{run_id}.json"
    path.write_text(json.dumps(judgement(**over)), encoding="utf-8")
    return judge(repo, "judge", run_id, str(path))


def set_record_judgement(repo, run_id: str, **over) -> None:
    """The judgement put into the record by hand, past `judge`, as a checker test breaks a record."""
    path = repo / "experiments" / "runs" / run_id / "record.json"
    record = load(path)
    record["judgement"] = judgement(**over)
    save(path, record)


def set_started(repo, run_id: str, at: str) -> None:
    """Pin a run's start time in its record and its index file, which `exp check` keeps equal."""
    path = repo / "experiments" / "runs" / run_id / "record.json"
    record = load(path)
    record["start"]["at"] = at
    save(path, record)
    index = repo / "experiments" / "index" / f"{run_id}.json"
    entry = load(index)
    entry["started_at"] = at
    save(index, entry)


def check_findings(repo) -> list[str]:
    """The judgement's findings: a confirmatory run here owes a stored analysis it never gets,
    and that finding is test_exp_analysis.py's, so it is left out."""
    done = exp(repo, "check")
    return [
        line
        for line in done.stdout.splitlines()
        if line.startswith("20") and ": analysis-missing: " not in line
    ]


def test_judge_writes_the_judgement_into_the_record(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key")

    done = write_judgement(repo, run_id)

    assert done.returncode == 0, done.stdout + done.stderr
    stored = load(repo / "experiments" / "runs" / run_id / "record.json")["judgement"]
    assert {k: v for k, v in stored.items() if k != "at"} == judgement()
    assert check_findings(repo) == []


def test_judge_refuses_a_judgement_missing_a_field(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key")
    path = repo / "j.json"
    data = judgement()
    del data["axes"]
    path.write_text(json.dumps(data), encoding="utf-8")

    done = judge(repo, "judge", run_id, str(path))

    assert done.returncode == 2
    assert "axes is missing" in done.stderr
    assert "judgement" not in load(repo / "experiments" / "runs" / run_id / "record.json")


def test_checker_rejects_a_malformed_judgement(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key")
    set_record_judgement(repo, run_id, threshold={"rule": "three-runs", "inputs": {}, "n": 3})

    assert check_findings(repo) == [
        f"{run_id}: invalid-judgement: threshold.rule three-runs is not one of "
        "existence, zero-failure, two-sample-16, two-proportion-16, unknown-inputs"
    ]


@pytest.mark.parametrize("bad", ["cost-text", "judgement-list"])
def test_checker_reports_a_malformed_judgement_on_a_smoke_record_without_crashing(tmp_path, bad):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "smoke")
    path = repo / "experiments" / "runs" / run_id / "record.json"
    record = load(path)
    record["judgement"] = ["x"] if bad == "judgement-list" else judgement(cost="cheap")
    save(path, record)

    done = exp(repo, "check")

    assert "Traceback" not in done.stderr, done.stderr
    expected = (
        "the judgement is not an object" if bad == "judgement-list" else "cost is not an object"
    )
    assert [line for line in done.stdout.splitlines() if line.startswith("20")] == [
        f"{run_id}: invalid-judgement: {expected}"
    ]


def test_checker_survives_a_wall_clock_with_and_without_a_timezone(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "smoke")
    path = repo / "experiments" / "runs" / run_id / "record.json"
    record = load(path)
    record["end"]["at"] = (
        datetime.fromisoformat(record["start"]["at"]).replace(tzinfo=None).isoformat()
    )
    save(path, record)

    done = exp(repo, "check")

    assert "Traceback" not in done.stderr, done.stderr
    assert not any("smoke-above-floor" in line for line in done.stdout.splitlines())


def test_judge_refuses_an_in_flight_run(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key")
    path = repo / "experiments" / "runs" / run_id / "record.json"
    record = load(path)
    record["status"], record["end"] = "in-flight", None
    save(path, record)

    done = write_judgement(repo, run_id)

    assert done.returncode == 2
    assert f"run {run_id} is still in flight" in done.stderr


# --- the class floor — a robot run, or one above the cheap limit, cannot be smoke -------------


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({"robot": True}, "a robot run"),
        ({"usd": 6}, "above the cheap limit (usd 6 > 5)"),
        ({"compute_hours": 1.5}, "above the cheap limit (compute_hours 1.5 > 1)"),
        ({"external_action": True}, "above the cheap limit (an action in an external account)"),
    ],
    ids=["robot", "usd", "compute", "external"],
)
def test_checker_rejects_a_smoke_record_above_the_floor(tmp_path, over, reason):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "smoke")
    set_record_judgement(repo, run_id, **over)

    assert check_findings(repo) == [f"{run_id}: smoke-above-floor: a smoke run cannot be {reason}"]


def test_checker_accepts_a_smoke_record_at_the_cheap_limit(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "smoke")
    set_record_judgement(repo, run_id, usd=5, compute_hours=1)

    assert check_findings(repo) == []


def test_checker_accepts_a_robot_record_that_is_not_smoke(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "exploratory")
    set_record_judgement(repo, run_id, robot=True)

    assert check_findings(repo) == []


def test_checker_reads_the_wall_clock_of_a_smoke_record_with_no_judgement(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "smoke")
    path = repo / "experiments" / "runs" / run_id / "record.json"
    record = load(path)
    started = datetime.fromisoformat(record["start"]["at"])
    record["end"]["at"] = (started + timedelta(minutes=61)).isoformat(timespec="seconds")
    save(path, record)

    assert check_findings(repo) == [
        f"{run_id}: smoke-above-floor: a smoke run cannot be above the cheap limit (wall clock 61 min > 60)"
    ]


def test_judge_warns_when_the_checker_will_reject_the_class(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "smoke")

    done = write_judgement(repo, run_id, robot=True)

    assert done.returncode == 0, done.stderr
    assert "warning: smoke-above-floor: a smoke run cannot be a robot run" in done.stderr


# --- an empty "unexplained" on a confirmatory or costly run triggers the press ----------------

PRESS = 4  # the exit code of `judge` when the press is required


@pytest.mark.parametrize("text", ["", "None.", "  nothing unexplained ", "N/A", "as expected"])
def test_empty_or_boilerplate_unexplained_on_a_confirmatory_run_triggers_the_press(tmp_path, text):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "confirmatory", "--criterion", "criterion.md")

    done = write_judgement(repo, run_id, unexplained=text)

    assert done.returncode == PRESS, done.stdout + done.stderr
    assert (
        done.stdout.splitlines()[-1]
        == f"exp_judge judge: press required for {run_id}: unexplained is empty or boilerplate"
    )
    assert check_findings(repo) == [
        f"{run_id}: press-outcome-missing: unexplained is empty or boilerplate and no press outcome is recorded"
    ]


def test_an_aborted_confirmatory_run_owes_the_press_to_the_checker_as_well(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "confirmatory", "--criterion", "criterion.md")
    for path, field in (
        (repo / "experiments" / "runs" / run_id / "record.json", "status"),
        (repo / "experiments" / "index" / f"{run_id}.json", "status"),
    ):
        data = load(path)
        data[field] = "aborted"
        save(path, data)

    done = write_judgement(repo, run_id, unexplained="")

    assert done.returncode == PRESS, done.stdout + done.stderr
    assert (
        f"{run_id}: press-outcome-missing: unexplained is empty or boilerplate and no press outcome is recorded"
        in (check_findings(repo))
    )


def test_press_outcome_is_written_in_the_record_and_clears_the_finding(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "confirmatory", "--criterion", "criterion.md")
    assert write_judgement(repo, run_id, unexplained="").returncode == PRESS

    done = judge(
        repo,
        "press",
        run_id,
        "--result",
        "none-found",
        "--outcome",
        "read all 30 runs' channels; no outlier",
    )

    assert done.returncode == 0, done.stderr
    stored = load(repo / "experiments" / "runs" / run_id / "record.json")["judgement"]
    assert {k: v for k, v in stored["press"].items() if k != "at"} == {
        "result": "none-found",
        "outcome": "read all 30 runs' channels; no outlier",
    }
    assert stored["unexplained"] == ""
    assert check_findings(repo) == []


def test_a_press_that_finds_something_writes_it_into_unexplained(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "confirmatory", "--criterion", "criterion.md")
    write_judgement(repo, run_id, unexplained="none")

    done = judge(
        repo, "press", run_id, "--result", "found", "--outcome", "run 7 returned before its timeout"
    )

    assert done.returncode == 0, done.stderr
    stored = load(repo / "experiments" / "runs" / run_id / "record.json")["judgement"]
    assert stored["unexplained"] == "run 7 returned before its timeout"
    assert stored["press"]["result"] == "found"


def test_a_written_unexplained_needs_no_press(tmp_path):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "confirmatory", "--criterion", "criterion.md")

    done = write_judgement(repo, run_id, unexplained="run 2 took twice as long as run 1")

    assert done.returncode == 0, done.stdout + done.stderr
    assert check_findings(repo) == []


@pytest.mark.parametrize(
    ("over", "code"),
    [({}, 0), ({"compute_hours": 2}, PRESS), ({"robot": True}, PRESS)],
    ids=["cheap", "costly-compute", "robot"],
)
def test_an_exploratory_run_is_pressed_only_when_costly(tmp_path, over, code):
    repo = make_repo(tmp_path)
    run_id = run_with_key(repo, "q-key", "exploratory")

    done = write_judgement(repo, run_id, unexplained="", **over)

    assert done.returncode == code, done.stdout + done.stderr


# --- a re-run of a key with prior runs needs a recorded reason (D9) ---------------------------


def test_checker_rejects_a_rerun_without_a_reason(tmp_path):
    repo = make_repo(tmp_path)
    first = run_with_key(repo, "q-key")
    second = run_with_key(repo, "q-key")
    # One minute apart, so the order does not hang on two runs landing in different seconds.
    second_at = datetime.fromisoformat(
        load(repo / "experiments" / "runs" / second / "record.json")["start"]["at"]
    )
    set_started(repo, first, (second_at - timedelta(minutes=1)).isoformat(timespec="seconds"))
    write_judgement(repo, first)

    done = write_judgement(repo, second)

    assert done.returncode == 0
    assert (
        f"warning: rerun-without-reason: 1 earlier run(s) of q-key (first {first})" in done.stderr
    )
    # The first run has no earlier run, so only the second is reported.
    assert check_findings(repo) == [
        f"{second}: rerun-without-reason: 1 earlier run(s) of q-key (first {first})"
    ]


def test_a_run_started_in_the_same_second_counts_as_a_prior_run(tmp_path):
    repo = make_repo(tmp_path)
    first = run_with_key(repo, "q-key")
    second = run_with_key(repo, "q-key")
    second_at = load(repo / "experiments" / "runs" / second / "record.json")["start"]["at"]
    set_started(repo, first, second_at)

    done = write_judgement(repo, second)

    assert (
        f"warning: rerun-without-reason: 1 earlier run(s) of q-key (first {first})" in done.stderr
    )


def test_the_rerun_check_reads_past_an_index_file_that_is_not_an_object(tmp_path):
    # The rerun check and `exp lookup` share one index reader: a file that parses but is
    # not an index entry is skipped by both, never a crash of `judge`.
    repo = make_repo(tmp_path)
    first = run_with_key(repo, "q-key")
    second = run_with_key(repo, "q-key")
    second_at = datetime.fromisoformat(
        load(repo / "experiments" / "runs" / second / "record.json")["start"]["at"]
    )
    set_started(repo, first, (second_at - timedelta(minutes=1)).isoformat(timespec="seconds"))
    (repo / "experiments" / "index" / "odd.json").write_text("[1]", encoding="utf-8")

    done = write_judgement(repo, second)

    assert done.returncode == 0, done.stdout + done.stderr
    assert (
        f"warning: rerun-without-reason: 1 earlier run(s) of q-key (first {first})" in done.stderr
    )


def test_checker_accepts_a_rerun_with_a_reason(tmp_path):
    repo = make_repo(tmp_path)
    run_with_key(repo, "q-key")
    second = run_with_key(repo, "q-key")

    write_judgement(
        repo,
        second,
        rerun_reason={"kind": "confirm-exploratory", "text": "the first run was exploratory"},
    )

    assert check_findings(repo) == []
