#!/usr/bin/env python3
"""SessionStart hook: list decision-journal predictions past their by-date (Osasuwu/jarvis#2130).

Decision entries in `decisions.md` carry `predicts: ... by YYYY-MM-DD` (user-level CLAUDE.md
§ Memory), and `/decision-retro` scores them, but the retro is hand-invoked only, so a prediction
whose date passed waited on someone remembering. This hook lists, at session start, each entry of
the project's journal whose `by` date is before today and which no follow-up names. It shows the
list to the user (`systemMessage`, since only the user can run `/decision-retro`) and to the agent
(`additionalContext`), and prints nothing when none is due.

The journal is `decisions-archive.md` then `decisions.md` in the project's memory directory:
`autoMemoryDirectory` from the session's settings (local, then project, in the session's `cwd` and
its git top level, then user; a leading `~` is the home directory), else
`~/.claude/projects/<key>/memory/`, where `<key>` is the main checkout's path with every
non-alphanumeric character replaced by `-`, so every worktree of a repository reads the same
directory (code.claude.com/docs/en/memory). That covers the settings files a person edits, not
every source Claude Code has: managed policy settings, `--settings`, `CLAUDE_CONFIG_DIR`,
`CLAUDE_CODE_PROJECT_DIR_NAME` and the hashed key Claude Code gives a path too long for a
directory name are not read, and a session using one reads a journal elsewhere or none.

An entry is a line `- YYYY-MM-DD — ...` (em dash, en dash or hyphen) holding
`predicts: ... by YYYY-MM-DD`, due after its last `by` date; `predicts: none` has no date and is
never due. A prediction that names its dates in another form (`through 2026-10-31`) is counted, not
listed, once the last of them has passed or when none is a real date: which one it is due on would be
a guess. Only the entry's own `· predicts:` field counts (Osasuwu/jarvis#2168): one opened by
`·` after a space, the last if there are several, since the fields whose text may quote one come
first. A `predicts:` an answer names or quotes is not it, so it sets neither whether the entry is
listed nor its date, and neither does one opened inside a closed quote or code span in a later
field. A quote left open is ignored here, so a stray quote cannot hide the field. A line whose
head is one of `/implement`'s claim, plan or outcome lines
(`claim ...`, `claimed ...`, `outcome ...`, `planner...`, `#N plan:`, `#N plan locked:`,
`#N outcome:`) or a dispatch line (`refused dispatch ...`, `dispatched batch ...`) is never an
entry: the retro reads those as evidence, not subjects (skills/decision-retro/SKILL.md step 1),
though they carry `why:` and `confidence` like a decision. A decision whose answer opens with an
issue reference (`octo-org/service#48: rewrite ...`) stays an entry.

An entry is followed up when another line names it: a revisit `revisits YYYY-MM-DD "<first
clause>": held|reversed` (CLAUDE.md § Memory, Osasuwu/jarvis#2160), a legacy revisit `revisits
YYYY-MM-DD <label>: held|reversed` (the label may be empty), or a `/decision-retro` review line
`review of YYYY-MM-DD "<first clause>"`. A revisit is a `· revisits` field outside quoted text
and code spans, so the same words in an answer's prose or quoted there name nothing
(Osasuwu/jarvis#2168). A quote left open runs to the end of the line, so a revisit behind it
leaves its entry listed until the quote is closed: a false alarm, not a silent clear. A review
whose own outcome field reads `outcome too-early
recheck <date>` names nothing once that date is before today; each review on a line is judged by
the first such field after its clause, and a lesson that uses `too-early` and `recheck` apart
does not count. Case is ignored throughout, a review's clause holding a `"` of its own is cut at
it (the shorter clause still matches), and a clause the retro shortened with `…` matches when its
parts occur in order.

A quoted revisit resolves at most one entry of its date: the one whose first clause (as the
notice shows it) equals the quote, else the one whose answer starts with it. Two or more entries
that equal it, or none that equal it and two or more that start with it, resolve none, as does a
clause that starts no entry of its date: a typo or an ambiguous quote stays listed rather than
clearing a neighbour, and the writer lengthens the quote. Its clause runs to the `"` just before
the outcome's colon, so it may hold `:` (a ref-prefixed answer), `·`, `—` and `"`. Curly quotes
(`“…”`) are not quotes here, so such a line reads as a legacy revisit, and a quote that opens with
`…` never matches, since its first part must open the answer; both leave the entry listed.

A legacy revisit or a review resolves the entries of its date whose text holds the label or
clause. One that names no entry of its date, or only a date, resolves one only when it is that
date's one entry other than the follow-up itself. That is deliberate and fail-visible: the bare
`revisits <date>: held`, which old lines use and are never rewritten, names only a date, and on a
shared date it would otherwise clear every entry of that day at once, most never revisited. An
entry left listed is a false alarm, cleared by a revisit in the quoted form. An entry cleared in
silence is a prediction nobody judges.

A repo that keeps its journal in quarter shards (`docs/decisions/<year>-Q<n>.md`) has its due entries
listed with the others, read from the work tree by skills/decision-retro/shards.py. One decision per file
(`docs/decisions/<date>-<slug>.md`) is not checked: its reviews are PR comments, which a session start
does not fetch. A notice shown for another reason says so.

Output is bounded: the count plus the MAX_LISTED entries due longest, oldest by-date first. Each
distinct (date, label, exact) scans its date's entries once, however many lines repeat it: 2,000 entries
on one date against 5,000 follow-ups with distinct labels take about 5 s, with fifty
labels about 0.1 s. The hook reads the journal as it is at session start; `memory-sync.py pull` runs in
parallel, so a revisit made on another device since the last pull shows from the next session on.

Dependency-free (stdlib only). A broken check must never break a session: a missing or malformed
journal, an unreadable payload or any internal error exits 0, with no output on error.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

MAX_LISTED = 5
CLAUSE_CHARS = 120
GIT_TIMEOUT_S = 5
RETRO = Path(__file__).resolve().parents[1] / "skills" / "decision-retro"  # shards.py is there

DATE = r"\d{4}-\d{2}-\d{2}"
ENTRY = re.compile(rf"^- ({DATE})\s+[—–-]\s+(.*)$")
PREDICTS = r"predicts:"
BY = re.compile(rf"\bby ({DATE})\b")
# A revisit is a `· revisits` field. Group 2 is a quoted revisit's clause, group 3 a legacy
# revisit's label.
REVISITS = re.compile(rf"(?:^|(?<=\s))·\s+revisits:?\s+({DATE})(?:\s+\"([^\n]*?)\"\s*:|([^:·\n]*))")
# Quoted text and code spans (the journal-entry guard keeps the same rule): a straight quote opens
# only at the line's start or after a space or an opening bracket, the next `"` closes it, and a
# span that never closes runs to the end of the line.
CLOSING = {"`": "`", "“": "”", "«": "»"}
REVIEW = re.compile(rf"\breview of ({DATE})(?:\s+\"([^\"]*)\")?")
TOO_EARLY = re.compile(rf"\boutcome too-early recheck ({DATE})")
CLAUSE_END = re.compile(r"\s+[·—]\s+")
# /implement's claim, plan and outcome lines and dispatch lines: evidence for the retro, never
# its subjects (skills/decision-retro/SKILL.md step 1). Matched on the head of the entry, since
# they carry `why:`, `rejected:` and `confidence` like a decision does.
NOT_A_SUBJECT = re.compile(
    r"^(?:claim(?:ed)?|outcome|planner|refused dispatch|dispatched batch)\b"
    r"|^\S*#\d+:?\s+(?:plan(?:\s+locked)?|outcome)\b"
)


def parse_date(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def spans(line: str) -> list[tuple[int, int]]:
    """The [start, end) ranges of the line's quoted text and code spans, quote marks included."""
    found = []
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
        found.append((i, end))
        i = end
    return found


