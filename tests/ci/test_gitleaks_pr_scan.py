"""The required `gitleaks` check scans every commit a PR brings in (#2253).

gitleaks-action v3 takes a PR's range from page 1 of the PR commits API, so on a PR of more
than 30 commits its head is the 30th, and it scans `--no-merges --first-parent`, so a commit
reached only through a merge's second parent is never read. On `pull_request`,
`.github/workflows/gitleaks.yml` runs gitleaks itself over the event's base and head SHAs.

These tests run that workflow step, as written, against a real git history. The gitleaks binary
is replaced by a stand-in that runs the `git log` gitleaks 8.24.3 runs for `--log-opts`
(`sources/git.go`, `NewGitLogCmd`: `git -C <source> log -p -U0 <log-opts split on spaces>`)
and exits 1, as gitleaks does on a leak, when a planted marker is in that log. The stand-in
cannot catch a secret gitleaks' rules miss; it checks which commits the step hands to gitleaks.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

_root = next(p for p in Path(__file__).resolve().parents if (p / ".github" / "workflows").is_dir())
WORKFLOW = _root / ".github" / "workflows" / "gitleaks.yml"
SCAN_STEP = "Scan the PR's commits with gitleaks"
MARKER = "PLANTED_LEAK_2253"

# `$RUNNER_TEMP/gitleaks` in the workflow resolves to this file.
_STAND_IN = f"""#!/bin/sh
[ "$1" = git ] || {{ echo "expected the git subcommand, got: $1" >&2; exit 3; }}
opts=
for arg in "$@"; do
  case "$arg" in --log-opts=*) opts=${{arg#--log-opts=}} ;; esac
done
[ -n "$opts" ] || {{ echo "no --log-opts: gitleaks would scan every ref" >&2; exit 3; }}
# Unquoted on purpose: gitleaks splits --log-opts on spaces.
git log -p -U0 $opts > "$0.log" || exit 4
if grep -q {MARKER} "$0.log"; then exit 1; fi
exit 0
"""

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None,
    reason="runs the workflow's bash step; CI runs it on Linux",
)


def _git(cwd, *args):
    return subprocess.run(
        [
            "git",
            "-C",
            str(cwd),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _commit(cwd, name, content=None):
    (cwd / name).write_text(content if content is not None else name, "utf-8")
    _git(cwd, "add", name)
    _git(cwd, "commit", "-q", "-m", name)
    return _git(cwd, "rev-parse", "HEAD")


def _scan_step():
    doc = yaml.safe_load(WORKFLOW.read_text("utf-8"))
    steps = [s for s in doc["jobs"]["gitleaks"]["steps"] if s.get("name") == SCAN_STEP]
    assert len(steps) == 1, f"{WORKFLOW.name} has {len(steps)} steps named {SCAN_STEP!r}"
    return steps[0]


def _run_scan(repo, tmp_path, base, head):
    """Run the workflow's scan step in `repo` for a PR into `main`, whose tip as fetched by the
    checkout (`refs/remotes/origin/main`) is `base`, with head `head`; its exit code."""
    step = _scan_step()
    assert step["env"] == {
        "BASE_REF": "${{ github.event.pull_request.base.ref }}",
        "HEAD_SHA": "${{ github.event.pull_request.head.sha }}",
    }
    _git(repo, "update-ref", "refs/remotes/origin/main", base)
    runner_temp = tmp_path / "runner-temp"
    runner_temp.mkdir(exist_ok=True)
    stand_in = runner_temp / "gitleaks"
    stand_in.write_text(_STAND_IN, "utf-8", newline="\n")
    stand_in.chmod(0o755)
    env = {**os.environ, "RUNNER_TEMP": str(runner_temp), "BASE_REF": "main", "HEAD_SHA": head}
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", step["run"]],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode in (0, 1), result.stderr  # 3/4: the stand-in was misused
    return result.returncode


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    _git(path, "init", "-q", "-b", "main")
    return path


def test_pr_scan_reads_a_secret_past_the_30th_commit(repo, tmp_path):
    base = _commit(repo, "base")
    _git(repo, "switch", "-q", "-c", "pr")
    shas = [_commit(repo, f"c{i:02d}") for i in range(1, 33)]
    shas.append(_commit(repo, "c33", MARKER))
    shas += [_commit(repo, f"c{i:02d}") for i in range(34, 36)]
    assert len(shas) == 35
    # 32 commits, none with the marker: clean. 35 commits, the 33rd with it: a leak.
    assert _run_scan(repo, tmp_path, base, shas[31]) == 0
    assert _run_scan(repo, tmp_path, base, shas[34]) == 1


def test_pr_scan_reads_a_secret_behind_a_merge_second_parent(repo, tmp_path):
    base = _commit(repo, "base")
    _git(repo, "switch", "-q", "-c", "side")
    _commit(repo, "side-change", MARKER)
    _git(repo, "switch", "-q", "-c", "pr", base)
    before_merge = _commit(repo, "pr-change")
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    head = _git(repo, "rev-parse", "HEAD")
    assert _git(repo, "rev-parse", "HEAD^1") == before_merge
    assert _run_scan(repo, tmp_path, base, before_merge) == 0
    assert _run_scan(repo, tmp_path, base, head) == 1


def test_pr_scan_skips_commits_the_base_branch_already_has(repo, tmp_path):
    """A PR that merges in a newer `main` does not rescan `main`'s commits. jarvis squash-merges,
    so a `.gitleaksignore` fingerprint names the PR-branch commit, never the squash commit on
    `main`: reading `main`'s commits would turn allowlisted findings red. The event's
    `base.sha` can be older than the `main` merged in, so the range excludes the fetched tip."""
    old_base = _commit(repo, "base")
    _git(repo, "switch", "-q", "-c", "pr")
    _commit(repo, "pr-change")
    _git(repo, "switch", "-q", "main")
    main_tip = _commit(repo, "squashed-on-main", MARKER)
    _git(repo, "switch", "-q", "pr")
    _git(repo, "merge", "-q", "--no-ff", "-m", "merge main", "main")
    head = _git(repo, "rev-parse", "HEAD")
    assert _run_scan(repo, tmp_path, main_tip, head) == 0
    # The same PR against the older tip reads main's commit: the stand-in sees the marker.
    assert _run_scan(repo, tmp_path, old_base, head) == 1
