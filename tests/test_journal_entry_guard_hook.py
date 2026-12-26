"""PreToolUse hook that blocks a decision entry whose `counter:` lacks its source and timing.

Each test runs the real `hooks/journal-entry-guard.py` as a subprocess, with the payload Claude Code
sends on stdin. These are the hook's main cases on its own; `tests/test_settings_hooks.py`, where the
repo has it, runs the quoting edge cases through the command registered in `hooks/hooks.json`.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parent.parent / "hooks" / "journal-entry-guard.py"
JOURNAL = "~/.claude/projects/p/memory/decisions.md"

NO_COUNTER = (
    "- 2026-01-10 — adopt X · why: cheaper · rejected: Y (slow) · reversible · confidence 0.7"
)
SOURCED = NO_COUNTER.replace(
    " · rejected:", " · counter: agent, at journaling — none raised · rejected:"
)
BARE = NO_COUNTER.replace(" · rejected:", " · counter: Y is safer → measured · rejected:")


def run_raw(stdin: bytes) -> tuple[int, str]:
    proc = subprocess.run([sys.executable, str(HOOK)], input=stdin, capture_output=True, timeout=30)
    return proc.returncode, proc.stderr.decode("utf-8")


def guard(tool: str, **tool_input: str) -> tuple[int, str]:
    """(exit code, stderr) of the hook for one tool call; exit 2 blocks the call."""
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input}
    return run_raw(json.dumps(payload).encode())


def append(line: str) -> str:
    return f"cat >> {JOURNAL} <<'EOF'\n{line}\nEOF"


def test_an_entry_without_a_counter_is_blocked_and_the_example_shown_is_accepted():
    code, message = guard("Bash", command=append(NO_COUNTER))
    assert code == 2
    assert message.startswith(
        "BLOCKED: decision entry needs `· counter: <user|agent|critic>, <before lock|at journaling>"
        " — <objection> → <answer>`"
    )
    [example] = re.findall(r"A valid entry: `([^`]+)`", message)
    assert guard("Bash", command=append(example)) == (0, "")
    # It passes on its counter, not because the guard takes it for no entry at all.
    assert guard("Bash", command=append(re.sub(r" · counter: .*?(?= · )", "", example)))[0] == 2


def test_a_counter_without_source_and_timing_is_blocked_and_quoted():
    code, message = guard("Bash", command=append(BARE))
    assert code == 2
    assert message.endswith(
        ": · counter: Y is safer → measured · rejected: Y (slow) · reversible · confidence 0.7\n"
    )


def test_every_source_and_timing_passes():
    for source in ("user", "agent", "critic"):
        for timing in ("before lock", "at journaling"):
            entry = SOURCED.replace("agent, at journaling", f"{source}, {timing}")
            assert guard("Bash", command=append(entry)) == (0, ""), (source, timing)


def test_a_counter_the_answer_only_quotes_is_not_the_entrys_own():
    quoted = "adopt X, the `· counter: agent, at journaling — none raised` form"
    code, message = guard("Bash", command=append(NO_COUNTER.replace("adopt X", quoted)))
    assert code == 2
    assert "is not the entry's own field" in message


def test_lines_that_are_no_decision_entry_and_commands_that_only_read_pass():
    review = (
        '- 2026-02-10 — review of 2026-01-10 "adopt X" — process sound · outcome held · by user'
    )
    assert guard("Bash", command=append(review)) == (0, "")
    assert guard("Bash", command=f"grep -n '{NO_COUNTER}' {JOURNAL}") == (0, "")
    assert guard("Write", file_path="/nonexistent/notes.md", content=NO_COUNTER) == (0, "")


def test_every_tool_that_writes_the_journal_is_checked():
    calls = [
        ("PowerShell", {"command": f'Add-Content -Path "{JOURNAL}" -Value "{BARE}"'}),
        ("mcp__terminal__run_in_terminal", {"command": append(BARE)}),
        ("Edit", {"file_path": JOURNAL, "old_string": "", "new_string": BARE}),
        ("Write", {"file_path": "/nonexistent/decisions.md", "content": BARE}),
        # A file name split by quotes is still the journal's.
        ("Bash", {"command": f'echo "{BARE}" >> ~/.claude/projects/p/memory/deci""sions.md'}),
    ]
    codes = [(tool, guard(tool, **tool_input)[0]) for tool, tool_input in calls]
    assert codes == [(tool, 2) for tool, _ in calls]


def test_only_the_lines_a_write_adds_are_checked(tmp_path):
    """Entries already in the journal, or moved from it into the archive, keep the form they have."""
    journal, archive = tmp_path / "decisions.md", tmp_path / "decisions-archive.md"
    journal.write_text(f"{BARE}\n", encoding="utf-8")
    assert guard("Write", file_path=str(journal), content=f"{BARE}\n{SOURCED}\n") == (0, "")
    assert guard("Write", file_path=str(archive), content=f"{BARE}\n") == (0, "")
    new = BARE.replace("adopt X", "adopt Z")
    assert guard("Write", file_path=str(journal), content=f"{BARE}\n{new}\n")[0] == 2


def test_an_event_the_guard_cannot_read_is_blocked():
    code, message = run_raw(b"not json")
    assert code == 2
    assert message.startswith("BLOCKED (journal-entry-guard): guard error, call blocked: ")


def test_a_written_decision_is_shown_the_recorded_ones_nearest_to_it(tmp_path):
    """The writer learns of an older decision on the same thing while naming it is still cheap."""
    journal = tmp_path / "memory" / "octo-org" / "service" / "decisions.md"
    journal.parent.mkdir(parents=True)
    old = SOURCED.replace("2026-01-10 — adopt X", "2026-01-05 — the cache is cleared at midnight")
    journal.write_text(
        old + "\n" + SOURCED.replace("adopt X", "retries back off twice") + "\n", encoding="utf-8"
    )
    hooks = tmp_path / "plugin" / "hooks"
    shutil.copytree(HOOK.parent, hooks, ignore=shutil.ignore_patterns("__pycache__"))

    def context(tool: str, **tool_input: str) -> str:
        payload = {"tool_name": tool, "tool_input": tool_input, "cwd": str(tmp_path)}
        proc = subprocess.run(
            [sys.executable, str(hooks / HOOK.name)],
            input=json.dumps(payload).encode(),
            capture_output=True,
            timeout=30,
            cwd=str(tmp_path),
            env={**os.environ, "JARVIS_MEMORY_STORE": str(tmp_path)},
        )
        assert proc.returncode == 0, proc.stderr
        return (
            json.loads(proc.stdout)["hookSpecificOutput"]["additionalContext"]
            if proc.stdout.strip()
            else ""
        )

    kept = append(SOURCED.replace("adopt X", "the cache is kept overnight"))
    near = f"- 2026-01-05 — the cache is cleared at midnight (`{journal.as_posix()}`)"
    shown = context("Bash", command=kept)
    assert near in shown and "retries back off" not in shown
    assert (
        context("Bash", command=append("- 2026-01-10 — claim octo-org/service#4 the cache")) == ""
    )
    # A decision in a repo's own docs/decisions/, whose format this guard does not check, is searched alike.
    folder = f"{tmp_path.as_posix()}/mill/docs/decisions"
    assert near in context(
        "Write",
        file_path=f"{folder}/2026-01-10-cache.md",
        content="## Answer\n\nThe cache stays.\n",
    )
    assert near in context(
        "Edit",
        file_path=f"{folder}/2026-Q1.md",
        old_string="x",
        new_string="x\n\n## 2026-01-10 — the cache stays\n",
    )
    # The search cannot run: said, never blocked and never silent.
    (hooks / "journal_news.py").unlink()
    assert "could not be searched (ModuleNotFoundError" in context("Bash", command=kept)
