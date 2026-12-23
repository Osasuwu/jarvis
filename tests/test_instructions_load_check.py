"""User-level stub @imports are checked as loaded, not only as written (Osasuwu/jarvis#2136).

`~/.claude/CLAUDE.md` is a stub of `@import` lines; a check on their form stayed green while two
mid-prose imports silently never loaded for months. `hooks/instructions-load-check.py log` runs on
`InstructionsLoaded` and appends each load to a bounded log; `check` runs on `Stop` and warns when
an import of the user CLAUDE.md loaded this session has no load of its own. InstructionsLoaded
output is discarded by Claude Code, which is why the warning comes from the second hook.

Payload shape: code.claude.com/docs/en/hooks.md (InstructionsLoaded input), checked against a
real `claude -p` run on 2026-10-20 (Claude Code 2.1.302): the stub arrives as
`memory_type: User`, `load_reason: session_start`; each import as `load_reason: include` with
`parent_file_path` set to the stub. Every test runs the real script, against a synthetic stub
under a temp HOME and a temp `CLAUDE_PLUGIN_DATA`: never the developer's real files.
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
HOOK = REPO_ROOT / "hooks" / "instructions-load-check.py"
HOOKS = REPO_ROOT / "hooks" / "hooks.json"


def git_bash() -> str | None:
    """The bash Claude Code runs hooks under: CLAUDE_CODE_GIT_BASH_PATH, else Git for Windows'
    bash, else bash on PATH. On Windows a PATH lookup can find System32's WSL launcher, which runs
    the command in a Linux distro that has neither these paths nor this Python, so it is skipped."""
    configured = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH", "")
    if configured and Path(configured).is_file():
        return configured
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            root = Path(git).resolve().parent.parent
            for candidate in (root / "bin" / "bash.exe", root / "usr" / "bin" / "bash.exe"):
                if candidate.is_file():
                    return str(candidate)
    found = shutil.which("bash")
    if found and os.name == "nt" and "system32" in found.lower():
        return None
    return found


BASH = git_bash()
SESSION = "11111111-2222-3333-4444-555555555555"


def env_for(home: Path, data: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    return {**env, "HOME": str(home), "USERPROFILE": str(home), "CLAUDE_PLUGIN_DATA": str(data)}


def run(mode: str, payload: dict | str, home: Path, data: Path) -> subprocess.CompletedProcess:
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(
        [sys.executable, str(HOOK), mode],
        input=stdin.encode(),
        capture_output=True,
        env=env_for(home, data),
        cwd=str(home),
        timeout=30,
    )


def setup(tmp_path: Path) -> tuple[Path, Path, Path, Path, Path]:
    """(home, data dir, stub, imported CLAUDE.md, imported CONDUCT.md): a stub whose two bare imports
    point at a marketplace checkout, as the real stub does."""
    home, data = tmp_path / "home", tmp_path / "data"
    market = home / ".claude" / "plugins" / "marketplaces" / "market"
    market.mkdir(parents=True)
    data.mkdir()
    rules, soul = market / "CLAUDE.md", market / "CONDUCT.md"
    rules.write_text("# rules\n", encoding="utf-8")
    soul.write_text("# conduct\n", encoding="utf-8")
    stub = home / ".claude" / "CLAUDE.md"
    stub.write_text(
        "# User-level CLAUDE.md — stub\n\nKeep the imports bare, e.g. `@not/an/import.md`, not `see @spanned/not/an/import.md`.\n"
        "Mail noreply@example.com.\n\n```\n@fenced/not/an/import.md\n```\n\n"
        f"@{rules.as_posix()}\n\n@~/.claude/plugins/marketplaces/market/CONDUCT.md\n",
        encoding="utf-8",
    )
    return home, data, stub, rules, soul


def load(
    path: Path,
    reason: str,
    parent: Path | None = None,
    session: str = SESSION,
    memory_type: str = "User",
) -> dict:
    payload = {
        "session_id": session,
        "transcript_path": "/t.jsonl",
        "cwd": "/w",
        "hook_event_name": "InstructionsLoaded",
        "file_path": str(path),
        "memory_type": memory_type,
        "load_reason": reason,
    }
    if parent is not None:
        payload["parent_file_path"] = str(parent)
    return payload


def stop(session: str = SESSION) -> dict:
    return {
        "session_id": session,
        "transcript_path": "/t.jsonl",
        "cwd": "/w",
        "hook_event_name": "Stop",
        "stop_hook_active": False,
    }


def warning(proc: subprocess.CompletedProcess) -> str:
    """The text the user is shown at Stop: "" when silent."""
    assert proc.returncode == 0, proc.stderr.decode()
    out = proc.stdout.decode("utf-8")
    if not out.strip():
        return ""
    body = json.loads(out)
    assert set(body) == {"systemMessage"}, (
        body
    )  # no decision/additionalContext: Stop must not continue
    assert body["systemMessage"], "an empty systemMessage is output, not silence"
    return body["systemMessage"]


def expected_warning(stub: Path, missing: list[Path]) -> str:
    return "\n".join(
        [
            f"Instruction imports: {len(missing)} @import(s) in {stub} did not load this session. "
            "Check that each file exists and its import sits outside backticks, on its own line."
        ]
        + [f"- {p}" for p in missing]
    )


def test_warns_naming_the_import_that_did_not_load(tmp_path):
    home, data, stub, rules, soul = setup(tmp_path)
    for payload in (load(stub, "session_start"), load(rules, "include", stub)):
        assert run("log", payload, home, data).returncode == 0
    assert warning(run("check", stop(), home, data)) == expected_warning(stub, [soul])


def test_silent_when_every_import_loaded(tmp_path):
    home, data, stub, rules, soul = setup(tmp_path)
    for payload in (
        load(stub, "session_start"),
        load(rules, "include", stub),
        load(soul, "include", stub),
    ):
        run("log", payload, home, data)
    assert warning(run("check", stop(), home, data)) == ""


def test_loads_of_another_session_do_not_count(tmp_path):
    """Sessions run in parallel and share the log: an import that loaded in a sibling session
    says nothing about this one."""
    home, data, stub, rules, soul = setup(tmp_path)
    for payload in (
        load(stub, "session_start"),
        load(rules, "include", stub),
        load(soul, "include", stub, session="other"),
    ):
        run("log", payload, home, data)
    assert warning(run("check", stop(), home, data)) == expected_warning(stub, [soul])


def test_a_load_with_another_parent_does_not_count(tmp_path):
    """The same file loaded for another reason (a session inside the marketplace checkout loads
    its CLAUDE.md as project instructions) is not the stub's import resolving."""
    home, data, stub, rules, soul = setup(tmp_path)
    for payload in (
        load(stub, "session_start"),
        load(rules, "include", stub),
        load(soul, "session_start"),
    ):
        run("log", payload, home, data)
    assert warning(run("check", stop(), home, data)) == expected_warning(stub, [soul])


