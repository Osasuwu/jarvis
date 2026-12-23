#!/usr/bin/env python3
"""PostToolUse[Bash|PowerShell|Edit|Write|MultiEdit] hook: the experiment record checker, advisory.

After a tool call that touches the experiment layer, this hook checks every run of the repo and its
manifest (`skills/experiment/exp_advisory.py`) and shows the findings to the user
(`systemMessage`) and the agent (`additionalContext`). A clean check prints nothing.

Which calls: a shell command that runs `exp.py` with a subcommand (`exp.py run`, `exp.py check`,
...), or an Edit/Write/MultiEdit of a file under a directory named `experiments` in a git repo that
has the settings file `experiments/exp.toml` (the settings, the runs, the index). Reading `exp.py`,
listing a folder, or editing an `experiments/` folder of a repo without the settings is not one.

It never blocks: it always exits 0 and never returns a decision. When it cannot run (the manifest
is missing or does not parse, the checker raises or does not import, the input is not JSON) it says
so in the same two places instead of passing silently. The registration in `hooks.json` says so
too when there is no Python or no hook script, or this script exits non-zero.

Adoption log: where the memory store (`$JARVIS_MEMORY_STORE`, else `~/.claude/memory-store`) has a
`memory/` folder, each run that checked, or tried to, appends one line to
`<store>/memory/exp-check/log.md`:

    - <UTC time> · <host> · <owner/repo> · findings <n> · runs <m>[ · skipped: <part not checked>]
    - <UTC time> · <host> · <owner/repo or -> · could not run: <reason>

`/decision-retro`, where the plugin has it, counts these lines. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

EXP_DIR = Path(__file__).resolve().parent.parent / "skills" / "experiment"
CHECK_COMMAND = f'python "{(EXP_DIR / "exp.py").as_posix()}" check'
LOG_DIR = "exp-check"
LOG_FILE = "log.md"
SHELL_TOOLS = ("Bash", "PowerShell")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit")
SETTINGS_FILE = "experiments/exp.toml"  # exp_record.SETTINGS_FILE; read before that module imports
# `exp.py` followed by a subcommand word: `exp.py run ...`, `exp.py" check`; not `cat exp.py`.
EXP_CALL = re.compile(r"exp\.py[\"']?\s+[a-z][a-z-]*(?=$|[\s\"';&|)])")
ORIGIN = re.compile(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/*$")


def store() -> Path:
    env = os.environ.get("JARVIS_MEMORY_STORE")
    return Path(env).expanduser() if env else Path.home() / ".claude" / "memory-store"


def git(cwd: Path, *args: str) -> str | None:
    try:
        done = subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def git_root(start: Path) -> Path | None:
    out = git(start, "rev-parse", "--show-toplevel")
    return Path(out) if out else None


def repo_label(root: Path) -> str:
    url = git(root, "remote", "get-url", "origin") or ""
    match = ORIGIN.search(url)
    return match.group(1) if match else root.name


def target(data: dict) -> tuple[Path | None, str | None] | None:
    """None when the call does not touch the experiment layer; else (repo root, None), or
    (None, why the repo could not be found)."""
    tool = data.get("tool_name")
    tool_input = data.get("tool_input") or {}
    cwd = Path(data.get("cwd") or os.getcwd())
    if tool in SHELL_TOOLS:
        command = tool_input.get("command")
        if not isinstance(command, str) or not EXP_CALL.search(command):
            return None
        root = git_root(cwd)
        return (root, None) if root else (None, f"{cwd.as_posix()} is not inside a git repo")
    if tool in EDIT_TOOLS:
        name = tool_input.get("file_path")
        if not isinstance(name, str) or not name:
            return None
        path = Path(name) if Path(name).is_absolute() else cwd / name
        start = next((p for p in path.parents if p.is_dir()), None)
        root = git_root(start) if start else None
        if root is None:
            return None
        try:
            rel = path.resolve().relative_to(root.resolve())
        except ValueError:
            return None
        # An edit in a repo that never adopted the layer (no settings file) is not checked: an
        # `experiments/` folder alone does not make one, and a "could not run" there would be noise
        # in every such repo. A shell call that runs `exp.py` still says why it could not run.
        if "experiments" not in rel.parts[:-1] or not (root / SETTINGS_FILE).is_file():
            return None
        return (root, None)
    return None


def one_line(text: str) -> str:
    return " ".join(str(text).split())


def log(repo: str, fields: list[str]) -> None:
    memory = store() / "memory"
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    line = " · ".join(["- " + stamp, socket.gethostname() or "-", repo, *map(one_line, fields)])
    if not memory.is_dir():  # a cloud session's inbox, where the plugin has it; else no line
        try:
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import memory_inbox

            memory_inbox.append_line(f"{LOG_DIR}/{LOG_FILE}", line, "")
        except Exception:
            pass
        return
    try:
        (memory / LOG_DIR).mkdir(exist_ok=True)
        with open(memory / LOG_DIR / LOG_FILE, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def emit(text: str) -> None:
    out = {
        "systemMessage": text,
        "hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text},
    }
    sys.stdout.buffer.write(json.dumps(out).encode("ascii"))
    sys.stdout.buffer.flush()


def could_not_run(repo: str, reason: str) -> None:
    reason = one_line(reason)
    log(repo, [f"could not run: {reason}"])
    emit(f"exp-check could not run: {reason}; the experiment records were not checked.")


def run() -> None:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        if not isinstance(data, dict):
            raise ValueError(f"a JSON {type(data).__name__}, not an object")
    except ValueError as exc:
        could_not_run("-", f"the hook input is not a JSON object: {exc}")
        return
    found = target(data)
    if found is None:
        return
    root, reason = found
    if root is None:
        could_not_run("-", reason or "no repo")
        return
    repo = repo_label(root)
    try:
        sys.path.insert(0, str(EXP_DIR))
        import exp_advisory

        report = exp_advisory.report(root, repo)
    except Exception as exc:  # noqa: BLE001 - a broken checker is reported, never passed silently
        could_not_run(repo, f"the checker failed: {type(exc).__name__}: {exc}")
        return
    if report.could_not_run is not None:
        could_not_run(repo, report.could_not_run)
        return
    log(
        repo,
        [
            f"findings {len(report.findings)}",
            f"runs {report.runs}",
            *(f"skipped: {s}" for s in report.skipped),
        ],
    )
    text = report.text(repo, CHECK_COMMAND)
    if text:
        emit(text)


def main() -> int:
    try:
        run()
    except BaseException as exc:  # noqa: BLE001 - never block: any failure is said, then exit 0
        try:
            could_not_run("-", f"the hook failed: {type(exc).__name__}: {exc}")
        except BaseException:  # noqa: BLE001
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
