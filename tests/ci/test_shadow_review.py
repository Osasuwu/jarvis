"""Behaviour of `.github/scripts/shadow_review.py`, the shadow review's helper (#2233).

The shadow review runs beside code-gate and decides nothing; these tests pin what
makes its records usable for the measurement: the reply schema and its `path:line`
evidence rule, the decision-conflict check, the cost read from a run's execution log,
the AutoCraft rate cap, and the per-PR record that pairs code-gate with each leg.
"""

from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "shadow_review", REPO_ROOT / ".github" / "scripts" / "shadow_review.py"
)
shadow = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shadow)

SHA = "a" * 40
OTHER_SHA = "b" * 40


def _review(**over):
    base = {
        "verdict": "take",
        "sure": True,
        "reason": "does what it says",
        "fixes": [],
        "risks": [],
        "claims": [
            {
                "claim": "the cap counts only today's runs",
                "status": "verified",
                "evidence": ".github/scripts/shadow_review.py:120 filters by date",
            }
        ],
        "conflicts": [],
    }
    base.update(over)
    return base


@pytest.fixture
def decisions(tmp_path):
    root = tmp_path / "docs" / "decisions"
    root.mkdir(parents=True)
    journal = "# Decision journal\n\n## 2026-11-29 — a day\n\n### Reviews run on Sonnet\n\n- **Answer:** x\n"
    (root / "2026-Q4.md").write_text(journal, encoding="utf-8")
    # The same heading outside docs/decisions/: a conflict naming it must still drop.
    (tmp_path / "docs" / "outside.md").write_text(journal, encoding="utf-8")
    return root


# --- validate -----------------------------------------------------------------


def test_validate_accepts_a_well_formed_review(decisions):
    errors, review = shadow.validate(_review(), decisions)
    assert errors == []
    assert review["claims"][0]["status"] == "verified"
    assert review["dropped_conflicts"] == 0


@pytest.mark.parametrize(
    ("over", "message"),
    [
        ({"verdict": "approve"}, "verdict"),
        ({"sure": "yes"}, "sure"),
        ({"verdict": "take-fix", "fixes": []}, "take-fix"),
        ({"fixes": [{"file": "a.py", "change": "x"}]}, "line"),
        ({"fixes": [{"file": "a.py", "line": "3", "change": "x"}]}, "line"),
    ],
)
def test_validate_rejects_each_broken_field(decisions, over, message):
    errors, _ = shadow.validate(_review(**over), decisions)
    assert len(errors) == 1
    assert message in errors[0]


def test_validate_rejects_a_reply_that_is_not_an_object(decisions):
    errors, review = shadow.validate([_review()], decisions)
    assert errors == ["the reply is not one JSON object"]
    assert review is None


def test_claim_without_path_line_evidence_becomes_unverified_unknown(decisions):
    claim = {"claim": "fixes the cap", "status": "verified", "evidence": "the cap code"}
    errors, review = shadow.validate(_review(claims=[claim]), decisions)
    assert errors == []
    assert review["claims"][0]["status"] == "unverified"
    assert review["claims"][0]["impact"] == "unknown"


def test_contradicted_claim_keeps_its_impact_when_it_has_evidence(decisions):
    claim = {
        "claim": "no behaviour change",
        "status": "contradicted",
        "evidence": "src/a.py:12 changes the default",
        "impact": "code-wrong",
    }
    _, review = shadow.validate(_review(claims=[claim]), decisions)
    assert review["claims"][0]["status"] == "contradicted"
    assert review["claims"][0]["impact"] == "code-wrong"


def test_conflict_is_kept_only_when_it_names_a_real_decision_heading(decisions):
    conflicts = [
        {"id": "2026-Q4.md#Reviews run on Sonnet", "reason": "the PR moves reviews to Opus"},
        {"id": "2026-Q4.md#A heading nobody wrote", "reason": "made up"},
        {"id": "../outside.md#Reviews run on Sonnet", "reason": "escapes the journal"},
    ]
    errors, review = shadow.validate(_review(conflicts=conflicts), decisions)
    assert errors == []
    assert [c["id"] for c in review["conflicts"]] == ["2026-Q4.md#Reviews run on Sonnet"]
    assert review["dropped_conflicts"] == 2


