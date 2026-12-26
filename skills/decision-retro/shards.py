"""A repo's quarter-shard decision journal, row per entry, for /decision-retro step 1.

Some repos keep their decisions in `docs/decisions/<year>-Q<n>.md` (Osasuwu/jarvis): hand-written
shards of `## <date> — <title>` sections, each holding `### <title>` entries, or one entry written
directly under the section. An entry is a block with a `- **Answer:**` bullet or its own
`**Confidence:**` (a decision written as a table, jarvis 2026-Q4.md:306); its other fields are
bullets too (`- **Predicts:**`, `- **Revisits:**`, a `**Confidence:**` that may share a line with
`**Reversibility:**`). A shard with no such blocks (the 2026-Q2 export, whose entries are already
in the memory journal) gives no rows, and per-decision files (a team journal's `<date>-<slug>.md`) are
not read: they are `REPO-JOURNAL.md`'s.

Usage: python shards.py DIR   (the repo's `docs/decisions`; a missing directory is named on stderr)

Prints one row per entry, oldest first, tab-separated:

  date  by  confidence  follow-up  loop  place  first-clause

- `by`: the latest date the `Predicts` bullet sets with `by <date>` (any case), else the latest
  date it names at all (`from merge to 2027-02-28`); `-` when it predicts `none …` or has no
  bullet. A prediction with two checks is judged once both dates have passed.
- `confidence`: the entry's `**Confidence:**` number, `-` when absent.
- `follow-up`: `reviewed` when a `review of <date> "<clause>"` line in any shard names it (the
  review line format of SKILL.md step 6), `recheck <date>` when every such review said
  `outcome too-early recheck <date>` (the latest date), `reversed` when its heading says
  `— superseded …` or a later `Revisits` bullet quotes it (`<date> "<clause>" — **reversed**`),
  else `-`. A quoted clause names the entry of its date whose printed clause or title equals it,
  else the one whose title it opens (a `…` shortening is read as the memory hook reads it), else
  the sole entry of the section whose `##` heading it opens (jarvis revisits quote headings,
  2026-Q4.md:2045); one that fits two or more names none, so an ambiguous quote leaves both listed rather than
  clearing a neighbour.
- `loop`: `loop` when the entry predicts something (a `Predicts` bullet that is not `none …`)
  and its section heading or that bullet names the self-improve loop: the loop's own
  prediction, whose verdict the user confirms rather than the loop scoring itself
  (2026-11-30 decision, D14), else `-`. No jarvis prediction says "self-improve" itself, so
  the heading is what finds it; an entry that predicts none is judged on its why.
- `place`: `<shard file>:<line of the entry's heading>`.
- `first-clause`: the title up to its first ` — ` or ` · `, as the memory journal's clause, or
  the whole title when another entry of the same date has the same first clause (jarvis numbers
  a grill's answers `D1 — …` per branch). Double quotes in the title are dropped, since the
  clause sits inside them in a review line. A review quotes it as printed.

The review and clause helpers are the memory hook's (`hooks/decision-overdue.py`), loaded rather
than copied, as `fields.py` does.
"""

from __future__ import annotations

import importlib.util
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

HOOK = Path(__file__).resolve().parents[2] / "hooks" / "decision-overdue.py"
_spec = importlib.util.spec_from_file_location("decision_overdue", HOOK)
overdue = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(overdue)

DATE = overdue.DATE
SHARD_NAME = re.compile(r"\d{4}-Q[1-4]\.md")
SECTION = re.compile(rf"^## ({DATE})\s+[—–-]\s+(.*)$")
ANY_DATE = re.compile(rf"\b{DATE}\b")
BY_DATE = re.compile(rf"\bby\s+({DATE})\b", re.IGNORECASE)
CONFIDENCE = re.compile(r"\*\*Confidence:\*\*\s*(\d(?:\.\d+)?)")
SUPERSEDED = re.compile(r"\s[—–-]\s+superseded\b", re.IGNORECASE)
LOOP = re.compile(r"\bself[- ]improve", re.IGNORECASE)
QUOTED = re.compile(rf"({DATE})\s+\"([^\"\n]+)\"")
REVERSED = re.compile(r"\breversed\b", re.IGNORECASE)


@dataclass
class Entry:
    day: str
    title: str
    section: str
    place: str
    lines: list[str] = field(default_factory=list)
    clause: str = ""

    @property
    def name(self) -> str:
        """The title without double quotes, which would end a quoted clause."""
        return " ".join(self.title.replace('"', "").split())

    def bullet(self, name: str) -> str | None:
        """The text of the entry's `- **<name>:**` bullet with its indented continuation lines."""
        for i, line in enumerate(self.lines):
            if line.startswith(f"- **{name}:**"):
                text = [line[len(f"- **{name}:**") :]]
                for more in self.lines[i + 1 :]:
                    if not more.strip() or not more[0].isspace():
                        break
                    text.append(more.strip())
                return " ".join(part.strip() for part in text).strip()
        return None

    @property
    def is_subject(self) -> bool:
        return self.bullet("Answer") is not None or bool(CONFIDENCE.search("\n".join(self.lines)))

    @property
    def by(self) -> str | None:
        predicts = self.bullet("Predicts")
        if not predicts or predicts.lower().startswith("none"):
            return None
        dates = BY_DATE.findall(predicts) or ANY_DATE.findall(predicts)
        valid = [d for d in dates if overdue.parse_date(d)]
        return max(valid) if valid else None

    @property
    def confidence(self) -> str:
        m = CONFIDENCE.search("\n".join(self.lines))
        return f"{float(m.group(1)):g}" if m else "-"

    @property
    def loop(self) -> bool:
        predicts = self.bullet("Predicts")
        if not predicts or predicts.lower().startswith("none"):
            return False
        return bool(LOOP.search(self.section) or LOOP.search(predicts))


