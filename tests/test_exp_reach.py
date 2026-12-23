"""Whether a run's commit is on the default branch.

In a repo that merges with `--squash`, a run made on a feature branch names a commit that no fresh
clone of the default branch can check out once the branch is merged and deleted. The record says so
at run start (`context.commit_reach`), and `exp check` reports such a run as the case `commit-not-on-default`, computed when the check runs, so a run whose branch was later
merged with its commits kept passes. Each test drives the real CLI in a throwaway repo with a
bare clone as its `origin` (`exp_repo.py`).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from exp_repo import exp, git, load, make_repo, only_run, run_args, save


def with_origin(tmp_path: Path) -> tuple[Path, str]:
    """A repo whose `origin` is a bare clone of it, `origin/HEAD` set; and its default branch."""
    repo = make_repo(tmp_path)
    default = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    origin = tmp_path / "origin.git"
    git(tmp_path, "clone", "-q", "--bare", str(repo), str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "fetch", "-q", "origin")
    git(repo, "remote", "set-head", "origin", default)
    return repo, default


def feature_commit(repo: Path) -> str:
    """A commit on branch `feature`, not pushed; HEAD stays on it."""
    git(repo, "switch", "-q", "-c", "feature")
    (repo / "harness_note.txt").write_text("feature work\n", encoding="utf-8")
    git(repo, "add", "harness_note.txt")
    git(repo, "commit", "-q", "-m", "feature work")
    return git(repo, "rev-parse", "HEAD")


def run_ok(repo: Path) -> tuple[Path, dict]:
    done = exp(repo, *run_args())
    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    return run_dir, record


def findings(done) -> list[str]:
    return [line for line in done.stdout.splitlines() if line.startswith("20")]


# The record says, at run start, whether its commit is on the default branch.


def test_record_says_a_branch_commit_is_not_on_the_default_branch(tmp_path):
    repo, default = with_origin(tmp_path)
    feature_commit(repo)

    _, record = run_ok(repo)

    assert record["context"]["commit_reach"] == {
        "default_ref": f"origin/{default}",
        "on_default": False,
        "branch": "feature",
    }


def test_record_says_a_pushed_default_commit_is_on_the_default_branch(tmp_path):
    repo, default = with_origin(tmp_path)

    _, record = run_ok(repo)

    assert record["context"]["commit_reach"] == {
        "default_ref": f"origin/{default}",
        "on_default": True,
        "branch": default,
    }


def test_record_says_unknown_when_the_repo_has_no_origin_head(tmp_path):
    repo = make_repo(tmp_path)
    default = git(repo, "rev-parse", "--abbrev-ref", "HEAD")

    _, record = run_ok(repo)

    assert record["context"]["commit_reach"] == {
        "default_ref": None,
        "on_default": None,
        "branch": default,
    }


# `exp check` reports a run whose commit is not an ancestor of the default branch.


def test_check_reports_a_run_whose_branch_was_squash_merged(tmp_path):
    repo, default = with_origin(tmp_path)
    commit = feature_commit(repo)
    run_dir, _ = run_ok(repo)
    # A squash merge: one new commit on the default branch, branch deleted.
    git(repo, "switch", "-q", default)
    git(repo, "merge", "-q", "--squash", "feature")
    git(repo, "commit", "-q", "-m", "feature work (squashed)")
    git(repo, "push", "-q", "origin", default)
    git(repo, "branch", "-q", "-D", "feature")

    done = exp(repo, "check")

    assert done.returncode == 1, done.stdout + done.stderr
    found = findings(done)
    assert len(found) == 1, found
    run_id, case, detail = found[0].split(": ", 2)
    assert (run_id, case) == (run_dir.name, "commit-not-on-default")
    assert commit in detail and f"origin/{default}" in detail and "feature" in detail


def test_check_passes_a_run_whose_branch_was_merged_with_its_commits(tmp_path):
    repo, default = with_origin(tmp_path)
    feature_commit(repo)
    run_ok(repo)
    git(repo, "switch", "-q", default)
    git(repo, "merge", "-q", "--no-ff", "-m", "merge feature", "feature")
    git(repo, "push", "-q", "origin", default)

    done = exp(repo, "check")

    assert done.returncode == 0, done.stdout + done.stderr
    assert findings(done) == []


def test_check_reports_a_commit_this_clone_does_not_have(tmp_path):
    repo, default = with_origin(tmp_path)
    run_dir, record = run_ok(repo)
    record["context"]["code_version"]["commit"] = "0123456789abcdef0123456789abcdef01234567"
    save(run_dir / "record.json", record)

    done = exp(repo, "check")

    assert done.returncode == 1, done.stdout + done.stderr
    found = findings(done)
    assert len(found) == 1, found
    assert found[0].startswith(f"{run_dir.name}: commit-not-on-default: ")
    assert "0123456789abcdef0123456789abcdef01234567" in found[0] and "unknown" in found[0]


def test_check_says_it_could_not_check_reachability_without_origin_head(tmp_path):
    repo = make_repo(tmp_path)
    run_ok(repo)

    done = exp(repo, "check")

    assert done.returncode == 0, done.stdout + done.stderr
    assert findings(done) == []
    assert "commit reachability not checked" in done.stderr


# After a squash merge, `exp landed` names the default-branch commit that holds the run's
# code; the record keeps the commit the run executed, and `exp check` passes the run.


def squash_merge(repo: Path, default: str) -> str:
    """Squash-merge `feature` into the default branch, push it, delete the branch; the new commit."""
    git(repo, "switch", "-q", default)
    git(repo, "merge", "-q", "--squash", "feature")
    git(repo, "commit", "-q", "-m", "feature work (squashed)")
    git(repo, "push", "-q", "origin", default)
    git(repo, "branch", "-q", "-D", "feature")
    return git(repo, "rev-parse", "HEAD")


def test_landed_names_the_squash_commit_and_keeps_the_executed_one(tmp_path):
    repo, default = with_origin(tmp_path)
    executed = feature_commit(repo)
    run_dir, _ = run_ok(repo)
    squashed = squash_merge(repo, default)

    done = exp(repo, "landed", run_dir.name, "--commit", squashed[:10], "--note", "PR #9")

    assert done.returncode == 0, done.stdout + done.stderr
    record = load(run_dir / "record.json")
    assert record["context"]["code_version"]["commit"] == executed
    landed = record["landed"]
    assert (landed["commit"], landed["default_ref"], landed["note"]) == (
        squashed,
        f"origin/{default}",
        "PR #9",
    )
    assert landed["at"]
    check = exp(repo, "check")
    assert check.returncode == 0, check.stdout + check.stderr
    assert findings(check) == []


def test_landed_refuses_a_commit_that_is_not_on_the_default_branch(tmp_path):
    repo, default = with_origin(tmp_path)
    feature_commit(repo)
    run_dir, _ = run_ok(repo)
    # A later commit on the same branch, never merged: it holds the code but no fresh clone has it.
    (repo / "harness_note.txt").write_text("more feature work\n", encoding="utf-8")
    git(repo, "commit", "-q", "-am", "more feature work")
    later = git(repo, "rev-parse", "HEAD")

    done = exp(repo, "landed", run_dir.name, "--commit", later)

    assert done.returncode == 2, done.stdout + done.stderr
    assert f"{later} is not an ancestor of origin/{default}" in done.stderr
    assert "landed" not in load(run_dir / "record.json")


def test_landed_refuses_a_default_commit_that_changes_none_of_the_runs_files(tmp_path):
    repo, default = with_origin(tmp_path)
    feature_commit(repo)
    run_dir, _ = run_ok(repo)
    # The default branch moves on after the fork: the squash commit's parent is the likely slip.
    git(repo, "switch", "-q", default)
    (repo / "other.txt").write_text("unrelated\n", encoding="utf-8")
    git(repo, "add", "other.txt")
    git(repo, "commit", "-q", "-m", "unrelated work")
    parent = git(repo, "rev-parse", "HEAD")
    squash_merge(repo, default)

    done = exp(repo, "landed", run_dir.name, "--commit", parent)

    assert done.returncode == 2, done.stdout + done.stderr
    assert f"{parent} changes none of the files the run's branch changed" in done.stderr
    assert "landed" not in load(run_dir / "record.json")


def test_landed_clears_a_run_whose_commit_is_gone_from_the_clone(tmp_path):
    repo, default = with_origin(tmp_path)
    executed = feature_commit(repo)
    run_dir, _ = run_ok(repo)
    squashed = squash_merge(repo, default)
    # What a fresh clone sees once the branch is deleted: the executed commit is gone.
    git(repo, "reflog", "expire", "--expire=now", "--all")
    git(repo, "gc", "-q", "--prune=now")
    assert subprocess.run(["git", "cat-file", "-e", executed], cwd=repo).returncode != 0

    done = exp(repo, "landed", run_dir.name, "--commit", squashed)

    assert done.returncode == 0, done.stdout + done.stderr
    assert f"run commit {executed} is unknown to this clone" in done.stderr
    assert load(run_dir / "record.json")["landed"]["commit"] == squashed
    check = exp(repo, "check")
    assert check.returncode == 0, check.stdout + check.stderr
    assert findings(check) == []


def test_landed_refuses_a_run_still_in_flight(tmp_path):
    repo, default = with_origin(tmp_path)
    feature_commit(repo)
    run_dir, record = run_ok(repo)
    squashed = squash_merge(repo, default)
    record["status"] = "in-flight"
    save(run_dir / "record.json", record)

    done = exp(repo, "landed", run_dir.name, "--commit", squashed)

    assert done.returncode == 2, done.stdout + done.stderr
    assert "still in flight" in done.stderr
    assert "landed" not in load(run_dir / "record.json")


def test_landed_refuses_a_run_whose_commit_is_already_on_the_default_branch(tmp_path):
    repo, _ = with_origin(tmp_path)
    run_dir, record = run_ok(repo)
    on_default = record["context"]["code_version"]["commit"]

    done = exp(repo, "landed", run_dir.name, "--commit", on_default)

    assert done.returncode == 2, done.stdout + done.stderr
    assert f"the run's commit {on_default} is already on" in done.stderr
    assert "landed" not in load(run_dir / "record.json")


def test_landed_refuses_a_commit_the_runs_commit_descends_from(tmp_path):
    repo, default = with_origin(tmp_path)
    before = git(repo, "rev-parse", "HEAD")  # on the default branch, but predates the run's code
    feature_commit(repo)
    run_dir, _ = run_ok(repo)
    squash_merge(repo, default)

    done = exp(repo, "landed", run_dir.name, "--commit", before)

    assert done.returncode == 2, done.stdout + done.stderr
    assert f"{before} is an ancestor of the run's commit" in done.stderr
    assert "landed" not in load(run_dir / "record.json")


def test_check_reports_a_run_whose_landed_commit_is_not_on_the_default_branch(tmp_path):
    repo, default = with_origin(tmp_path)
    executed = feature_commit(repo)
    run_dir, record = run_ok(repo)
    squash_merge(repo, default)
    # A record edited by hand to name the branch commit itself as where the code landed.
    record["landed"] = {
        "commit": executed,
        "default_ref": f"origin/{default}",
        "at": "x",
        "note": None,
    }
    save(run_dir / "record.json", record)

    done = exp(repo, "check")

    assert done.returncode == 1, done.stdout + done.stderr
    found = findings(done)
    assert len(found) == 1, found
    run_id, case, detail = found[0].split(": ", 2)
    assert (run_id, case) == (run_dir.name, "commit-not-on-default")
    assert f"landed commit {executed}" in detail and f"origin/{default}" in detail


def test_check_reports_a_run_whose_landed_commit_is_unknown_to_the_clone(tmp_path):
    repo, default = with_origin(tmp_path)
    feature_commit(repo)
    run_dir, record = run_ok(repo)
    squash_merge(repo, default)
    unknown = "0123456789abcdef0123456789abcdef01234567"  # no such object in the clone
    record["landed"] = {
        "commit": unknown,
        "default_ref": f"origin/{default}",
        "at": "x",
        "note": None,
    }
    save(run_dir / "record.json", record)

    done = exp(repo, "check")

    assert done.returncode == 1, done.stdout + done.stderr
    found = findings(done)
    assert len(found) == 1, found
    run_id, case, detail = found[0].split(": ", 2)
    assert (run_id, case) == (run_dir.name, "commit-not-on-default")
    assert f"landed commit {unknown}" in detail and "is unknown to this clone" in detail