def _quoted(at: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start <= at < end for start, end in ranges)


def own_field(body: str, head: str) -> str | None:
    """The text of the entry's own `· <head>` field, None when it has none (Osasuwu/jarvis#2168).

    A field opens at `·` after a space and runs to the next ` · `; the same words without the
    `·`, as an answer that names the field writes them, are no field. Of several the last is the
    entry's: the format puts the answer, `why:`, `counter:` and `rejected:`, whose text may quote
    one, ahead of it. A field that opens inside a closed quote or code span is quoted text, not the
    entry's, wherever it stands. A quote left open is ignored rather than run to the end of the
    line, so it cannot hide the entry's own field: the entry stays listed, not silent.
    """
    closed = [
        (s, e) for s, e in spans(body) if e - s >= 2 and body[e - 1] == CLOSING.get(body[s], '"')
    ]
    fields = [
        m
        for m in re.finditer(rf"(?:^|(?<=\s))·\s+{head}\s*(.*?)(?=\s+·\s+|$)", body)
        if not _quoted(m.start(), closed)
    ]
    return fields[-1].group(1) if fields else None


def first_clause(body: str) -> str:
    clause = CLAUSE_END.split(body, maxsplit=1)[0].strip()
    return clause if len(clause) <= CLAUSE_CHARS else clause[: CLAUSE_CHARS - 1] + "…"


