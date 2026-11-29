"""Structural guard for `.github/workflows/shadow-review.yml` (#2233).

The shadow review must never change code-gate's verdict or anything a PR waits
on (AC7). These tests pin the properties that keep it out of the merge path —
its trigger, its name and path, its token scopes, its artifact names, its tool
lists — and the two strings the rate cap depends on: the run-name it parses and
the job name whose runs it counts.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
SHADOW = WORKFLOWS / "shadow-review.yml"
COMPOSITE = REPO_ROOT / ".github" / "actions" / "code-review" / "action.yml"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shadow = _load("shadow_review", ".github/scripts/shadow_review.py")
verdict = _load("code_gate_verdict_for_shadow_guard", ".github/scripts/code_gate_verdict.py")


def _wf(path=SHADOW):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _on(wf):
    # PyYAML reads the bare key `on` as the boolean True.
    return wf.get("on", wf.get(True))


def _steps(wf):
    for job in wf["jobs"].values():
        yield from job.get("steps", [])


_ALLOWED = re.compile(r'--allowed-tools\s+"([^"]*)"')
_DISALLOWED = re.compile(r'--disallowed-tools\s+((?:"[^"]*"\s*)+)')


def _tool_lists(path):
    text = path.read_text(encoding="utf-8")
    allowed = _ALLOWED.findall(text)
    disallowed = [re.findall(r'"([^"]*)"', block) for block in _DISALLOWED.findall(text)]
    return allowed, disallowed


def test_shadow_is_not_the_review_workflow_code_gate_reads():
    assert _wf()["name"] == "Shadow Review"
    assert verdict.REVIEW_WORKFLOW == ".github/workflows/code-review.yml"
    assert SHADOW.relative_to(REPO_ROOT).as_posix() != verdict.REVIEW_WORKFLOW


def test_only_trigger_is_a_completed_code_review_run():
    assert _on(_wf()) == {"workflow_run": {"workflows": ["Code Review"], "types": ["completed"]}}


def test_no_token_can_write():
    wf = _wf()
    assert wf["permissions"] == {}
    for name, job in wf["jobs"].items():
        scopes = job.get("permissions", {})
        assert "id-token" not in scopes, name
        assert set(scopes.values()) <= {"read"}, f"{name}: {scopes}"


def test_kill_switch_and_trusted_runs_gate_the_first_job():
    condition = " ".join(_wf()["jobs"]["target"]["if"].split())
    assert "vars.SHADOW_REVIEW != 'off'" in condition
    assert "github.event.workflow_run.event == 'pull_request'" in condition
    assert "github.event.workflow_run.conclusion == 'success'" in condition


def test_review_checks_out_the_base_commit():
    checkout = _wf()["jobs"]["review"]["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"]["ref"] == "${{ needs.target.outputs.base_sha }}"


def test_tool_lists_are_the_composites_with_only_the_write_grant_moved():
    allowed, disallowed = _tool_lists(SHADOW)
    gate_allowed, gate_disallowed = _tool_lists(COMPOSITE)
    findings_grant = "Edit(/${{ github.workspace }}/.review/findings.json)"
    reply_grant = "Edit(/${{ github.workspace }}/.review/shadow.json)"
    assert findings_grant in gate_allowed[0].split(",")
    assert allowed == [gate_allowed[0].replace(findings_grant, reply_grant)]
    assert disallowed == [gate_disallowed[0]]


def test_no_artifact_can_pass_for_code_gate_evidence():
    names = [
        step["with"]["name"]
        for step in _steps(_wf())
        if step.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert names, "the workflow uploads no artifact"
    assert not [n for n in names if n.startswith("review-evidence")]


def test_run_name_renders_to_the_title_the_cap_parses():
    wf = _wf()
    pr_expr = "${{ github.event.workflow_run.pull_requests[0].number }}"
    sha_expr = "${{ github.event.workflow_run.head_sha }}"
    rendered = wf["run-name"].replace(pr_expr, "123").replace(sha_expr, "f" * 40)
    match = shadow.TITLE.fullmatch(rendered)
    assert match and match.group(1) == "123", rendered
    # The target step refuses a PR the run-name does not name, so the cap's count
    # and the review agree on the PR.
    bind = next(s for s in wf["jobs"]["target"]["steps"] if s.get("id") == "target")
    assert bind["env"]["TITLE_PR"] == pr_expr


def test_review_leg_job_name_is_the_one_the_cap_counts():
    job = _wf()["jobs"]["review"]
    assert "opus" in job["strategy"]["matrix"]["model"]
    assert job["name"].replace("${{ matrix.model }}", "opus") == shadow.CAPPED_JOB
    assert any(step.get("name") == shadow.REVIEW_STEP for step in job["steps"])


def test_record_downloads_every_attempts_legs_of_this_run():
    """The record picks each model's newest attempt, so it must download them all,
    through the API that lists a run's artifacts across attempts."""
    record = _wf()["jobs"]["record"]
    legs = next(s for s in record["steps"] if s.get("name") == "Download the legs")
    assert legs["with"]["pattern"] == "shadow-review-pr${{ needs.target.outputs.pr }}-*"
    assert legs["with"]["run-id"] == "${{ github.run_id }}"


def test_no_workflow_listens_to_the_shadow():
    for path in sorted(WORKFLOWS.glob("*.yml")):
        trigger = _on(_wf(path)) or {}
        run = trigger.get("workflow_run") if isinstance(trigger, dict) else None
        if run:
            assert "Shadow Review" not in run.get("workflows", []), path.name
