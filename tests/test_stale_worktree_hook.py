"""SessionStart hook warning that the checkout lags origin's default branch.

Runs the real `hooks/stale-worktree-check.py` as a subprocess against real tmp git repositories: a
bare origin, a writer clone that moves it, and the checkout under test. Payload shape:
code.claude.com/docs/en/hooks.md. The git environment is scrubbed, so no developer config or a
surrounding git hook's `GIT_DIR` reaches the repositories.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "hooks" / "stale-worktree-check.py"
HOOKS = REPO_ROOT / "hooks" / "hooks.json"
BASH = shutil.which("bash")
SOURCES = ("startup", "resume", "clear", "compact", "fork")


def clean_env(home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    return {
        **env,
        "HOME": str(home),
        "USERPROFILE": str(home),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "PYTHONUTF8": "1",
    }


class Repos:
    """A bare origin with a writer clone and a checkout, both on `branch`."""

    def __init__(self, root: Path, branch: str = "master"):
        self.root = root
        self.branch = branch
        self.home = root / "home"
        self.home.mkdir()
        self.origin = root / "origin.git"
        self.writer = root / "writer"
        self.checkout = root / "checkout"
        self.git(root, "init", "-q", "--bare", "-b", branch, str(self.origin))
        self.git(root, "init", "-q", "-b", branch, str(self.writer))
        self.git(self.writer, "remote", "add", "origin", str(self.origin))
        self.commit(self.writer, "AGENTS.md", "rules v1\n")
        self.commit(self.writer, "sub/code.py", "v1\n")
        self.git(self.writer, "push", "-q", "origin", branch)
        self.git(root, "clone", "-q", str(self.origin), str(self.checkout))

    def git(self, cwd: Path, *args: str) -> str:
        identity = ("-c", "user.name=t", "-c", "user.email=t@t")
        result = subprocess.run(
            ["git", *identity, *args],
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
            env=clean_env(self.home),
        )
        return result.stdout.strip()

    def commit(self, repo: Path, name: str, content: str) -> None:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        self.git(repo, "add", name)
        self.git(repo, "commit", "-q", "-m", f"change {name}")

    def advance_origin(self, name: str, content: str = "next\n") -> None:
        self.commit(self.writer, name, content)
        self.git(self.writer, "push", "-q", "origin", self.branch)

    def run_hook(self, cwd: Path | None = None) -> subprocess.CompletedProcess:
        return run_script(self.home, payload(cwd or self.checkout))


def payload(cwd, source: str = "startup") -> bytes:
    return json.dumps(
        {
            "session_id": "sess-1",
            "transcript_path": "/x/t.jsonl",
            "cwd": str(cwd),
            "hook_event_name": "SessionStart",
            "source": source,
        }
    ).encode()


def run_script(home: Path, stdin: bytes) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=stdin,
        capture_output=True,
        env=clean_env(home),
        timeout=30,
    )


def context(result: subprocess.CompletedProcess) -> str:
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout.decode())
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    return out["hookSpecificOutput"]["additionalContext"]


def assert_silent(result: subprocess.CompletedProcess) -> None:
    assert result.returncode == 0, result.stderr
    assert result.stdout == b""


@pytest.fixture
def repos(tmp_path):
    return Repos(tmp_path)


@pytest.mark.parametrize("rules_file", ["AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md"])
def test_rules_changed_upstream_names_the_file_and_how_to_read_it(repos, rules_file):
    repos.advance_origin(rules_file)

    text = context(repos.run_hook())

    assert "1 commit(s) behind origin/master" in text
    assert f"git show origin/master:{rules_file}" in text


def test_lag_is_counted_from_a_fresh_fetch(repos):
    repos.advance_origin("AGENTS.md")
    assert repos.git(repos.checkout, "rev-list", "--count", "HEAD..origin/master") == "0"

    assert "1 commit(s) behind" in context(repos.run_hook())


@pytest.mark.parametrize("changed", ["sub/code.py", "docs/AGENTS.md"])
def test_lag_without_a_rules_change_makes_no_claim_about_rules(repos, changed):
    repos.advance_origin(changed, "one\n")
    repos.advance_origin(changed, "two\n")

    text = context(repos.run_hook())

    assert "2 commit(s) behind origin/master" in text
    assert "AGENTS.md" not in text
    assert "CLAUDE.md" not in text


def test_up_to_date_checkout_is_silent(repos):
    assert_silent(repos.run_hook())


def test_branch_ahead_of_origin_is_silent(repos):
    repos.git(repos.checkout, "checkout", "-q", "-b", "feature")
    repos.commit(repos.checkout, "AGENTS.md", "rules on the branch\n")

    assert_silent(repos.run_hook())


def test_rules_edited_only_on_this_branch_are_not_called_stale(repos):
    repos.git(repos.checkout, "checkout", "-q", "-b", "feature")
    repos.commit(repos.checkout, "AGENTS.md", "rules on the branch\n")
    repos.advance_origin("sub/code.py")

    text = context(repos.run_hook())

    assert "1 commit(s) behind origin/master" in text
    assert "AGENTS.md" not in text


def test_rules_at_the_top_are_found_from_a_subdirectory(repos):
    repos.advance_origin("AGENTS.md")

    text = context(repos.run_hook(repos.checkout / "sub"))

    assert "git show origin/master:AGENTS.md" in text


def test_failed_fetch_reports_the_known_lag_and_says_so(repos):
    repos.advance_origin("AGENTS.md")
    repos.git(repos.checkout, "fetch", "-q", "origin")
    repos.git(repos.checkout, "remote", "set-url", "origin", str(repos.root / "gone.git"))

    text = context(repos.run_hook())

    assert "1 commit(s) behind origin/master" in text
    assert "last successful fetch" in text


def test_successful_fetch_does_not_claim_a_failure(repos):
    repos.advance_origin("AGENTS.md")

    assert "last successful fetch" not in context(repos.run_hook())


def test_failed_fetch_without_known_lag_is_silent(repos):
    repos.git(repos.checkout, "remote", "set-url", "origin", str(repos.root / "gone.git"))

    assert_silent(repos.run_hook())


def test_default_branch_comes_from_origin_head(tmp_path):
    repos = Repos(tmp_path, branch="trunk")
    repos.advance_origin("AGENTS.md")

    assert "git show origin/trunk:AGENTS.md" in context(repos.run_hook())


@pytest.mark.parametrize("branch", ["master", "main"])
def test_missing_origin_head_falls_back_to_the_usual_names(tmp_path, branch):
    repos = Repos(tmp_path, branch=branch)
    repos.git(repos.checkout, "remote", "set-head", "origin", "--delete")
    repos.advance_origin("AGENTS.md")

    assert f"git show origin/{branch}:AGENTS.md" in context(repos.run_hook())


def test_not_a_git_directory_is_silent(tmp_path):
    assert_silent(run_script(tmp_path, payload(tmp_path)))


def test_missing_directory_is_silent(tmp_path):
    assert_silent(run_script(tmp_path, payload(tmp_path / "gone")))


@pytest.mark.parametrize(
    "stdin",
    [
        b"",
        b"not json",
        b"[1, 2]",
        b'"a string"',
        b'{"source": "startup"}',
        b'{"cwd": 7}',
        b"\xff\xfe\x00",
    ],
    ids=["empty", "garbage", "list", "string", "no-cwd", "bad-cwd", "binary"],
)
def test_malformed_payload_is_silent(tmp_path, stdin):
    assert_silent(run_script(tmp_path, stdin))


@pytest.mark.parametrize("stdin", [b'{"source": "startup"}', b'{"cwd": ""}'], ids=["none", "empty"])
def test_payload_without_cwd_does_not_inspect_the_process_directory(repos, stdin):
    repos.advance_origin("AGENTS.md")

    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=stdin,
        capture_output=True,
        cwd=repos.checkout,
        env=clean_env(repos.home),
        timeout=30,
    )

    assert_silent(result)


@pytest.mark.parametrize("source", SOURCES)
def test_registered_for_every_session_source(source):
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    ours = [
        h
        for entry in entries
        if re.fullmatch(entry.get("matcher", ".*"), source)
        for h in entry["hooks"]
        if "stale-worktree-check.py" in h["command"]
    ]
    assert len(ours) == 1
    assert "${CLAUDE_PLUGIN_ROOT}/hooks/stale-worktree-check.py" in ours[0]["command"]


@pytest.mark.skipif(BASH is None, reason="hook commands run under bash")
def test_registered_command_delivers_the_warning(repos):
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    command = next(
        h["command"]
        for entry in entries
        for h in entry["hooks"]
        if "stale-worktree-check.py" in h["command"]
    )
    repos.advance_origin("AGENTS.md")

    result = subprocess.run(
        [BASH, "-c", command],
        input=payload(repos.checkout, source="compact"),
        capture_output=True,
        env={**clean_env(repos.home), "CLAUDE_PLUGIN_ROOT": REPO_ROOT.as_posix()},
        timeout=30,
    )

    assert "git show origin/master:AGENTS.md" in context(result)


def test_a_count_git_cannot_give_is_said_not_read_as_zero(repos):
    repos.git(repos.checkout, "checkout", "-q", "--orphan", "fresh")  # HEAD names no commit yet
    assert context(repos.run_hook()) == (
        "Could not count how far this checkout is behind origin/master: code and docs read here may be out of date."
    )


def test_a_rules_diff_git_cannot_give_is_said(repos):
    repos.git(repos.checkout, "checkout", "-q", "--orphan", "fresh")
    repos.commit(repos.checkout, "a.py", "1\n")  # no merge base with origin/master
    text = context(repos.run_hook())
    assert "2 commit(s) behind origin/master" in text
    assert (
        "Whether its rules files (AGENTS.md, CLAUDE.md, .claude/CLAUDE.md) changed there could not be read."
        in text
    )
