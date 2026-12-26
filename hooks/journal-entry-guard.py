#!/usr/bin/env python3
"""PreToolUse[Bash|PowerShell|terminal|Edit|Write] hook: a decision entry written to decisions.md carries a sourced `counter:`.

The journal format (user-level CLAUDE.md § Memory; EXAMPLE below is a whole entry) requires
`· counter: <user|agent|critic>, <before lock|at journaling> — <objection> → <answer>` on every
decision entry. Without it a proposal that was only agreed to reads like one that was argued; the
counter field is the trace that an objection was put. The lock is the moment the decision was made.
A bare counter read the same whether it was put to the user before the lock or first written
while journaling, so its source and timing come first.
Prose alone did not hold the format, so this hook does.

A decision entry is a line holding `- <date>` that carries `· why:` and `confidence`; review
lines and /implement's claim lines carry neither, so they pass. Every `· counter:` outside a
quoted `· revisits <date> "…": held|reversed` clause must be sourced, and one of them must be the
entry's own field: written after a space, after the entry's `· why:`, and outside quoted text or
a code span (Osasuwu/jarvis#2168). A revisited clause missing its closing quote still ends at its
`: held` or `: reversed`. Where a clause ends is read both ways, as short and as long as it can
be, and each check takes the reading that blocks (Osasuwu/jarvis#2175). The short reading skips an
inner quote only as a pair holding no `·`. So a closing quote with no outcome after it, and no such
pair opened by it, ends the clause, and a bare counter after that quote is checked, not masked by a
later `"…": held`. A quote that does open a `·`-free pair reads as an inner quote and the clause
runs on, as `"set "v" · counter: …": held` must (Osasuwu/jarvis#2162).
Checked writes:
- a Bash, PowerShell or Terminal-panel (`mcp__*__run_in_terminal`) command naming `decisions`
  that writes to a file: `>>`, `tee`, `Add-Content`, `Out-File` or `Set-Content`. Both are looked
  for in the text and in its loose readings (`shell_read.loose`: quotes, backticks and backslashes
  gone), so `deci""sions.md` or `t''ee` is checked like the plain spelling (Osasuwu/jarvis#2145);
- an Edit or Write of a file named `decisions*`. Only lines the call adds are checked: a line
  already in any `decisions*` file in the same directory is not added, so rewriting a journal,
  or moving its older entries into the archive, passes whatever counter form they carry.
A write that passes is given the recorded decisions nearest to its first entry (`journal_news.near_notice`),
as context beside the tool result: a decision that repeats or overturns an older one is seen while it
is still cheap to say so. That half never blocks; when the search fails, the context says it did.
Exit 2 blocks the call; stderr is shown to the agent. An event the guard cannot read, or a bug in
it, blocks too: an unhandled exit 1 would let the write through unchecked (Osasuwu/jarvis#2145).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import shell_read  # noqa: E402
except Exception:  # read in written_lines, inside main's try: the call blocks
    shell_read = None

# pre_lock.py in skills/decision-retro keeps the same marker list: what this hook guards is
# what the retro must find.
WRITE_MARKERS = (">>", "tee ", "add-content", "out-file", "set-content")
ENTRY = re.compile(r"- \d{4}-\d{2}-\d{2}\b.*")
COUNTER = re.compile(r"· counter: (?:user|agent|critic), (?:before lock|at journaling) — \S")
COUNTER_FIELD = re.compile(r"· counter:")
# The revisited entry's first clause: the `· revisits <date> "<clause>": held|reversed` field. It
# opens only at a field (`· revisits`), so a "revisits <date> "…"" in the answer's prose cannot open
# a clause that runs on to the real one and hides the counter between them. It ends at the first
# closing quote followed by `: held` or `: reversed`, so a `":` or `»:` inside the clause does not
# end it early. A clause whose closing quote is missing ends at the first `: held` or `: reversed`
# that ends its field (a ` · ` or the end of the line follows), with no closing quote before it, so
# it masks what the closed clause would (Osasuwu/jarvis#2168) and no more: a closed clause that
# lacks its outcome, or a `: held` inside a later field, cannot stretch it over a bare counter.
# This is the clause read as long as it can be: the closed form also runs past a closing quote
# that has no outcome after it, on to any later `"…": held` (Osasuwu/jarvis#2175).
REVISITED_CLAUSE = re.compile(
    r'· revisits:?\s+\d{4}-\d{2}-\d{2}\s+["“«]'
    r'(?:.*?["”»]\s*:\s*(?:held|reversed)\b|[^"”»]*?:\s*(?:held|reversed)(?=\s+·\s|\s*$))'
)
# The same clause read as short as it can be (Osasuwu/jarvis#2175). A quote inside it is skipped
# only as a pair that holds no `·`: a straight one opened after a space or an opening bracket, a
# curly one, a guillemet, a Russian low-high one (`„…“`). Any other quote ends the clause, and the
# closed form matches only when `: held` or `: reversed` follows that quote. No skipped pair spans a
# `·`, so none spans a counter field: a closing quote with no outcome after it ends the clause unless
# it opens a pair that closes before the next `·`, and an inner opener with no closer before the next
# `·` stops it too. The form missing its closing quote is the same as above.
REVISITED_CLAUSE_SHORT = re.compile(
    r'· revisits:?\s+\d{4}-\d{2}-\d{2}\s+["“«]'
    r'(?:(?:[^"”»“«„]|(?<=[\s(\[{])"[^"·]*"|“[^”·]*”|«[^»·]*»|„[^“”·]*[“”])*?["”»]\s*:\s*(?:held|reversed)\b'
    r'|[^"”»]*?:\s*(?:held|reversed)(?=\s+·\s|\s*$))'
)
WHY_FIELD = re.compile(r"· why:")
# Quoted text and code spans: what the entry quotes is not one of its fields. A straight quote opens
# only at the line's start or after a space or an opening bracket, so an inch mark (`12"`) opens
# nothing; the next `"` closes it. A span that never closes runs to the end of the line, which can
# only hide a counter and so block, never pass.
CLOSING = {"`": "`", "“": "”", "«": "»"}
EXPECTED = "· counter: <user|agent|critic>, <before lock|at journaling> — <objection> → <answer>"
# A whole valid entry: the block message shows it, so the writer needs no other page to fix theirs.
EXAMPLE = (
    "- 2026-01-31 — adopt X · why: it is cheaper · counter: agent, at journaling — none raised"
    " · rejected: Y (slower) · predicts: X is used in two repos by 2026-03-31 · reversible · confidence 0.7"
)
NOT_OWN = (
    "A `· counter:` inside quotes, a code span, a revisited clause or the answer ahead of `· why:` "
    "is not the entry's own field"
)


def _spans(line: str) -> list[tuple[int, int]]:
    """The [start, end) ranges of the line's quoted text and code spans, quote marks included."""
    spans = []
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if ch == '"' and (i == 0 or line[i - 1].isspace() or line[i - 1] in "([{"):
            close = '"'
        elif ch in CLOSING:
            close = CLOSING[ch]
        else:
            i += 1
            continue
        end = line.find(close, i + 1)
        end = n if end < 0 else end + 1
        spans.append((i, end))
        i = end
    return spans