def test_a_mid_prose_import_is_expected_too(tmp_path):
    """The failure the check exists for: two imports sat mid-prose for months and never loaded.
    An `@path` after prose on its line is an import that owes a load, so its absence warns."""
    home, data, stub, rules, soul = setup(tmp_path)
    stub.write_text(
        stub.read_text(encoding="utf-8")
        + "\nBounds and rotation live in @reference/memory-bounds.md too.\n",
        encoding="utf-8",
    )
    for payload in (
        load(stub, "session_start"),
        load(rules, "include", stub),
        load(soul, "include", stub),
    ):
        run("log", payload, home, data)
    missing = (
        stub.parent / "reference" / "memory-bounds.md"
    )  # relative to the stub, as Claude Code resolves it
    assert warning(run("check", stop(), home, data)) == expected_warning(stub, [missing])


def test_warns_once_per_session(tmp_path):
    """Stop fires after every turn; the warning is shown at the first one only."""
    home, data, stub, rules, soul = setup(tmp_path)
    run("log", load(stub, "session_start"), home, data)
    assert warning(run("check", stop(), home, data)) == expected_warning(stub, [rules, soul])
    assert warning(run("check", stop(), home, data)) == ""


def test_silent_when_the_stub_itself_did_not_load(tmp_path):
    """A session started without user settings (`--setting-sources project`) loads no stub, so
    it owes no imports either. The project's own CLAUDE.md, whose import did not load either, is
    not the stub."""
    home, data, stub, rules, _ = setup(tmp_path)
    project = tmp_path / "proj" / "CLAUDE.md"
    project.parent.mkdir()
    project.write_text(f"@{rules.as_posix()}\n", encoding="utf-8")
    run("log", load(project, "session_start", memory_type="Project"), home, data)
    assert warning(run("check", stop(), home, data)) == ""


