"""Guard for the lane's distribution shape (#2013, D2, D7, F7).

The AFK lane is shared: its logic lives in reusable workflows that other repos call from a
thin caller pinned to a jarvis commit. Nothing errors when that drifts. A literal jarvis
login in a shared file runs fine in jarvis and hands another host the wrong bot; a caller
that forgets a secret fails at run time in the host, not in jarvis's CI; a `secrets: inherit`
hands a host's whole secret store to a pinned callee; a shared job that runs `.lane-src`
code without verifying the pin runs the lane repository's default branch instead.

The shared files are the ones the callers reference, read from the callers rather than
listed here; the callers themselves are a closed set whose membership is the contract.

Convention: docs/reference/ci-guard-meta-tests.md (#326).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
ACTION = REPO_ROOT / ".github" / "actions" / "risk-tier" / "action.yml"
REVIEW_ACTION = REPO_ROOT / ".github" / "actions" / "code-review" / "action.yml"
REVIEW_CALLER = WORKFLOWS / "code-review.yml"

# #2205 PR 1 bootstrap: code-review.yml calls the new action by same-commit local ref, because
# no main commit carries the action yet. Exactly this one entry; removed by PR 2, which pins
# it to PR 1's merge SHA with every other jarvis reference.
BOOTSTRAP_LOCAL_REFS = {"code-review.yml:review": "./.github/actions/code-review"}

# The jarvis callers of the shared lane; adding a lane trigger means adding it here.
CALLERS = {"agent-dispatch.yml", "lane-red-check-watcher.yml", "lane-ledger-close.yml"}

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


def _trigger(workflow: dict) -> dict:
    return workflow.get("on", workflow.get(True))  # PyYAML reads the bare key `on` as True


def _lane_calls() -> list[tuple[str, str, dict]]:
    """Every (caller file, job id, job) whose `uses` names a shared lane workflow."""
    calls = []
    for name, workflow in _all_workflows().items():
        for job_id, job in workflow["jobs"].items():
            match = USES.fullmatch(job.get("uses", ""))
            if match and Path(match["path"]).parent.name == "workflows":
                if Path(match["path"]).name.startswith("lane"):
                    calls.append((name, job_id, job))
    return calls


def _shared_files() -> list[Path]:
    return sorted(
        {WORKFLOWS / Path(USES.fullmatch(j["uses"])["path"]).name for _, _, j in _lane_calls()}
    )


def test_the_callers_found_are_the_closed_set_and_reach_three_shared_workflows():
    calls = _lane_calls()
    assert {name for name, _, _ in calls} == CALLERS
    assert [path.name for path in _shared_files()] == [
        "lane-close.yml",
        "lane-watch.yml",
        "lane.yml",
    ]


def test_no_workflow_hands_a_caller_the_whole_secret_store():
    # `secrets: inherit` passes every secret the host has to the pinned callee; D2 passes by name.
    offenders = [
        f"{name}:{job_id}"
        for name, workflow in _all_workflows().items()
        for job_id, job in workflow["jobs"].items()
        if job.get("secrets") == "inherit"
    ]
    assert offenders == []


def test_shared_files_carry_no_operator_or_host_literal():
    # Comments are not in the parsed tree, so this reads what the runner reads.
    files = [*_shared_files(), ACTION, REVIEW_ACTION]
    assert len(files) == 5
    offenders = []
    for path in files:
        parsed = json.dumps(_load(path), default=str)
        for what, pattern in (
            ("operator handle", r"osasuwu"),
            ("repository variable", r"\bvars\."),
            ("owner/repo#N reference", r"[\w.-]+/[\w.-]+#\d+"),
        ):
            if re.search(pattern, parsed, re.IGNORECASE):
                offenders.append(f"{path.name}: {what}")
    assert offenders == []


def test_shared_workflows_are_triggered_only_as_callees():
    for path in _shared_files():
        assert list(_trigger(_load(path))) == ["workflow_call"], path.name


def test_no_caller_declares_concurrency():
    # The group is the callee's (F7); a caller group equal to it deadlocks the run.
    offenders = []
    for name, job_id, _ in _lane_calls():
        workflow = _all_workflows()[name]
        if "concurrency" in workflow:
            offenders.append(f"{name}: workflow")
        if "concurrency" in workflow["jobs"][job_id]:
            offenders.append(f"{name}:{job_id}")
    assert offenders == []


def test_each_caller_passes_exactly_the_callees_secrets_and_inputs():
    problems = []
    for name, job_id, job in _lane_calls():
        callee = _trigger(_load(WORKFLOWS / Path(USES.fullmatch(job["uses"])["path"]).name))[
            "workflow_call"
        ]
        declared_secrets = set(callee.get("secrets", {}))
        declared_inputs = callee.get("inputs", {})
        required_inputs = {k for k, v in declared_inputs.items() if v.get("required")}
        passed_secrets = set(job.get("secrets", {}))
        passed_inputs = set(job.get("with", {}))
        if passed_secrets != declared_secrets:
            problems.append(
                f"{name}:{job_id} secrets {sorted(passed_secrets)} != {sorted(declared_secrets)}"
            )
        if not required_inputs <= passed_inputs:
            problems.append(
                f"{name}:{job_id} lacks required inputs {sorted(required_inputs - passed_inputs)}"
            )
        if not passed_inputs <= set(declared_inputs):
            problems.append(
                f"{name}:{job_id} passes unknown inputs {sorted(passed_inputs - set(declared_inputs))}"
            )
    assert problems == []


def test_shared_workflows_reference_only_declared_inputs_and_secrets():
    problems = []
    for path in _shared_files():
        text = path.read_text(encoding="utf-8")
        declared = _trigger(_load(path))["workflow_call"]
        for kind, declared_names in (
            ("inputs", set(declared.get("inputs", {}))),
            ("secrets", set(declared.get("secrets", {})) | {"GITHUB_TOKEN"}),
        ):
            used = set(re.findall(rf"\b{kind}\.([\w-]+)", text))
            if not used <= declared_names:
                problems.append(f"{path.name}: {kind} {sorted(used - declared_names)} undeclared")
    assert problems == []


def test_every_shared_job_that_runs_lane_code_pins_it_before_the_first_use():
    checked = 0
    for path in _shared_files():
        for job_id, job in _load(path)["jobs"].items():
            steps = job["steps"]
            first_use = next(
                (i for i, s in enumerate(steps) if ".lane-src/" in s.get("run", "")), None
            )
            if first_use is None:
                continue
            checked += 1
            where = f"{path.name}:{job_id}"
            checkout = next(
                (
                    s
                    for s in steps[:first_use]
                    if str(s.get("uses", "")).startswith("actions/checkout@")
                    and s.get("with", {}).get("path") == ".lane-src"
                ),
                None,
            )
            assert checkout is not None, f"{where}: no `.lane-src` checkout before its first use"
            assert checkout["with"]["repository"] == "${{ job.workflow_repository }}", where
            assert checkout["with"]["ref"] == "${{ job.workflow_sha }}", where
            assert checkout["with"]["persist-credentials"] is False, where
            verify = [
                s
                for s in steps[:first_use]
                if s.get("env", {}).get("LANE_SHA") == "${{ job.workflow_sha }}"
                and "rev-parse HEAD" in s.get("run", "")
            ]
            assert len(verify) == 1, f"{where}: the pin is not verified before the first use"
            assert steps.index(verify[0]) > steps.index(checkout), where
    # intake, publish, escalate, ledger (lane.yml), watch (lane-watch.yml), finalise (lane-close.yml)
    assert checked == 6


def test_every_jarvis_reference_is_pinned_and_all_name_one_commit():
    # A local ref runs the caller's own tree; a host has no lane there, and `@main` moves under
    # every caller at once. Each jarvis use of a shared lane file names one 40-hex commit.
    refs, shas, problems, bootstrapped = [], set(), [], {}
    for name, workflow in _all_workflows().items():
        for job_id, job in workflow["jobs"].items():
            found = [job["uses"]] if "uses" in job else []
            found += [s["uses"] for s in job.get("steps", []) if "uses" in s]
            for ref in found:
                if not re.match(r"(\./|Osasuwu/jarvis/)\.github/(workflows|actions)/", ref):
                    continue
                if BOOTSTRAP_LOCAL_REFS.get(f"{name}:{job_id}") == ref:
                    bootstrapped[f"{name}:{job_id}"] = ref
                    continue
                refs.append(f"{name}:{job_id}")
                match = USES.fullmatch(ref)
                if not (match and match["repo"] == "Osasuwu/jarvis" and match["sha"]):
                    problems.append(f"{name}:{job_id}: {ref!r} is not `Osasuwu/jarvis/...@<sha>`")
                else:
                    shas.add(match["sha"])
    assert problems == []
    assert bootstrapped == BOOTSTRAP_LOCAL_REFS, "the bootstrap exemption is unused: drop it"
    assert len(shas) == 1, f"jarvis references pin different commits: {sorted(shas)}"
    # the three lane callers plus the `risk-tier` job of pr-body-check.yml
    assert sorted(refs) == [
        "agent-dispatch.yml:lane",
        "lane-ledger-close.yml:finalise",
        "lane-red-check-watcher.yml:watch",
        "pr-body-check.yml:risk-tier",
    ]


def test_code_review_caller_is_three_steps_and_passes_exactly_the_actions_inputs():
    # #2205: the caller keeps what a composite action cannot hold (triggers, run-name,
    # concurrency, environment, permissions, secrets) plus dispatch validation and the base
    # checkout; every review step lives in the action, so a host's caller is this thin.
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
        }
    )
    assert call["with"]["claude-code-oauth-token"] == "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"
    # The action owns the scrub and the `-I` isolation: no env on the call or the
    # workflow can override what it exports, and no caller step runs a gate script.
    assert "env" not in call
    assert "env" not in _load(REVIEW_CALLER)
    assert [s.get("name") for s in steps if "code_gate_verdict.py" in s.get("run", "")] == []


def test_callers_hold_no_job_steps():
    # A caller is `uses:` + `with:` + `secrets:`; steps of its own would be lane logic in the host.
    offenders = [
        f"{name}:{job_id}"
        for name in sorted(CALLERS)
        for job_id, job in _load(WORKFLOWS / name)["jobs"].items()
        if "steps" in job or "runs-on" in job
    ]
    assert offenders == []


def _jarvis_pins() -> set[str]:
    pins = set()
    for workflow in _all_workflows().values():
        for job in workflow["jobs"].values():
            found = [job["uses"]] if "uses" in job else []
            found += [s["uses"] for s in job.get("steps", []) if "uses" in s]
            for ref in found:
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