def _masked(line: str, clause: re.Pattern) -> set[int]:
    """The positions of `line` inside a match of `clause`."""
    return {i for m in clause.finditer(line) for i in range(m.start(), m.end())}


def _blanked(line: str, positions: set[int]) -> str:
    """`line` with `positions` blanked, same length, so a position in it is one in `line`."""
    return "".join(" " if i in positions else ch for i, ch in enumerate(line))


def _unsourced_counter(line: str) -> int | None:
    """Where the entry's counter fails: None when it holds, -1 when it has no counter field.

    A revisited clause is another entry's text and may carry a counter of either form
    (jarvis#2162), so it is blanked first. Every `· counter:` left must be sourced: a sourced one
    elsewhere cannot stand in for a bare one, and a failing one is returned by position.

    The entry's own counter is one of those that is a field: written after a space, after the
    entry's `· why:` and outside quoted text or a code span. A sourced counter only quoted in the
    answer, a `why:` or a `rejected:` is not one, so an entry with nothing else has no counter
    field (Osasuwu/jarvis#2168).

    Where a clause ends can be read two ways, and each check takes the reading that blocks
    (Osasuwu/jarvis#2175): a counter is exempt from being sourced only when both readings put it
    in the clause, and it can be the entry's own only when neither does. So a counter that only
    the long reading masks can neither hide unsourced nor stand in as the entry's own.
    """
    long = _masked(line, REVISITED_CLAUSE)
    # Intersected, so the short reading never masks more than the long one: by construction this
    # check blocks every line the long reading alone would block.
    short = _masked(line, REVISITED_CLAUSE_SHORT) & long
    for m in COUNTER_FIELD.finditer(_blanked(line, short)):
        if not COUNTER.match(line, m.start()):
            return m.start()
    own = _blanked(line, long)
    fields = [m.start() for m in COUNTER_FIELD.finditer(own)]
    spans = _spans(own)

    def quoted(at: int) -> bool:
        return any(start <= at < end for start, end in spans)

    why = next((m.start() for m in WHY_FIELD.finditer(own) if not quoted(m.start())), len(own))
    if any(at > why and own[at - 1].isspace() and not quoted(at) for at in fields):
        return None
    return -1


def _bad(lines) -> list[tuple[str, int]]:
    """Decision entries whose counter fails, each with where it fails (-1: no counter field)."""
    bad = []
    for raw in lines:
        match = ENTRY.search(raw)
        line = match.group(0) if match else ""
        if "· why:" in line and "confidence" in line:
            at = _unsourced_counter(line)
            if at is not None:
                bad.append((line, at))
    return bad


