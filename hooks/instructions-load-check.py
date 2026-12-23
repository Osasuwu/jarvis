#!/usr/bin/env python3
"""Check that the user CLAUDE.md stub's @imports loaded, not only that they are written (Osasuwu/jarvis#2136).

`~/.claude/CLAUDE.md` is a stub of `@import` lines pointing at the rules in the marketplace
checkout. A guard that matched the import text stayed green for months while two imports sat
mid-prose and silently never loaded. This hook measures the load itself, in two modes:

- `log`, on `InstructionsLoaded` (no matcher, every load reason): appends the load's
  `file_path`, `memory_type`, `load_reason` and `parent_file_path` to a local JSONL log, with
  the session id. Claude Code discards this hook's output (code.claude.com/docs/en/hooks.md,
  InstructionsLoaded), so it never prints.
- `check`, on `Stop`: for each user CLAUDE.md the session loaded (`memory_type` User, a load
  reason other than `include`, file name `CLAUDE.md`), reads its imports and warns about each
  one that has no load in the same session whose `parent_file_path` is that stub. When the log
  holds no load at all for the session while `~/.claude/CLAUDE.md` exists, the logger itself is
  not running (a Claude Code without InstructionsLoaded, a hook shell that is not bash, an
  unwritable log directory), so the import check would be silent for the wrong reason: it warns
  that instead. The warning is a `systemMessage`, shown to the user only: `decision` or
  `additionalContext` would make Claude continue the turn. It runs on Stop, not SessionStart,
  because InstructionsLoaded is async and its order against SessionStart is not guaranteed.
  The desktop app drops a SessionStart `systemMessage` but is reported to show a Stop one, so this
  hook needs no agent relay (Osasuwu/jarvis#2181); if a desktop check finds it hidden, the fallback
  is a pending warning relayed at the next SessionStart, in its own issue.

The first Stop of a session decides, warning or not, and the session id goes into its own small
file, `instructions-load-check.sessions` beside the log, so later Stops of the session return at
once: a warning shows once, and a log that rotated the session's loads away later cannot read as
a logger that never ran. A live `claude -p` run (2.1.302) logged the stub and its imports for the
session id about six seconds before the first Stop, also on `--resume` and `--continue`, which
fire InstructionsLoaded again under the resumed id. A resumed session that was decided is not
checked again. The file keeps the newest MAX_SESSIONS ids; two Stops trimming it at the same
moment can drop an id, which costs one repeated warning at most. When the directory is not
writable the id cannot be kept, and the warning shows at every Stop.

- `start`, on `SessionStart` (startup, clear): names each stub import whose target is not a file
  on disk, as `additionalContext` for the agent to relay. The Stop
  check alone missed a stub that imported a deleted `SOUL.md`.

An import is read the way Claude Code reads it, by `claude_imports.py` beside this file (its
docstring has the rules): a backslash other than `\\ ` ends the path,
an `#anchor` is dropped, a quoted path is no import, trailing punctuation stays in the path, and
code spans, fenced and indented code blocks are skipped. A mid-prose import counts: that form is
exactly what failed to load. Only the stub's own imports are checked, not imports of the files
it imports. The check measures loading, not whether the model attends to what loaded.

The log is `$CLAUDE_PLUGIN_DATA/instructions-loaded.jsonl` (`~/.claude/instructions-load-check/`
when the variable is unset). It is bounded: a write that finds it past MAX_BYTES first moves it
to `instructions-loaded.1.jsonl`, replacing the older one, so the two files hold at most about
2 x MAX_BYTES. Two loads rotating at the same moment can drop the older file early; the check
reads both files and only needs the current session's lines.

Dependency-free (stdlib only). A broken check must never break a session: a missing, empty or
malformed log, an unreadable stub or payload, or any internal error exits 0 with no output.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # for claude_imports, imported where used

MAX_BYTES = 256 * 1024
LOG_NAME = "instructions-loaded.jsonl"
OLD_NAME = "instructions-loaded.1.jsonl"
SESSIONS_NAME = "instructions-load-check.sessions"
MAX_SESSIONS = 500
FIELDS = ("file_path", "memory_type", "load_reason", "parent_file_path")


def log_dir() -> Path:
    data = os.environ.get("CLAUDE_PLUGIN_DATA", "").strip()
    return Path(data) if data else Path.home() / ".claude" / "instructions-load-check"


def append(entry: dict) -> None:
    folder = log_dir()
    folder.mkdir(parents=True, exist_ok=True)
    log = folder / LOG_NAME
    try:
        if log.stat().st_size >= MAX_BYTES:
            os.replace(log, folder / OLD_NAME)
    except OSError:  # no log yet, or another session holds it open on Windows
        pass
    with log.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


def read_log() -> list[dict]:
    entries: list[dict] = []
    for name in (OLD_NAME, LOG_NAME):
        try:
            text = (log_dir() / name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                entries.append(entry)
    return entries


def key(path: str) -> str:
    """A path as a comparable key: absolute, links resolved, case folded where the OS folds it."""
    return os.path.normcase(os.path.realpath(path))


def imports(stub: Path) -> list[Path]:
    """The stub's @imports, resolved, in file order, read as Claude Code reads them (claude_imports.py).

    Imported here, inside main's guard, so a missing module exits 0 like any other internal error."""
    import claude_imports

    return claude_imports.import_paths(stub, stub.read_text(encoding="utf-8-sig", errors="replace"))


