"""PostToolUse hook that reports memory-file bound breaches.

User-level CLAUDE.md § Memory sets byte bounds for the memory dirs: `~/.claude/projects/*/memory/`
and the synced store's `~/.claude/memory-store/memory/<owner>/<repo>/`. The hook
is what makes them more than prose. Each test runs the real `hooks/memory-bounds-check.py` (and, for the
registration test, the real command from `hooks/hooks.json`) against synthetic memory files under a
temp HOME - never the developer's real memory.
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
HOOK = REPO_ROOT / "hooks" / "memory-bounds-check.py"
HOOKS = REPO_ROOT / "hooks" / "hooks.json"
BASH = shutil.which("bash")


def memory_dir(home: Path, project: str = "p") -> Path:
    d = home / ".claude" / "projects" / project / "memory"
    d.mkdir(parents=True, exist_ok=True)
    return d


def store_dir(home: Path, owner: str = "Foo", repo: str = "bar") -> Path:
    """A project's directory in the synced memory store."""
    d = home / ".claude" / "memory-store" / "memory" / owner / repo
    d.mkdir(parents=True, exist_ok=True)
    return d


def run_hook(home: Path, tool: str, tool_input: dict, store: Path | None = None) -> str:
    """The additionalContext the hook returns to the agent, "" when it stays silent.

    `store` relocates the synced store through `$JARVIS_MEMORY_STORE`; without it the variable is
    removed, so a developer's own setting never leaks in."""
    payload = {"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": tool_input}
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "PYTHONUTF8": "1"}
    env.pop("JARVIS_MEMORY_STORE", None)
    if store is not None:
        env["JARVIS_MEMORY_STORE"] = str(store)
    proc = subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env=env,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr.decode()
    out = proc.stdout.decode("utf-8")
    if not out.strip():
        return ""
    body = json.loads(out)["hookSpecificOutput"]
    assert body["hookEventName"] == "PostToolUse"
    return body["additionalContext"]


def put(path: Path, text: str) -> None:
    """Exact bytes: write_text turns LF into CRLF on Windows and moves the sizes."""
    path.write_bytes(text.encode("utf-8"))


def edited(path: Path) -> dict:
    return {"file_path": str(path), "old_string": "a", "new_string": "b"}


def line_of(n_bytes: int, prefix: str = "- 2026-10-01 ") -> str:
    """One journal line of exactly n_bytes bytes, newline included."""
    return prefix + "x" * (n_bytes - len(prefix) - 1) + "\n"


def lines_of_total(n_lines: int, n_bytes: int) -> str:
    """n_lines lines, n_bytes bytes in all."""
    body = ["l" * 9 + "\n"] * (n_lines - 1)
    last = n_bytes - sum(len(x) for x in body)
    return "".join(body) + "z" * (last - 1) + "\n"


# --- breaches are reported with file, size and bound -------------------------------------------


def test_decisions_over_50000_bytes_names_file_size_and_bound(tmp_path):
    f = memory_dir(tmp_path) / "decisions.md"
    put(f, line_of(500) * 99 + line_of(511))
    assert f.stat().st_size == 50_011

    msg = run_hook(tmp_path, "Edit", edited(f))

    assert str(f) in msg
    assert "50011 bytes" in msg
    assert "50000" in msg


def test_size_is_counted_in_bytes_not_characters(tmp_path):
    f = memory_dir(tmp_path) / "decisions.md"
    # 26 000 Cyrillic characters = 52 000 bytes: under 50 000 characters, over 50 000 bytes.
    entries = ["- 2026-10-01 " + "ж" * 499 + "\n"] * 52
    put(f, "".join(entries))
    assert len(f.read_text(encoding="utf-8")) < 50_000 < f.stat().st_size

    msg = run_hook(tmp_path, "Write", {"file_path": str(f), "content": "ignored"})

    assert f"{f.stat().st_size} bytes" in msg


def test_memory_index_over_150_lines_reports_line_count(tmp_path):
    f = memory_dir(tmp_path) / "MEMORY.md"
    put(f, lines_of_total(151, 3000))

    msg = run_hook(tmp_path, "Edit", edited(f))

    assert str(f) in msg
    assert "151 lines" in msg
    assert "150" in msg


def test_memory_index_over_20000_bytes_reports_size(tmp_path):
    f = memory_dir(tmp_path) / "MEMORY.md"
    put(f, lines_of_total(100, 20_001))

    msg = run_hook(tmp_path, "Edit", edited(f))

    assert str(f) in msg
    assert "20001 bytes" in msg
    assert "20000" in msg
    assert "lines" not in msg