def logger_down(stub: Path, data: Path) -> str:
    return (
        f"Instruction imports: no instruction load was logged this session, so whether the "
        f"@imports in {stub} loaded is unknown. The InstructionsLoaded logger is not running: "
        "check that this Claude Code fires InstructionsLoaded, that hooks run under bash, and "
        f"that {data} is writable."
    )


MALFORMED = 'not json\n{"session_id": 3}\n'
OTHER_SESSION = (
    json.dumps(
        {
            "session_id": "other",
            "file_path": "/x/CLAUDE.md",
            "memory_type": "User",
            "load_reason": "session_start",
        }
    )
    + "\n"
)


@pytest.mark.parametrize(
    "log_text",
    [None, "", MALFORMED, OTHER_SESSION],
    ids=["missing", "empty", "malformed", "another-session"],
)
def test_warns_that_the_logger_is_not_running_when_nothing_was_logged(tmp_path, log_text):
    """A log with no load of this session while the stub exists: the logger never ran (a Claude
    Code without InstructionsLoaded, a non-bash hook shell, an unwritable log directory). The
    import check alone would be silent then, green while nothing is measured."""
    home, data, stub, *_ = setup(tmp_path)
    if log_text is not None:
        (data / "instructions-loaded.jsonl").write_text(log_text, encoding="utf-8")
    assert warning(run("check", stop(), home, data)) == logger_down(stub, data)
    assert warning(run("check", stop(), home, data)) == ""  # once per session


@pytest.mark.parametrize("log_text", [None, "", MALFORMED], ids=["missing", "empty", "malformed"])
def test_missing_empty_or_malformed_log_is_silent_without_a_stub(tmp_path, log_text):
    """No ~/.claude/CLAUDE.md, so nothing owes a load; bad stdin carries no session to check."""
    home, data, stub, *_ = setup(tmp_path)
    stub.unlink()
    if log_text is not None:
        (data / "instructions-loaded.jsonl").write_text(log_text, encoding="utf-8")
    assert warning(run("check", stop(), home, data)) == ""
    assert warning(run("check", "garbage", home, data)) == ""


def test_a_session_decided_at_its_first_stop_stays_decided_after_the_log_rotates(tmp_path):
    """The decision is kept outside the rotating log: once other sessions' loads have rotated
    this session's away, a later Stop must not read that as a logger that never ran."""
    home, data, stub, rules, soul = setup(tmp_path)
    for payload in (
        load(stub, "session_start"),
        load(rules, "include", stub),
        load(soul, "include", stub),
    ):
        run("log", payload, home, data)
    assert warning(run("check", stop(), home, data)) == ""
    filler = (
        json.dumps(load(tmp_path / ("x" * 200) / "CLAUDE.md", "nested_traversal", session="old"))
        + "\n"
    )
    for name in ("instructions-loaded.1.jsonl", "instructions-loaded.jsonl"):
        (data / name).write_text(filler * 10, encoding="utf-8")
    assert warning(run("check", stop(), home, data)) == ""


def test_decided_sessions_file_stays_bounded_and_keeps_the_newest(tmp_path):
    home, data, stub, rules, soul = setup(tmp_path)
    sessions = data / "instructions-load-check.sessions"
    sessions.write_text("".join(f"s{i}\n" for i in range(1000)), encoding="utf-8")
    run("log", load(stub, "session_start"), home, data)
    run("check", stop(), home, data)
    assert sessions.read_text(encoding="utf-8").splitlines() == [
        f"s{i}" for i in range(501, 1000)
    ] + [SESSION]