def is_stub(entry: dict) -> bool:
    path = entry.get("file_path")
    return (
        isinstance(path, str)
        and entry.get("memory_type") == "User"
        and entry.get("load_reason") != "include"
        and Path(path).name.lower() == "claude.md"
    )


def missing_imports(entries: list[dict], session: str) -> list[tuple[str, list[Path]]]:
    """(stub, its imports with no load) for each stub the session loaded that lacks one."""
    mine = [e for e in entries if e.get("session_id") == session]
    loaded = {
        (key(e["file_path"]), key(e["parent_file_path"]))
        for e in mine
        if isinstance(e.get("file_path"), str) and isinstance(e.get("parent_file_path"), str)
    }
    stubs = list(dict.fromkeys(e["file_path"] for e in mine if is_stub(e)))
    seen: set[str] = set()
    out: list[tuple[str, list[Path]]] = []
    for stub in stubs:
        if key(stub) in seen:
            continue
        seen.add(key(stub))
        try:
            expected = imports(Path(stub))
        except OSError:
            continue
        missing = [p for p in expected if (key(str(p)), key(stub)) not in loaded]
        if missing:
            out.append((stub, missing))
    return out


def render(stub: str, missing: list[Path]) -> str:
    head = (
        f"Instruction imports: {len(missing)} @import(s) in {stub} did not load this session. "
        "Check that each file exists and its import sits outside backticks, on its own line."
    )
    return "\n".join([head] + [f"- {p}" for p in missing])


def logger_down(stub: Path) -> str:
    return (
        f"Instruction imports: no instruction load was logged this session, so whether the "
        f"@imports in {stub} loaded is unknown. The InstructionsLoaded logger is not running: "
        "check that this Claude Code fires InstructionsLoaded, that hooks run under bash, and "
        f"that {log_dir()} is writable."
    )


def decided_sessions() -> list[str]:
    try:
        text = (log_dir() / SESSIONS_NAME).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line.strip() for line in text.splitlines() if line.strip()]


def mark_decided(session: str, known: list[str]) -> None:
    """Keep the session id, trimming the file to the newest MAX_SESSIONS ids once it doubles."""
    path = log_dir() / SESSIONS_NAME
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if len(known) >= 2 * MAX_SESSIONS:
            path.write_text(
                "\n".join(known[-(MAX_SESSIONS - 1) :] + [session]) + "\n", encoding="utf-8"
            )
        else:
            with path.open("a", encoding="utf-8") as f:
                f.write(session + "\n")
    except OSError:  # unwritable: the warning repeats at every Stop rather than going silent
        pass


def check(payload: dict) -> None:
    session = payload.get("session_id")
    if not isinstance(session, str) or not session.strip() or "\n" in session:
        return
    known = decided_sessions()
    if session in known:
        return
    entries = read_log()
    stub = Path.home() / ".claude" / "CLAUDE.md"
    message = ""
    if not any(e.get("session_id") == session for e in entries):
        if stub.is_file():
            message = logger_down(stub)
    else:
        message = "\n".join(render(s, m) for s, m in missing_imports(entries, session))
    mark_decided(session, known)
    if message:
        # ASCII JSON: stdout under Claude Code on Windows is the ANSI code page, which cannot
        # encode every path, and the error would silence the warning.
        print(json.dumps({"systemMessage": message}))


def log(payload: dict) -> None:
    if not isinstance(payload.get("file_path"), str):
        return
    entry = {"ts": time.time(), "session_id": payload.get("session_id")}
    entry.update({f: payload[f] for f in FIELDS if f in payload})
    append(entry)


def start() -> None:
    """At session start, name each stub import whose target is not a file.

    A deleted import target cannot load, and a stub that imported a deleted SOUL.md silently lost
    the imports after it too. This reads the disk only, so it does not wait on the async log, and
    hands the finding to the agent as SessionStart context: the desktop app drops a SessionStart
    systemMessage.
    """
    stub = Path.home() / ".claude" / "CLAUDE.md"
    if not stub.is_file():
        return
    try:
        missing = [p for p in imports(stub) if not p.is_file()]
    except OSError:
        return
    if not missing:
        return
    head = (
        f"Instruction imports: {len(missing)} @import(s) in {stub} point at a file that does not "
        "exist, so they cannot load. Tell the user; fix the stub or restore the file."
    )
    message = "\n".join([head] + [f"- {p}" for p in missing])
    print(
        json.dumps(
            {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}}
        )
    )


def main() -> int:
    try:
        try:
            payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        except ValueError:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        mode = sys.argv[1] if len(sys.argv) > 1 else ""
        if mode == "log":
            log(payload)
        elif mode == "check":
            check(payload)
        elif mode == "start":
            start()
    except Exception:  # noqa: BLE001 - a broken check must not break the session
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
