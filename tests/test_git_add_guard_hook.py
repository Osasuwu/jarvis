"""git-add-guard.py: `git add -A` / `--all` / `.` is refused, and only when the shell would run it.

Runs the registered command from the plugin's real `hooks/hooks.json` through bash, with the stdin
payload Claude Code sends and `CLAUDE_PLUGIN_ROOT` set to this repo.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOKS = REPO_ROOT / "hooks" / "hooks.json"
BASH = shutil.which("bash")
# The Terminal-panel tool of the desktop app; its MCP server name may change, so matchers say `mcp__.*__`.
TERMINAL = "mcp__terminal__run_in_terminal"

pytestmark = pytest.mark.skipif(BASH is None, reason="hook commands run under bash")


def registered(tool: str) -> str:
    """The one command that runs the guard for this tool."""
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    [command] = [
        h["command"]
        for e in entries
        if re.search(e["matcher"], tool)
        for h in e["hooks"]
        if "git-add-guard.py" in h["command"]
    ]
    return command


def guard(tool: str, command: str, plugin_root: Path = REPO_ROOT) -> tuple[int, str]:
    """Exit code and the start of stderr."""
    stdin = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": command}}
    env = {**os.environ, "PYTHONUTF8": "1", "CLAUDE_PLUGIN_ROOT": plugin_root.as_posix()}
    done = subprocess.run(
        [BASH, "-c", registered(tool)],
        input=json.dumps(stdin).encode(),
        capture_output=True,
        env=env,
        timeout=30,
    )
    return done.returncode, done.stderr.decode()[:31]


BLOCKED = (2, "BLOCKED: git add -A / --all / .")
PASSED = (0, "")


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize(
    "command",
    [
        "git add -A",
        "git add --all && git commit -m x",
        "git add .",
        "git -C repo add -A",
        "cd repo && git add .",
        "git status\ngit add -A",
    ],
)
def test_bulk_git_add_is_blocked_with_exit_2(tool, command):
    assert guard(tool, command) == BLOCKED


# --- git add: the parsed command, not the text ---

# A `git add` the shell would run, in a spelling or a place the text rule did not need to know.
BULK_ADD_RUNS = [
    ('git a""dd -A', "Bash"),
    ("git 'add' .", "Bash"),
    ("git ad\\d --all", "Bash"),
    ("echo $(git add -A)", "Bash"),
    ("(cd repo && git add -A)", "Bash"),
    ("git status | git add -A", "Bash"),
    ("bash <<'EOF'\ngit add -A\nEOF", "Bash"),
    ("for d in a b; do git -C $d add -A; done", "Bash"),
    ("GIT_TRACE=1 git add .", "Bash"),
    ("git --no-pager add .", "Bash"),
    ("git add . README.md", "Bash"),
    ("git add -A 'unclosed", "Bash"),  # cannot be parsed: matched as text
    ("git a`dd .", "PowerShell"),
    ("git status; git add --all", "PowerShell"),
]

# The audit's false denials: the string in a search pattern, in a message, in text written to a file.
# Each was denied by the text rule (the string follows `;`, `&`, `|`, `(` or a newline).
BULK_ADD_TEXT = [
    "grep -rn 'x; git add -A' docs",
    'grep -n "cd repo && git add ." tests/test_x.py',
    "grep -En '(git add --all)|(git add -A)' hooks/hooks.json",
    "echo 'BLOCKED; git add -A is refused'",
    'git commit -m "wip; git add . comes later"',
    "git commit -m 'Stage named paths\n\ngit add -A is refused by the hook'",
    "cat > notes.md <<'EOF'\nNever run:\ngit add -A\nEOF",
    "gh pr comment 5 --body 'the guard refuses\ngit add .'",
    "git log --grep '(git add -A)'",
]


@pytest.mark.parametrize(("command", "tool"), BULK_ADD_RUNS)
def test_bulk_git_add_is_blocked_in_any_spelling_or_place_the_shell_runs_it(command, tool):
    assert guard(tool, command) == BLOCKED


# The Terminal-panel tool runs its command in PowerShell on Windows and in the host's sh over SSH
# (Osasuwu/jarvis#2145 AC2), so the guards read it both ways. Each spelling is `git add` to one shell only.
@pytest.mark.parametrize("command", ["git add `-A", "git ad\\d -A"])
def test_bulk_git_add_in_the_terminal_tool_is_blocked_in_either_shell(command):
    assert guard(TERMINAL, command) == BLOCKED


@pytest.mark.parametrize("command", BULK_ADD_TEXT)
def test_bulk_git_add_named_in_text_is_not_a_git_add(command):
    assert guard("Bash", command) == PASSED


@pytest.mark.parametrize(
    "command", ["git add -A", "cd repo && git add .", "git status\ngit add --all"]
)
def test_bulk_git_add_is_blocked_when_the_guard_script_is_missing(tmp_path, command):
    assert guard("Bash", command, plugin_root=tmp_path) == BLOCKED


@pytest.mark.parametrize(
    "command",
    [
        "git add hooks/x.py tests/test_x.py",
        "git add --renormalize .",
        "git add -u",
        "git add .gitignore ./docs/a.md",
        'git commit -m "git add . was blocked"',
    ],
)
def test_named_path_git_add_passes(command):
    assert guard("Bash", command) == PASSED
