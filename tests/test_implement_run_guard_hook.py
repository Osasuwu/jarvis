"""implement-run-guard: an /implement run ends every turn on one STATE line.

Field names, from code.claude.com/docs/en/hooks.md (fetched 2026-12-18):
- common input: `session_id`, `transcript_path`, `cwd`, `hook_event_name`; a subagent's tool call also
  carries `agent_id` and `agent_type`. The page does not say whether that call's `session_id` is the
  parent's; the hook keys on `session_id` alone, and the subagent test below pins the parent-id shape.
- Stop input: `last_assistant_message` (the doc: use it "instead of reading the transcript"). The read
  of the page was cut before the Stop section's field table, so `stop_hook_active` is the name the
  harness has long used, not confirmed in this read; the hook falls back to `transcript_path` when
  `last_assistant_message` is absent.
- UserPromptSubmit input: `prompt` (not in the part of the page read; taken from the harness's input).
- SessionStart input: `source`; matchers `startup`, `resume`, `clear`, `compact`, `fork`.
- PreToolUse: `tool_name`, `tool_input`; Bash `tool_input.run_in_background` (the doc's example);
  Agent `tool_input.run_in_background` (the Agent tool's own parameter); Skill `tool_input.skill`.
- Stop block output: `{"decision": "block", "reason": ...}` on stdout, exit 0 (the doc's example).

The two probe-run fixtures at the end are reconstructed from the issue text, not from transcripts.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "hooks" / "implement-run-guard.py"
HOOKS = ROOT / "hooks" / "hooks.json"
SKILL = ROOT / "skills" / "implement" / "SKILL.md"
SH = shutil.which("dash") or shutil.which("sh")
SID = "sess-1"
STATE = "STATE: held_for_human — octo-org/service#392 — https://github.com/x/y/pull/1 — protected change"
BG_DENY = [
    ("Bash", {"command": "gh pr checks 1 --watch", "run_in_background": True}),
    ("PowerShell", {"command": "x", "run_in_background": True}),
    ("Agent", {"prompt": "review", "run_in_background": True}),
    ("Task", {"prompt": "review", "run_in_background": True}),
    ("Monitor", {"command": "tail -f x"}),
    ("ScheduleWakeup", {}),
    ("CronCreate", {}),
    ("mcp__claude-code-remote__send_later", {}),
    ("mcp__claude-code-remote__create_trigger", {}),
    ("mcp__claude-code-remote__update_trigger", {}),
    ("mcp__claude-code-remote__fire_trigger", {}),
    ("mcp__claude-code-remote__subscribe_pr_activity", {}),
    ("mcp__claude-code-remote__watch_url", {}),
]
ALLOW = [
    ("Bash", {"command": "gh pr checks 1 --watch"}),
    ("Bash", {"command": "pytest", "run_in_background": False}),
    ("Agent", {"prompt": "review", "run_in_background": False}),
    ("PowerShell", {"command": "gh pr checks 1 --watch"}),
    ("Task", {"prompt": "review", "run_in_background": False}),
    ("mcp__ccd_pr__set_monitor", {}),
    ("TaskStop", {}),
    ("Read", {"file_path": "x"}),
]


def run(mode, payload, tmp_path, registered=False):
    env = {
        **os.environ,
        "TMPDIR": str(tmp_path),
        "TEMP": str(tmp_path),
        "TMP": str(tmp_path),
        "CLAUDE_PLUGIN_ROOT": str(ROOT),
    }
    if registered:
        cmd = [SH, "-c", command(mode)]
    else:
        cmd = ["python3", str(HOOK), mode]
    return subprocess.run(
        cmd, input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=30
    )


def command(mode):
    events = {
        "prompt": "UserPromptSubmit",
        "pre": "PreToolUse",
        "stop": "Stop",
        "sessionstart": "SessionStart",
    }
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"][events[mode]]
    found = [
        h["command"]
        for e in entries
        for h in e["hooks"]
        if "implement-run-guard.py" in h["command"]
    ]
    assert len(found) == 1
    assert found[0].endswith(f" {mode}")
    return found[0]


def marker(tmp_path):
    return tmp_path / "jarvis-implement-run" / f"{SID}.json"


def pre(tool, tool_input, tmp_path, sid=SID, **kw):
    return run(
        "pre",
        {
            "session_id": sid,
            "hook_event_name": "PreToolUse",
            "tool_name": tool,
            "tool_input": tool_input,
            **kw,
        },
        tmp_path,
    )


def stop(tmp_path, text="", active=False, **kw):
    payload = {
        "session_id": SID,
        "hook_event_name": "Stop",
        "stop_hook_active": active,
        "last_assistant_message": text,
        **kw,
    }
    return run("stop", payload, tmp_path)


def open_run(tmp_path, prompt="/implement #392"):
    r = run(
        "prompt",
        {"session_id": SID, "hook_event_name": "UserPromptSubmit", "prompt": prompt},
        tmp_path,
    )
    assert r.returncode == 0
    return r


def denied(r):
    return r.returncode == 2 and r.stderr.startswith("BLOCKED (implement-run-guard): ")


def blocked(r):
    return (
        r.returncode == 0 and r.stdout.strip() and json.loads(r.stdout).get("decision") == "block"
    )


@pytest.mark.parametrize("tool,tool_input", BG_DENY)
def test_background_and_wakeups_denied_inside_run_only(tool, tool_input, tmp_path):
    assert pre(tool, tool_input, tmp_path).returncode == 0
    open_run(tmp_path)
    r = pre(tool, tool_input, tmp_path)
    assert denied(r)
    assert "gh pr checks --watch" in r.stderr and "run_in_background: false" in r.stderr


@pytest.mark.parametrize("tool,tool_input", ALLOW)
def test_foreground_and_other_tools_allowed_inside_run(tool, tool_input, tmp_path):
    open_run(tmp_path)
    assert pre(tool, tool_input, tmp_path).returncode == 0


@pytest.mark.parametrize("tool", ["Agent", "Task"])
def test_a_subagent_call_that_leaves_the_choice_out_is_asked_once_for_foreground(tool, tmp_path):
    # It would start in the background. Where the tool has no such parameter the repeat passes, or
    # no run there could spawn a planner or a reviewer.
    call = (tool, {"prompt": "review"})
    assert pre(*call, tmp_path).returncode == 0, "outside a run nothing is asked"
    open_run(tmp_path)
    first = pre(*call, tmp_path)
    assert denied(first) and "run_in_background: false" in first.stderr
    assert pre(*call, tmp_path).returncode == 0
    assert pre(*call, tmp_path).returncode == 0
    open_run(tmp_path)
    assert denied(pre(*call, tmp_path)), "a new run asks again"


def test_a_subagent_call_may_not_leave_out_a_parameter_the_run_has_used(tmp_path):
    open_run(tmp_path)
    assert pre("Agent", {"prompt": "plan", "run_in_background": False}, tmp_path).returncode == 0
    for _ in range(3):
        assert denied(pre("Agent", {"prompt": "review"}, tmp_path))


@pytest.mark.parametrize(
    "prompt",
    [
        "/implement #392",
        "/jarvis:implement #1",
        "Brief from the hub.\n\n  /implement #392\nGoal: x",
    ],
)
def test_prompt_opens_run(prompt, tmp_path):
    open_run(tmp_path, prompt)
    assert marker(tmp_path).is_file()


def test_plain_prompt_and_mid_line_mention_do_not_open(tmp_path):
    open_run(tmp_path, "please look at how /implement works")
    assert not marker(tmp_path).exists()


@pytest.mark.parametrize("skill", ["implement", "jarvis:implement"])
def test_skill_call_opens_run(skill, tmp_path):
    assert pre("Skill", {"skill": skill, "args": "#392"}, tmp_path).returncode == 0
    assert marker(tmp_path).is_file()


def test_other_skill_does_not_open(tmp_path):
    pre("Skill", {"skill": "grill"}, tmp_path)
    assert not marker(tmp_path).exists()


def test_passing_stop_closes_run(tmp_path):
    open_run(tmp_path)
    r = stop(tmp_path, f"Done.\n\n{STATE}\n")
    assert r.returncode == 0 and not r.stdout.strip()
    assert not marker(tmp_path).exists()
    assert pre("Bash", {"command": "x", "run_in_background": True}, tmp_path).returncode == 0


@pytest.mark.parametrize(
    "text",
    [
        f"{STATE}\n{STATE}",
        f"{STATE}\nI'll keep watching CI.",
        "no state here",
        "STATE: finished — x",
        f"Status: {STATE}",
    ],
)
def test_bad_final_text_blocks(text, tmp_path):
    open_run(tmp_path)
    r = stop(tmp_path, text)
    assert blocked(r)
    assert "STATE" in json.loads(r.stdout)["reason"]
    assert marker(tmp_path).exists()


def test_transcript_fallback(tmp_path):
    open_run(tmp_path)
    t = tmp_path / "t.jsonl"
    t.write_text(
        json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": STATE}]}})
        + "\n"
    )
    r = run(
        "stop", {"session_id": SID, "stop_hook_active": False, "transcript_path": str(t)}, tmp_path
    )
    assert r.returncode == 0 and not r.stdout.strip()


def test_transcript_fallback_ignores_an_earlier_turns_state(tmp_path):
    open_run(tmp_path)
    t = tmp_path / "t.jsonl"
    recs = [
        {"type": "assistant", "message": {"content": [{"type": "text", "text": STATE}]}},
        {"type": "user", "message": {"content": "next prompt"}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]}},
    ]
    t.write_text("".join(json.dumps(r) + "\n" for r in recs))
    r = run(
        "stop", {"session_id": SID, "stop_hook_active": False, "transcript_path": str(t)}, tmp_path
    )
    assert json.loads(r.stdout)["decision"] == "block"


def test_stdin_is_read_as_utf8_whatever_the_locale(tmp_path):
    open_run(tmp_path)
    payload = json.dumps(
        {"session_id": SID, "stop_hook_active": False, "last_assistant_message": STATE},
        ensure_ascii=False,
    ).encode("utf-8")
    env = {
        **os.environ,
        "TMPDIR": str(tmp_path),
        "TEMP": str(tmp_path),
        "TMP": str(tmp_path),
        "PYTHONIOENCODING": "cp1251",
        "PYTHONUTF8": "0",
        "LC_ALL": "C",
    }
    r = subprocess.run(
        [sys.executable, str(HOOK), "stop"], input=payload, capture_output=True, env=env, timeout=30
    )
    assert r.returncode == 0 and not r.stdout.strip(), r.stdout
    assert not marker(tmp_path).exists(), "the passing Stop must close the run"


def reply(text, tmp_path, tool="mcp__hearthbot__reply"):
    assert pre(tool, {"text": text}, tmp_path).returncode == 0


def test_duet_reply_with_state_passes(tmp_path):
    open_run(tmp_path)
    reply(f"PR is up.\n{STATE}", tmp_path)
    r = stop(tmp_path, "")
    assert r.returncode == 0 and not r.stdout.strip()
    assert not marker(tmp_path).exists()


@pytest.mark.parametrize("texts", [["Waiting on CI."], [STATE, STATE], [STATE, "one more thing"]])
def test_duet_bad_replies_block(texts, tmp_path):
    open_run(tmp_path)
    for t in texts:
        reply(t, tmp_path, "mcp__hearthbot__post_message")
    assert blocked(stop(tmp_path, ""))


def test_reports_cleared_after_block(tmp_path):
    open_run(tmp_path)
    reply(STATE, tmp_path)
    assert blocked(stop(tmp_path, STATE))  # the reply and the final text: two STATE lines
    # after the block, the next turn starts with no recorded reports
    assert json.loads(marker(tmp_path).read_text())["reports"] == []


def test_stop_hook_active_no_loop(tmp_path):
    open_run(tmp_path)
    r = stop(tmp_path, "still nothing", active=True)
    assert r.returncode == 0
    out = json.loads(r.stdout)
    assert "decision" not in out and "without exactly one STATE line" in out["systemMessage"]
    assert not marker(tmp_path).exists()


def test_stale_marker_is_absent(tmp_path):
    open_run(tmp_path)
    m = marker(tmp_path)
    data = json.loads(m.read_text())
    data["opened"] = time.time() - 7 * 3600
    m.write_text(json.dumps(data))
    assert pre("Monitor", {}, tmp_path).returncode == 0
    open_run(tmp_path)
    data["opened"] = time.time() - 7 * 3600
    m.write_text(json.dumps(data))
    r = stop(tmp_path, "no state")
    assert r.returncode == 0 and not r.stdout.strip()


def test_sessionstart_clears(tmp_path):
    open_run(tmp_path)
    run("sessionstart", {"session_id": SID, "source": "clear"}, tmp_path)
    assert not marker(tmp_path).exists()


def test_no_session_id_is_silent(tmp_path):
    r = run("prompt", {"prompt": "/implement #1"}, tmp_path)
    assert r.returncode == 0 and not r.stdout and not (tmp_path / "jarvis-implement-run").exists()


def test_subagent_call_with_parent_session_id_denied(tmp_path):
    open_run(tmp_path)
    r = pre(
        "Bash",
        {"command": "x", "run_in_background": True},
        tmp_path,
        agent_id="a1",
        agent_type="general",
    )
    assert denied(r)


def test_broken_marker_never_blocks(tmp_path):
    open_run(tmp_path)
    marker(tmp_path).write_text("{not json")
    r = stop(tmp_path, "x")
    assert r.returncode == 0 and "decision" not in r.stdout
    assert pre("Monitor", {}, tmp_path).returncode == 0
    assert not marker(tmp_path).exists(), "a corrupt marker must be deleted on read"


def test_reply_with_trailing_id_field_still_passes(tmp_path):
    open_run(tmp_path)
    pre(
        "mcp__hearthbot__reply",
        {"text": "done\nSTATE: merged — o/r#1 — u", "replaces_message_id": "cmsg_x"},
        tmp_path,
    )
    r = stop(tmp_path, "")
    assert r.returncode == 0 and "decision" not in r.stdout


def test_skill_state_lines_match_grammar():
    text = SKILL.read_text(encoding="utf-8")
    block = re.search(r"## Terminal state line\n.*?```\n(.*?)```", text, re.S).group(1)
    lines = [l for l in block.splitlines() if l.strip()]
    assert len(lines) == 8
    import importlib.util

    spec = importlib.util.spec_from_file_location("irg", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert all(mod.STATE_RE.match(l) for l in lines)


def test_skill_names_the_guard():
    assert SKILL.read_text(encoding="utf-8").count("implement-run-guard") >= 2


# --- registered commands under sh -------------------------------------------------------------------


@pytest.mark.skipif(SH is None, reason="no sh")
def test_registered_commands_end_to_end(tmp_path):
    p = lambda mode, payload: run(mode, payload, tmp_path, registered=True)
    p("prompt", {"session_id": SID, "prompt": "/implement #392"})
    assert marker(tmp_path).is_file()
    r = p("pre", {"session_id": SID, "tool_name": "Monitor", "tool_input": {}})
    assert denied(r)
    assert blocked(
        p("stop", {"session_id": SID, "stop_hook_active": False, "last_assistant_message": "x"})
    )
    r = p("stop", {"session_id": SID, "stop_hook_active": False, "last_assistant_message": STATE})
    assert r.returncode == 0 and not marker(tmp_path).exists()
    p("prompt", {"session_id": SID, "prompt": "/implement #392"})
    p("sessionstart", {"session_id": SID, "source": "startup"})
    assert not marker(tmp_path).exists()


def test_pretooluse_matcher_covers_every_listed_tool():
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    m = [
        e["matcher"]
        for e in entries
        if any("implement-run-guard" in h["command"] for h in e["hooks"])
    ]
    assert len(m) == 1
    for tool, _ in BG_DENY + [
        ("Skill", {}),
        ("mcp__hearthbot__reply", {}),
        ("mcp__hearthbot__post_message", {}),
    ]:
        assert re.search(m[0], tool), tool


# --- AC3: the two probe runs (reconstructed from the issue text) ------------------------------------


def test_ac3_cloud_probe_377(tmp_path):
    """Cloud: printed STATE, then watched CI in the background, woke on notifications, made a trigger."""
    open_run(tmp_path)
    assert denied(
        pre("Bash", {"command": "gh pr checks 377 --watch", "run_in_background": True}, tmp_path)
    )
    assert denied(pre("Monitor", {"command": "gh run watch"}, tmp_path))
    assert denied(
        pre("mcp__claude-code-remote__create_trigger", {"name": "backup check"}, tmp_path)
    )
    assert blocked(stop(tmp_path, f"{STATE}\nWatching CI; a backup check is scheduled."))


def test_ac3_local_probe_386(tmp_path):
    """Local: ended turns without STATE, waiting on a background /code-review and a pytest chunk."""
    open_run(tmp_path)
    assert denied(pre("Agent", {"prompt": "/code-review", "run_in_background": True}, tmp_path))
    assert denied(
        pre("Bash", {"command": "python -m pytest tests/a", "run_in_background": True}, tmp_path)
    )
    assert blocked(stop(tmp_path, "I'll continue when the review finishes"))
