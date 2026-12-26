"""PreToolUse stack-merge-guard: no `gh pr merge --delete-branch` on the root of a PR stack (Osasuwu/jarvis#1926).

Runs the real `hooks/stack-merge-guard.py` as a subprocess with PreToolUse payloads (shape:
code.claude.com/docs/en/hooks.md), and the real `hooks/hooks.json` registration through bash.
Only `gh` is replaced: `tests/fake_gh.py` sits first on PATH, answers the two lookups from a
scenario file and logs every call, so a test can tell "denied", "allowed after a lookup" and
"allowed without one" apart. Exit 2 is the harness's "block this call" contract.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "hooks" / "stack-merge-guard.py"
HOOKS = REPO_ROOT / "hooks" / "hooks.json"
FAKE_GH = Path(__file__).resolve().parent / "fake_gh.py"
BASH = shutil.which("bash")

ROOT_PR = {
    "number": 5,
    "headRefName": "feat/root",
    "baseRefName": "main",
    "isCrossRepository": False,
    "url": "https://github.com/o/r/pull/5",
}
LEAF_PR = {
    **ROOT_PR,
    "number": 6,
    "headRefName": "feat/leaf",
    "url": "https://github.com/o/r/pull/6",
}
CHILDREN = {
    "feat/root": [
        {"number": 7, "title": "child one", "url": "https://github.com/o/r/pull/7"},
        {"number": 9, "title": "child two", "url": "https://github.com/o/r/pull/9"},
    ]
}
SCENARIO = {"prs": {"5": ROOT_PR, "6": LEAF_PR, "": ROOT_PR}, "children": CHILDREN}


class Gh:
    """A fake `gh` on PATH; `calls` is what the hook ran."""

    def __init__(self, tmp: Path, scenario: dict):
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.log = tmp / "gh-calls.jsonl"
        self.state = tmp / "gh-state.json"
        self.state.write_text(json.dumps({**scenario, "log": str(self.log)}), encoding="utf-8")
        if os.name == "nt":
            (self.bin / "gh.cmd").write_text(
                f'@"{sys.executable}" "{FAKE_GH}" %*\r\n', encoding="utf-8"
            )
        else:
            sh = self.bin / "gh"
            sh.write_text(
                f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_GH}" "$@"\n', encoding="utf-8"
            )
            sh.chmod(0o755)

    def env(self, **extra) -> dict:
        return {
            **os.environ,
            "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_GH_STATE": str(self.state),
            "PYTHONUTF8": "1",
            **extra,
        }

    @property
    def calls(self) -> list[dict]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]


def payload(command: str, tool: str = "Bash", cwd: str | None = None) -> bytes:
    data = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": command}}
    if cwd is not None:
        data["cwd"] = cwd
    return json.dumps(data).encode()


def run_hook(
    gh: Gh, command: str, tool: str = "Bash", cwd: str | None = None, env: dict | None = None
):
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=payload(command, tool, cwd),
        capture_output=True,
        env=env if env is not None else gh.env(),
        cwd=str(gh.bin.parent),
        timeout=60,
    )


@pytest.fixture
def gh(tmp_path):
    return Gh(tmp_path, SCENARIO)


# --- the matcher: every spelling of a delete-branch merge of PR 5 --------------------------

DELETE_MERGES_OF_5 = [
    "gh pr merge 5 --delete-branch",
    "gh pr merge 5 -d",
    "gh pr merge -d 5",
    "gh pr merge --squash --delete-branch 5",
    "gh pr merge 5 -sd",
    "gh pr merge 5 --delete-branch=true --squash",
    "gh pr merge 5 --repo o/r -d",
    "gh pr merge -R o/r 5 --squash -d",
    "gh pr merge --repo=o/r 5 --auto -d",
    'gh pr merge 5 --squash --body "stacked; see #7" --delete-branch',
    "cd repo && gh pr merge 5 -d",
    "git fetch origin; gh pr merge 5 -d | tail -1",
    "gh pr merge 6 --squash\ngh pr merge 5 -d",
    "gh pr merge 6 --squash && gh pr merge 5 -d",
    "gh pr merge 5 --body=see#7 -d",
    '"C:\\Program Files\\GitHub CLI\\gh.exe" pr merge 5 -d',
]


@pytest.mark.parametrize("command", DELETE_MERGES_OF_5)
def test_delete_branch_merge_of_a_stack_root_is_denied(gh, command):
    result = run_hook(gh, command)
    assert result.returncode == 2
    assert [c["argv"][2] for c in gh.calls if c["argv"][:2] == ["pr", "view"]] == ["5"]


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_deny_reason_lists_children_and_the_retarget_step(gh, tool):
    result = run_hook(gh, "gh pr merge 5 --squash --delete-branch", tool)
    assert result.returncode == 2
    stderr = result.stderr.decode()
    assert stderr.startswith("BLOCKED (stack-merge-guard): PR #5 in o/r is the root of a stack.")
    assert "#7 child one" in stderr and "#9 child two" in stderr
    assert "gh pr edit 7 --repo o/r --base main" in stderr
    assert "gh pr edit 9 --repo o/r --base main" in stderr


@pytest.mark.parametrize(
    "command",
    ["gh pr merge 5 -R o/r -d", "gh pr merge 5 --repo o/r -d", "gh pr merge --repo=o/r 5 -d"],
)
def test_repo_flag_reaches_the_lookup_and_children_are_listed_in_the_prs_repo(gh, command):
    run_hook(gh, command)
    assert [c["argv"][:3] for c in gh.calls] == [["pr", "view", "5"], ["pr", "list", "--repo"]]
    view, listing = (c["argv"] for c in gh.calls)
    assert view[view.index("--repo") + 1] == "o/r"
    assert listing[listing.index("--repo") + 1] == "o/r"
    assert listing[listing.index("--base") + 1] == "feat/root"
    assert listing[listing.index("--state") + 1] == "open"


def test_merge_without_a_selector_looks_up_the_current_branch_in_the_session_cwd(gh, tmp_path):
    workdir = tmp_path / "work"
    workdir.mkdir()
    result = run_hook(gh, "gh pr merge --squash -d", cwd=str(workdir))
    assert result.returncode == 2
    view = gh.calls[0]
    assert view["argv"][:3] == ["pr", "view", "--json"]
    assert Path(view["cwd"]).resolve() == workdir.resolve()


# --- parse, then match: spellings the shell reads as `merge -d` (Osasuwu/jarvis#2145) ------

SPELLINGS_OF_5 = [
    ("gh pr merge 5 \\\n  --delete-branch", "Bash"),
    ("gh pr merge 5 --squash \\\n  -d", "Bash"),
    ("gh pr $'merge' 5 -d", "Bash"),
    ("gh pr $'\\x6derge' 5 -d", "Bash"),
    ("gh pr mer`ge 5 -d", "PowerShell"),
    ("gh pr merge 5 `\n  --delete-branch", "PowerShell"),
    ('gh pr mer""ge 5 -d', "PowerShell"),
]


@pytest.mark.parametrize(("command", "tool"), SPELLINGS_OF_5)
def test_escaped_or_continued_spelling_of_a_stack_root_merge_is_denied(gh, command, tool):
    result = run_hook(gh, command, tool)
    assert result.returncode == 2
    assert result.stderr.decode().startswith(
        "BLOCKED (stack-merge-guard): PR #5 in o/r is the root of a stack."
    )


@pytest.mark.parametrize(
    "command",
    [
        "gh pr me'rge 5 -d",
        'gh pr merge 6 -d "unclosed',
        'gh pr mer"ge 6 --delete-branch',
    ],
)
def test_command_that_cannot_be_parsed_is_denied_without_a_lookup(gh, command):
    result = run_hook(gh, command)
    assert result.returncode == 2
    assert result.stderr.decode().startswith(
        "BLOCKED (stack-merge-guard): cannot parse this command"
    )
    assert gh.calls == []


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge $N -d",
        'gh pr merge "$(gh pr list --json number -q .[0].number)" --squash --delete-branch',
        "gh pr merge 5 --repo $REPO -d",
        "gh pr merge 5 --squash $FLAGS",
    ],
)
def test_merge_word_the_hook_cannot_read_is_denied_without_a_lookup(gh, command):
    result = run_hook(gh, command)
    assert result.returncode == 2
    assert "an expansion the hook cannot read" in result.stderr.decode()
    assert gh.calls == []


# The Terminal-panel tool's command runs in PowerShell on Windows and in the host's sh over SSH, so it
# is read both ways (Osasuwu/jarvis#2145 AC2). Each spelling is `merge` to one shell only.
@pytest.mark.parametrize("command", ["gh pr mer\\ge 5 -d", "gh pr m`e`rge 5 -d"])
def test_a_terminal_command_is_read_as_powershell_and_as_posix_shell(gh, command):
    result = run_hook(gh, command, "mcp__terminal__run_in_terminal")
    assert result.returncode == 2
    assert result.stderr.decode().startswith(
        "BLOCKED (stack-merge-guard): PR #5 in o/r is the root of a stack."
    )


def run_terminal(gh: Gh, session_cwd: Path, **tool_input):
    data = {
        "hook_event_name": "PreToolUse",
        "tool_name": "mcp__terminal__run_in_terminal",
        "tool_input": tool_input,
        "cwd": str(session_cwd),
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps(data).encode(),
        capture_output=True,
        env=gh.env(),
        cwd=str(gh.bin.parent),
        timeout=60,
    )


def test_a_terminal_merge_looks_up_the_pr_in_the_tabs_cwd(gh, tmp_path):
    session, tab = tmp_path / "session", tmp_path / "tab"
    session.mkdir()
    tab.mkdir()
    result = run_terminal(gh, session, command="gh pr merge 5 -d", cwd=str(tab))
    assert result.returncode == 2
    assert Path(gh.calls[0]["cwd"]).resolve() == tab.resolve()


@pytest.mark.parametrize("command", ["gh pr merge 5 -d", "gh pr merge --squash -d"])
def test_a_reused_terminal_tab_blocks_a_delete_branch_merge_whose_repo_is_implicit(
    gh, tmp_path, command
):
    # A reused tab's shell is wherever earlier commands left it: a lookup from the session's
    # directory would read the wrong repo, and a failed one allows the merge.
    result = run_terminal(gh, tmp_path, command=command, tab_id="3")
    assert result.returncode == 2
    assert "unknown working directory" in result.stderr.decode()
    assert gh.calls == []


@pytest.mark.parametrize(
    "command", ["gh pr merge 5 --repo o/r -d", "gh pr merge https://github.com/o/r/pull/5 -d"]
)
def test_a_reused_terminal_tab_still_looks_up_a_merge_that_names_its_repo(gh, tmp_path, command):
    state = json.loads(gh.state.read_text(encoding="utf-8"))
    state["prs"][ROOT_PR["url"]] = ROOT_PR
    gh.state.write_text(json.dumps(state), encoding="utf-8")
    result = run_terminal(gh, tmp_path, command=command, tab_id="3")
    assert result.returncode == 2
    assert result.stderr.decode().startswith(
        "BLOCKED (stack-merge-guard): PR #5 in o/r is the root of a stack."
    )


def test_pr_number_in_a_powershell_variable_is_denied(gh):
    result = run_hook(gh, "gh pr merge $pr --squash --delete-branch", "PowerShell")
    assert result.returncode == 2
    assert "an expansion the hook cannot read" in result.stderr.decode()


@pytest.mark.parametrize(
    ("command", "tool"),
    [
        ("git commit -m \"$(cat <<'EOF'\nDon't merge yet, then gh pr merge it\nEOF\n)\"", "Bash"),
        ("cat <<'EOF' > notes.md\nDon't gh pr merge this one\nEOF", "Bash"),
        ("gh pr merge 5 --squash --body \"$(cat <<'EOF'\nIt's merged\nEOF\n)\"", "Bash"),
        ("gh pr merge $N --squash", "Bash"),
        ("gh pr view 5 --json mergeable,mergeStateStatus", "Bash"),
        ("git merge --no-ff feat/x && git push", "Bash"),
        ("git commit -m @'\nDon't gh pr merge yet\n'@", "PowerShell"),
        ('Write-Host "say `"merge`""', "PowerShell"),
        ('echo "it\'s done"', "Bash"),
        ("gh pr list --state merged --limit 5", "Bash"),
    ],
)
def test_ordinary_commands_that_mention_merge_pass_without_a_lookup(gh, command, tool):
    result = run_hook(gh, command, tool)
    assert (result.returncode, result.stderr.decode(), gh.calls) == (0, "", [])


# --- pass-through: no added prompt, and no lookup unless one is needed ---------------------


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 5 --squash",
        "gh pr merge 5 --auto --squash",
        "gh pr merge 5 --delete-branch=false --squash",
        'gh pr merge 5 --squash --body "-d"',
        'gh pr merge 5 --squash --body "fixes -d handling"',
        "gh pr merge 5 -b -d",
        "gh pr merge 5 --subject --delete-branch",
        "gh pr view 5 --json headRefName",
        "gh pr checkout 5",
        "gh issue list -d",
        'git commit -m "gh pr merge 5 -d"',
        "echo 'gh pr merge 5 --delete-branch'",
        "git merge -d feat/root",
    ],
)
def test_commands_that_delete_no_branch_pass_without_a_lookup(gh, command):
    result = run_hook(gh, command)
    assert (result.returncode, result.stderr.decode(), gh.calls) == (0, "", [])


def test_delete_branch_merge_with_no_dependent_prs_passes_silently(gh):
    result = run_hook(gh, "gh pr merge 6 --squash -d")
    assert (result.returncode, result.stderr.decode()) == (0, "")
    assert [c["argv"][:2] for c in gh.calls] == [["pr", "view"], ["pr", "list"]]


def test_cross_repository_pr_passes_without_listing_children(tmp_path):
    fork = {**ROOT_PR, "isCrossRepository": True}
    gh = Gh(tmp_path, {"prs": {"5": fork}, "children": CHILDREN})
    result = run_hook(gh, "gh pr merge 5 -d")
    assert (result.returncode, result.stderr.decode()) == (0, "")
    assert [c["argv"][:2] for c in gh.calls] == [["pr", "view"]]


# --- fail-open on the lookup itself (the AC's one sanctioned allow-on-error) ---------------


def unchecked(result: subprocess.CompletedProcess) -> str:
    """The note of a merge let through: to the user and the agent, and with no permission decision, so the
    permission rules still judge the call."""
    assert result.returncode == 0
    out = json.loads(result.stdout)
    note = out["systemMessage"]
    assert out == {
        "systemMessage": note,
        "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note},
    }
    return note


@pytest.mark.parametrize("mode", ["fail", "garbage"])
def test_lookup_error_allows_and_says_it_went_unchecked(tmp_path, mode):
    gh = Gh(tmp_path, {**SCENARIO, "mode": mode})
    assert unchecked(run_hook(gh, "gh pr merge 5 -d")).startswith(
        "stack-merge-guard: lookup failed, allowing the merge unchecked (gh pr view "
    )
    assert gh.calls != []


def test_gh_missing_from_path_allows_and_says_it_went_unchecked(gh, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    env = {**gh.env(), "PATH": str(empty)}
    if os.name == "nt":
        env["PATH"] += os.pathsep + os.environ.get("SystemRoot", r"C:\Windows") + r"\System32"
    assert unchecked(run_hook(gh, "gh pr merge 5 -d", env=env)) == (
        "stack-merge-guard: lookup failed, allowing the merge unchecked (gh not found on PATH)"
    )


def test_unreadable_hook_input_is_denied_not_allowed(gh):
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=b"gh pr merge 5 -d",
        capture_output=True,
        env=gh.env(),
        timeout=60,
    )
    assert result.returncode == 2
    assert result.stderr.decode().startswith("BLOCKED (stack-merge-guard): unreadable hook input")


# --- registration: the real hooks/hooks.json command, run through bash ------------------

needs_bash = pytest.mark.skipif(BASH is None, reason="hook commands run under bash")


def registered() -> list[tuple[str, str]]:
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    return [
        (e["matcher"], h["command"])
        for e in entries
        for h in e["hooks"]
        if "stack-merge-guard.py" in h["command"]
    ]


def run_registered(gh: Gh, home: Path, command: str, plugin_root: Path = REPO_ROOT):
    ((_, hook_command),) = registered()
    env = gh.env(HOME=str(home), USERPROFILE=str(home), CLAUDE_PLUGIN_ROOT=plugin_root.as_posix())
    return subprocess.run(
        [BASH, "-c", hook_command], input=payload(command), capture_output=True, env=env, timeout=60
    )


@needs_bash
def test_registered_command_runs_the_plugin_guard(gh, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    denied = run_registered(gh, home, "gh pr merge 5 --delete-branch")
    assert denied.returncode == 2
    assert denied.stderr.decode().startswith(
        "BLOCKED (stack-merge-guard): PR #5 in o/r is the root of a stack."
    )
    allowed = run_registered(gh, home, "gh pr merge 6 -d")
    assert (allowed.returncode, allowed.stderr.decode()) == (0, "")


@needs_bash
@pytest.mark.parametrize(
    "command",
    [
        'gh pr mer""ge 5 -d',
        "gh pr me''rge 5 --delete-branch",
        "gh pr mer\\ge 5 -d",
        "gh pr $'\\x6derge' 5 -d",
    ],
)
def test_registered_command_reaches_the_guard_for_a_quoted_split_merge(gh, tmp_path, command):
    """The prefilter in front of the script must not let a split spelling of `merge` skip it."""
    result = run_registered(gh, tmp_path, command)
    assert result.returncode == 2
    assert result.stderr.decode().startswith(
        "BLOCKED (stack-merge-guard): PR #5 in o/r is the root of a stack."
    )


@needs_bash
@pytest.mark.parametrize(
    ("command", "code"),
    [
        ("gh pr merge 5 --delete-branch", 2),
        ("gh pr merge 5 -sd", 2),
        ('gh pr mer""ge 5 -d', 2),
        ('gh pr merge 5 -"d"', 2),
        ("gh pr merge 5 --squash", 0),
    ],
)
def test_missing_guard_script_denies_only_delete_branch_merges(gh, tmp_path, command, code):
    result = run_registered(gh, tmp_path, command, plugin_root=tmp_path)
    assert result.returncode == code
    if code == 2:
        assert result.stderr.decode().startswith(
            "BLOCKED (stack-merge-guard): guard script not found"
        )
