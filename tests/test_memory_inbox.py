"""Cloud inbox for the shared journals: append where the session can, fold on the default branch.

Runs `hooks/memory_inbox.py` as the CLI a session and CI run, against throwaway git repos: a fake
checkout of the config repo the test's operator.json names for the cloud path, a fake store for the
device path, and a repo with a default branch and another for the fold.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "hooks" / "memory_inbox.py"
GUARD = REPO_ROOT / "hooks" / "unattended-guard.py"  # only where the plugin has it
CONFIG = "https://github.com/Octo-Org/my-config"
# This repo's own rules where it holds a memory store itself, so a rule dropped there turns these red.
UNIONS = (
    (REPO_ROOT / ".gitattributes").read_text(encoding="utf-8")
    if (REPO_ROOT / "memory").is_dir()
    else (
        "memory/**/decisions.md merge=union\nmemory/**/decisions-archive.md merge=union\n"
        "memory/gaps.md merge=union\nmemory/unattended-denies.md merge=union\n"
    )
)

GOOD_DECISION = (
    "- 2026-12-15 — use the inbox · why: cloud cannot push master · counter: agent, at journaling "
    "— none raised · rejected: PR body only (nothing folds it) · predicts: none (infra) · "
    "reversible · confidence 0.7 · session abcd1234"
)
BARE_COUNTER = GOOD_DECISION.replace(
    "counter: agent, at journaling — none raised", "counter: none raised"
)
CLAIM = "- 2026-12-15 — claim: cloud probe — the issue's contract — octo-org/my-config#402"
GAP = "- gap · 2026-12-15 · session · abc-123 · cloud · octo-org/my-config · cloud-memory-write · no store in the cloud"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@t",
        },
    ).stdout


def config_repo(path: Path, branch: str = "master") -> Path:
    """A work tree that reads as a checkout of the config repo: its origin, `.gitattributes`, `memory/`."""
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", branch)
    git(path, "remote", "add", "origin", CONFIG)
    (path / ".gitattributes").write_text(UNIONS, encoding="utf-8")
    (path / "memory" / "octo-org" / "my-config").mkdir(parents=True)
    (path / "memory" / "octo-org" / "my-config" / "decisions.md").write_text(
        "- old line\n", encoding="utf-8"
    )
    git(path, "add", "-A")
    git(path, "commit", "-qm", "init")
    return path


def name_config_repo(home: Path) -> None:
    (home / ".claude").mkdir(parents=True, exist_ok=True)
    (home / ".claude" / "operator.json").write_text(
        '{"config_repo": "Octo-Org/my-config"}', encoding="utf-8"
    )


def run(
    args: list[str], tmp: Path, *, stdin: str = "", env: dict | None = None, cwd: Path | None = None
):
    base = {
        k: v
        for k, v in os.environ.items()
        if k
        not in (
            "JARVIS_MEMORY_STORE",
            "MY_CONFIG_CHECKOUT",
            "CLAUDE_CODE_REMOTE",
            "CLAUDE_PROJECT_DIR",
        )
    }
    home = tmp / "home"
    name_config_repo(home)
    base.update(
        HOME=str(home),
        USERPROFILE=str(home),
        CLAUDE_PROJECT_DIR=str(cwd or home),
        CLAUDE_CODE_SESSION_ID="sess-9",
        JARVIS_MEMORY_STORE=str(tmp / "no-store"),
        PYTHONUTF8="1",
    )
    base.update(env or {})
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input=stdin,
        capture_output=True,
        text=True,
        env=base,
        cwd=str(cwd or home),
        timeout=60,
    )


# --- append ----------------------------------------------------------------------------------------


def test_cloud_append_queues_target_and_entry_in_the_checkout_inbox(tmp_path):
    checkout = config_repo(tmp_path / "work" / "my-config")
    project = tmp_path / "work" / "other-repo"
    project.mkdir()
    r = run(
        ["append", "octo-org/my-config/decisions.md"],
        tmp_path,
        stdin=CLAIM + "\n",
        env={"CLAUDE_CODE_REMOTE": "true"},
        cwd=project,
    )  # found as a sibling of the project
    assert r.returncode == 0, r.stderr
    inbox = checkout / "memory" / "inbox" / "sess-9.md"
    assert inbox.read_text(encoding="utf-8") == f"octo-org/my-config/decisions.md {CLAIM}\n"
    assert (checkout / "memory" / "octo-org" / "my-config" / "decisions.md").read_text(
        encoding="utf-8"
    ) == "- old line\n"


def test_an_appended_decision_is_shown_the_recorded_ones_nearest_to_it(tmp_path):
    """The Bash guard shows this on a device; an entry on this script's stdin never passes it."""
    checkout = config_repo(tmp_path / "work" / "my-config")
    decision = (
        "- 2026-12-{} — {} · why: x · counter: agent, at journaling — none raised · confidence 0.7"
    )
    journal = checkout / "memory" / "octo-org" / "my-config" / "decisions.md"
    journal.write_text(
        "\n".join(
            [
                decision.format("01", "cache cleared at midnight"),
                decision.format("02", "retries back off twice"),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    r = run(
        ["append", "octo-org/service/decisions.md"],
        tmp_path,
        env={"CLAUDE_CODE_REMOTE": "true"},
        stdin=decision.format("09", "cache kept overnight") + "\n",
        cwd=tmp_path / "work",
    )
    assert r.returncode == 0, r.stderr
    assert f"- 2026-12-01 — cache cleared at midnight (`{journal.as_posix()}`)" in r.stdout
    assert "retries back off" not in r.stdout


def test_cloud_append_finds_the_checkout_inside_the_folder_the_session_started_in(tmp_path):
    checkout = config_repo(tmp_path / "work" / "my-config")
    r = run(
        ["append", "octo-org/my-config/decisions.md"],
        tmp_path,
        stdin=CLAIM + "\n",
        env={"CLAUDE_CODE_REMOTE": "true"},
        cwd=tmp_path / "work",
    )
    assert r.returncode == 0, r.stderr
    assert (checkout / "memory" / "inbox" / "sess-9.md").is_file()


def test_the_checkout_is_found_where_its_variable_points(tmp_path):
    checkout = config_repo(tmp_path / "elsewhere" / "deep" / "clone")
    r = run(
        ["where"], tmp_path, env={"CLAUDE_CODE_REMOTE": "true", "MY_CONFIG_CHECKOUT": str(checkout)}
    )
    assert r.returncode == 0 and str(checkout / "memory" / "inbox" / "sess-9.md") in r.stdout


@pytest.mark.parametrize("branch", ["master", "main"])
def test_the_queued_line_says_what_folds_it_and_into_which_branch(tmp_path, branch):
    checkout = config_repo(tmp_path / "home" / "my-config", branch)
    cloud = {"CLAUDE_CODE_REMOTE": "true"}
    r = run(["append", "gaps.md"], tmp_path, stdin=GAP + "\n", env=cloud)
    assert (
        "has no memory-inbox workflow" in r.stdout and f"into {branch}'s memory/gaps.md" in r.stdout
    )
    (checkout / ".github" / "workflows").mkdir(parents=True)
    (checkout / ".github" / "workflows" / "memory-inbox.yml").write_text(
        "name: memory-inbox\n", encoding="utf-8"
    )
    r = run(["append", "gaps.md"], tmp_path, stdin=GAP + "\n", env=cloud)
    assert (
        f"commit `memory/inbox/sess-9.md` in that checkout and push its branch: the memory-inbox workflow "
        f"folds it into {branch}'s memory/gaps.md"
    ) in r.stdout


@pytest.mark.parametrize(
    ("config", "said"),
    [
        ('{"config_repo": "octo-org/other"}', "no checkout of octo-org/other"),
        ("{", "the config repo cannot be read"),
    ],
    ids=["another-repo", "broken"],
)
def test_a_checkout_the_config_does_not_name_is_not_written(tmp_path, config, said):
    checkout = config_repo(tmp_path / "work" / "my-config")
    home = tmp_path / "home2"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "operator.json").write_text(config, encoding="utf-8")
    env = {"CLAUDE_CODE_REMOTE": "true", "HOME": str(home), "USERPROFILE": str(home)}
    r = run(["append", "gaps.md"], tmp_path, stdin=GAP + "\n", env=env, cwd=checkout)
    assert r.returncode == 3 and said in r.stderr
    assert not (checkout / "memory" / "inbox").exists()


def test_with_no_config_repo_named_there_is_no_cloud_inbox(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "hooks"))
    import memory_inbox

    checkout = config_repo(tmp_path / "work" / "my-config")
    monkeypatch.setattr(
        memory_inbox, "_config_repo", lambda: None
    )  # as on a plugin that ships no operator.json
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(checkout))
    monkeypatch.setenv("JARVIS_MEMORY_STORE", str(tmp_path / "no-store"))
    assert memory_inbox.find_checkout() is None and memory_inbox.destination("s") is None
    assert "names no config repo" in memory_inbox.nowhere()
    bare = tmp_path / "work" / "no-origin"  # a repo with no origin is not the repo nobody named
    (bare / "memory").mkdir(parents=True)
    (bare / ".gitattributes").write_text(UNIONS, encoding="utf-8")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(bare))
    assert memory_inbox.find_checkout() is None


