#!/usr/bin/env python3
"""PostToolUse[Bash|PowerShell|Edit|Write|MultiEdit] hook: report memory files over their bound.

User-level CLAUDE.md § Memory sets byte bounds for the files in a memory dir:
`~/.claude/projects/*/memory/`, or a project's dir in the synced store,
`<store>/memory/<owner>/<repo>/`. The store is found as `hooks/memory-sync.py`
finds it: `$JARVIS_MEMORY_STORE`, else `~/.claude/memory-store`. Prose alone did
not hold them. After a tool call that touched a memory file, this hook measures
it and, when a bound is broken, tells the agent which file, its size and the bound, as
`hookSpecificOutput.additionalContext`. It never blocks (the call already ran) and stays silent for
a file within its bounds and for any file outside a memory dir.

Bounds, in bytes (`wc -c`), as in CLAUDE.md § Memory:
- `MEMORY.md`: more than 150 lines or more than 20 000 bytes;
- `decisions.md`: more than 50 000 bytes; its last entry (from the last line starting with a
  date, optionally after `- `, `## ` or `**`, to the end of the file) more than 1 500 bytes,
  newline included, as `tail -n 1 decisions.md | wc -c` counts a one-line entry;
- any other `*.md` topic file: more than 8 000 bytes. `decisions-archive.md` is exempt, and so
  is `delegate-shadow.md`, a closed log kept as a record, which nothing loads.
- nothing under `<store>/memory/weekly-retro/` is checked: that is the weekly routine's own
  directory, where the plugin has one, not a project's memory dir, and its `route/backlog.md`
  only grows by design.

Which files: Edit/Write/MultiEdit name one; Bash/PowerShell name a memory dir in the command (the
store by its path, or as `$JARVIS_MEMORY_STORE` / `$env:JARVIS_MEMORY_STORE` when that is set), and
the files checked are the ones named in it by file name, or, when the command writes (`>`, `tee`,
`sed -i`, `mv`, `Set-Content` ...) without naming one, every `*.md` in that dir (a loop or glob).

Dependency-free (stdlib only). A broken check must never block a session: any internal error
exits 0 with no output.
"""

import glob
import json
import os
import re
import sys
from pathlib import Path

MEMORY_MD_LINES = 150
MEMORY_MD_BYTES = 20_000
JOURNAL_BYTES = 50_000
ENTRY_BYTES = 1_500
TOPIC_BYTES = 8_000
EXEMPT = ("decisions-archive.md", "delegate-shadow.md")
LOOP_DIR = "weekly-retro"  # <store>/memory/weekly-retro/: a routine's records, not project memory

ENTRY_START = re.compile(r"^(- |## |\*\*)?\[?\d{4}-\d{2}-\d{2}")
# A project's default memory dir, relative to ~/.claude. The synced store is matched in _roots().
_SEG = r"[^/\s\"'`;|&<>()$]+"
_END = r"(?=[/\s\"'`;|&<>)]|$)"
MEMORY_FILE = re.compile(r"(?:^|/)\.claude/+projects/+[^/]+/+memory/+[^/]+$")
# `>` also matches `>>`; `2>&1` and `>&2` redirect streams, not files.
WRITE_MARKER = re.compile(
    r"(?<![0-9&])>(?!&)|\btee\b|\bsed\s+(?:-\w*i|--in-place)|\b(?:mv|cp|rm|truncate|dd)\b"
    r"|add-content|out-file|set-content|remove-item|move-item|copy-item",
    re.I,
)


def _norm(text: str) -> str:
    return text.replace("\\", "/")


def store_dir() -> Path:
    """The synced store, resolved as `store_dir()` in hooks/memory-sync.py resolves it."""
    env = os.environ.get("JARVIS_MEMORY_STORE")
    return Path(env).expanduser() if env else Path.home() / ".claude" / "memory-store"


