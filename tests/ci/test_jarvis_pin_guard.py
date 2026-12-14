"""Guard for jarvis's pinned actions (#2013 D7, #2087, #2205).

The `risk-tier` job of pr-body-check.yml and the code-review step of code-review.yml run the
shared actions at one pinned jarvis commit. Nothing errors when that drifts: a local ref runs
the PR's own tree, two different pins judge one PR with two rule sets, a pin that exists only
in a fork names code nobody reviewed on main, and `secrets: inherit` hands a pinned callee the
whole secret store. Pin-bump procedure: docs/reference/pinned-actions.md.

Convention: docs/reference/ci-guard-meta-tests.md (#326).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
REVIEW_ACTION = REPO_ROOT / ".github" / "actions" / "code-review" / "action.yml"
REVIEW_CALLER = WORKFLOWS / "code-review.yml"

# A local ref (same commit) or `owner/repo/.github/...@<40-hex sha>`; the pin test rejects the first.
USES = re.compile(
    r"(?P<local>\./|(?P<repo>[\w.-]+/[\w.-]+)/)"
    r"(?P<path>\.github/(?:workflows|actions)/[\w./-]+?)"
    r"(?:@(?P<sha>[0-9a-f]{40}))?"
)


def _load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _all_workflows() -> dict[str, dict]:
    return {p.name: _load(p) for p in sorted(WORKFLOWS.glob("*.yml"))}


def _uses(job: dict) -> list[str]:
    found = [job["uses"]] if "uses" in job else []
    return found + [s["uses"] for s in job.get("steps", []) if "uses" in s]


def test_no_workflow_hands_a_callee_the_whole_secret_store():
    # `secrets: inherit` passes every secret to the callee; D2 passes them by name.
    offenders = [
        f"{name}:{job_id}"
        for name, workflow in _all_workflows().items()
        for job_id, job in workflow["jobs"].items()
        if job.get("secrets") == "inherit"
    ]
    assert offenders == []


def test_every_jarvis_reference_is_pinned_and_all_name_one_commit():
    # A local ref runs the PR's own tree, and `@main` moves under every caller at once. Each
    # jarvis use of a shared file names one 40-hex commit.
    refs, shas, problems = [], set(), []
    for name, workflow in _all_workflows().items():
        for job_id, job in workflow["jobs"].items():
            for ref in _uses(job):
                if not re.match(r"(\./|Osasuwu/jarvis/)\.github/(workflows|actions)/", ref):
                    continue
                refs.append(f"{name}:{job_id}")
                match = USES.fullmatch(ref)
                if not (match and match["repo"] == "Osasuwu/jarvis" and match["sha"]):
                    problems.append(f"{name}:{job_id}: {ref!r} is not `Osasuwu/jarvis/...@<sha>`")
                else:
                    shas.add(match["sha"])
    assert problems == []
    assert len(shas) == 1, f"jarvis references pin different commits: {sorted(shas)}"
    # the `risk-tier` job of pr-body-check.yml and the code-review action call (#2205)
    assert sorted(refs) == ["code-review.yml:review", "pr-body-check.yml:risk-tier"]


def test_code_review_caller_is_three_steps_and_passes_exactly_the_actions_inputs():
    # #2205: the caller keeps what a composite action cannot hold (triggers, run-name,
    # concurrency, environment, permissions, secrets) plus dispatch validation and the base
    # checkout; every review step lives in the action.
    (job,) = _load(REVIEW_CALLER)["jobs"].values()
    steps = job["steps"]
    assert [s.get("name") for s in steps[:1]] == ["Validate dispatch inputs"]
    assert str(steps[1]["uses"]).startswith("actions/checkout@")
    assert len(steps) == 3
    call = steps[2]
    assert USES.fullmatch(call["uses"])["path"] == ".github/actions/code-review"
    inputs = _load(REVIEW_ACTION)["inputs"]
    required = {key for key, spec in inputs.items() if spec.get("required") is True}
    assert (
        required
        == set(inputs)
        == set(call["with"])
        == {
            "claude-code-oauth-token",
            "pr-number",
            "head-sha",
            "model",
        }
    )
    assert call["with"]["claude-code-oauth-token"] == "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"
    # The action owns the scrub and the `-I` isolation: no env on the call or the
    # workflow can override what it exports, and no caller step runs a gate script.
    assert "env" not in call
    assert "env" not in _load(REVIEW_CALLER)
    assert [s.get("name") for s in steps if "code_gate_verdict.py" in s.get("run", "")] == []


def _jarvis_pins() -> set[str]:
    pins = set()
    for workflow in _all_workflows().values():
        for job in workflow["jobs"].values():
            for ref in _uses(job):
                match = USES.fullmatch(ref)
                if match and match["repo"] == "Osasuwu/jarvis" and match["sha"]:
                    pins.add(match["sha"])
    return pins


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True, check=False
    )


def test_the_pin_is_a_commit_on_jarvis_main():
    # #2087: GitHub resolves a commit that exists only in a fork as `Osasuwu/jarvis@<sha>`, so a
    # well-formed pin can name code that was never reviewed on main. The pin must be an ancestor
    # of origin/main. A re-pin PR names an earlier merge commit, which is already on main.
    if _git("rev-parse", "--is-shallow-repository").stdout.strip() != "false":
        pytest.skip("shallow or non-git checkout: cannot tell whether the pin is on main")
    if _git("rev-parse", "--verify", "--quiet", "origin/main^{commit}").returncode != 0:
        pytest.skip("no origin/main ref: cannot tell whether the pin is on main")
    pins = _jarvis_pins()
    assert pins, "no jarvis pin found"
    off_main = [
        sha
        for sha in sorted(pins)
        if _git("merge-base", "--is-ancestor", sha, "origin/main").returncode != 0
    ]
    assert off_main == [], f"pinned commit(s) not on origin/main: {off_main}"


def test_ci_runs_the_pin_on_main_check_with_full_history():
    # The check above skips on a shallow clone; CI's default checkout is depth 1, so without
    # full history the skip would fire on every PR and the guard would be fail-open.
    steps = _load(WORKFLOWS / "pytest.yml")["jobs"]["pytest"]["steps"]
    checkout = next(s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout.get("with", {}).get("fetch-depth") == 0
