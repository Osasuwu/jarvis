"""Required checks fail when their tool had nothing to check (#2222, failure-class row 5).

ruff exits 0 on a tree with no Python files, and gitleaks passes on a commit range that holds
no commits. `.github/scripts/nonempty_input.py` reads the input set each tool is about to
check and fails on an empty one; these tests run it against real ruff output, a real git
history, and the workflows that wire it in.
"""

import importlib.util
import io
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

_root = next(p for p in Path(__file__).resolve().parents if (p / ".github" / "scripts").is_dir())
_spec = importlib.util.spec_from_file_location(
    "nonempty_input", _root / ".github" / "scripts" / "nonempty_input.py"
)
ni = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ni)

WORKFLOWS = _root / ".github" / "workflows"
SCRIPT = "python -I .github/scripts/nonempty_input.py"


def _run(monkeypatch, argv, stdin=""):
    monkeypatch.setattr(sys, "stdin", io.StringIO(stdin))
    return ni.main(argv)


# --- ruff check: the file listing -----------------------------------------


def test_ruff_files_fails_on_an_empty_listing(monkeypatch, capsys):
    assert _run(monkeypatch, ["ruff-files"], "") == 1
    assert capsys.readouterr().err == (
        "::error::ruff check found no Python files to check; an empty input is not a pass\n"
    )


def test_ruff_files_passes_a_listing_and_prints_its_count(monkeypatch, capsys):
    assert _run(monkeypatch, ["ruff-files"], "/w/a.py\n/w/pkg/b.py\n\n") == 0
    assert capsys.readouterr().out == "ruff check: 2 files\n"


# --- ruff format --check: the summary line --------------------------------


@pytest.mark.parametrize(
    ("output", "code"),
    [
        ("130 files already formatted\n", 0),
        ("1 file already formatted\n", 0),
        (
            "unformatted: File would be reformatted\n --> b.py:1:2\n\n"
            "1 file would be reformatted, 1 file already formatted\n",
            0,
        ),
        ("2 files would be reformatted\n", 0),
        ("", 1),
        ("0 files already formatted\n", 1),
        ("All done\n", 1),
    ],
    ids=["many", "one", "mixed", "all-unformatted", "empty", "zero", "unknown-summary"],
)
def test_ruff_format_reads_the_file_count_from_the_summary(monkeypatch, capsys, output, code):
    assert _run(monkeypatch, ["ruff-format"], output) == code
    captured = capsys.readouterr()
    assert captured.out == output  # ruff's own report still reaches the log
    if code:
        assert captured.err == (
            "::error::ruff format --check reported no files; an empty input is not a pass\n"
        )


# --- against the locked ruff itself ---------------------------------------