def test_append_with_a_store_writes_the_store_file_as_the_pc_does(tmp_path):
    store = config_repo(tmp_path / "store")
    r = run(
        ["append", "gaps.md"], tmp_path, stdin=GAP + "\n", env={"JARVIS_MEMORY_STORE": str(store)}
    )
    assert r.returncode == 0, r.stderr
    assert (store / "memory" / "gaps.md").read_text(encoding="utf-8") == GAP + "\n"
    assert not (store / "memory" / "inbox").exists()


def test_outside_a_cloud_session_without_a_store_nothing_is_written(tmp_path):
    checkout = config_repo(tmp_path / "home" / "my-config")
    r = run(["append", "gaps.md"], tmp_path, stdin=GAP + "\n")
    assert r.returncode == 3
    assert not (checkout / "memory" / "inbox").exists()


def test_cloud_append_with_no_checkout_says_nowhere(tmp_path):
    r = run(["append", "gaps.md"], tmp_path, stdin=GAP + "\n", env={"CLAUDE_CODE_REMOTE": "true"})
    assert r.returncode == 3 and "PR or issue body" in r.stderr


@pytest.mark.parametrize(
    ("target", "entry"),
    [
        ("octo-org/my-config/decisions.md", BARE_COUNTER),  # journal-entry-guard's counter rule
        ("octo-org/my-config/MEMORY.md", CLAIM),  # not an append-only journal
        ("octo-org/my-config/decisions-archive.md", CLAIM),  # archive, not the live file
        ("../outside/decisions.md", CLAIM),
        ("gaps.md", "- gap · 2026-12-15 · session"),  # gap ledger field count
        ("octo-org/my-config/decisions.md", "no dash"),
    ],
    ids=["bare-counter", "topic-file", "archive", "dotdot", "gap-format", "not-an-entry"],
)
def test_append_refuses_what_the_pc_guards_would_and_writes_nothing(tmp_path, target, entry):
    checkout = config_repo(tmp_path / "home" / "my-config")
    r = run(["append", target], tmp_path, stdin=entry + "\n", env={"CLAUDE_CODE_REMOTE": "true"})
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert not (checkout / "memory" / "inbox").exists()


