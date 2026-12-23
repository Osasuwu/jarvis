"""Each decision entry's own predicted date and confidence, for /decision-retro steps 1 and 4.

An entry's answer, `why:`, `counter:` or `rejected:` may quote the words `predicts:` or
`confidence` (the journal's own entries do), so a scan for the words reads the wrong date or
confidence. The fields are read the way hooks/decision-overdue.py reads them: a field opens at
`·` after a space, one inside a closed quote or code span is quoted text, and the last of a name
that is left is the entry's own (Osasuwu/jarvis#2168). That hook is
loaded rather than copied, so the retro and the session-start reminder cannot disagree on which
entries are due.

An entry from before the `·` fields (`— why: … — confidence 0.75`) has no field to tell from a
quote, and none in the journal quotes a second confidence, so its one `confidence N` is read.

Usage: python fields.py FILE...   (the journal files, e.g. decisions-archive.md decisions.md)
Prints one row per subject entry, tab-separated: entry date, its own predicted by-date (`-` when
it has no dated `predicts:` field or predicts none), its own confidence (`-` when absent), and its
first clause. A subject is a dated line carrying `why:`; claim, outcome, review and dispatch lines
are left out. A file that does not exist (a journal that never rotated has no archive) is named on
stderr and skipped; exit 1 when none of them exists.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / "hooks" / "decision-overdue.py"
_spec = importlib.util.spec_from_file_location("decision_overdue", HOOK)
overdue = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(overdue)

NUMBER = re.compile(r"\d(?:\.\d+)?")
LEGACY_CONFIDENCE = re.compile(r"\bconfidence\s+(\d(?:\.\d+)?)")


def _confidence(body: str) -> float | None:
    if overdue.own_field(body, r"why:") is None:
        number = LEGACY_CONFIDENCE.search(body)
        return float(number.group(1)) if number else None
    stated = overdue.own_field(body, r"confidence\b:?")
    number = NUMBER.match(stated) if stated is not None else None
    return float(number.group(0)) if number else None


def entries(lines: list[str]) -> list[tuple[str, str | None, float | None, str]]:
    """(entry date, own by-date or None, own confidence or None, first clause) per subject entry."""
    found = []
    for line in lines:
        m = overdue.ENTRY.match(line.strip())
        if (
            not m
            or overdue.parse_date(m.group(1)) is None
            or overdue.NOT_A_SUBJECT.match(m.group(2))
        ):
            continue
        body = m.group(2)
        if "why:" not in body:
            continue
        predicts = overdue.own_field(body, overdue.PREDICTS)
        dates = (
            overdue.BY.findall(predicts)
            if predicts and not predicts.lower().startswith("none")
            else []
        )
        by = dates[-1] if dates and overdue.parse_date(dates[-1]) else None
        found.append((m.group(1), by, _confidence(body), overdue.first_clause(body)))
    return found


def main(paths: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    found = [path for path in paths if Path(path).is_file()]
    for path in paths:
        if path not in found:
            print(f"no such file, skipped: {path}", file=sys.stderr)
    for path in found:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        for day, by, confidence, clause in entries(lines):
            stated = "-" if confidence is None else f"{confidence:g}"
            print(f"{day}\t{by or '-'}\t{stated}\t{clause}")
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
