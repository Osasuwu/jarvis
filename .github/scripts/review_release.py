"""Re-run a hold check's last `pull_request` run after a review turned the check green.

`waiting-human-review` and `risk-tier` are jobs that run on `pull_request` and on
`pull_request_review`. GitHub keeps one check run per event on the head and a required check
needs them all green, so the red run from the push or the review request still blocks the PR after
the owner approved it. Both jobs read the PR live, so a re-run of the old run reaches the verdict
the review's run reached.

Called by `.github/workflows/review-release.yml` when a `pull_request_review` run of one of those
workflows ends green. It waits for that end on purpose: `risk-tier` runs of one PR cancel each
other. Only the newest `pull_request` run is re-run, since it replaces the older ones. The re-run is
a `pull_request` run, so it does not start this again.

Stdlib only, with the shared client `github_client.py` beside this script, loaded by file path.
"""

import importlib.util
import os
import sys
from pathlib import Path

RED = ("failure", "cancelled", "timed_out")


def _github_client():
    name = "_jarvis_github_client"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).resolve().with_name("github_client.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)  # a half-built module must not be handed out next time
        raise
    return module


def release(api, repo, workflow_id, head_sha):
    """What was done, in words; a refused API call raises."""
    runs = _github_client().paged(
        api,
        f"repos/{repo}/actions/workflows/{workflow_id}/runs?head_sha={head_sha}&event=pull_request",
        key="workflow_runs",
    )
    if not runs:
        return f"no pull_request run on {head_sha[:7]}"
    run = max(runs, key=lambda r: (r["created_at"], r["id"]))
    if run["conclusion"] not in RED:
        return f"run {run['id']} is {run['conclusion'] or run['status']}: nothing to re-run"
    api("POST", f"repos/{repo}/actions/runs/{run['id']}/rerun-failed-jobs", {}, idempotent=False)
    return f"re-ran the failed jobs of run {run['id']} on {head_sha[:7]}"


def main(make_client=None):
    gh = _github_client()
    client = (make_client or (lambda t: gh.Client(t, user_agent="review-release")))(
        os.environ["GH_TOKEN"]
    )
    print(
        release(
            client,
            os.environ["GITHUB_REPOSITORY"],
            os.environ["WORKFLOW_ID"],
            os.environ["HEAD_SHA"],
        )
    )


if __name__ == "__main__":
    main()
