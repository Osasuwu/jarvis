"""pre_lock.py must hand the process judge the dialogue up to the decision's lock and nothing after.

The blinding is the whole point: if post-lock text leaks into the output, the process verdict is
judged with hindsight and /decision-retro grades outcomes twice.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "decision-retro" / "pre_lock.py"
_spec = importlib.util.spec_from_file_location("pre_lock", SCRIPT)
pre_lock = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pre_lock)

ENTRY = (
    "- 2026-10-01 — adopt plan X · why: cheaper · rejected: Y (slow) · reversible · confidence 0.7"
)
APPEND_CMD = f"cat >> decisions.md <<'EOF'\n{ENTRY}\nEOF"


def _user(text, ts="2026-10-01T10:00:00Z"):
    return {"type": "user", "timestamp": ts, "message": {"content": text}}


def _assistant(*blocks, sidechain=False, ts="2026-10-01T10:01:00Z"):
    return {
        "type": "assistant",
        "timestamp": ts,
        "isSidechain": sidechain,
        "message": {"content": list(blocks)},
    }


def _bash(cmd, tool_id="t1"):
    return {"type": "tool_use", "id": tool_id, "name": "Bash", "input": {"command": cmd}}


def _write(projects: Path, name: str, records: list[dict]) -> Path:
    path = projects / "proj" / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8"
    )
    return path


def _locking_session(projects: Path) -> Path:
    return _write(
        projects,
        "lock",
        [
            _user("should we adopt plan X?"),
            _assistant({"type": "text", "text": "PRE_LOCK_REASONING"}),
            _assistant(
                _bash(APPEND_CMD),
                {"type": "text", "text": "SAME_MESSAGE_AFTER_APPEND"},
            ),
            _user("POST_LOCK_USER it broke later"),
            _assistant({"type": "text", "text": "POST_LOCK_ASSISTANT"}),
        ],
    )


def test_dialogue_stops_at_the_append(tmp_path):
    path = _locking_session(tmp_path)

    out = pre_lock.pre_lock_dialogue(path, "adopt plan X")

    assert "should we adopt plan X?" in out
    assert "PRE_LOCK_REASONING" in out
    assert out.rstrip().endswith(f"JOURNAL_APPEND: {APPEND_CMD}")
    assert "SAME_MESSAGE_AFTER_APPEND" not in out
    assert "POST_LOCK" not in out


def test_only_the_appending_main_thread_session_matches(tmp_path):
    lock = _locking_session(tmp_path)
    _write(tmp_path, "mentions", [_user(f"quoting the entry: {ENTRY}")])
    _write(tmp_path, "reads", [_assistant(_bash("grep -n 'adopt plan X' decisions.md"))])
    _write(tmp_path, "subagent", [_assistant(_bash(APPEND_CMD), sidechain=True)])
    review = '- 2026-10-13 — review of 2026-10-01 "adopt plan X" — process sound · outcome held · deserved'
    _write(tmp_path, "retro", [_assistant(_bash(f"cat >> decisions.md <<'EOF'\n{review}\nEOF"))])

    assert pre_lock.find_sessions(tmp_path, "adopt plan X") == [lock]


def _subagent_file(projects: Path, *under: str) -> Path:
    """A transcript as the harness keeps it: every record a sidechain, the brief as its user text."""
    path = projects.joinpath("proj", "sess1234", "subagents", *under, "agent-a.jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    records = [
        dict(_user("BRIEF weigh plan X"), isSidechain=True),
        _assistant({"type": "text", "text": "PRE_LOCK_REASONING"}, sidechain=True),
        _assistant(_bash(APPEND_CMD), sidechain=True),
        _assistant({"type": "text", "text": "POST_LOCK_ASSISTANT"}, sidechain=True),
    ]
    path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8"
    )
    return path


def test_an_entry_only_a_subagent_wrote_is_found_and_cut_at_the_lock(tmp_path):
    direct = _subagent_file(tmp_path)
    in_workflow = _subagent_file(tmp_path, "workflows", "w1")

    assert pre_lock.find_sessions(tmp_path, "adopt plan X") == sorted(
        [direct, in_workflow], key=str
    )
    assert pre_lock.find_sessions(tmp_path, "adopt plan X", "other") == []

    in_workflow.unlink()
    assert pre_lock.find_sessions(tmp_path, "adopt plan X", "sess") == [direct]
    out = tmp_path / "out.txt"
    assert (
        pre_lock.main(
            ["--entry", "adopt plan X", "--out", str(out), "--projects-dir", str(tmp_path)]
        )
        == 0
    )
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# subagent agent-a of session sess1234\n")
    assert "USER: BRIEF weigh plan X" in text
    assert "PRE_LOCK_REASONING" in text
    assert "POST_LOCK" not in text


def test_a_main_thread_append_outranks_a_subagent_that_wrote_the_same_entry(tmp_path):
    lock = _locking_session(tmp_path)
    _subagent_file(tmp_path)

    assert pre_lock.find_sessions(tmp_path, "adopt plan X") == [lock]


def test_edit_and_powershell_writes_are_found_and_an_edit_shows_only_its_new_lines(tmp_path):
    older = "- 2026-09-01 — OLDER_ENTRY · why: x · reversible · confidence 0.5"
    edit = {
        "type": "tool_use",
        "id": "e1",
        "name": "Edit",
        "input": {
            "file_path": "/m/decisions.md",
            "old_string": older,
            "new_string": f"{older}\n{ENTRY}",
        },
    }
    lock = _write(tmp_path, "lock", [_user("adopt plan X?"), _assistant(edit)])
    powershell = _bash(f'Add-Content -Path decisions.md -Value "{ENTRY}"')
    powershell["name"] = "PowerShell"
    ps_lock = _write(tmp_path, "pslock", [_assistant(powershell, ts="2026-10-02T10:00:00Z")])
    carry = dict(
        edit,
        input={"file_path": "/m/decisions.md", "old_string": ENTRY, "new_string": f"{ENTRY}\nmore"},
    )
    _write(tmp_path, "carry", [_assistant(carry)])

    assert pre_lock.find_sessions(tmp_path, "adopt plan X") == [lock, ps_lock]
    assert (
        pre_lock.pre_lock_dialogue(lock, "adopt plan X")
        .rstrip()
        .endswith(f"JOURNAL_APPEND: {ENTRY}")
    )


def test_a_write_of_a_repo_decision_file_is_found(tmp_path):
    answer = "AGENTS.md is the only project rules file"
    body = f"---\nslug: agents-md\n---\n\n## Ответ\n\n{answer}\n"
    write = {
        "type": "tool_use",
        "id": "w1",
        "name": "Write",
        "input": {"file_path": "/r/docs/decisions/2026-10-01-agents-md.md", "content": body},
    }
    lock = _write(tmp_path, "lock", [_user("one rules file?"), _assistant(write)])
    other = dict(
        write,
        input={"file_path": "/r/docs/decisions-notes/2026-10-01-agents-md.md", "content": body},
    )
    _write(tmp_path, "notes", [_assistant(other)])

    assert pre_lock.find_sessions(tmp_path, answer) == [lock]


def test_several_writers_are_listed_earliest_write_first(tmp_path):
    late = _write(tmp_path, "a-late", [_assistant(_bash(APPEND_CMD), ts="2026-10-05T10:00:00Z")])
    early = _write(tmp_path, "b-early", [_assistant(_bash(APPEND_CMD), ts="2026-10-01T10:00:00Z")])

    assert pre_lock.find_sessions(tmp_path, "adopt plan X") == [early, late]


def test_a_handoff_read_and_its_result_reach_the_dialogue(tmp_path):
    def result(tool_id, text):
        return {
            "type": "user",
            "timestamp": "2026-10-01T10:00:30Z",
            "message": {
                "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": text}]
            },
        }

    path = _write(
        tmp_path,
        "lock",
        [
            _assistant(_bash("cat retro/HANDOFF.md", tool_id="h1"), ts="2026-10-01T10:00:10Z"),
            result("h1", "HANDOFF_BODY weigh X against Y"),
            _assistant(_bash("ls retro", tool_id="l1"), ts="2026-10-01T10:00:20Z"),
            result("l1", "UNRELATED_LISTING"),
            _assistant(_bash(APPEND_CMD)),
        ],
    )

    out = pre_lock.pre_lock_dialogue(path, "adopt plan X")

    assert "RESULT<Bash>: HANDOFF_BODY weigh X against Y" in out
    assert "UNRELATED_LISTING" not in out


def test_entry_with_quotes_matches_a_quote_free_substring(tmp_path):
    quoted = (
        '- 2026-10-01 — read the AC as "no stale claims" · why: x · reversible · confidence 0.7'
    )
    lock = _write(
        tmp_path, "lock", [_assistant(_bash(f"cat >> decisions.md <<'EOF'\n{quoted}\nEOF"))]
    )

    assert pre_lock.find_sessions(tmp_path, "read the AC as no stale claims") == [lock]
    assert pre_lock.find_sessions(tmp_path, 'read the AC as "no stale claims') == [lock]


def test_exit_codes(tmp_path):
    out = tmp_path / "out.txt"
    args = ["--entry", "adopt plan X", "--out", str(out), "--projects-dir", str(tmp_path)]

    assert pre_lock.main(args) == 1
    assert not out.exists()

    _locking_session(tmp_path)
    assert pre_lock.main(args) == 0
    assert out.read_text(encoding="utf-8").startswith("# session lock\n")

    assert pre_lock.main([*args, "--prior", "nosuch"]) == 3

    _write(tmp_path, "relock", [_assistant(_bash(APPEND_CMD))])
    assert pre_lock.main(args) == 2


def test_session_prefix_picks_one_of_several_appenders(tmp_path):
    _locking_session(tmp_path)
    relock = _write(tmp_path, "relock", [_assistant(_bash(APPEND_CMD))])

    assert pre_lock.find_sessions(tmp_path, "adopt plan X", "rel") == [relock]


def test_prior_session_is_prepended_and_cut_at_the_lock(tmp_path):
    _locking_session(tmp_path)  # appends the entry at 10:01
    _write(
        tmp_path,
        "handoff",
        [
            _user("PRIOR_BEFORE weigh plan X against Y", ts="2026-10-01T10:00:00Z"),
            _assistant(
                {"type": "text", "text": "PRIOR_AFTER plan X failed"}, ts="2026-10-01T10:05:00Z"
            ),
        ],
    )
    out = tmp_path / "out.txt"

    code = pre_lock.main(
        [
            "--entry",
            "adopt plan X",
            "--out",
            str(out),
            "--projects-dir",
            str(tmp_path),
            "--prior",
            "hand",
        ]
    )

    text = out.read_text(encoding="utf-8")
    assert code == 0
    assert text.startswith("# prior session handoff\n")
    assert "PRIOR_BEFORE weigh plan X against Y" in text
    assert "PRIOR_AFTER" not in text
    assert (
        text.index("PRIOR_BEFORE")
        < text.index("# session lock\n")
        < text.index("PRE_LOCK_REASONING")
    )