def test_topic_file_over_8000_bytes_reports_size(tmp_path):
    f = memory_dir(tmp_path) / "build-notes.md"
    put(f, lines_of_total(40, 8001))

    msg = run_hook(tmp_path, "Write", {"file_path": str(f), "content": "x"})

    assert str(f) in msg
    assert "8001 bytes" in msg
    assert "8000" in msg


def test_last_one_line_entry_over_1500_bytes_is_reported_not_the_older_ones(tmp_path):
    f = memory_dir(tmp_path) / "decisions.md"
    put(f, line_of(2000, "- 2026-09-01 ") + line_of(300, "- 2026-10-01 ") + line_of(1501))

    msg = run_hook(tmp_path, "Edit", edited(f))

    assert str(f) in msg
    assert "1501 bytes" in msg
    assert "1500" in msg
    assert "2000" not in msg


def test_last_block_entry_over_1500_bytes_is_reported(tmp_path):
    # A journal may use `## <date>` blocks: the entry is the heading plus its body.
    f = memory_dir(tmp_path) / "decisions.md"
    older = "## 2026-09-01 old\n" + "o" * 3000 + "\n"
    last = "## 2026-10-02 new\n" + "n" * 800 + "\n" + "m" * 800 + "\n"
    put(f, older + last)

    msg = run_hook(tmp_path, "Edit", edited(f))

    assert f"{len(last.encode())} bytes" in msg


# --- silent inside the bounds and outside the memory dirs ---------------------------------------


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("decisions.md", "".join(line_of(500) for _ in range(100))),  # 50 000 B exactly
        ("decisions.md", line_of(300, "- 2026-09-01 ") + line_of(1500)),  # last entry 1 500 B
        ("MEMORY.md", lines_of_total(150, 20_000)),
        ("build-notes.md", lines_of_total(40, 8000)),
    ],
    ids=["decisions-at-bound", "entry-at-bound", "index-at-bound", "topic-at-bound"],
)
def test_file_exactly_at_its_bound_is_silent(tmp_path, name, text):
    f = memory_dir(tmp_path) / name
    put(f, text)

    assert run_hook(tmp_path, "Edit", edited(f)) == ""


def test_archive_is_exempt_from_every_bound(tmp_path):
    f = memory_dir(tmp_path) / "decisions-archive.md"
    put(f, line_of(3000) * 100)

    assert run_hook(tmp_path, "Edit", edited(f)) == ""


def test_delegate_shadow_log_is_exempt_from_the_topic_bound(tmp_path):
    # The log of a closed /grill trial, a line per question, kept as its record.
    f = memory_dir(tmp_path) / "delegate-shadow.md"
    put(f, line_of(200) * 100)

    assert run_hook(tmp_path, "Edit", edited(f)) == ""


def test_the_loop_directory_in_the_store_is_not_a_memory_dir(tmp_path):
    # <store>/memory/weekly-retro/route/backlog.md has the <owner>/<repo>/<file> shape of a project's
    # dir, but it is the weekly routine's own record and only ever grows.
    f = store_dir(tmp_path, "weekly-retro", "route") / "backlog.md"
    put(f, line_of(1000) * 9)
    command = "cat >> ~/.claude/memory-store/memory/weekly-retro/route/backlog.md <<'EOF'\n- x\nEOF"

    assert run_hook(tmp_path, "Edit", edited(f)) == ""
    assert run_hook(tmp_path, "Bash", {"command": command}) == ""


def test_big_files_outside_the_memory_dirs_are_silent(tmp_path):
    memory_dir(tmp_path)  # the HOME has a real memory dir; the edited files are not in it
    outside = [
        tmp_path / ".claude" / "projects" / "p" / "decisions.md",
        tmp_path / "work" / "memory" / "decisions.md",
        tmp_path / ".claude" / "memory" / "decisions.md",
        tmp_path / ".claude" / "projects" / "p" / "memory" / "sub" / "decisions.md",
        tmp_path / ".claude" / "projects" / "p" / "memory" / "notes.txt",
        tmp_path / ".claude" / "projects" / "p" / "other" / "decisions.md",
        tmp_path / ".claude" / "memory-store" / "decisions.md",
        tmp_path / ".claude" / "memory-store" / "memory" / "Foo" / "decisions.md",
        tmp_path / ".claude" / "memory-store" / "memory" / "Foo" / "bar" / "sub" / "decisions.md",
    ]
    for f in outside:
        f.parent.mkdir(parents=True, exist_ok=True)
        put(f, "x" * 60_000)
        assert run_hook(tmp_path, "Edit", edited(f)) == "", f


def test_a_file_in_the_synced_store_is_checked_like_one_under_projects(tmp_path):
    f = store_dir(tmp_path) / "decisions.md"
    put(f, line_of(1000) * 51)

    msg = run_hook(tmp_path, "Edit", edited(f))

    assert str(f) in msg
    assert "51000 bytes" in msg


