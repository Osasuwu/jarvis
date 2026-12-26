"""SessionStart[compact] re-check-list hook.

Runs the real `hooks/post-compact-reminder.py` as a subprocess with sample SessionStart payloads
(shape: code.claude.com/docs/en/hooks.md) and reads the real `hooks/hooks.json` registration. HOME is
redirected to a tmp dir so nothing the hook might write lands in the developer's `~/.claude`.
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
SCRIPT = REPO_ROOT / "hooks" / "post-compact-reminder.py"
HOOKS = REPO_ROOT / "hooks" / "hooks.json"
SEARCH = REPO_ROOT / "skills" / "transcript-search" / "search.py"


def run_hook(home: Path, stdin: bytes, remote: str = "", script: Path = SCRIPT):
    env = {
        **os.environ,
        "CLAUDE_CODE_REMOTE": remote,
        "HOME": str(home),
        "USERPROFILE": str(home),
        "PYTHONUTF8": "1",
    }
    return subprocess.run(
        [sys.executable, str(script)], input=stdin, capture_output=True, env=env, timeout=30
    )


def payload(source: str, session_id: str = "sess-1", agent_id: str | None = None) -> bytes:
    data = {
        "session_id": session_id,
        "transcript_path": "/x/t.jsonl",
        "cwd": "/x",
        "hook_event_name": "SessionStart",
        "source": source,
    }
    if agent_id is not None:
        # Hooks reference, common input fields: present only when the hook fires inside a subagent.
        data["agent_id"] = agent_id
        data["agent_type"] = "Explore"
    return json.dumps(data).encode()


def context(result) -> str:
    out = json.loads(result.stdout.decode())
    assert out["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    return out["hookSpecificOutput"]["additionalContext"]


def test_registered_for_compact_matcher_only():
    hooks = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    ours = [
        entry
        for entry in hooks
        if any("post-compact-reminder.py" in h["command"] for h in entry["hooks"])
    ]
    assert len(ours) == 1
    assert ours[0]["matcher"] == "compact"
    # every path the command runs is the script in this repo, under the plugin root
    for h in ours[0]["hooks"]:
        command = h["command"]
        under_root = command.count('"${CLAUDE_PLUGIN_ROOT}/hooks/post-compact-reminder.py"')
        assert under_root == command.count("post-compact-reminder.py") > 0
    assert SCRIPT.is_file()


def test_compact_keeps_the_premises_are_hypotheses_reminder(tmp_path):
    result = run_hook(tmp_path, payload("compact"))
    assert result.returncode == 0
    text = context(result)
    assert "premises carried by the summary" in text
    assert "hypotheses, not facts" in text
    assert "Before the first mutating action" in text


# One marker per item the list has to name, each from the line that names it.
CHECKLIST_ITEMS = {
    "background tasks and agents": "- Background tasks and agents",
    "PR / branch / staging state": "- PR, branch and working-tree state",
    "deferred tools reload": "- Deferred tools loaded with ToolSearch",
    "unsent drafts": "drafted or pending: send it",
    "ordering rules from the summary": "- Ordering rules the summary records",
}


@pytest.mark.parametrize("marker", CHECKLIST_ITEMS.values(), ids=CHECKLIST_ITEMS.keys())
def test_reminder_names_each_recheck_item(tmp_path, marker):
    assert marker in context(run_hook(tmp_path, payload("compact")))


@pytest.mark.skipif(
    not SEARCH.is_file(), reason="this copy of the plugin has no transcript-search skill"
)
def test_the_command_for_the_tasks_words_names_a_script_that_has_it(tmp_path):
    text = context(run_hook(tmp_path, payload("compact")))
    assert "show sess-1 --role user --first 1" in text
    script = re.search(r'python -X utf8 "([^"]+)" show', text)[1]
    helped = subprocess.run(
        [sys.executable, script, "show", "--help"], capture_output=True, text=True, timeout=30
    )
    assert helped.returncode == 0 and "--role" in helped.stdout and "--first" in helped.stdout


def test_a_plugin_without_the_search_script_names_no_command_for_it(tmp_path):
    hooks = tmp_path / "plugin" / "hooks"
    hooks.mkdir(parents=True)
    shutil.copy(SCRIPT, hooks)
    text = context(run_hook(tmp_path, payload("compact"), script=hooks / SCRIPT.name))
    assert "search.py" not in text and "- Ordering rules the summary records" in text


def test_a_cloud_session_which_keeps_no_transcript_is_not_sent_to_one(tmp_path):
    text = context(run_hook(tmp_path, payload("compact"), remote="true"))
    assert "--role user" not in text and "- Ordering rules the summary records" in text


def test_many_compactions_never_produce_a_handoff_instruction(tmp_path):
    # The old hook appended "write a handoff ... continue in a fresh session" from the 4th
    # compaction on; the audit behind #60 found the count predicts nothing.
    texts = [context(run_hook(tmp_path, payload("compact"))) for _ in range(8)]
    assert len(set(texts)) == 1
    assert "fresh session" not in texts[-1]
    assert "write a handoff" not in texts[-1]
    assert "Compaction #" not in texts[-1]


def test_subagent_and_main_compactions_get_the_same_text(tmp_path):
    main = context(run_hook(tmp_path, payload("compact")))
    sub = context(run_hook(tmp_path, payload("compact", agent_id="agent-a")))
    assert main == sub


def test_compact_leaves_nothing_under_home(tmp_path):
    for _ in range(5):
        run_hook(tmp_path, payload("compact"))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("source", ["startup", "resume", "clear", "fork"])
def test_non_compact_sources_emit_nothing(tmp_path, source):
    result = run_hook(tmp_path, payload(source))
    assert result.returncode == 0
    assert result.stdout == b""


@pytest.mark.parametrize(
    "stdin",
    [b"", b"not json", b"[1, 2]", b'"compact"', b"{}", b'{"source": 7}', b"\xff\xfe\x00{"],
    ids=["empty", "garbage", "list", "string", "no-source", "bad-source", "binary"],
)
def test_broken_input_exits_zero_without_output(tmp_path, stdin):
    result = run_hook(tmp_path, stdin)
    assert result.returncode == 0
    assert result.stdout == b""