def _journal_lines(path: Path) -> set[str]:
    """Lines already in any journal file beside `path`: moving an entry is not writing one."""
    lines = set()
    try:
        siblings = list(path.parent.glob("decisions*"))
    except OSError:
        return lines
    for sibling in siblings:
        try:
            lines.update(line.strip() for line in sibling.read_text(encoding="utf-8").splitlines())
        except (OSError, UnicodeDecodeError):
            continue
    return lines


def _added(old: str, new: str, path: Path) -> list[str]:
    before = {line.strip() for line in old.splitlines()} | _journal_lines(path)
    return [line for line in new.splitlines() if line.strip() not in before]


def written_lines(tool: str, tool_input: dict) -> list[str]:
    """The lines this call adds to a decision journal; [] when it writes none."""
    if tool in ("Bash", "PowerShell") or shell_read.TERMINAL.fullmatch(tool):
        command = str(tool_input.get("command", ""))
        texts = [command, *shell_read.loose(command)]
        if not any("decisions" in t and any(m in t.lower() for m in WRITE_MARKERS) for t in texts):
            return []
        return command.splitlines()
    path = Path(str(tool_input.get("file_path", "")))
    if not path.name.startswith("decisions"):
        return []
    if tool == "Edit":
        return _added(
            str(tool_input.get("old_string", "")), str(tool_input.get("new_string", "")), path
        )
    if tool == "Write":
        return _added("", str(tool_input.get("content", "")), path)
    return []


def repo_decision(tool: str, tool_input: dict) -> list[str]:
    """The decision a Write or Edit puts into a repo's own `docs/decisions/`, as a journal line, so the
    search below reads it like one. Nothing is checked in such a file: its README sets its format."""
    path = Path(str(tool_input.get("file_path", "")))
    if tool not in ("Write", "Edit") or path.parts[-3:-1] != ("docs", "decisions"):
        return []
    import journal_news

    text = str(tool_input.get("content" if tool == "Write" else "new_string", ""))
    if journal_news.SHARD.match(path.name):
        heads = [m for m in map(journal_news.SHARD_HEADING.match, text.splitlines()) if m]
        return [f"- {m.group(1)} — {m.group(2)}" for m in heads[-1:]]
    named, answer = journal_news.DECISION_FILE.match(path.name), journal_news.ANSWER.search(text)
    return [f"- {named.group(1)} — {answer.group(1).strip()}"] if named and answer else []


def nearest_decisions(
    lines: list[str], cwd: str = ".", tool: str = "", tool_input: dict | None = None
) -> str:
    """What to show beside a write that passed; '' when it writes no decision."""
    entries = [
        m.group(0)
        for m in map(ENTRY.search, lines)
        if m and "· why:" in m.group(0) and "confidence" in m.group(0)
    ]
    try:
        entries = entries or repo_decision(tool, tool_input or {})
        if not entries:
            return ""
        import journal_news

        return journal_news.near_notice(entries[0], Path(cwd))
    except Exception as exc:  # advice, so it never blocks; its silence would read as "none is near"
        return f"The recorded decisions nearest to this entry could not be searched ({type(exc).__name__}: {exc})."


def main() -> int:
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        tool, tool_input = str(payload.get("tool_name", "")), payload.get("tool_input") or {}
        lines = written_lines(tool, tool_input)
        bad = _bad(lines)
    except Exception as exc:  # an unhandled exit 1 lets the write through unchecked; block instead
        note = f"BLOCKED (journal-entry-guard): guard error, call blocked: {type(exc).__name__}: {exc}\n"
        sys.stderr.buffer.write(note.encode("utf-8", "replace"))
        return 2
    if bad:
        # Show the counter that failed when there is one; the head of a long entry hides it.
        line, at = bad[0]
        excerpt = line[at:][:120] if at >= 0 else line[:120]
        # A line that holds a counter but has none of its own: say why that one does not count.
        # Any other line: show where the field stands in a whole entry.
        misplaced = at < 0 and COUNTER_FIELD.search(line)
        note = f". {NOT_OWN}" if misplaced else f". A valid entry: `{EXAMPLE}`. Yours"
        message = (
            f"BLOCKED: decision entry needs `{EXPECTED}` — who raised the objection and when; "
            "none put before the lock is `· counter: agent, at journaling — none raised` "
            f"(journal format, user-level CLAUDE.md){note}: {excerpt}\n"
        )
        # Bytes, not text: a cp1252 stderr would raise on the middot and exit 1, which does not block.
        sys.stderr.buffer.write(message.encode("utf-8"))
        return 2
    cwd = str(payload.get("cwd") or ".")
    if near := nearest_decisions(lines, cwd, tool, tool_input):
        context = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": near}}
        sys.stdout.write(json.dumps(context) + "\n")  # ASCII, so any stdout encoding takes it
    return 0


if __name__ == "__main__":
    sys.exit(main())