def _blocks(name: str, lines: list[str]) -> list[Entry]:
    blocks: list[Entry] = []
    section: tuple[str, str] | None = None
    current: Entry | None = None
    for n, line in enumerate(lines, start=1):
        if line.startswith("# ") or line.startswith("## ") or line.startswith("### "):
            current = None
            if line.startswith("### "):
                if section:
                    current = Entry(section[0], line[4:].strip(), section[1], f"{name}:{n}")
            else:
                m = SECTION.match(line) if line.startswith("## ") else None
                section = (m.group(1), m.group(2).strip()) if m else None
                if section:
                    current = Entry(section[0], section[1], section[1], f"{name}:{n}")
            if current:
                blocks.append(current)
        elif current:
            current.lines.append(line)
    return blocks


def _clauses(entries: list[Entry]) -> None:
    """Set each entry's clause: its first clause, or its whole title when another entry of its
    date has the same first clause, so the clause a review quotes names one entry."""
    seen: dict[tuple[str, str], int] = {}
    for e in entries:
        key = (e.day, overdue.first_clause(e.name).lower())
        seen[key] = seen.get(key, 0) + 1
    for e in entries:
        first = overdue.first_clause(e.name)
        e.clause = first if seen[(e.day, first.lower())] == 1 else e.name


def _named(day: str, clause: str, entries: list[Entry]) -> Entry | None:
    """The one entry of `day` that the quoted `clause` names: the entry whose clause equals it,
    else the one whose title it opens, else the sole entry of the `##` section whose heading it
    equals or opens; None for none or several."""
    quote = clause.strip().lower()
    of_day = [e for e in entries if e.day == day]
    hits = [e for e in of_day if quote in (e.clause.lower(), e.name.lower())]
    if not hits:
        hits = [e for e in of_day if overdue._names(clause, e.name.lower(), exact=True)]
    if not hits:
        sections = {
            e.section for e in of_day if overdue._names(clause, e.section.lower(), exact=True)
        }
        if len(sections) == 1:
            hits = [e for e in of_day if e.section in sections]
    return hits[0] if len(hits) == 1 else None


def rows(directory: Path) -> list[tuple[Entry, str]]:
    """(entry, follow-up) per entry of the directory's quarter shards, oldest first."""
    if not directory.is_dir():
        return []
    shards = sorted(p for p in directory.iterdir() if p.is_file() and SHARD_NAME.fullmatch(p.name))
    texts = [(p.name, p.read_text(encoding="utf-8").splitlines()) for p in shards]
    entries = [e for name, lines in texts for e in _blocks(name, lines) if e.is_subject]
    _clauses(entries)

    reviewed: set[int] = set()
    rechecks: dict[int, str] = {}
    reversed_: set[int] = {id(e) for e in entries if SUPERSEDED.search(e.title)}
    for _name, lines in texts:
        for line in lines:
            for m in overdue.REVIEW.finditer(line):
                target = _named(m.group(1), m.group(2) or "", entries)
                if target is None:
                    continue
                recheck = overdue.TOO_EARLY.search(line, m.end())
                if recheck:
                    rechecks[id(target)] = max(rechecks.get(id(target), ""), recheck.group(1))
                else:
                    reviewed.add(id(target))
    for e in entries:
        revisits = e.bullet("Revisits") or ""
        quotes = list(QUOTED.finditer(revisits))
        for i, m in enumerate(quotes):
            end = quotes[i + 1].start() if i + 1 < len(quotes) else len(revisits)
            said = revisits[m.end() : end].split(";", 1)[0]
            target = _named(m.group(1), m.group(2), entries)
            if target is not None and target is not e and REVERSED.search(said):
                reversed_.add(id(target))

    def follow_up(e: Entry) -> str:
        if id(e) in reviewed:
            return "reviewed"
        if id(e) in rechecks:
            return f"recheck {rechecks[id(e)]}"
        return "reversed" if id(e) in reversed_ else "-"

    ordered = sorted(enumerate(entries), key=lambda pair: (pair[1].day, pair[0]))
    return [(e, follow_up(e)) for _i, e in ordered]


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(argv) != 1:
        print("usage: shards.py DIR", file=sys.stderr)
        return 2
    if not Path(argv[0]).is_dir():
        print(f"no such directory: {argv[0]}", file=sys.stderr)
    for e, follow in rows(Path(argv[0])):
        print(
            "\t".join(
                [
                    e.day,
                    e.by or "-",
                    e.confidence,
                    follow,
                    "loop" if e.loop else "-",
                    e.place,
                    e.clause,
                ]
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
