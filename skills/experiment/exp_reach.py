"""Whether a run's commit is on the default branch, so a fresh clone can check it out.

In a repo that merges with `--squash`, a run made on a feature branch names a branch commit, and
once the branch is merged and deleted no fresh clone of the default branch has that commit. The
run's evidence then points at code nobody can recover.

Two halves:

- `commit_reach` (called by `exp run`): the record's `context.commit_reach`, written at run start,
  says whether the commit is already an ancestor of the default branch. `on_default: false` is the
  record saying a fresh clone may not be able to check the commit out.
- `finding` (called by `exp check`): the case `commit-not-on-default`, computed when the check
  runs, so a branch later merged with its commits kept passes and a squash-merged one is reported.

A squash-merged run is cleared with `exp landed` (`landed`): the record's top-level `landed`
names a default-branch commit holding the run's code (the squash commit, the branch's final state,
which can differ from what the run executed), and `context.code_version.commit` keeps the executed
commit as provenance. `finding` passes a run whose landed commit is on the default branch.

The default branch is the local `origin/HEAD` (`git remote set-head origin --auto` sets it); no
fetch is made, so a stale `origin/HEAD` errs toward reporting. A repo without one is not checked,
and `exp check` says so.
"""

from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

import exp_record as rec

CASE = "commit-not-on-default"
SKIPPED = (
    "commit reachability not checked: no origin/HEAD (set it: git remote set-head origin --auto)"
)


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8"
    )


@lru_cache(maxsize=None)
def default_ref(root: Path) -> str | None:
    """`origin/<default>` from the local `origin/HEAD`, or None when the repo has none."""
    done = _git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    return (done.stdout.strip() or None) if done.returncode == 0 else None


@lru_cache(maxsize=None)
def ancestry(root: Path, commit: str, ref: str) -> bool | None:
    """True: `commit` is an ancestor of `ref`; False: it is not; None: this clone lacks the commit."""
    if _git(root, "cat-file", "-e", f"{commit}^{{commit}}").returncode != 0:
        return None
    return _git(root, "merge-base", "--is-ancestor", commit, ref).returncode == 0


def branch(root: Path) -> str | None:
    """The checked-out branch, or None on a detached HEAD."""
    done = _git(root, "symbolic-ref", "--short", "-q", "HEAD")
    return (done.stdout.strip() or None) if done.returncode == 0 else None


def commit_reach(root: Path, commit: str) -> dict:
    """The record's `context.commit_reach`: {default_ref, on_default, branch}; null where unknown."""
    ref = default_ref(root)
    return {
        "default_ref": ref,
        "on_default": ancestry(root, commit, ref) if ref else None,
        "branch": branch(root),
    }


def finding(root: Path, record: dict) -> str | None:
    """The detail of a `commit-not-on-default` finding for this record, or None when it has none.

    A run whose own commit is off the default branch passes when its `landed.commit` is on it.
    None also when the record names no commit (`missing-context-field` reports that) or the repo has
    no `origin/HEAD` (`skip_note`)."""
    ref = default_ref(root)
    commit = ((record.get("context") or {}).get("code_version") or {}).get("commit")
    if not ref or not isinstance(commit, str) or not commit:
        return None
    reach = ancestry(root, commit, ref)
    if reach:
        return None
    landed = (record.get("landed") or {}).get("commit")
    if isinstance(landed, str) and landed:
        landed_reach = ancestry(root, landed, ref)
        if landed_reach:
            return None
        why = "is unknown to this clone" if landed_reach is None else f"is not an ancestor of {ref}"
        return f"landed commit {landed} (named for run commit {commit}) {why}"
    ran_on = ((record.get("context") or {}).get("commit_reach") or {}).get("branch")
    where = f" (ran on branch {ran_on})" if ran_on else ""
    if reach is None:
        return f"commit {commit}{where} is unknown to this clone, so it cannot be checked out here"
    return (
        f"commit {commit}{where} is not an ancestor of {ref}: "
        "after a squash merge a fresh clone cannot check it out (exp landed names the commit it landed in)"
    )


def _paths(root: Path, *revs: str) -> set[str]:
    done = _git(root, "diff", "--name-only", "--no-renames", *revs)
    return set(done.stdout.splitlines()) if done.returncode == 0 else set()


def landed(
    root: Path, record: dict, commit: str, note: str | None, at: str
) -> tuple[dict, str | None]:
    """The record's `landed` entry, and a warning or None.

    `commit` is a default-branch commit holding the run's code. After a squash merge the commit the
    run executed (`context.code_version.commit`, kept as provenance) is on no fresh clone; the squash
    commit holds the branch's final state, which can differ from what the run executed. Raises
    ValueError when `commit` cannot serve: no `origin/HEAD`, not a commit here, not on the default
    branch, an ancestor of the run's commit, or a commit that changes none of the files the run's
    branch changed up to the run (the squash commit's parent is the likely slip). The last two need
    the run's commit in this clone; without it they are skipped, and the warning says so."""
    ref = default_ref(root)
    if not ref:
        raise ValueError(SKIPPED)
    done = _git(root, "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}")
    if done.returncode != 0:
        raise ValueError(f"{commit} is not a commit in this clone")
    full = done.stdout.strip()
    run_commit = ((record.get("context") or {}).get("code_version") or {}).get("commit")
    run_reach = (
        ancestry(root, run_commit, ref) if isinstance(run_commit, str) and run_commit else None
    )
    if run_reach:
        raise ValueError(f"the run's commit {run_commit} is already on {ref}: nothing to name")
    if not ancestry(root, full, ref):
        raise ValueError(
            f"{full} is not an ancestor of {ref}, so it does not clear commit-not-on-default"
        )
    warning = None
    if run_reach is None:
        warning = (
            f"run commit {run_commit} is unknown to this clone, so whether {full} holds its code "
            "is not checked"
        )
    else:
        if full != run_commit and ancestry(root, full, run_commit):
            raise ValueError(
                f"{full} is an ancestor of the run's commit {run_commit}: it predates the run's code"
            )
        fork = _git(root, "merge-base", run_commit, ref).stdout.strip()
        branch_paths = _paths(root, fork, run_commit) if fork else set()
        if branch_paths and not branch_paths & _paths(root, f"{full}^!"):
            raise ValueError(
                f"{full} changes none of the files the run's branch changed before the run "
                f"({len(branch_paths)} since {fork[:12]}): it does not hold the run's code"
            )
    return {"commit": full, "default_ref": ref, "at": at, "note": note}, warning


def cmd_landed(args) -> int:
    """`exp landed RUN_ID --commit SHA [--note TEXT]`: write the run's `landed` entry."""
    settings = rec.load_settings(rec.repo_root(Path.cwd()))
    record = rec.load_run(settings, args.run_id)
    if record["status"] == "in-flight":
        # The wrapper saves its own copy of the record when the run ends, which would erase the entry.
        raise rec.ExpError(
            f"run {args.run_id} is still in flight: name where it landed once it has ended"
        )
    try:
        record["landed"], warning = landed(settings.root, record, args.commit, args.note, rec.now())
    except ValueError as exc:
        raise rec.ExpError(f"refused: {exc}") from None
    if warning:
        rec.stderr_print(f"exp landed: warning: {warning}")
    rec.save(record, settings)
    print(
        f"exp landed: {args.run_id} landed in {record['landed']['commit']} on {record['landed']['default_ref']}"
    )
    return 0


def skip_note(root: Path) -> str | None:
    """What `exp check` says when it cannot check reachability, or None when it can."""
    return None if default_ref(root) else SKIPPED