def _ruff(*args, cwd):
    return subprocess.run(
        [sys.executable, "-m", "ruff", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def test_real_ruff_on_an_empty_tree_exits_zero_and_the_guard_fails_it(monkeypatch, tmp_path):
    """The defect itself: ruff passes on no files. The guard turns both runs red."""
    listing = _ruff("check", "--show-files", ".", cwd=tmp_path)
    fmt = _ruff("format", "--check", ".", cwd=tmp_path)
    assert (listing.returncode, fmt.returncode) == (0, 0)
    assert _run(monkeypatch, ["ruff-files"], listing.stdout) == 1
    assert _run(monkeypatch, ["ruff-format"], fmt.stdout) == 1


def test_real_ruff_on_one_file_passes_the_guard(monkeypatch, tmp_path):
    """ruff's summary wording is the contract `ruff-format` parses; a ruff bump that
    changes it turns this red before the CI job does."""
    (tmp_path / "a.py").write_text("x = 1\n", "utf-8")
    listing = _ruff("check", "--show-files", ".", cwd=tmp_path)
    fmt = _ruff("format", "--check", ".", cwd=tmp_path)
    assert (listing.returncode, fmt.returncode) == (0, 0)
    assert _run(monkeypatch, ["ruff-files"], listing.stdout) == 0
    assert _run(monkeypatch, ["ruff-format"], fmt.stdout) == 0


# --- gitleaks: the PR's commit range --------------------------------------


def _git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


def _commit(cwd, name):
    (cwd / name).write_text(name, "utf-8")
    _git(cwd, "add", name)
    _git(
        cwd,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-q",
        "-m",
        name,
    )
    return _git(cwd, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    _git(tmp_path, "init", "-q", "-b", "main")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_git_range_passes_a_pr_with_a_commit(repo, monkeypatch, capsys):
    base = _commit(repo, "base")
    head = _commit(repo, "change")
    assert _run(monkeypatch, ["git-range", base, head]) == 0
    assert capsys.readouterr().out == "gitleaks: 1 commit to scan\n"


def test_git_range_fails_when_head_is_base(repo, monkeypatch, capsys):
    base = _commit(repo, "base")
    assert _run(monkeypatch, ["git-range", base, base]) == 1
    assert capsys.readouterr().err == (
        f"::error::no non-merge commit in {base}..{base} for gitleaks to scan; "
        "an empty input is not a pass\n"
    )


def test_git_range_counts_the_commits_behind_a_merge(repo, monkeypatch, capsys):
    """The PR scan reads `--no-merges BASE..HEAD` (#2253): a PR whose only commit is a
    merge brings in the merged side's commits, and the guard counts them."""
    base = _commit(repo, "base")
    _git(repo, "switch", "-q", "-c", "side")
    _commit(repo, "side-change")
    _git(repo, "switch", "-q", "-c", "pr", base)
    _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "merge",
        "-q",
        "--no-ff",
        "-m",
        "merge side",
        "side",
    )
    head = _git(repo, "rev-parse", "HEAD")
    assert _run(monkeypatch, ["git-range", base, head]) == 0
    assert capsys.readouterr().out == "gitleaks: 1 commit to scan\n"


def test_git_range_fails_a_pr_made_only_of_a_merge_of_base_commits(repo, monkeypatch):
    """A merge whose parents are both already in the base brings no commit to scan."""
    _commit(repo, "first")
    base = _commit(repo, "base")
    head = _git(
        repo,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
        "commit-tree",
        f"{base}^{{tree}}",
        "-p",
        base,
        "-p",
        f"{base}~1",
        "-m",
        "merge",
    )
    assert _run(monkeypatch, ["git-range", base, head]) == 1


def test_git_range_fails_closed_on_an_unknown_commit(repo, monkeypatch, capsys):
    base = _commit(repo, "base")
    missing = "0" * 40
    assert _run(monkeypatch, ["git-range", base, missing]) == 1
    assert capsys.readouterr().err.startswith(f"::error::git rev-list {base}..{missing} failed")


# --- the wiring: each required job runs the guard before its tool --------


def _steps(workflow, job):
    doc = yaml.safe_load((WORKFLOWS / workflow).read_text("utf-8"))
    return doc["jobs"][job]["steps"]


def _lines(step):
    return [line.strip() for line in step["run"].strip().splitlines()]


def test_ruff_job_guards_both_runs_on_their_file_sets():
    steps = {s.get("name"): s for s in _steps("ruff.yml", "ruff")}
    assert _lines(steps["ruff check"]) == [
        "set -euo pipefail",
        f"uv run --no-sync ruff check --show-files . | {SCRIPT} ruff-files",
        "uv run --no-sync ruff check .",
    ]
    assert _lines(steps["ruff format --check"]) == [
        "set -euo pipefail",
        f"uv run --no-sync ruff format --check . | {SCRIPT} ruff-format",
    ]


def test_gitleaks_job_checks_the_pr_range_before_the_scan():
    """On a PR the job scans with its own gitleaks run, after the guard, and gitleaks-action
    (whose PR range stops at the 30th commit and skips second parents, #2253) scans pushes
    only."""
    steps = _steps("gitleaks.yml", "gitleaks")
    names = [s.get("name") for s in steps]
    scan = names.index("Scan the PR's commits with gitleaks")
    assert steps[scan]["if"] == "github.event_name == 'pull_request'"
    action = [i for i, s in enumerate(steps) if s.get("uses", "").startswith("gitleaks/")]
    assert len(action) == 1
    assert steps[action[0]]["if"] == "github.event_name == 'push'"
    guard = [i for i, s in enumerate(steps) if "nonempty_input.py" in s.get("run", "")]
    assert guard == [scan - 1]
    step = steps[guard[0]]
    assert step["if"] == "github.event_name == 'pull_request'"
    # The guard counts the range the scan reads: same env, same base (the fetched base tip).
    assert (
        step["env"]
        == steps[scan]["env"]
        == {
            "BASE_REF": "${{ github.event.pull_request.base.ref }}",
            "HEAD_SHA": "${{ github.event.pull_request.head.sha }}",
        }
    )
    # The job sets up no Python of its own: the runner image's python3 runs the stdlib script.
    assert _lines(step) == [
        "set -euo pipefail",
        "python3 -I .github/scripts/nonempty_input.py git-range"
        ' "refs/remotes/origin/$BASE_REF" "$HEAD_SHA"',
    ]
