#!/usr/bin/env python3
"""Verdict-closure hooks, advisory: the session-start overdue list and the PR-close check.

The logic lives in `skills/experiment/exp_closure.py`; this script only finds the
repo and prints the result to the user (`systemMessage`) and the agent (`additionalContext`).

    exp-closure.py session   SessionStart (startup, clear): the runs past their timebox with no
                             verdict and no timeout, at most five, each with its three closings
                             (`exp verdict`, `exp extend`, `exp timeout`).
    exp-closure.py pr        PostToolUse (Bash, PowerShell) after `gh pr create|edit|ready|merge`:
                             for each experiment issue (label `experiment`) the PR closes, does the
                             PR body name a run whose record has a verdict? A timeout does not count.

Both act only in a git repo with `experiments/exp.toml`, and print nothing when there is nothing to
say. They never block: exit 0 always, no decision returned. When they cannot run they say so in the
same two places. The registration in `hooks.json` says so too when there is no Python or no hook
script, or this script exits non-zero. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gh_cloud  # noqa: E402

EXP_DIR = Path(__file__).resolve().parent.parent / "skills" / "experiment"
EXP_COMMAND = f'python "{(EXP_DIR / "exp.py").as_posix()}"'
SETTINGS_FILE = "experiments/exp.toml"  # exp_record.SETTINGS_FILE; read before that module imports
SHELL_TOOLS = ("Bash", "PowerShell")
EVENTS = {"session": "SessionStart", "pr": "PostToolUse"}
WHAT = {
    "session": "the overdue experiments were not listed",
    "pr": "the closing PR was not checked",
}
PR_CALL = re.compile(
    r"(?:^|[\s;&|(])(?:\S*[/\\])?gh(?:\.exe)?[\"']?\s+pr\s+(create|edit|ready|merge)\b"
)
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
PR_SELECTOR = re.compile(r"^(?:\d+|https://github\.com/[\w.-]+/[\w.-]+/pull/\d+)$")
# gh pr create|edit|ready flags that take a value: their value is never the PR selector.
VALUE_FLAGS = {
    "--title",
    "-t",
    "--body",
    "-b",
    "--body-file",
    "-F",
    "--base",
    "-B",
    "--head",
    "-H",
    "--label",
    "-l",
    "--add-label",
    "--remove-label",
    "--assignee",
    "-a",
    "--add-assignee",
    "--remove-assignee",
    "--reviewer",
    "-r",
    "--add-reviewer",
    "--remove-reviewer",
    "--milestone",
    "-m",
    "--project",
    "-p",
    "--add-project",
    "--remove-project",
    "--template",
    "-T",
    "--recover",
}
# gh pr merge has its own: there -m (--merge) and -r (--rebase) are switches, and -A takes a value.
MERGE_VALUE_FLAGS = {
    "--subject",
    "-t",
    "--body",
    "-b",
    "--body-file",
    "-F",
    "--match-head-commit",
    "--author-email",
    "-A",
}


def emit(event: str, text: str) -> None:
    out = {
        "systemMessage": text,
        "hookSpecificOutput": {"hookEventName": event, "additionalContext": text},
    }
    sys.stdout.buffer.write(json.dumps(out).encode("ascii"))
    sys.stdout.buffer.flush()


def could_not_run(mode: str, reason: str) -> None:
    emit(EVENTS[mode], f"exp-closure could not run: {' '.join(str(reason).split())}; {WHAT[mode]}.")


def experiment_root(cwd: Path) -> Path | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0 or not done.stdout.strip():
        return None
    root = Path(done.stdout.strip())
    return root if (root / SETTINGS_FILE).is_file() else None


def pr_target(verb: str, after: str, response: object) -> tuple[str, str]:
    """(selector, repo) for the PR a `gh pr ...` call acted on: the number or URL among its
    arguments, else the PR URL in its output, else "" (the current branch's PR)."""
    after = re.split(r"[;&|\n]", after, maxsplit=1)[0]
    try:
        words = shlex.split(after)
    except ValueError:
        words = after.split()
    value_flags = MERGE_VALUE_FLAGS if verb == "merge" else VALUE_FLAGS
    selector, repo, skip = "", "", None
    for word in words:
        if skip:
            if skip in ("--repo", "-R"):
                repo = word
            skip = None
        elif word in value_flags or word in ("--repo", "-R"):
            skip = word
        elif word.startswith("--repo="):
            repo = word.split("=", 1)[1]
        elif not selector and PR_SELECTOR.match(word):
            selector = word
    if not selector:
        found = PR_URL.search(json.dumps(response))
        selector = found.group(0) if found else ""
    return selector, repo


def import_closure():
    sys.path.insert(0, str(EXP_DIR))
    import exp_closure

    return exp_closure


def session(data: dict) -> None:
    root = experiment_root(Path(data.get("cwd") or os.getcwd()))
    if root is None:
        return
    try:
        exp_closure = import_closure()
    except Exception as exc:  # noqa: BLE001 - a broken module is said, never passed silently
        could_not_run("session", f"exp_closure did not import: {type(exc).__name__}: {exc}")
        return
    text = exp_closure.session_text(root, EXP_COMMAND)
    if text:
        emit("SessionStart", text)


def pr(data: dict) -> None:
    if data.get("tool_name") not in SHELL_TOOLS:
        return
    command = (data.get("tool_input") or {}).get("command")
    if not isinstance(command, str):
        return
    call = PR_CALL.search(command)
    if call is None:
        return
    root = experiment_root(Path(data.get("cwd") or os.getcwd()))
    if root is None:
        return
    selector, repo = pr_target(call.group(1), command[call.end() :], data.get("tool_response"))
    try:
        exp_closure = import_closure()
        import exp_record

        gh = gh_cloud.gh_path()
        if gh is None:
            raise exp_closure.GhError("gh is not on PATH")
        url, findings = exp_closure.pr_findings(
            root, exp_record.load_settings(root), selector, repo, gh
        )
    except Exception as exc:  # noqa: BLE001 - a failed check is said, never passed silently
        could_not_run("pr", f"{type(exc).__name__}: {exc}")
        return
    if findings:
        emit("PostToolUse", exp_closure.pr_text(url, findings, EXP_COMMAND))


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in EVENTS:
        print(f"usage: exp-closure.py {{{','.join(EVENTS)}}}", file=sys.stderr)
        return 0
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        if not isinstance(data, dict):
            raise ValueError(f"a JSON {type(data).__name__}, not an object")
        (session if mode == "session" else pr)(data)
    except BaseException as exc:  # noqa: BLE001 - never block: any failure is said, then exit 0
        try:
            could_not_run(mode, f"the hook failed: {type(exc).__name__}: {exc}")
        except BaseException:  # noqa: BLE001
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
