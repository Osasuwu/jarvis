"""AC3: .claude/settings.json must register the three standalone project hooks
(secret-scanner, protected-files, private_words) as PreToolUse hooks, loadable in a fresh
session, with commands anchored to $CLAUDE_PROJECT_DIR so they resolve
correctly in CI/Actions checkouts as well as local worktrees.
"""

import json
import re
from pathlib import Path

SETTINGS_PATH = Path(__file__).resolve().parent.parent.parent / ".claude" / "settings.json"

_COMMAND_RE = re.compile(r"^python \$CLAUDE_PROJECT_DIR/\.claude/hooks/([\w-]+\.py)$")


def _load_settings() -> dict:
    return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))


def _all_commands(settings: dict) -> list[str]:
    commands = []
    for entry in settings.get("hooks", {}).get("PreToolUse", []):
        for hook in entry.get("hooks", []):
            commands.append(hook["command"])
    return commands


def test_settings_file_is_valid_json():
    _load_settings()  # raises on parse failure


def test_settings_registers_exactly_three_distinct_hook_scripts():
    settings = _load_settings()
    commands = _all_commands(settings)
    assert commands, ".claude/settings.json must register at least one PreToolUse hook"

    scripts = set()
    for command in commands:
        match = _COMMAND_RE.match(command)
        assert match, (
            f"hook command not $CLAUDE_PROJECT_DIR-anchored under .claude/hooks/: {command!r}"
        )
        scripts.add(match.group(1))

    assert scripts == {"secret-scanner.py", "protected-files.py", "private_words.py"}, scripts


def test_edit_write_matcher_wires_both_scripts():
    settings = _load_settings()
    for entry in settings["hooks"]["PreToolUse"]:
        if entry["matcher"] == "Edit|Write|NotebookEdit":
            scripts = {_COMMAND_RE.match(h["command"]).group(1) for h in entry["hooks"]}
            assert scripts == {"secret-scanner.py", "protected-files.py"}
            return
    raise AssertionError("no Edit|Write|NotebookEdit matcher found in .claude/settings.json")


def test_github_write_matcher_wires_both_scanners():
    (entry,) = [
        e
        for e in _load_settings()["hooks"]["PreToolUse"]
        if e["matcher"].startswith("mcp__github__")
    ]
    scripts = {_COMMAND_RE.match(h["command"]).group(1) for h in entry["hooks"]}
    assert scripts == {"secret-scanner.py", "private_words.py"}
    assert re.fullmatch(entry["matcher"], "mcp__github__merge_pull_request")  # writes main's commit


def test_shell_matcher_wires_all_scripts_for_every_shell_tool():
    """Each tool that runs a shell command reaches every hook (#2145)."""
    settings = _load_settings()
    for entry in settings["hooks"]["PreToolUse"]:
        if entry["matcher"] == "Bash|PowerShell|mcp__terminal__run_in_terminal":
            scripts = {_COMMAND_RE.match(h["command"]).group(1) for h in entry["hooks"]}
            assert scripts == {"secret-scanner.py", "protected-files.py", "private_words.py"}
            return
    raise AssertionError(
        "no Bash|PowerShell|mcp__terminal__run_in_terminal matcher found in .claude/settings.json"
    )