def test_relative_path_is_resolved_against_the_payload_cwd(tmp_path):
    f = memory_dir(tmp_path) / "decisions.md"
    put(f, line_of(1000) * 51)
    payload = {
        "tool_name": "Edit",
        "cwd": str(f.parent),
        "tool_input": {"file_path": "decisions.md", "old_string": "a", "new_string": "b"},
    }
    env = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path), "PYTHONUTF8": "1"}
    out = subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env=env,
    )

    assert "51000 bytes" in json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"]


# --- a store relocated by $JARVIS_MEMORY_STORE ---------------------------------


def relocated(tmp_path: Path, owner: str = "Foo", repo: str = "bar") -> tuple[Path, Path]:
    """(home, the project's dir in a store outside ~/.claude), as memory-sync's store_dir() finds it."""
    home = tmp_path / "home"
    d = tmp_path / "elsewhere" / "store" / "memory" / owner / repo
    d.mkdir(parents=True, exist_ok=True)
    return home, d


def test_an_edit_in_a_relocated_store_is_checked(tmp_path):
    home, d = relocated(tmp_path)
    f = d / "decisions.md"
    put(f, line_of(1000) * 51)
    store = tmp_path / "elsewhere" / "store"

    assert "51000 bytes" in run_hook(home, "Edit", edited(f), store=store)
    assert run_hook(home, "Edit", edited(f)) == ""  # unset: that dir is not the store


def test_the_default_store_is_not_watched_once_the_store_is_relocated(tmp_path):
    home, d = relocated(tmp_path)
    put(d / "decisions.md", line_of(1000) * 52)  # the real store: not what the command names
    f = store_dir(home) / "decisions.md"
    put(f, line_of(1000) * 51)
    store = tmp_path / "elsewhere" / "store"
    command = (
        "cat >> ~/.claude/memory-store/memory/Foo/bar/decisions.md <<'EOF'\n- 2026-10-17 x\nEOF"
    )

    assert run_hook(home, "Edit", edited(f), store=store) == ""
    assert run_hook(home, "Bash", {"command": command}, store=store) == ""


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        (
            "Bash",
            "cat >> \"$JARVIS_MEMORY_STORE/memory/Foo/bar/decisions.md\" <<'EOF'\n- 2026-10-17 x\nEOF",
        ),
        ("Bash", "echo x >> ${JARVIS_MEMORY_STORE}/memory/Foo/bar/decisions.md"),
        (
            "PowerShell",
            r'Add-Content -Path "$env:JARVIS_MEMORY_STORE\memory\Foo\bar\decisions.md" -Value x',
        ),
        ("PowerShell", r'Add-Content -Path "{literal}\memory\Foo\bar\decisions.md" -Value x'),
    ],
    ids=["bash-var", "bash-braced-var", "powershell-env", "literal-path"],
)
def test_a_command_writing_to_a_relocated_store_is_checked(tmp_path, tool, command):
    home, d = relocated(tmp_path)
    put(d / "decisions.md", line_of(1000) * 51)
    other = tmp_path / "elsewhere" / "store" / "memory" / "Foo" / "baz" / "decisions.md"
    other.parent.mkdir(parents=True)
    put(other, line_of(1000) * 52)
    store = tmp_path / "elsewhere" / "store"
    command = command.replace("{literal}", str(store).replace("/", "\\"))

    msg = run_hook(home, tool, {"command": command}, store=store)

    assert "51000 bytes" in msg
    assert "52000 bytes" not in msg  # only the project dir the command names


# --- Bash / PowerShell: the memory file is named in the command ---------------------------------


def test_bash_append_to_a_memory_file_reports_it(tmp_path):
    f = memory_dir(tmp_path, "proj-a") / "decisions.md"
    put(f, line_of(1000) * 51)
    command = "cat >> ~/.claude/projects/proj-a/memory/decisions.md <<'EOF'\n- 2026-10-16 x\nEOF"

    msg = run_hook(tmp_path, "Bash", {"command": command})

    assert str(f) in msg
    assert "51000 bytes" in msg


def test_powershell_windows_path_is_recognised(tmp_path):
    f = memory_dir(tmp_path, "proj-a") / "decisions.md"
    put(f, line_of(1000) * 51)
    command = r'Add-Content -Path "$env:USERPROFILE\.claude\projects\proj-a\memory\decisions.md" -Value "x"'

    assert "51000 bytes" in run_hook(tmp_path, "PowerShell", {"command": command})


def test_bash_cd_into_memory_then_write_by_bare_name_reports_it(tmp_path):
    f = memory_dir(tmp_path, "proj-a") / "decisions.md"
    put(f, line_of(1000) * 51)
    other = memory_dir(tmp_path, "proj-a") / "lessons.md"
    put(other, "x" * 9000)
    command = "cd ~/.claude/projects/proj-a/memory && echo '- 2026-10-16 y' >> decisions.md"

    msg = run_hook(tmp_path, "Bash", {"command": command})

    assert str(f) in msg
    assert str(other) not in msg  # only the file the command names


