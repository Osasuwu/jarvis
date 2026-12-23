"""Cut a decision's session transcript at the moment the decision was locked.

Finds the session that wrote a decisions.md entry (matched by a substring of the entry; a
Bash/PowerShell append, an Edit or a Write) and writes that session's dialogue -- user text,
assistant text, AskUserQuestion, Skill and Agent calls and handoff-file reads with their
results -- up to and including the append, nothing after.
The process judge reads only this file, so it cannot see the outcome: structural blinding
against hindsight, where a prompt-level "ignore what happened later" does not hold.

The main threads are searched first. Only when none of them wrote the entry are subagent
transcripts searched: an unattended worker journals from one, and it counts as its own session.

`--prior` prepends the session the locking one continued from (a handoff), cut at the lock's
timestamp, so deliberation done there reaches the judge without anything after the lock.

Usage: python pre_lock.py --entry "<substring>" --out FILE [--session ID8] [--prior ID8]
       [--projects-dir DIR]
Exit codes: 0 written, 1 no session found, 2 several sessions match (paths on stderr, earliest
write first), 3 --prior matches no session or several.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

KEPT_TOOLS = ("AskUserQuestion", "Skill", "Agent", "Task")
TEXT_CAP = 6000
RESULT_CAP = 3000
# hooks/journal-entry-guard.py keeps the same marker list: what the hook guards is what this finds.
WRITE_MARKERS = (">>", "tee ", "add-content", "out-file", "set-content")


def _written_text(block: dict) -> str:
    """The text a tool call writes into a decisions journal, or "" if it writes none."""
    if block.get("type") != "tool_use":
        return ""
    name, args = block.get("name"), block.get("input") or {}
    if name in ("Bash", "PowerShell"):
        cmd = str(args.get("command", ""))
        lowered = cmd.lower()
        return cmd if "decisions" in cmd and any(m in lowered for m in WRITE_MARKERS) else ""
    path = Path(str(args.get("file_path", "")))
    # A repo journal keeps one file per decision under docs/decisions/ (see REPO-JOURNAL.md).
    if name in ("Edit", "Write") and (
        path.name.startswith("decisions") or path.parent.name == "decisions"
    ):
        return str(args.get("new_string" if name == "Edit" else "content", ""))
    return ""


def _appended_lines(block: dict, entry: str) -> list[str]:
    # The caller's substring carries no quotes, so they are dropped from both sides. A review line
    # quotes the entry's first clause; the session that wrote it did not lock it. An Edit line
    # already in its old_string was there before the call.
    entry = entry.replace('"', "")
    old = (
        str((block.get("input") or {}).get("old_string", "")) if block.get("name") == "Edit" else ""
    )
    return [
        line
        for line in _written_text(block).splitlines()
        if entry in line.replace('"', "") and " review of " not in line and line not in old
    ]


def _is_append(block: dict, entry: str) -> bool:
    return bool(_appended_lines(block, entry))


def _is_handoff_read(block: dict) -> bool:
    """A Read, Bash or PowerShell call that opens a handoff file: its result is pre-lock context."""
    if block.get("type") != "tool_use" or block.get("name") not in ("Read", "Bash", "PowerShell"):
        return False
    args = block.get("input") or {}
    return "handoff" in str(args.get("file_path") or args.get("command") or "").lower()


def _is_subagent(path: Path) -> bool:
    return "subagents" in path.parts


def _records(path: Path):
    # Every record of a subagent's own transcript is a sidechain, so the filter holds for a main
    # thread only.
    keep_sidechains = _is_subagent(path)
    with open(path, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            try:
                rec = json.loads(raw)
            except ValueError:
                continue
            if keep_sidechains or not rec.get("isSidechain"):
                yield rec


def find_sessions(projects_dir: Path, entry: str, session: str = "") -> list[Path]:
    """Every session that wrote `entry` into a decisions journal, earliest write first.

    Subagent transcripts count only when no main thread wrote it. `session` is the entry's
    `session <id8>` prefix; it narrows the scan to that session, whose subagents carry the same id.
    """
    return _writers(projects_dir.glob(f"*/{session}*.jsonl"), entry) or _writers(
        projects_dir.glob(f"*/{session}*/subagents/**/*.jsonl"), entry
    )


def _writers(paths, entry: str) -> list[Path]:
    hits = []
    for path in paths:
        with open(path, encoding="utf-8", errors="replace") as fh:
            if not any("decisions" in line for line in fh):
                continue
        for rec in _records(path):
            content = (rec.get("message") or {}).get("content")
            if isinstance(content, list) and any(_is_append(b, entry) for b in content):
                hits.append((rec.get("timestamp") or "", str(path), path))
                break
    return [path for _, _, path in sorted(hits)]


def _dialogue(path: Path, entry: str | None = None, until: str = "") -> tuple[str, str]:
    """The dialogue of `path` and the timestamp it stopped at.

    With `entry`, it ends at that entry's append, inclusive. With `until`, it ends before the
    first record stamped at or after it.
    """
    lines: list[str] = []
    kept_ids: dict[str, str] = {}
    for rec in _records(path):
        stamp = rec.get("timestamp") or ""
        if until and stamp >= until:
            return "\n".join(lines) + "\n", stamp
        ts = stamp[:16]
        content = (rec.get("message") or {}).get("content")
        if rec.get("type") == "user":
            if isinstance(content, str):
                content = [{"type": "text", "text": content}]
            for block in content or []:
                if block.get("type") == "text":
                    lines.append(f"[{ts}] USER: {block['text'][:TEXT_CAP]}")
                elif block.get("type") == "tool_result" and block.get("tool_use_id") in kept_ids:
                    body = block.get("content")
                    body = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
                    lines.append(
                        f"[{ts}] RESULT<{kept_ids[block['tool_use_id']]}>: {body[:RESULT_CAP]}"
                    )
        elif rec.get("type") == "assistant" and isinstance(content, list):
            for block in content:
                appended = _appended_lines(block, entry) if entry is not None else []
                if appended:
                    # A Bash append is shown whole; an Edit or Write shows only the entry's lines,
                    # since its content may be the entire journal.
                    written = block["input"].get("command") or "\n".join(appended)
                    lines.append(f"[{ts}] JOURNAL_APPEND: {written}")
                    return "\n".join(lines) + "\n", stamp
                if block.get("type") == "text":
                    lines.append(f"[{ts}] ASSISTANT: {block['text'][:TEXT_CAP]}")
                elif block.get("type") == "tool_use" and (
                    block.get("name") in KEPT_TOOLS or _is_handoff_read(block)
                ):
                    kept_ids[block["id"]] = block["name"]
                    args = json.dumps(block.get("input"), ensure_ascii=False)[:RESULT_CAP]
                    lines.append(f"[{ts}] TOOL<{block['name']}>: {args}")
    if entry is not None:
        raise ValueError(f"{path}: no append of the entry found")
    return "\n".join(lines) + "\n", ""


def pre_lock_dialogue(path: Path, entry: str) -> str:
    return _dialogue(path, entry)[0]


def _header(path: Path) -> str:
    if not _is_subagent(path):
        return f"# session {path.stem}"
    parts = path.parts
    return f"# subagent {path.stem} of session {parts[parts.index('subagents') - 1]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--entry", required=True, help="substring of the decisions.md entry")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument(
        "--session", default="", help="the entry's `session <id8>` value, if it has one"
    )
    parser.add_argument(
        "--prior", default="", help="id prefix of the session the locking one continued from"
    )
    parser.add_argument(
        "--projects-dir",
        type=Path,
        default=Path(os.path.expanduser("~/.claude/projects")),
    )
    args = parser.parse_args(argv)

    sessions = find_sessions(args.projects_dir, args.entry, args.session)
    if not sessions:
        print("no session found", file=sys.stderr)
        return 1
    if len(sessions) > 1:
        print("several sessions match:", *sessions, sep="\n", file=sys.stderr)
        return 2
    text, lock_stamp = _dialogue(sessions[0], args.entry)
    text = f"{_header(sessions[0])}\n\n{text}"
    if args.prior:
        priors = sorted(args.projects_dir.glob(f"*/{args.prior}*.jsonl"))
        if len(priors) != 1:
            print(
                f"--prior {args.prior} matches {len(priors)} sessions",
                *priors,
                sep="\n",
                file=sys.stderr,
            )
            return 3
        prior_text, _ = _dialogue(priors[0], until=lock_stamp)
        text = f"# prior session {priors[0].stem}\n\n{prior_text}\n{text}"
    args.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