# --- cost -----------------------------------------------------------------------


def test_cost_reads_the_last_result_message(tmp_path):
    log = tmp_path / "exec.json"
    log.write_text(
        json.dumps(
            [
                {"type": "system", "subtype": "init"},
                {"type": "result", "total_cost_usd": 0.11, "num_turns": 2},
                {"type": "assistant"},
                {
                    "type": "result",
                    "total_cost_usd": 0.8123,
                    "num_turns": 17,
                    "duration_ms": 120500,
                    "usage": {"input_tokens": 900, "output_tokens": 4100},
                },
            ]
        ),
        encoding="utf-8",
    )
    assert shadow.cost(log) == {
        "total_cost_usd": 0.8123,
        "num_turns": 17,
        "duration_ms": 120500,
        "usage": {"input_tokens": 900, "output_tokens": 4100},
    }


@pytest.mark.parametrize("content", [None, "[]", '[{"type": "assistant"}]', "not json"])
def test_cost_is_null_when_the_log_or_its_result_is_missing(tmp_path, content):
    log = tmp_path / "exec.json"
    if content is not None:
        log.write_text(content, encoding="utf-8")
    assert shadow.cost(log) == {
        "total_cost_usd": None,
        "num_turns": None,
        "duration_ms": None,
        "usage": None,
    }


# --- cap ------------------------------------------------------------------------

NOW = datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)
CURRENT_RUN = 999


def _run(run_id, pr=7, sha=SHA):
    return {"id": run_id, "display_title": f"Shadow review PR #{pr} @ {sha}"}


def _jobs(started, conclusion="success", name="review (opus)", step="Run shadow review", job=None):
    """A run's jobs as the jobs API lists them. `conclusion` is the reviewer step's;
    the job's own is `job` when given (a leg that failed in `prepare` is a failed job
    whose reviewer step was skipped)."""
    stamp = None if started is None else started.strftime("%Y-%m-%dT%H:%M:%SZ")
    return [
        {"name": "target", "started_at": stamp, "conclusion": "success", "steps": []},
        {
            "name": name,
            "started_at": stamp,
            "conclusion": conclusion if job is None else job,
            "steps": [
                {"name": "Prepare review inputs", "started_at": stamp, "conclusion": "success"},
                {"name": step, "started_at": stamp, "conclusion": conclusion},
            ],
        },
    ]


def _cap(runs, jobs):
    return shadow.cap_decision(runs, jobs, pr=7, now=NOW, current_run_id=CURRENT_RUN)


def test_cap_skips_the_fourth_review_of_a_pr_in_one_utc_day():
    runs = [_run(1), _run(2), _run(3)]
    jobs = {
        1: _jobs(NOW - timedelta(hours=14)),
        2: _jobs(NOW - timedelta(hours=8)),
        3: _jobs(NOW - timedelta(hours=3)),
    }
    assert _cap(runs, jobs) == "3 shadow reviews of PR #7 already ran today (UTC)"


def test_cap_skips_within_120_minutes_of_the_last_review():
    runs = [_run(1), _run(2)]
    jobs = {1: _jobs(NOW - timedelta(hours=6)), 2: _jobs(NOW - timedelta(minutes=119))}
    assert _cap(runs, jobs) == "the last shadow review of PR #7 started 119 minutes ago (< 120)"


def test_cap_allows_a_review_121_minutes_after_the_last():
    runs = [_run(1), _run(2)]
    jobs = {1: _jobs(NOW - timedelta(hours=6)), 2: _jobs(NOW - timedelta(minutes=121))}
    assert _cap(runs, jobs) == ""


def test_cap_does_not_count_runs_from_before_midnight_utc():
    runs = [_run(1), _run(2), _run(3)]
    yesterday = datetime(2026, 11, 29, 20, 0, tzinfo=timezone.utc)
    jobs = {n: _jobs(yesterday + timedelta(minutes=n)) for n in (1, 2, 3)}
    assert _cap(runs, jobs) == ""


