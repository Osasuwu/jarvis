"""Hook: an /implement run ends every turn on exactly one STATE line.

Invariant 11 of skills/implement/SKILL.md, held by the harness instead of by prose. The 2026-12-14
probe broke it from both sides: a cloud run printed STATE and then kept watching CI in the background,
woke on notifications and scheduled its own trigger; a local run ended turns without STATE while a
background review and pytest ran.

Modes, by argv:
- `prompt` (UserPromptSubmit): a prompt with a line starting `/implement` or `/jarvis:implement`
  (after leading blanks) opens the run, clearing any old one.
- `pre` (PreToolUse): a Skill call of `implement`/`jarvis:implement` opens the run. While a run is open,
  background work and self-scheduled wake-ups are denied (exit 2): Bash/PowerShell/Agent/Task with
  `run_in_background` true, an Agent/Task call that leaves it out (see SUBAGENTS), Monitor, ScheduleWakeup, CronCreate, and the MCP tools `send_later`,
  `create_trigger`, `update_trigger`, `fire_trigger`, `subscribe_pr_activity`, `watch_url`. A Duet
  report (`mcp__hearthbot__reply` / `post_message`) is recorded in the run, so the Stop check sees it.
- `stop` (Stop): the turn's reports and its final text (`last_assistant_message`, else the transcript)
  must hold exactly one STATE line, the last non-blank line of the last report sent (or of the final
  text when none was sent). Pass: the run closes. Fail: the turn is blocked once; with
  `stop_hook_active` true it is not blocked again, a systemMessage says so and the run closes.
- `sessionstart` (SessionStart startup|clear): the session's run closes.

The run is a marker file `<tmp>/jarvis-implement-run/<session_id>.json`; one older than 6 hours counts
as absent. No session id: nothing happens. Any error of its own: exit 0 with a systemMessage, never
a block or a deny. A shell `&` is not parsed: it cannot wake the session, and the Stop check still
catches a turn end without STATE.

Stdlib only.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
import time
from pathlib import Path

MAX_AGE = 6 * 3600
OPEN_PROMPT = re.compile(r"^\s*/(jarvis:)?implement\b", re.M)
SKILLS = {"implement", "jarvis:implement"}
STATE_RE = re.compile(
    r"^STATE: (merged|auto_merge_queued|held_for_human|green_awaiting_human|already_done"
    r"|grill_required|split_required|blocked) — "
)
BACKGROUND = {"Bash", "PowerShell", "Agent", "Task"}
# A subagent starts in the background unless the call says `run_in_background: false`. Some sessions'
# Agent tool has no such parameter, and nothing here can tell which. So the first call without it is
# denied and asks for it; the same call again means there is none, and passes from then on. Once a
# call of this run has carried the parameter, leaving it out is always denied.
SUBAGENTS = {"Agent", "Task"}
WAKEUPS = {"Monitor", "ScheduleWakeup", "CronCreate"}
MCP_WAKEUPS = re.compile(
    r"^mcp__.+__(send_later|create_trigger|update_trigger|fire_trigger|subscribe_pr_activity|watch_url)$"
)
REPORTS = re.compile(r"^mcp__hearthbot__(reply|post_message)$")
DENY = (
    "BLOCKED (implement-run-guard): an /implement run may not leave background work or schedule a "
    "wake-up for itself (SKILL.md invariant 11): {tool}. Instead, wait with one blocking foreground "
    "call with a timeout, e.g. gh pr checks --watch; run subagents with run_in_background: false."
)
DENY_UNSAID = (
    "BLOCKED (implement-run-guard): a subagent starts in the background unless told otherwise, and an "
    "/implement run may not leave background work (SKILL.md invariant 11). Call {tool} again with "
    "run_in_background: false. If the tool has no such parameter here, repeat the call unchanged."
)
REASON = (
    "implement-run-guard: this /implement run must end the turn on exactly one STATE line from "
    "skills/implement/SKILL.md § Terminal state line, as the last line (in Duet, in the reply's text), "
    "or keep working inside one blocking call. Do not end the turn waiting on background work."
)


def marker_path(payload: dict) -> Path | None:
    sid = re.sub(r"[^A-Za-z0-9_-]", "", str(payload.get("session_id") or ""))
    if not sid:
        return None
    return Path(tempfile.gettempdir()) / "jarvis-implement-run" / f"{sid}.json"


def load(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        stale = not isinstance(data, dict) or time.time() - float(data["opened"]) > MAX_AGE
    except (ValueError, KeyError, TypeError):
        stale = True  # a corrupt marker counts as absent and is deleted, like a stale one
    if stale:
        path.unlink(missing_ok=True)
        return None
    data.setdefault("reports", [])
    return data


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def open_run(path: Path) -> None:
    save(path, {"opened": time.time(), "reports": []})


def state_lines(text: str) -> list[str]:
    return [l for l in text.splitlines() if STATE_RE.match(l.strip())]


def ends_on_state(text: str) -> bool:
    lines = [l for l in text.splitlines() if l.strip()]
    return bool(lines) and bool(STATE_RE.match(lines[-1].strip()))


def final_text(payload: dict) -> str:
    text = payload.get("last_assistant_message")
    if isinstance(text, str):
        return text
    tp = payload.get("transcript_path")
    if not isinstance(tp, str) or not Path(tp).is_file():
        return ""
    last = ""
    for raw in Path(tp).read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        if rec.get("type") == "user":
            # a typed prompt starts a new turn: text from earlier turns is not this turn's
            uc = (rec.get("message") or {}).get("content")
            if isinstance(uc, str) or (
                isinstance(uc, list)
                and any(isinstance(c, dict) and c.get("type") == "text" for c in uc)
            ):
                last = ""
            continue
        if rec.get("type") != "assistant":
            continue
        content = (rec.get("message") or {}).get("content")
        if isinstance(content, str):
            last = content
        elif isinstance(content, list):
            texts = [
                c.get("text", "")
                for c in content
                if isinstance(c, dict) and c.get("type") == "text"
            ]
            if texts:
                last = "\n".join(texts)
    return last


def passes(reports: list[str], final: str) -> bool:
    if len(state_lines("\n".join(reports + [final]))) != 1:
        return False
    return ends_on_state(reports[-1] if reports else final)


def mode_pre(payload: dict, path: Path) -> int:
    tool = str(payload.get("tool_name") or "")
    tin = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    if tool == "Skill" and str(tin.get("skill", "")).strip().lstrip("/") in SKILLS:
        open_run(path)
        return 0
    data = load(path)
    if data is None:
        return 0
    if REPORTS.match(tool):
        text = tin.get("text")  # the message text only: ids and other fields are not the report
        data["reports"].append(text if isinstance(text, str) else "")
        save(path, data)
        return 0
    if tool in SUBAGENTS:
        said = isinstance(tin.get("run_in_background"), bool)
        seen = data.get("foreground")
        if said and seen != "said":
            data["foreground"] = "said"
            save(path, data)
        elif not said and seen != "absent":
            if seen != "said":
                data["foreground"] = "absent" if seen == "asked" else "asked"
                save(path, data)
            if seen != "asked":
                print(DENY_UNSAID.format(tool=tool), file=sys.stderr)
                return 2
    bad = (
        (tool in BACKGROUND and tin.get("run_in_background") is True)
        or tool in WAKEUPS
        or MCP_WAKEUPS.match(tool)
    )
    if bad:
        what = f"{tool} with run_in_background" if tool in BACKGROUND else tool
        print(DENY.format(tool=what), file=sys.stderr)
        return 2
    return 0


def mode_stop(payload: dict, path: Path) -> int:
    data = load(path)
    if data is None:
        return 0
    if passes(data["reports"], final_text(payload)):
        path.unlink(missing_ok=True)
        return 0
    if payload.get("stop_hook_active") is True:
        path.unlink(missing_ok=True)
        print(
            json.dumps(
                {
                    "systemMessage": "implement-run-guard: the /implement run ended a turn without exactly one STATE line"
                }
            )
        )
        return 0
    data["reports"] = []
    save(path, data)
    print(json.dumps({"decision": "block", "reason": REASON}))
    return 0


def main(argv: list[str]) -> int:
    mode = argv[1] if len(argv) > 1 else ""
    # bytes decoded as UTF-8: Windows' locale codec garbles the em dash in a STATE line
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace") or "{}")
    if not isinstance(payload, dict):
        return 0
    path = marker_path(payload)
    if path is None:
        return 0
    if mode == "prompt":
        if OPEN_PROMPT.search(str(payload.get("prompt") or "")):
            open_run(path)
        return 0
    if mode == "sessionstart":
        path.unlink(missing_ok=True)
        return 0
    if mode == "pre":
        return mode_pre(payload, path)
    if mode == "stop":
        return mode_stop(payload, path)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Exception as exc:  # a broken guard must never loop a thread or stop unrelated work
        print(
            json.dumps(
                {
                    "systemMessage": f"implement-run-guard: error {exc.__class__.__name__}; nothing checked"
                }
            )
        )
        sys.exit(0)