def test_a_sourced_decision_and_the_deny_log_are_accepted(tmp_path):
    checkout = config_repo(tmp_path / "home" / "my-config")
    deny = "- deny · 2026-12-15T00:00:00Z · routine · s · cloud · Bash · hostname"
    for target, entry in (
        ("octo-org/my-config/decisions.md", GOOD_DECISION),
        ("unattended-denies.md", deny),
    ):
        r = run(
            ["append", target], tmp_path, stdin=entry + "\n", env={"CLAUDE_CODE_REMOTE": "true"}
        )
        assert r.returncode == 0, r.stderr
    assert (
        len((checkout / "memory" / "inbox" / "sess-9.md").read_text(encoding="utf-8").splitlines())
        == 2
    )


# --- fold ------------------------------------------------------------------------------------------


def decisions(repo: Path) -> list[str]:
    return (
        (repo / "memory" / "octo-org" / "my-config" / "decisions.md")
        .read_text(encoding="utf-8")
        .splitlines()
    )


def test_fold_takes_a_branch_inbox_once_and_its_merge_folds_nothing_twice(tmp_path):
    repo = config_repo(tmp_path / "ci")
    git(repo, "switch", "-qc", "claude/x")
    inbox = repo / "memory" / "inbox"
    inbox.mkdir()
    (inbox / "s1.md").write_text(
        f"octo-org/my-config/decisions.md {CLAIM}\ngaps.md {GAP}\n", encoding="utf-8"
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "inbox")
    branch_sha = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "switch", "-q", "master")

    r = run(["fold", "--root", str(repo), "--ref", branch_sha], tmp_path)
    assert r.returncode == 0, r.stderr
    assert decisions(repo) == ["- old line", CLAIM]
    assert (repo / "memory" / "gaps.md").read_text(encoding="utf-8") == GAP + "\n"
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fold")

    git(repo, "merge", "-q", "--no-edit", "claude/x")  # the branch's PR merges later
    r = run(["fold", "--root", str(repo)], tmp_path)
    assert r.returncode == 0, r.stderr
    assert decisions(repo) == ["- old line", CLAIM]
    assert not (inbox / "s1.md").exists()