def test_cap_gap_spans_midnight():
    runs = [_run(1)]
    late = datetime(2026, 11, 29, 23, 30, tzinfo=timezone.utc)
    now = datetime(2026, 11, 30, 0, 30, tzinfo=timezone.utc)
    reason = shadow.cap_decision(runs, {1: _jobs(late)}, pr=7, now=now, current_run_id=CURRENT_RUN)
    assert reason == "the last shadow review of PR #7 started 60 minutes ago (< 120)"


def test_cap_ignores_other_prs_the_current_run_and_skipped_or_unstarted_legs():
    runs = [
        _run(1, pr=8),
        _run(CURRENT_RUN),
        _run(3),
        _run(4),
        _run(5),
        {"id": 6, "display_title": "Shadow review PR #7 @ not-a-sha"},
    ]
    recent = NOW - timedelta(minutes=10)
    jobs = {
        1: _jobs(recent),
        CURRENT_RUN: _jobs(recent),
        3: _jobs(recent, conclusion="skipped"),
        4: _jobs(None, conclusion=None),
        5: _jobs(recent, name="review (sonnet)"),
        6: _jobs(recent),
    }
    assert _cap(runs, jobs) == ""


def test_cap_counts_a_leg_still_running():
    runs = [_run(1)]
    jobs = {1: _jobs(NOW - timedelta(minutes=5), conclusion=None)}
    assert _cap(runs, jobs) == "the last shadow review of PR #7 started 5 minutes ago (< 120)"


def test_cap_does_not_count_a_leg_whose_reviewer_never_ran():
    """A leg that failed in `prepare` (the head moved after code-gate) spent nothing:
    it must not take the 120-minute slot from the new head's shadow."""
    runs = [_run(1), _run(2)]
    recent = NOW - timedelta(minutes=10)
    jobs = {
        1: _jobs(recent, conclusion="skipped", job="failure"),
        2: _jobs(recent, step="Seed the reply file", job="failure"),
    }
    assert _cap(runs, jobs) == ""


def test_cap_looks_back_to_the_previous_utc_day_when_the_gap_spans_midnight():
    assert shadow.cap_since(datetime(2026, 11, 30, 0, 30, tzinfo=timezone.utc)) == "2026-11-29"
    assert shadow.cap_since(datetime(2026, 11, 30, 15, 0, tzinfo=timezone.utc)) == "2026-11-30"


# --- target binding ---------------------------------------------------------------


def test_pick_target_binds_code_gates_pr_and_its_base_sha():
    targets = [{"pr_number": 7, "head_sha": SHA}]
    pull_requests = [
        {"number": 9, "base": {"ref": "release", "sha": "c" * 40}},
        {"number": 7, "base": {"ref": "main", "sha": OTHER_SHA}},
    ]
    assert shadow.pick_target(targets, pull_requests) == (7, SHA, OTHER_SHA)


@pytest.mark.parametrize(
    ("targets", "pull_requests"),
    [
        ([], [{"number": 7, "base": {"sha": OTHER_SHA}}]),
        ([{"pr_number": 7, "head_sha": SHA}], []),
        ([{"pr_number": 7, "head_sha": SHA}], [{"number": 7, "base": {"sha": "short"}}]),
        ([{"pr_number": 7, "head_sha": "HEAD"}], [{"number": 7, "base": {"sha": OTHER_SHA}}]),
    ],
)
def test_pick_target_is_none_without_a_bound_pr_and_two_full_shas(targets, pull_requests):
    assert shadow.pick_target(targets, pull_requests) is None