def _key(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _in_store(path: Path) -> bool:
    """`path` is a file directly in a project's dir of the store: <store>/memory/<owner>/<repo>/<file>."""
    parts = Path(_key(path)).parts
    root = Path(_key(store_dir() / "memory")).parts
    if len(parts) != len(root) + 3 or parts[: len(root)] != root:
        return False
    return parts[len(root)] != os.path.normcase(LOOP_DIR)


def _roots() -> list[tuple[re.Pattern, Path]]:
    """(pattern, base): a memory dir a command can name, as group 1 relative to base."""
    home = Path.home() / ".claude"
    store = store_dir()
    roots = [(re.compile(rf"\.claude/+(projects/+{_SEG}/+memory){_END}"), home)]
    names = []
    if os.environ.get("JARVIS_MEMORY_STORE"):
        names.append(r"(?i:\$env:JARVIS_MEMORY_STORE)|\$\{?JARVIS_MEMORY_STORE\}?(?!\w)")
    if _key(store) == _key(home / "memory-store"):
        names.append(r"\.claude/+memory-store")
    literal = _norm(os.path.abspath(store)).rstrip("/")
    flags = "i" if os.name == "nt" else ""  # Windows paths are case-insensitive
    names.append(rf"(?{flags}:(?<![\w.~/-]){re.escape(literal)})")
    for name in names:
        roots.append((re.compile(rf"(?:{name})/+(memory/+{_SEG}/+{_SEG}){_END}"), store))
    return roots


def breaches(path: Path) -> list[str]:
    """One message per bound `path` (a file inside a memory dir) breaks."""
    name = path.name
    if name in EXEMPT or path.suffix != ".md":
        return []
    try:
        data = path.read_bytes()
    except OSError:
        return []
    size = len(data)
    out = []
    if name == "MEMORY.md":
        lines = len(data.decode("utf-8", "replace").splitlines())
        if size > MEMORY_MD_BYTES:
            out.append(
                f"{path} is {size} bytes, over the {MEMORY_MD_BYTES}-byte bound for MEMORY.md."
            )
        if lines > MEMORY_MD_LINES:
            out.append(
                f"{path} is {lines} lines, over the {MEMORY_MD_LINES}-line bound for MEMORY.md."
            )
    elif name == "decisions.md":
        if size > JOURNAL_BYTES:
            out.append(
                f"{path} is {size} bytes, over the {JOURNAL_BYTES}-byte bound for decisions.md."
            )
        lines = data.decode("utf-8", "replace").splitlines()
        starts = [i for i, line in enumerate(lines) if ENTRY_START.match(line)]
        if starts:
            last = "\n".join(lines[starts[-1] :]).rstrip()
            last_bytes = len(last.encode("utf-8")) + 1
            if last_bytes > ENTRY_BYTES:
                out.append(
                    f"the last entry of {path} is {last_bytes} bytes, over the {ENTRY_BYTES}-byte "
                    "bound for one decisions.md entry."
                )
    elif size > TOPIC_BYTES:
        out.append(f"{path} is {size} bytes, over the {TOPIC_BYTES}-byte bound for a topic file.")
    return out


def _edited_file(tool_input: dict, cwd: str) -> list[Path]:
    raw = str(tool_input.get("file_path", ""))
    if not raw:
        return []
    path = Path(raw)
    if not path.is_absolute() and cwd:
        path = Path(cwd) / path
    return [path] if MEMORY_FILE.search(_norm(str(path))) or _in_store(path) else []


def _command_files(command: str) -> list[Path]:
    text = _norm(command)
    writes = bool(WRITE_MARKER.search(text))
    files: list[Path] = []
    for regex, base in _roots():
        for match in regex.finditer(text):
            pattern = str(base / match.group(1))  # pathlib folds repeated "/"
            for directory in sorted(glob.glob(pattern)):
                if base == store_dir() and not _in_store(Path(directory) / "x.md"):
                    continue
                candidates = sorted(Path(directory).glob("*.md"))
                named = [p for p in candidates if p.name in text]
                files.extend(named if named else (candidates if writes else []))
    return files


def main() -> int:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        tool = str(payload.get("tool_name", ""))
        tool_input = payload.get("tool_input") or {}
        if tool in ("Bash", "PowerShell"):
            files = _command_files(str(tool_input.get("command", "")))
        else:
            files = _edited_file(tool_input, str(payload.get("cwd", "")))
        messages = []
        for path in dict.fromkeys(files):
            messages.extend(breaches(path))
        if messages:
            note = (
                "Memory bound exceeded (CLAUDE.md § Memory): "
                + " ".join(messages)
                + " Fix it now: rotation and shrink commands are in ~/.claude/plugins/marketplaces/jarvis/reference/memory-bounds.md."
            )
            print(
                json.dumps(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PostToolUse",
                            "additionalContext": note,
                        }
                    }
                )
            )
    except Exception:  # noqa: BLE001 - a broken check must not break the session
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