def variant(path: Path, form: str) -> str:
    if form == "dotdot":
        return str(path.parent / ".." / path.parent.name / path.name)
    text = str(path)  # windows: other drive-letter case, forward slashes
    return text[0].swapcase() + text[1:].replace("\\", "/")


@pytest.mark.parametrize(
    "form",
    [
        "dotdot",
        pytest.param(
            "windows",
            marks=pytest.mark.skipif(
                os.name != "nt", reason="case and slashes fold on Windows only"
            ),
        ),
    ],
)
def test_a_load_under_another_spelling_of_the_same_path_counts(tmp_path, form):
    """Claude Code reports paths in its own spelling (backslashes, the drive letter as it found
    it), not the stub's: the same file spelled another way is the same load."""
    home, data, stub, rules, soul = setup(tmp_path)
    run("log", load(stub, "session_start"), home, data)
    for path in (rules, soul):
        payload = load(path, "include", stub)
        payload.update(file_path=variant(path, form), parent_file_path=variant(stub, form))
        run("log", payload, home, data)
    assert warning(run("check", stop(), home, data)) == ""


def test_trailing_punctuation_is_part_of_the_import(tmp_path):
    """Claude Code strips no sentence punctuation: `@a.md,` asks for a file named `a.md,`, which
    does not load even when `a.md` exists."""
    home, data, stub, rules, soul = setup(tmp_path)
    (stub.parent / "reference").mkdir()
    for n in "abcd":
        (stub.parent / "reference" / f"{n}.md").write_text("x\n", encoding="utf-8")
    stub.write_text(
        stub.read_text(encoding="utf-8") + "\nSee @reference/a.md, then @reference/b.md; "
        "also @reference/c.md: and (see @reference/d.md).\n",
        encoding="utf-8",
    )
    for payload in (
        load(stub, "session_start"),
        load(rules, "include", stub),
        load(soul, "include", stub),
    ):
        run("log", payload, home, data)
    missing = [stub.parent / "reference" / name for name in ("a.md,", "b.md;", "c.md:", "d.md).")]
    assert warning(run("check", stop(), home, data)) == expected_warning(stub, missing)


def test_malformed_lines_do_not_hide_the_sessions_loads(tmp_path):
    """A torn or foreign line (a crash mid-write, a non-object) is skipped, not taken as the end
    of the log: the session's loads written after it still count."""
    home, data, stub, rules, soul = setup(tmp_path)
    (data / "instructions-loaded.jsonl").write_text('{"torn": \n[1]\n', encoding="utf-8")
    for payload in (load(stub, "session_start"), load(rules, "include", stub)):
        run("log", payload, home, data)
    assert warning(run("check", stop(), home, data)) == expected_warning(stub, [soul])


def test_log_stays_bounded_and_keeps_the_newest_loads(tmp_path):
    """The log rotates once past MAX_BYTES (256 KiB) into one older file: on disk it never holds
    more than two files' worth, and the current session's loads survive the rotation."""
    home, data, stub, rules, soul = setup(tmp_path)
    filler = load(tmp_path / ("x" * 200) / "CLAUDE.md", "nested_traversal", session="old")
    log = data / "instructions-loaded.jsonl"
    log.write_text((json.dumps(filler) + "\n") * 1400, encoding="utf-8")  # > 256 KiB
    for payload in (load(stub, "session_start"), load(rules, "include", stub)):
        run("log", payload, home, data)
    sizes = {p.name: p.stat().st_size for p in data.iterdir()}
    assert sorted(sizes) == ["instructions-loaded.1.jsonl", "instructions-loaded.jsonl"]
    assert sizes["instructions-loaded.jsonl"] < 4096
    assert warning(run("check", stop(), home, data)) == expected_warning(stub, [soul])