def test_evidence_reason_shadows_only_a_reviewed_code_gate_run(tmp_path):
    assert shadow.evidence_reason(tmp_path / "missing.json", SHA) == "code-gate left no evidence"
    path = tmp_path / "review-evidence.json"
    path.write_text(json.dumps({"status": "skipped", "sha": SHA, "reason": "draft"}))
    assert shadow.evidence_reason(path, SHA) == "code-gate skipped this head (draft)"
    path.write_text(json.dumps({"status": "reviewed", "sha": OTHER_SHA}))
    assert shadow.evidence_reason(path, SHA) == "code-gate's evidence is for another head"
    path.write_text(json.dumps({"status": "reviewed", "sha": SHA}))
    assert shadow.evidence_reason(path, SHA) == ""


# --- stamp and record -------------------------------------------------------------


def test_stamp_marks_an_invalid_reply_and_still_records_its_cost(decisions):
    cost = {"total_cost_usd": 0.5, "num_turns": 20, "duration_ms": 1, "usage": None}
    out = shadow.stamp(
        {"status": "unreviewed"},
        decisions,
        pr=7,
        head_sha=SHA,
        base_sha=OTHER_SHA,
        model="opus",
        cost=cost,
    )
    assert out["status"] == "invalid"
    assert out["review"] is None
    assert out["errors"] == [
        "verdict must be one of take, take-fix, hold, close",
        "sure must be true or false",
    ]
    assert out["cost"] == cost
    assert (out["pr"], out["head_sha"], out["base_sha"], out["model"]) == (
        7,
        SHA,
        OTHER_SHA,
        "opus",
    )
    assert out["prompt"] == "claims-v1"


def test_stamp_keeps_a_valid_review(decisions):
    out = shadow.stamp(
        _review(), decisions, pr=7, head_sha=SHA, base_sha=OTHER_SHA, model="sonnet", cost={}
    )
    assert out["status"] == "reviewed"
    assert out["review"]["verdict"] == "take"
    assert out["errors"] == []


def test_record_pairs_code_gate_with_each_leg():
    evidence = {
        "status": "reviewed",
        "sha": SHA,
        "blocking": True,
        "findings": [{"class": "regression", "file": "a.py"}],
    }
    gate_cost = {"total_cost_usd": 0.13, "num_turns": 5, "duration_ms": 14000, "usage": None}
    opus = {
        "status": "reviewed",
        "model": "opus",
        "review": _review(
            verdict="hold",
            claims=[
                {
                    "claim": "x",
                    "status": "contradicted",
                    "evidence": "a.py:3",
                    "impact": "code-wrong",
                },
                {"claim": "y", "status": "verified", "evidence": "a.py:9"},
            ],
            conflicts=[{"id": "2026-Q4.md#Reviews run on Sonnet", "reason": "r"}],
        ),
        "cost": {"total_cost_usd": 0.81, "num_turns": 18, "duration_ms": 1, "usage": None},
    }
    sonnet = {
        "status": "invalid",
        "model": "sonnet",
        "review": None,
        "cost": {"total_cost_usd": 0.2},
    }
    record, summary = shadow.record(
        pr=7,
        head_sha=SHA,
        run_id=55,
        attempt=2,
        evidence=evidence,
        gate_cost=gate_cost,
        legs=[opus, sonnet],
    )
    assert record["code_gate"] == {
        "run_id": 55,
        "attempt": 2,
        "blocking": True,
        "findings": [{"class": "regression", "file": "a.py"}],
        "cost": gate_cost,
    }
    assert record["legs"]["opus"] is opus
    assert record["legs"]["sonnet"] is sonnet
    assert (record["pr"], record["head_sha"]) == (7, SHA)
    assert summary.splitlines()[2:] == [
        "| code-gate | blocking | 1 finding(s) | - | - | 0.13 |",
        "| opus | hold | - | 1 contradicted / 2 | 1 | 0.81 |",
        "| sonnet | invalid | - | - | - | 0.2 |",
    ]


def test_record_shows_missing_code_gate_evidence_as_missing_not_passing():
    record, summary = shadow.record(
        pr=7, head_sha=SHA, run_id=55, attempt=1, evidence={}, gate_cost={}, legs=[]
    )
    assert record["code_gate"]["blocking"] is None
    assert summary.splitlines()[2] == "| code-gate | missing | - | - | - | - |"