def test_bash_rotation_script_over_a_glob_checks_every_file_it_may_write(tmp_path):
    big = memory_dir(tmp_path, "proj-a") / "lessons.md"
    put(big, "x" * 9000)
    command = "for f in ~/.claude/projects/*/memory/*.md; do sed -i 's/a/b/' \"$f\"; done"

    assert "9000 bytes" in run_hook(tmp_path, "Bash", {"command": command})


def test_bash_append_to_a_store_file_reports_it(tmp_path):
    f = store_dir(tmp_path) / "decisions.md"
    put(f, line_of(1000) * 51)
    other = store_dir(tmp_path, "Foo", "baz") / "decisions.md"
    put(other, line_of(1000) * 52)
    command = (
        "cat >> ~/.claude/memory-store/memory/Foo/bar/decisions.md <<'EOF'\n- 2026-10-17 x\nEOF"
    )

    msg = run_hook(tmp_path, "Bash", {"command": command})

    assert str(f) in msg
    assert str(other) not in msg  # only the project dir the command names


def test_powershell_rotation_over_the_store_glob_checks_every_file_it_may_write(tmp_path):
    big = store_dir(tmp_path, "Foo", "baz") / "lessons.md"
    put(big, "x" * 9000)
    command = r'Get-ChildItem "$env:USERPROFILE\.claude\memory-store\memory\*\*\*.md" | Set-Content -Value x'

    assert "9000 bytes" in run_hook(tmp_path, "PowerShell", {"command": command})


def test_read_only_bash_on_a_memory_dir_is_silent(tmp_path):
    f = memory_dir(tmp_path, "proj-a") / "lessons.md"
    put(f, "x" * 9000)
    command = "wc -c ~/.claude/projects/proj-a/memory/*.md"

    assert run_hook(tmp_path, "Bash", {"command": command}) == ""


def test_bash_not_mentioning_a_memory_dir_is_silent_even_with_a_big_file_present(tmp_path):
    f = memory_dir(tmp_path, "proj-a") / "decisions.md"
    put(f, "x" * 60_000)

    assert run_hook(tmp_path, "Bash", {"command": "ls -la && echo done >> out.txt"}) == ""


# --- never breaks the session -------------------------------------------------------------------


def test_unreadable_payload_exits_zero_silently(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path)}
    proc = subprocess.run(
        [sys.executable, str(HOOK)], input=b"not json", capture_output=True, env=env
    )
    assert (proc.returncode, proc.stdout) == (0, b"")


def test_missing_edited_file_is_silent(tmp_path):
    f = memory_dir(tmp_path) / "decisions.md"
    assert run_hook(tmp_path, "Edit", edited(f)) == ""


# --- registered in hooks/hooks.json -------------------------------------------------------------


@pytest.mark.skipif(BASH is None, reason="hook commands run under bash")
def test_plugin_registers_the_hook_on_post_tool_use_and_it_runs(tmp_path):
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["PostToolUse"]
    f = memory_dir(tmp_path) / "decisions.md"
    put(f, line_of(1000) * 51)
    elsewhere = tmp_path / "notes" / "decisions.md"
    elsewhere.parent.mkdir()
    put(elsewhere, "x" * 60_000)

    def contexts(tool: str, tool_input: dict) -> list[str]:
        stdin = json.dumps(
            {"hook_event_name": "PostToolUse", "tool_name": tool, "tool_input": tool_input}
        )
        env = {
            **os.environ,
            "HOME": str(tmp_path),
            "USERPROFILE": str(tmp_path),
            "PYTHONUTF8": "1",
            "CLAUDE_PLUGIN_ROOT": REPO_ROOT.as_posix(),
        }
        found = []
        for entry in entries:
            if not re.fullmatch(entry["matcher"], tool):
                continue
            for h in entry["hooks"]:
                out = subprocess.run(
                    [BASH, "-c", h["command"]],
                    input=stdin.encode(),
                    capture_output=True,
                    env=env,
                    timeout=30,
                )
                assert out.returncode == 0, out.stderr.decode()
                if out.stdout.strip():
                    found.append(json.loads(out.stdout)["hookSpecificOutput"]["additionalContext"])
        return found

    for tool in ("Edit", "Write", "Bash", "PowerShell"):
        tool_input = {"command": f"echo x >> {f}"} if tool in ("Bash", "PowerShell") else edited(f)
        reported = contexts(tool, tool_input)
        assert len(reported) == 1 and "51000 bytes" in reported[0], tool
    assert contexts("Edit", edited(elsewhere)) == []