def _follow_ups(lines: list[str], today: date) -> list[tuple[int, str, str, bool]]:
    """(line index, date named, label, exact) of every line that follows an entry up. The label
    is a revisit's quoted clause (exact), the text between a legacy revisit's date and its colon,
    or a review's quoted clause; "" when absent."""
    found: list[tuple[int, str, str, bool]] = []
    for i, line in enumerate(lines):
        ranges = spans(line) if "revisits" in line else []
        for match in REVISITS.finditer(line):
            if _quoted(match.start(), ranges):
                # A revisit the line quotes, as an answer naming the form does, names nothing.
                continue
            quoted = match.group(2)
            exact = quoted is not None
            found.append((i, match.group(1), quoted if exact else match.group(3), exact))
        for match in REVIEW.finditer(line):
            # The review's own outcome field, after its clause; a lesson's words are not it.
            recheck = TOO_EARLY.search(line, match.end())
            if recheck and (parse_date(recheck.group(1)) or today) < today:
                continue
            found.append((i, match.group(1), match.group(2) or "", False))
    return found


def _names(label: str, text: str, exact: bool = False) -> bool:
    """Whether `label` names the entry whose lowercased text is `text`: every part of it between
    the `…` /decision-retro shortens a clause with occurs in the text, in order, ignoring case.
    `exact` (a quoted revisit) also needs the first part to open the text, the entry's answer."""
    stripped = label.strip() if exact else label.strip(" ()[]")
    parts = [p.strip() for p in stripped.lower().split("…")]
    if not any(parts):
        return False
    at = 0
    for n, part in enumerate(filter(None, parts)):
        at = text.find(part, at)
        if at < 0 or (exact and n == 0 and at != 0):
            return False
        at += len(part)
    return True


def overdue(lines: list[str], today: date) -> list[tuple[str, str, str]]:
    """(entry date, by date, first clause) of every due entry, oldest by-date first; the by date is
    "" for one whose date is not written `by YYYY-MM-DD`."""
    entries: dict[str, list[tuple[int, str]]] = {}  # date -> (line index, lowercased text)
    due = []
    for i, line in enumerate(lines):
        m = ENTRY.match(line.strip())
        if not m or parse_date(m.group(1)) is None or NOT_A_SUBJECT.match(m.group(2)):
            continue
        entries.setdefault(m.group(1), []).append((i, m.group(2).lower()))
        predicts = own_field(m.group(2), PREDICTS)
        if predicts is None or predicts.lower().startswith("none"):
            continue
        dates = BY.findall(predicts)
        by = parse_date(dates[-1]) if dates else None
        if by is not None and by < today:
            due.append((i, m.group(1), dates[-1], m.group(2)))
        elif by is None and re.search(DATE, predicts):
            named = [d for d in map(parse_date, re.findall(DATE, predicts)) if d]
            if max(named, default=date.min) < today:
                due.append((i, m.group(1), "", m.group(2)))
    resolved: set[int] = set()
    # One scan of a date's entries per distinct (date, label, exact), however many lines repeat it:
    # the entries the label names, and for a quoted revisit those whose first clause equals it.
    named_by: dict[tuple[str, str, bool], tuple[list[int], list[int]]] = {}
    for j, day, label, exact in _follow_ups(lines, today):
        day_entries = entries.get(day, [])
        if (day, label, exact) not in named_by:
            quote = label.strip().lower()
            named_by[day, label, exact] = (
                [i for i, text in day_entries if _names(label, text, exact)],
                [i for i, text in day_entries if exact and first_clause(text) == quote],
            )
        # j, the follow-up line itself, is never one of the entries it names.
        named, equal = ([i for i in found if i != j] for found in named_by[day, label, exact])
        if exact:
            # One entry or none: an equal first clause wins, else a prefix only one entry has.
            named = equal if equal else named
            named = named if len(named) == 1 else []
        if not named and not exact and len(day_entries) <= 2:
            # A bare date, or a label no entry of that date holds, names an entry only when it
            # is the date's one entry: one revisit must not clear twenty decisions of that day.
            # A quoted revisit never falls back: its clause was meant to name one entry exactly.
            others = [i for i, _ in day_entries if i != j]
            named = others if len(others) == 1 else []
        resolved.update(named)
    listed = [(day, by, first_clause(body)) for i, day, by, body in due if i not in resolved]
    return sorted(listed, key=lambda e: (e[1], e[0]))