@pytest.mark.skipif(BASH is None, reason="hook commands run under bash")
def test_registered_commands_log_and_check_end_to_end(tmp_path):
    """The real commands from hooks/hooks.json: InstructionsLoaded logs every load reason (no
    matcher), Stop runs the check."""
    home, data, stub, rules, soul = setup(tmp_path)
    hooks = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]

    def commands(event: str, target: str) -> list[str]:
        return [
            h["command"]
            for entry in hooks.get(event, [])
            if re.fullmatch(entry.get("matcher", ".*") or ".*", target)
            for h in entry["hooks"]
            if "instructions-load-check" in h.get("command", "")
        ]

    env = {**env_for(home, data), "CLAUDE_PLUGIN_ROOT": REPO_ROOT.as_posix()}
    sh = lambda cmd, payload: subprocess.run(  # noqa: E731
        [BASH, "-c", cmd],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env=env,
        timeout=30,
    )
    for payload in (load(stub, "session_start"), load(rules, "include", stub)):
        (log_cmd,) = commands("InstructionsLoaded", payload["load_reason"])
        assert sh(log_cmd, payload).returncode == 0
    (check_cmd,) = commands("Stop", "")
    assert warning(sh(check_cmd, stop())) == expected_warning(stub, [soul])


# --- SessionStart: a stub import whose file does not exist ---------
# The stub imported a deleted SOUL.md, and the imports after it stopped loading unnoticed. `start`
# reads the stub at session start and names every import target that is not a file on disk.


def session_start() -> dict:
    return {
        "session_id": SESSION,
        "transcript_path": "/t.jsonl",
        "cwd": "/w",
        "hook_event_name": "SessionStart",
        "source": "startup",
    }


def start_context(proc: subprocess.CompletedProcess) -> str:
    """The context SessionStart hands the agent: "" when silent."""
    assert proc.returncode == 0, proc.stderr.decode()
    out = proc.stdout.decode("utf-8")
    if not out.strip():
        return ""
    body = json.loads(out)
    assert body["hookSpecificOutput"]["hookEventName"] == "SessionStart", body
    assert body["hookSpecificOutput"]["additionalContext"], "empty context is output, not silence"
    return body["hookSpecificOutput"]["additionalContext"]


def expected_dangling(stub: Path, missing: list[Path]) -> str:
    return "\n".join(
        [
            f"Instruction imports: {len(missing)} @import(s) in {stub} point at a file that does not "
            "exist, so they cannot load. Tell the user; fix the stub or restore the file."
        ]
        + [f"- {p}" for p in missing]
    )


def test_session_start_names_an_import_whose_file_does_not_exist(tmp_path):
    home, data, stub, rules, soul = setup(tmp_path)
    gone = rules.parent / "SOUL.md"
    stub.write_text(f"@{gone.as_posix()}\n\n" + stub.read_text(encoding="utf-8"), encoding="utf-8")
    soul.unlink()
    assert start_context(run("start", session_start(), home, data)) == expected_dangling(
        stub, [gone, soul]
    )


def test_session_start_is_silent_when_every_import_exists(tmp_path):
    home, data, stub, rules, soul = setup(tmp_path)
    assert start_context(run("start", session_start(), home, data)) == ""


