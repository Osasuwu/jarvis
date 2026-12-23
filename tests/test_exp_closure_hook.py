"""Verdict closure as advisory plugin hooks: the session-start overdue list and the PR-close check.

Every test runs the real command registered in `hooks/hooks.json` through sh, with the stdin Claude Code sends a
SessionStart or PostToolUse hook (code.claude.com/docs/en/hooks.md), in a throwaway repo
(`exp_repo.py`). The PR check talks to a fake `gh` (`fake_gh.py`) first on PATH, never GitHub.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from exp_repo import REPO_ROOT, clean_env, exp, git, load, make_repo, only_run, run_args, save

HOOKS = REPO_ROOT / "hooks" / "hooks.json"
HOOK_FILE = "exp-closure.py"
FAKE_GH = Path(__file__).resolve().parent / "fake_gh.py"
SH = shutil.which("sh") or shutil.which("bash")

pytestmark = pytest.mark.skipif(SH is None, reason="hook commands run under sh")


def registered(event: str, matcher_has: str) -> str:
    """The exp-closure command hooks.json runs for this event, in the entry whose matcher lists `matcher_has`."""
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"][event]
    found = [
        h["command"]
        for entry in entries
        if matcher_has in entry.get("matcher", "").split("|")
        for h in entry["hooks"]
        if HOOK_FILE in h["command"]
    ]
    assert len(found) == 1, f"one exp-closure {event} command for {matcher_has}, got {len(found)}"
    return found[0]


class Gh:
    """A fake `gh` first on PATH; `calls` is what the hook ran."""

    def __init__(self, tmp: Path, scenario: dict):
        self.bin = tmp / "gh-bin"
        self.bin.mkdir()
        self.log = tmp / "gh-calls.jsonl"
        self.state = tmp / "gh-state.json"
        self.state.write_text(json.dumps({**scenario, "log": str(self.log)}), encoding="utf-8")
        if os.name == "nt":
            (self.bin / "gh.cmd").write_text(
                f'@"{sys.executable}" "{FAKE_GH}" %*\r\n', encoding="utf-8"
            )
        else:
            launcher = self.bin / "gh"
            launcher.write_text(
                f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_GH}" "$@"\n', encoding="utf-8"
            )
            launcher.chmod(0o755)

    def env(self) -> dict:
        return {
            "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_GH_STATE": str(self.state),
        }

    @property
    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [
            json.loads(line)["argv"] for line in self.log.read_text(encoding="utf-8").splitlines()
        ]


def run_hook(
    tmp_path: Path,
    event: str,
    cwd: Path,
    command: str | None = None,
    tool_response: dict | None = None,
    gh: Gh | None = None,
    plugin_root: Path = REPO_ROOT,
) -> tuple[subprocess.CompletedProcess, dict | None]:
    if event == "SessionStart":
        payload = {
            "session_id": "t",
            "hook_event_name": event,
            "source": "startup",
            "cwd": str(cwd),
        }
        hook = registered(event, "startup")
    else:
        payload = {
            "session_id": "t",
            "hook_event_name": event,
            "tool_name": "Bash",
            "tool_input": {"command": command},
            "tool_response": tool_response or {"stdout": "", "stderr": ""},
            "cwd": str(cwd),
        }
        hook = registered(event, "Bash")
    env = {
        **clean_env(),
        "HOME": str(tmp_path / "home"),
        "USERPROFILE": str(tmp_path / "home"),
        "PYTHONUTF8": "1",
        "CLAUDE_PLUGIN_ROOT": plugin_root.as_posix(),
        "JARVIS_MEMORY_STORE": str(tmp_path / "store"),
        **(gh.env() if gh else {}),
    }
    proc = subprocess.run(
        [SH, "-c", hook],
        input=json.dumps(payload).encode(),
        capture_output=True,
        cwd=cwd,
        env=env,
        timeout=60,
    )
    out = proc.stdout.decode("utf-8").strip()
    return proc, (json.loads(out) if out else None)


def shown(out: dict | None, event: str) -> str:
    """What the user sees; the agent must get the same text."""
    assert out is not None, "the hook printed nothing"
    assert out["hookSpecificOutput"]["hookEventName"] == event
    assert out["hookSpecificOutput"]["additionalContext"] == out["systemMessage"]
    return out["systemMessage"]


def assert_never_blocks(proc: subprocess.CompletedProcess, out: dict | None) -> None:
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    if out is not None:
        assert "decision" not in out, out
        assert out.get("continue", True) is True, out


def repo_with_run(tmp_path: Path) -> tuple[Path, Path]:
    repo = make_repo(tmp_path)
    done = exp(repo, *run_args())
    assert done.returncode == 0, done.stderr
    run_dir, *_ = only_run(repo)
    return repo, run_dir


def make_overdue(run_dir: Path, days: int = 20) -> None:
    path = run_dir / "record.json"
    record = load(path)
    for block, key in ((record["start"], "at"), (record["start"]["timebox"], "due")):
        block[key] = (datetime.fromisoformat(block[key]) - timedelta(days=days)).isoformat(
            timespec="seconds"
        )
    save(path, record)


# --- session start: the overdue list ---------------------------------------------------------


def test_session_start_lists_an_overdue_run_and_its_three_closings(tmp_path):
    repo, run_dir = repo_with_run(tmp_path)
    make_overdue(run_dir)

    proc, out = run_hook(tmp_path, "SessionStart", repo)

    assert_never_blocks(proc, out)
    text = shown(out, "SessionStart")
    assert run_dir.name in text
    for verb in ("verdict", "extend", "timeout"):
        assert f'exp.py" {verb}' in text, text
    assert "not a verdict" in text
    assert "may leave the list alone" in text


def test_session_start_lists_at_most_five_runs(tmp_path):
    repo, run_dir = repo_with_run(tmp_path)
    make_overdue(run_dir)
    for i in range(5):
        twin = run_dir.parent / f"20261101T00000{i}Z-bbbbb{i}"
        shutil.copytree(run_dir, twin)
        record = load(twin / "record.json")
        record["run_id"] = twin.name
        save(twin / "record.json", record)

    proc, out = run_hook(tmp_path, "SessionStart", repo)

    assert_never_blocks(proc, out)
    text = shown(out, "SessionStart")
    assert sum(1 for line in text.splitlines() if line.lstrip().startswith("20261")) == 5
    assert "and 1 more" in text and "overdue" in text


def test_session_start_is_silent_without_an_overdue_run(tmp_path):
    repo, _ = repo_with_run(tmp_path)
    proc, out = run_hook(tmp_path, "SessionStart", repo)
    assert_never_blocks(proc, out)
    assert out is None

    plain = tmp_path / "plain"
    plain.mkdir()
    git(plain, "init", "-q")
    proc, out = run_hook(tmp_path, "SessionStart", plain)
    assert_never_blocks(proc, out)
    assert out is None, "a repo without experiments/exp.toml gets nothing"

    outside = tmp_path / "outside"
    outside.mkdir()
    proc, out = run_hook(tmp_path, "SessionStart", outside)
    assert_never_blocks(proc, out)
    assert out is None, "a folder outside git gets nothing"


def test_session_start_says_when_it_cannot_run(tmp_path):
    repo, _ = repo_with_run(tmp_path)
    settings = repo / "experiments" / "exp.toml"
    settings.write_text(
        settings.read_text(encoding="utf-8") + "\n[closure]\ntimebox_days = -1\n", encoding="utf-8"
    )

    proc, out = run_hook(tmp_path, "SessionStart", repo)
    assert_never_blocks(proc, out)
    assert shown(out, "SessionStart").startswith("exp-closure could not run:")
    assert "timebox_days" in shown(out, "SessionStart")


def test_session_start_says_so_when_the_script_is_missing_only_in_an_experiment_repo(tmp_path):
    repo, _ = repo_with_run(tmp_path)
    empty_plugin = tmp_path / "no-plugin"
    empty_plugin.mkdir()

    proc, out = run_hook(tmp_path, "SessionStart", repo, plugin_root=empty_plugin)
    assert_never_blocks(proc, out)
    assert shown(out, "SessionStart").startswith(
        "exp-closure could not run: hooks/exp-closure.py not found"
    )

    plain = tmp_path / "plain"
    plain.mkdir()
    git(plain, "init", "-q")
    proc, out = run_hook(tmp_path, "SessionStart", plain, plugin_root=empty_plugin)
    assert_never_blocks(proc, out)
    assert out is None


# --- PR close: a closing PR of an experiment issue names a run with a verdict -----------------

URL = "https://github.com/o/r/pull/12"


def scenario(
    body: str, labels: tuple[str, ...] = ("experiment",), closing: bool = True, **extra
) -> dict:
    pr = {
        "number": 12,
        "url": URL,
        "body": body,
        "closingIssuesReferences": [
            {"number": 7, "repository": {"name": "r", "owner": {"login": "o"}}}
        ]
        if closing
        else [],
    }
    return {
        "prs": {"12": pr, URL: pr, "": pr},
        "issues": {"o/r#7": {"labels": [{"name": name} for name in labels]}},
        **extra,
    }


def pr_hook(
    tmp_path: Path,
    repo: Path,
    gh: Gh,
    command: str = "gh pr edit 12 --body-file pr.md",
    response: str = "",
):
    return run_hook(
        tmp_path, "PostToolUse", repo, command=command, tool_response={"stdout": response}, gh=gh
    )


def set_closing(run_dir: Path, **keys) -> None:
    path = run_dir / "record.json"
    record = load(path)
    record.update(keys)
    save(path, record)


TIMEOUT = {
    "at": "2026-12-01T00:00:00+00:00",
    "reason": "parked",
    "due": "2026-11-30T00:00:00+00:00",
}


def test_closing_pr_naming_a_run_with_a_verdict_is_silent(tmp_path):
    repo, run_dir = repo_with_run(tmp_path)
    # A verdict that superseded a timeout counts: the verdict wins.
    set_closing(
        run_dir, timeout=TIMEOUT, verdict={"value": "rejected", "at": "2026-12-02T00:00:00+00:00"}
    )
    gh = Gh(tmp_path, scenario(f"Closes #7\n\nRun {run_dir.name}: rejected."))

    proc, out = pr_hook(
        tmp_path, repo, gh, command="gh pr create --title t --body-file pr.md", response=URL + "\n"
    )

    assert_never_blocks(proc, out)
    assert out is None
    assert gh.calls[0][:3] == ["pr", "view", URL], "the PR is read from the URL gh create printed"
    assert gh.calls[1][:3] == ["issue", "view", "7"]


@pytest.mark.parametrize(
    ("body_of", "closing", "why"),
    [
        (lambda run_id: "Closes #7. No run named here.", {}, "no run id in the PR body"),
        (lambda run_id: f"Closes #7, run {run_id}.", {}, "has no verdict"),
        (lambda run_id: f"Closes #7, run {run_id}.", {"timeout": TIMEOUT}, "timeout only"),
        (
            lambda run_id: "Closes #7, run 20200101T000000Z-abcdef.",
            {},
            "not found in this checkout",
        ),
    ],
    ids=["no-run-id", "no-verdict", "timeout-only", "unknown-run"],
)
def test_closing_pr_without_a_verdict_record_gets_one_advisory_finding(
    tmp_path, body_of, closing, why
):
    repo, run_dir = repo_with_run(tmp_path)
    if closing:
        set_closing(run_dir, **closing)
    gh = Gh(tmp_path, scenario(body_of(run_dir.name)))

    proc, out = pr_hook(tmp_path, repo, gh)

    assert_never_blocks(proc, out)
    text = shown(out, "PostToolUse")
    lines = text.splitlines()
    assert lines[0].startswith("exp-closure: 1 advisory finding") and lines[0].endswith(
        "nothing was blocked:"
    )
    assert lines[1].startswith("  [advisory] o/r#7: no-verdict-record: ")
    assert why in lines[1]


def test_a_closing_keyword_in_the_body_is_read_when_the_closing_field_is_empty(tmp_path):
    repo, run_dir = repo_with_run(tmp_path)
    gh = Gh(tmp_path, scenario(f"Fixes o/r#7 with run {run_dir.name}.", closing=False))

    proc, out = pr_hook(tmp_path, repo, gh)

    assert_never_blocks(proc, out)
    assert "o/r#7: no-verdict-record" in shown(out, "PostToolUse")


def test_a_closing_issue_without_the_experiment_label_is_not_checked(tmp_path):
    repo, _ = repo_with_run(tmp_path)
    gh = Gh(tmp_path, scenario("Closes #7, nothing about runs.", labels=("bug", "experiments")))

    proc, out = pr_hook(tmp_path, repo, gh)

    assert_never_blocks(proc, out)
    assert out is None
    assert [call[:2] for call in gh.calls] == [["pr", "view"], ["issue", "view"]]


def test_no_gh_call_for_other_pr_commands_or_repos_without_experiments(tmp_path):
    repo, _ = repo_with_run(tmp_path)
    gh = Gh(tmp_path, scenario("Closes #7."))

    proc, out = pr_hook(tmp_path, repo, gh, command="gh pr view 12 --json body")
    assert_never_blocks(proc, out)
    assert out is None
    # Passes the shell prefilter in hooks.json (it mentions "merge"), so the script's own matcher decides.
    proc, out = pr_hook(
        tmp_path, repo, gh, command="gh pr view 12 --json body --jq .body > merge-notes.md"
    )
    assert_never_blocks(proc, out)
    assert out is None

    plain = tmp_path / "plain"
    plain.mkdir()
    git(plain, "init", "-q")
    proc, out = pr_hook(tmp_path, plain, gh)
    assert_never_blocks(proc, out)
    assert out is None
    assert gh.calls == []


def test_a_merge_switch_before_the_pr_number_is_not_read_as_a_flag_value(tmp_path):
    # In `gh pr merge`, -m and -r are --merge and --rebase (switches); in create/edit they take a value.
    repo, run_dir = repo_with_run(tmp_path)
    gh = Gh(tmp_path, scenario(f"Closes #7, run {run_dir.name}."))

    for command in ("gh pr merge -m 12", "gh pr merge -r 12 --delete-branch"):
        proc, out = pr_hook(tmp_path, repo, gh, command=command)
        assert_never_blocks(proc, out)
        assert "o/r#7: no-verdict-record" in shown(out, "PostToolUse")

    views = [call[:3] for call in gh.calls if call[:2] == ["pr", "view"]]
    assert views == [["pr", "view", "12"]] * 2, (
        "the PR checked is the one merged, not the current branch's"
    )


def test_pr_check_says_when_gh_fails(tmp_path):
    repo, _ = repo_with_run(tmp_path)
    gh = Gh(tmp_path, scenario("Closes #7.", mode="fail"))

    proc, out = pr_hook(tmp_path, repo, gh)

    assert_never_blocks(proc, out)
    assert shown(out, "PostToolUse").startswith("exp-closure could not run:")


def test_exp_pr_check_exit_codes(tmp_path):
    repo, run_dir = repo_with_run(tmp_path)
    (tmp_path / "a").mkdir()
    no_verdict = Gh(tmp_path / "a", scenario(f"Closes #7, run {run_dir.name}."))
    found = exp(repo, "pr-check", "12", env=no_verdict.env())
    assert found.returncode == 1, found.stderr
    assert "o/r#7: no-verdict-record:" in found.stdout

    set_closing(run_dir, verdict={"value": "confirmed", "at": "2026-12-02T00:00:00+00:00"})
    clean = exp(repo, "pr-check", "12", env=no_verdict.env())
    assert clean.returncode == 0, clean.stdout + clean.stderr

    (tmp_path / "b").mkdir()
    broken = Gh(tmp_path / "b", scenario("Closes #7.", mode="garbage"))
    failed = exp(repo, "pr-check", "12", env=broken.env())
    assert failed.returncode == 2, failed.stdout + failed.stderr