def project_key(path: str) -> str:
    """The directory name Claude Code keeps a project under, in ~/.claude/projects."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def _git_roots(cwd: str) -> tuple[str | None, str | None]:
    """(top level of the checkout, main checkout) of `cwd`, None when it is no git checkout."""
    try:
        r = subprocess.run(
            [
                "git",
                "-C",
                cwd,
                "rev-parse",
                "--path-format=absolute",
                "--show-toplevel",
                "--git-common-dir",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError):
        return None, None
    out = r.stdout.splitlines()
    if r.returncode != 0 or len(out) != 2:
        return None, None
    top, common = str(Path(out[0])), Path(out[1])
    main = str(common.parent) if common.name == ".git" else top
    return top, main


def _setting(path: Path) -> str | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8")).get("autoMemoryDirectory")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, str) and value.strip() else None


def memory_dir(cwd: str, home: Path) -> Path:
    """The project's memory directory, as Claude Code resolves it for a session in `cwd`."""
    top, main = _git_roots(cwd)
    dirs = list(dict.fromkeys(d for d in (cwd, top) if d))
    names = ("settings.local.json", "settings.json")
    candidates = [Path(d) / ".claude" / name for name in names for d in dirs]
    for path in [*candidates, home / ".claude" / "settings.json"]:
        value = _setting(path)
        if value:
            value = str(home) + value[1:] if value.startswith("~") else value
            return Path(value)
    root = main or cwd
    return home / ".claude" / "projects" / project_key(root) / "memory"


def read_lines(memdir: Path) -> list[str]:
    lines: list[str] = []
    for name in ("decisions-archive.md", "decisions.md"):
        try:
            text = (memdir / name).read_text(encoding="utf-8-sig", errors="replace")
            lines.extend(text.splitlines())
        except OSError:
            pass
    return lines


def shards_due(folder: Path, today: date) -> list[tuple[str, str, str]]:
    """`overdue`'s rows for a repo's quarter shards."""
    if not folder.is_dir():
        return []
    sys.path.append(str(RETRO))
    import shards

    def open_(follow: str) -> bool:
        return follow == "-" or (
            follow.startswith("recheck ") and follow.split()[1] < today.isoformat()
        )

    return [
        (e.day, e.by, e.clause)
        for e, follow in shards.rows(folder)
        if e.by and e.by < today.isoformat() and open_(follow)
    ]


def render(found: list[tuple[str, str, str]], places: str, per_file: bool = False) -> str:
    """The notice; `places` names the journals the entries are in, `per_file` a repo journal not checked."""

    def count(n: int) -> str:
        return f"{n} prediction" if n == 1 else f"{n} predictions"

    due = sorted((e for e in found if e[1]), key=lambda e: (e[1], e[0]))
    n, undated = len(due), len(found) - len(due)
    out = []
    if due:
        out.append(
            f"Decision journal: {count(n)} past the by-date that no follow-up names, in {places}. "
            "Run /decision-retro to judge them."
        )
    out += [f"- {day} (due {by}): {clause}" for day, by, clause in due[:MAX_LISTED]]
    if n > MAX_LISTED:
        out.append(f"- … and {n - MAX_LISTED} more")
    if undated:
        out.append(
            f"Decision journal: {count(undated)} with a passed date not written `by YYYY-MM-DD`, not listed, "
            f"in {places}."
        )
    if per_file:
        out.append(
            "The decision files in docs/decisions are not checked here: /decision-retro reads them."
        )
    return "\n".join(out)


def main() -> int:
    try:
        try:
            payload = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
        except ValueError:
            payload = {}
        cwd = payload.get("cwd") if isinstance(payload, dict) else None
        cwd, today = str(cwd or os.getcwd()), date.today()
        memdir = memory_dir(cwd, Path.home())
        folder = Path(_git_roots(cwd)[0] or cwd) / "docs" / "decisions"
        found = {memdir: overdue(read_lines(memdir), today), folder: shards_due(folder, today)}
        due = [e for entries in found.values() for e in entries]
        if due:
            text = render(
                due,
                " and ".join(str(where) for where, entries in found.items() if entries),
                per_file=any(folder.glob("[0-9]*-[0-9]*-[0-9]*-*.md")),
            )
            # ASCII JSON (`…` for `…`): stdout under Claude Code on Windows is the ANSI code
            # page, which cannot encode journal text, and the error would silence the notice.
            print(
                json.dumps(
                    {
                        "systemMessage": text,
                        "hookSpecificOutput": {
                            "hookEventName": "SessionStart",
                            "additionalContext": text,
                        },
                    }
                )
            )
    except Exception:  # noqa: BLE001 - a broken check must not break the session
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