# An @token counts the way Claude Code's own parser takes it
# (code.claude.com/docs/en/memory § Import additional files, and the issue's runs). Each case:
# files that exist under the stub's directory, the text put before the stub, and the paths
# (relative to the stub's directory) the session-start note must name, in file order.
PARSE_CASES = {
    # A backslash ends the path, so `ref\a.md` asks for `ref`, never for ref/a.md.
    "backslash ends the path": (["ref/a.md", "ref\\a.md"], "@ref\\a.md\n", ["ref"]),
    # `\ ` is an escaped space, the one backslash that does not end the path.
    "escaped space": (
        ["Design Docs/a.md"],
        "@Design\\ Docs/a.md and @Design\\ Docs/gone.md\n",
        ["Design Docs/gone.md"],
    ),
    # Everything from `#` is dropped: the file loads, a missing one is named without its anchor.
    "anchor dropped": (["ref/a.md"], "@ref/a.md#section\n@ref/gone.md#part\n", ["ref/gone.md"]),
    # Only `./`, `~/`, `/` or [A-Za-z0-9._-] start an import.
    "quoted and other starts": (
        [],
        "@\"ref/q.md\" @'ref/s.md' @(ref/p.md) @<ref/a.md> @~nobody/x.md @~\n"
        "@./ref/dot.md @_ref/u.md\n",
        ["ref/dot.md", "_ref/u.md"],
    ),
    # An indented code block is code; an indented line that continues a paragraph is not.
    "indented code block": (
        [],
        "Intro.\n\n    @ref/code.md\n\n\t@ref/tab.md\n\nText\n    @ref/cont.md\n",
        ["ref/cont.md"],
    ),
    # In a list item the code threshold is the item's content indent plus four.
    # Five or more spaces after the marker make the item's first line indented code.
    "list item": (
        [],
        "- item\n\n    @ref/item.md\n\n      @ref/item-code.md\n\nAfter.\n\n"
        "-      @ref/first-line-code.md\n",
        ["ref/item.md"],
    ),
    # A fence closes only on its own character, at least as long as the opener.
    "fence closers": (
        [],
        "```\n~~~\n@ref/in-fence.md\n```\n\n````\n```\n@ref/in-long.md\n````\n@ref/after.md\n",
        ["ref/after.md"],
    ),
    # Inside a blockquote the same rules apply to the quoted text.
    "blockquote": ([], "> see @ref/q.md\n>\n>     @ref/q-code.md\n", ["ref/q.md"]),
}


@pytest.mark.parametrize("files,text,missing", PARSE_CASES.values(), ids=PARSE_CASES.keys())
def test_session_start_reads_imports_as_claude_code_does(tmp_path, files, text, missing):
    home, data, stub, rules, soul = setup(tmp_path)
    for name in files:
        if "\\" in name and os.name == "nt":
            continue  # on Windows ref\a.md is ref/a.md, made above
        (stub.parent / name).parent.mkdir(parents=True, exist_ok=True)
        (stub.parent / name).write_text("x\n", encoding="utf-8")
    stub.write_text(text + "\n" + stub.read_text(encoding="utf-8"), encoding="utf-8")
    expected = expected_dangling(stub, [stub.parent / m for m in missing]) if missing else ""
    assert start_context(run("start", session_start(), home, data)) == expected


def test_a_missing_parser_module_exits_quietly(tmp_path):
    """A broken check must never break a session: the hook alone, without claude_imports.py
    beside it, exits 0 with no output instead of a traceback."""
    home, data, stub, rules, soul = setup(tmp_path)
    soul.unlink()  # with the parser present this stub gets a note
    alone = tmp_path / "alone" / HOOK.name
    alone.parent.mkdir()
    shutil.copy(HOOK, alone)
    proc = subprocess.run(
        [sys.executable, str(alone), "start"],
        input=json.dumps(session_start()).encode(),
        capture_output=True,
        env=env_for(home, data),
        cwd=str(home),
        timeout=30,
    )
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, b"", b"")


def test_session_start_is_silent_without_a_stub(tmp_path):
    home, data, stub, rules, soul = setup(tmp_path)
    stub.unlink()
    assert start_context(run("start", session_start(), home, data)) == ""


@pytest.mark.skipif(BASH is None, reason="hook commands run under bash")
def test_registered_session_start_command_reports_a_dangling_import(tmp_path):
    home, data, stub, rules, soul = setup(tmp_path)
    soul.unlink()
    hooks = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]
    (cmd,) = [
        h["command"]
        for entry in hooks["SessionStart"]
        if re.fullmatch(entry.get("matcher", ".*") or ".*", "startup")
        for h in entry["hooks"]
        if "instructions-load-check" in h.get("command", "")
    ]
    env = {**env_for(home, data), "CLAUDE_PLUGIN_ROOT": REPO_ROOT.as_posix()}
    proc = subprocess.run(
        [BASH, "-c", cmd],
        input=json.dumps(session_start()).encode(),
        capture_output=True,
        env=env,
        timeout=30,
    )
    assert start_context(proc) == expected_dangling(stub, [soul])
