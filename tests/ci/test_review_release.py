"""After a green review run, the hold check's red `pull_request` run is re-run
(.github/scripts/review_release.py and its workflow)."""

import importlib.util
from pathlib import Path

import pytest
import yaml

from ._github_fake import FakeApi

_root = next(p for p in Path(__file__).resolve().parents if (p / ".github" / "scripts").is_dir())
_spec = importlib.util.spec_from_file_location(
    "review_release", _root / ".github" / "scripts" / "review_release.py"
)
review_release = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(review_release)

SHA = "a" * 40
RUNS = f"repos/o/r/actions/workflows/9/runs?head_sha={SHA}&event=pull_request"


def _run(id, created, conclusion, status="completed"):
    return {"id": id, "created_at": created, "conclusion": conclusion, "status": status}


def _writes(*runs):
    api = FakeApi({RUNS: {"workflow_runs": list(runs)}})
    review_release.release(api, "o/r", "9", SHA)
    return [path for method, path, _ in api.calls if method == "POST"]


@pytest.mark.parametrize("conclusion", ["failure", "cancelled"])
def test_the_newest_red_run_is_re_run_and_no_other(conclusion):
    old = _run(1, "2026-12-22T08:00:00Z", "failure")
    new = _run(2, "2026-12-22T09:00:00Z", conclusion)
    assert _writes(new, old) == ["repos/o/r/actions/runs/2/rerun-failed-jobs"]


@pytest.mark.parametrize(
    "runs",
    [
        [],
        [_run(1, "2026-12-22T08:00:00Z", "failure"), _run(2, "2026-12-22T09:00:00Z", "success")],
        [_run(2, "2026-12-22T09:00:00Z", None, "in_progress")],
    ],
)
def test_nothing_is_re_run_without_a_red_newest_run(runs):
    assert _writes(*runs) == []


def test_the_workflow_listens_to_the_hold_workflows_by_their_real_names():
    workflows = _root / ".github" / "workflows"

    def load(name):
        return yaml.safe_load((workflows / name).read_text(encoding="utf-8"))

    listens = load("review-release.yml")[True]["workflow_run"]["workflows"]
    held = [load("waiting-human-review.yml")["name"], load("pr-body-check.yml")["name"]]
    assert sorted(listens) == sorted(held)