def test_record_reads_each_legs_latest_attempt(tmp_path):
    """After "Re-run failed jobs" a leg that passed keeps its attempt-1 artifact; the
    re-run leg uploads under attempt 2. Each model's newest artifact is its result."""
    legs = tmp_path / "legs"
    for name, model, verdict in [
        ("shadow-review-pr7-opus-1", "opus", "hold"),
        ("shadow-review-pr7-sonnet-1", "sonnet", "hold"),
        ("shadow-review-pr7-sonnet-2", "sonnet", "take"),
        ("shadow-review-pr7-sonnet-10", "sonnet", "close"),
        ("shadow-review-pr70-opus-5", "opus", "take-fix"),
    ]:
        (legs / name).mkdir(parents=True)
        leg = {"model": model, "status": "reviewed", "review": _review(verdict=verdict)}
        (legs / name / f"shadow-{model}.json").write_text(json.dumps(leg), encoding="utf-8")
    found = shadow.latest_legs(legs, pr=7)
    assert found["opus"]["review"]["verdict"] == "hold"
    assert found["sonnet"]["review"]["verdict"] == "close"


def test_record_marks_a_leg_with_no_artifact_missing(tmp_path):
    (tmp_path / "legs").mkdir()
    assert shadow.latest_legs(tmp_path / "legs", pr=7) == {
        "opus": {"model": "opus", "status": "missing"},
        "sonnet": {"model": "sonnet", "status": "missing"},
    }


def test_pick_target_refuses_a_pr_the_run_name_does_not_name():
    targets = [{"pr_number": 7, "head_sha": SHA}]
    pull_requests = [{"number": 7, "base": {"ref": "main", "sha": OTHER_SHA}}]
    assert shadow.pick_target(targets, pull_requests, title_pr="7") == (7, SHA, OTHER_SHA)
    assert shadow.pick_target(targets, pull_requests, title_pr="8") is None


def test_stamp_marks_a_reply_written_beside_other_changes_invalid(decisions):
    out = shadow.stamp(
        _review(),
        decisions,
        pr=7,
        head_sha=SHA,
        base_sha=OTHER_SHA,
        model="opus",
        cost={},
        tree_clean=False,
    )
    assert out["status"] == "invalid"
    assert out["review"] is None
    assert out["errors"] == ["the workspace changed during the review"]


def test_cli_stamp_output_is_what_record_reads(tmp_path, decisions, monkeypatch):
    """The workflow uploads `shadow-<model>.json` from `stamp` and `record` finds it
    under the downloaded artifact directory; a leg that uploaded nothing is missing."""
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    reply = tmp_path / "shadow.json"
    reply.write_text(json.dumps(_review(verdict="hold")), encoding="utf-8")
    legs = tmp_path / "legs" / "shadow-review-pr7-opus-1"
    legs.mkdir(parents=True)
    common = ["--pr", "7", "--head-sha", SHA]
    assert (
        shadow.main(
            [
                "stamp",
                "--reply",
                str(reply),
                "--decisions",
                str(decisions),
                *common,
                "--base-sha",
                OTHER_SHA,
                "--model",
                "opus",
                "--out",
                str(legs / "shadow-opus.json"),
            ]
        )
        == 0
    )
    evidence = tmp_path / "review-evidence.json"
    evidence.write_text(
        json.dumps({"status": "reviewed", "sha": SHA, "blocking": False, "findings": []})
    )
    out = tmp_path / "record.json"
    assert (
        shadow.main(
            [
                "record",
                "--legs-dir",
                str(tmp_path / "legs"),
                "--evidence",
                str(evidence),
                *common,
                "--run-id",
                "55",
                "--attempt",
                "1",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    rec = json.loads(out.read_text(encoding="utf-8"))
    assert rec["legs"]["opus"]["review"]["verdict"] == "hold"
    assert rec["legs"]["sonnet"] == {"model": "sonnet", "status": "missing"}
    assert rec["code_gate"]["cost"]["total_cost_usd"] is None
