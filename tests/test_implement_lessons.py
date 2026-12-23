"""`/implement` step 2's lesson recall: `skills/implement/lessons.py recall`.

A lesson is journalled by issue and PR number, never by file, so the recall joins through git:
the files to touch -> the commits that touched them -> the `#N` refs in their subjects -> the
journal entries naming those refs. The audit of 2026-12-14 found the journal's lessons were
written and never read back before the next change to the same files.
Each test runs the real script against a
throwaway git repo and journal.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "implement" / "lessons.py"
REPO = "o/r"

LESSON_RENAMED = "- 2026-12-01 — outcome success — o/r#10 — https://github.com/o/r/pull/11 — lesson A: guard reads the whole tail"
LESSON_OTHER_FILE = "- 2026-12-02 — outcome success — o/r#20 — PR #21 — lesson B: unrelated file"
OTHER_REPO_LINE = "- 2026-12-03 — decided in Other/repo#41 that labels go — about another repo's 41"
DECISION_LINE = "- 2026-12-04 — claim o/r#41 (move guard docs): keep the old name readable"
ARCHIVED_LESSON = (
    "- 2026-11-01 — outcome failure — o/r#30 — lesson C: a split journal has two halves"
)
# Outcome lines often name the PR by URL alone, and a journal writes this repo's short name too.
URL_ONLY = (
    "- 2026-12-06 — outcome success — https://github.com/o/r/pull/51 — lesson D: named by URL alone"
)
SHORT_NAME = "- 2026-12-07 — outcome partial — r#50 — lesson E: the short form of this repo's name"
OTHER_URL = "- 2026-12-08 — decided at https://github.com/Other/repo/pull/51 — another repo's 51"
OTHER_SHORT = "- 2026-12-09 — see repo#50 — another repo's short name"


def run(args: list[str], cwd: Path, **extra: str) -> subprocess.CompletedProcess:
    env = {
        **os.environ,
        **extra,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.com",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", env=env)


def git(cwd: Path, *args: str) -> None:
    proc = run(["git", *args], cwd)
    assert proc.returncode == 0, proc.stderr


def commit(cwd: Path, msg: str) -> None:
    git(cwd, "add", "-A")
    git(cwd, "commit", "-q", "-m", msg)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    (r / "hooks").mkdir(parents=True)
    git(r, "init", "-q", "-b", "main")
    (r / "hooks" / "guard.py").write_text("v1\n")
    commit(r, "feat(guard): add the guard (#10) (#11)")
    (r / "other.py").write_text("x\n")
    commit(r, "fix(other): something else (#20) (#21)")
    git(r, "mv", "hooks/guard.py", "hooks/guard2.py")
    commit(r, "refactor(guard): rename it (#30)")
    (r / "hooks" / "guard2.py").write_text("v2\n")
    commit(r, "docs(guard): follow Other/repo#40 (#41)")
    (r / "hooks" / "guard2.py").write_text("v3\n")
    commit(r, "fix(guard): read the whole tail (o/r#50) (#51)")
    return r


@pytest.fixture
def journal(tmp_path: Path) -> Path:
    mem = tmp_path / "memory"
    mem.mkdir()
    (mem / "decisions.md").write_text(
        "\n".join(
            [
                "# Decisions",
                LESSON_RENAMED,
                LESSON_OTHER_FILE,
                OTHER_REPO_LINE,
                DECISION_LINE,
                URL_ONLY,
                SHORT_NAME,
                OTHER_URL,
                OTHER_SHORT,
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (mem / "decisions-archive.md").write_text(ARCHIVED_LESSON + "\n", encoding="utf-8")
    return mem / "decisions.md"


def recall(cwd: Path, journal: Path, *files: str, **env: str) -> subprocess.CompletedProcess:
    return run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(SCRIPT),
            "recall",
            "--repo",
            REPO,
            "--journal",
            str(journal),
            *files,
        ],
        cwd,
        **env,
    )


def shown(out: str) -> list[str]:
    """The journal text of each recalled entry, in printed order."""
    return [line.split("] ", 1)[1] for line in out.splitlines() if line.startswith("- [")]


def test_recall_returns_the_lessons_of_the_files_history_and_nothing_else(repo, journal):
    proc = recall(repo, journal, "hooks/guard2.py")
    assert proc.returncode == 0, proc.stderr
    # The short-name and URL-only lessons of the last commit, the renamed file's lesson (commit
    # before the rename), the archived one (the rename's own ref), and the claim line naming #41:
    # outcomes first, newest first, then decisions.
    assert shown(proc.stdout) == [
        SHORT_NAME[2:],
        URL_ONLY[2:],
        LESSON_RENAMED[2:],
        ARCHIVED_LESSON[2:],
        DECISION_LINE[2:],
    ]
    # `o/r#50` in a subject is this repo's ref; `Other/repo#40` is not.
    assert proc.stdout.splitlines()[1] == "refs: #51 #50 #41 #30 #11 #10"


def test_a_ref_into_another_repo_is_not_this_repos_number(repo, journal):
    # #41 is this repo's PR on the guard; `Other/repo#41` and `Other/repo#40` are someone else's.
    out = shown(recall(repo, journal, "hooks/guard2.py").stdout)
    for line in (OTHER_REPO_LINE, OTHER_URL, OTHER_SHORT):
        assert line[2:] not in out


def test_a_file_with_no_lesson_recalls_none_of_the_others(repo, journal):
    (repo / "new.py").write_text("n\n")
    commit(repo, "feat(new): a file nobody journalled (#99)")
    proc = recall(repo, journal, "new.py")
    assert proc.returncode == 0, proc.stderr
    assert shown(proc.stdout) == []
    assert (
        proc.stdout.splitlines()[0]
        == "recalled: 0 entries naming 1 refs from 1 commits over 1 files"
    )


def test_a_shallow_clone_is_refused_not_read_as_no_lessons(repo, journal, tmp_path):
    shallow = tmp_path / "shallow"
    proc = run(["git", "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow)], tmp_path)
    assert proc.returncode == 0, proc.stderr
    proc = recall(shallow, journal, "hooks/guard2.py")
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "shallow clone" in proc.stderr and "--unshallow" in proc.stderr


def test_a_missing_journal_is_refused(repo, tmp_path):
    proc = recall(repo, tmp_path / "nowhere" / "decisions.md", "hooks/guard2.py")
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "journal not found" in proc.stderr


def test_a_repo_journal_directory_gives_one_entry_per_decision_file(repo, tmp_path):
    decisions = tmp_path / "docs" / "decisions"
    decisions.mkdir(parents=True)
    (decisions / "README.md").write_text("Format: name #11 in the body.\n")
    (decisions / "2026-12-05-guard.md").write_text(
        "# Guard tail\nChosen in #11: read the whole tail.\n"
    )
    (decisions / "2026-12-06-other.md").write_text("# Other\nChosen in #21.\n")
    proc = recall(repo, decisions, "hooks/guard2.py")
    assert proc.returncode == 0, proc.stderr
    assert shown(proc.stdout) == ["# Guard tail Chosen in #11: read the whole tail."]
    assert "[2026-12-05 decision #11]" in proc.stdout


def test_paths_are_read_from_where_the_shell_stands(repo, journal):
    top = recall(repo, journal, "hooks/guard2.py")
    sub = recall(repo / "hooks", journal, "guard2.py")
    assert sub.returncode == 0, sub.stderr
    assert sub.stdout == top.stdout
    assert shown(sub.stdout) != []


def test_a_path_with_no_history_and_no_file_is_named_on_stderr(repo, journal):
    proc = recall(repo, journal, "hooks/gaurd2.py")
    assert proc.returncode == 0
    assert "hooks/gaurd2.py: no commit and not in the tree" in proc.stderr


def test_outside_a_git_work_tree_the_recall_is_refused(journal, tmp_path):
    bare = tmp_path / "plain"
    bare.mkdir()
    proc = recall(bare, journal, "x.py", GIT_CEILING_DIRECTORIES=str(tmp_path))
    assert proc.returncode == 2
    assert proc.stdout == ""
    assert "rev-parse" in proc.stderr


def test_limit_shows_the_first_entries_and_counts_the_rest(repo, journal):
    proc = run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(SCRIPT),
            "recall",
            "--repo",
            REPO,
            "--journal",
            str(journal),
            "--limit",
            "2",
            "hooks/guard2.py",
        ],
        repo,
    )
    assert shown(proc.stdout) == [SHORT_NAME[2:], URL_ONLY[2:]]
    assert proc.stdout.splitlines()[-1] == "… 3 older entries not shown (raise --limit to see them)"


def test_a_long_entry_keeps_its_closing_lesson(repo, tmp_path):
    mem = tmp_path / "long"
    mem.mkdir()
    head = "2026-12-10 — outcome success — o/r#10 — "
    (mem / "decisions.md").write_text(
        f"- {head}{'detail ' * 120}— lesson F: the tail survives\n", encoding="utf-8"
    )
    [text] = shown(recall(repo, mem / "decisions.md", "hooks/guard2.py").stdout)
    assert text.startswith(head)
    assert text.endswith("— lesson F: the tail survives")
    assert len(text) < 620


def test_an_archive_named_beside_its_journal_is_read_once(repo, journal):
    proc = run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(SCRIPT),
            "recall",
            "--repo",
            REPO,
            "--journal",
            str(journal),
            "--journal",
            str(journal.with_name("decisions-archive.md")),
            "hooks/guard2.py",
        ],
        repo,
    )
    assert shown(proc.stdout).count(ARCHIVED_LESSON[2:]) == 1