def test_fold_keeps_a_refused_line_in_its_file_and_fails(tmp_path):
    repo = config_repo(tmp_path / "ci")
    inbox = repo / "memory" / "inbox"
    inbox.mkdir()
    (inbox / "s2.md").write_text(
        f"octo-org/my-config/decisions.md {CLAIM}\nocto-org/my-config/MEMORY.md {CLAIM}\n",
        encoding="utf-8",
    )
    r = run(["fold", "--root", str(repo)], tmp_path)
    assert r.returncode == 1 and "MEMORY.md" in r.stderr
    assert decisions(repo) == ["- old line", CLAIM]
    assert (inbox / "s2.md").read_text(
        encoding="utf-8"
    ) == f"octo-org/my-config/MEMORY.md {CLAIM}\n"


def test_fold_skips_an_entry_already_in_the_archive(tmp_path):
    repo = config_repo(tmp_path / "ci")
    (repo / "memory" / "octo-org" / "my-config" / "decisions-archive.md").write_text(
        CLAIM + "\n", encoding="utf-8"
    )
    (repo / "memory" / "inbox").mkdir()
    (repo / "memory" / "inbox" / "s3.md").write_text(
        f"octo-org/my-config/decisions.md {CLAIM}\n", encoding="utf-8"
    )
    assert run(["fold", "--root", str(repo)], tmp_path).returncode == 0
    assert decisions(repo) == ["- old line"]


# --- the hook loggers ------------------------------------------------------------------------------


@pytest.mark.skipif(not GUARD.is_file(), reason="the plugin has no unattended-guard")
def test_unattended_guard_queues_its_deny_in_the_cloud_inbox(tmp_path):
    import json

    checkout = config_repo(tmp_path / "home" / "my-config")
    payload = json.dumps(
        {
            "session_id": "cloud-1",
            "cwd": str(tmp_path),
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": "gh repo delete octo-org/x --yes"},
        }
    )
    base = {
        k: v
        for k, v in os.environ.items()
        if k not in ("JARVIS_MEMORY_STORE", "CLAUDE_CODE_REMOTE")
    }
    name_config_repo(tmp_path / "home")
    base.update(
        HOME=str(tmp_path / "home"),
        USERPROFILE=str(tmp_path / "home"),
        JARVIS_MEMORY_STORE=str(tmp_path / "no-store"),
        CLAUDE_PROJECT_DIR=str(tmp_path / "home"),
        CLAUDE_CODE_SESSION_ATTENDED="0",
        PYTHONUTF8="1",
    )
    inbox = checkout / "memory" / "inbox" / "cloud-1.md"

    cloud = subprocess.run(
        [sys.executable, str(GUARD)],
        input=payload,
        capture_output=True,
        text=True,
        env={**base, "CLAUDE_CODE_REMOTE": "true"},
        cwd=str(tmp_path),
        timeout=60,
    )
    assert json.loads(cloud.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    line = inbox.read_text(encoding="utf-8").strip()
    assert (
        line.startswith("unattended-denies.md - deny · ")
        and " · cloud-unattended · cloud-1 · " in line
    )
