"""The confirmation pass over a repo journal's `proposed` decisions, for /decision-retro.

A file in `docs/decisions/` stays `proposed` until every login in `participants` has filled its own
column in the `**Решение целиком**` row of the confirmation table. The person fills their own
cell; an agent working under that person's login fills it only with the person's verbatim quote
in «…», with a date and where it was said, never a paraphrase (the repo's `docs/decisions/README.md`,
§ Тело, item 6). This script edits that one cell and the `status` line, so a
teammate's column is never touched and `confirmed` is set only when the row is full.

Usage:
  python confirm.py list DIR --login LOGIN [--cap N]
      Files in DIR with `status: proposed`, LOGIN in `participants` and LOGIN's cell empty, oldest
      first (date, then slug), at most N (default 25). One row each, tab-separated: date, slug,
      first line of `## Ответ`; then `-- <shown> of <total> awaiting LOGIN`. A file LOGIN is a
      participant of but whose cell cannot be found is named on stderr as `skip <file>: <reason>`; so
      is a proposed file with no participants, and one whose status is missing or a misspelt
      `proposed`. Exit 1 when DIR does not exist. Logins compare in any case, as on GitHub.
  python confirm.py confirm --login LOGIN --cell TEXT FILE...
      Writes TEXT into LOGIN's cell of each FILE and sets `status: confirmed` where every
      participant's cell is then filled. Prints `<file>\\t<status>` per file. Every file is checked
      before any is written: one refusal leaves all of them as they were (exit 1). TEXT that does
      not open with a «…» quote, or carries no YYYY-MM-DD date, is refused (exit 2).
  python confirm.py dispute --login LOGIN --point TEXT FILE...
      Adds `возражение: LOGIN — TEXT` under `## Возражения` (replacing a lone `нет`) and sets
      `status: disputed`. No cell is written.

Line endings and a BOM are kept as they are.
"""

from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

CAP = 25
SERVICE_FILES = {"README.md", "INDEX.md"}
SHARD_NAME = re.compile(
    r"\d{4}-Q[1-4]\.md"
)  # a quarter shard is shards.py's (SHARDS.md), not a decision file
TABLE_SECTION = "## Критики и подтверждения"
WHOLE_ROW = "Решение целиком"
QUOTE = re.compile(
    r"«[^»]+»"
)  # must open the cell: a «…» later on may be the question, not the answer
DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
PIPE = re.compile(r"(?<!\\)\|")


class Refused(Exception):
    pass


def _split_lines(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def _body(line: str) -> tuple[str, str]:
    stripped = line.rstrip("\r\n")
    return stripped, line[len(stripped) :]


def _frontmatter(lines: list[str]) -> tuple[dict[str, object], int]:
    """Keys of the leading `---` block and the index of its closing line."""
    if not lines or _body(lines[0])[0].lstrip("﻿") != "---":
        raise Refused("no frontmatter")
    fields: dict[str, object] = {}
    key = None
    for i in range(1, len(lines)):
        text = _body(lines[i])[0]
        if text == "---":
            return fields, i
        if not text.strip() or text.lstrip().startswith("#"):
            continue
        item = re.match(r"\s+-\s*(.*)$", text)
        if item and key is not None:
            fields.setdefault(key, [])
            if isinstance(fields[key], list):
                fields[key].append(item.group(1).strip().strip("\"'"))
            continue
        m = re.match(r"([A-Za-z_]+):\s*(.*)$", text)
        if not m:
            continue
        key, value = m.group(1), m.group(2).strip()
        if value.startswith("[") and value.endswith("]"):
            fields[key] = [v.strip().strip("\"'") for v in value[1:-1].split(",") if v.strip()]
        elif value:
            fields[key] = value.strip("\"'")
        else:
            fields[key] = []
    raise Refused("frontmatter not closed")


def _cells(row: str) -> list[str]:
    parts = PIPE.split(row)
    return parts[1:-1]


def _table(lines: list[str]) -> tuple[list[str], int]:
    """The header cells of the table under `## Критики и подтверждения` and its whole-decision row."""
    start = next((i for i, l in enumerate(lines) if _body(l)[0].strip() == TABLE_SECTION), None)
    if start is None:
        raise Refused(f"no {TABLE_SECTION} section")
    header = None
    for i in range(start + 1, len(lines)):
        text = _body(lines[i])[0].strip()
        if text.startswith("## "):
            break
        if not text.startswith("|"):
            continue
        cells = [c.strip() for c in _cells(text)]
        if header is None and cells and cells[0] == "#":
            header = cells
        elif header is not None and len(cells) > 1 and cells[1].strip("*").strip() == WHOLE_ROW:
            return header, i
    raise Refused("no confirmation table" if header is None else f"no «{WHOLE_ROW}» row")


class Decision:
    def __init__(self, path: Path) -> None:
        self.path = path
        with path.open(encoding="utf-8", newline="") as handle:
            self.lines = _split_lines(handle.read())
        self.fields, self.fm_end = _frontmatter(self.lines)

    @property
    def participants(self) -> list[str]:
        value = self.fields.get("participants", [])
        return value if isinstance(value, list) else [value]

    @property
    def status(self) -> str:
        return str(self.fields.get("status", ""))

    def answer(self) -> str:
        inside = False
        for line in self.lines[self.fm_end + 1 :]:
            text = _body(line)[0].strip()
            if text.startswith("## "):
                inside = text == "## Ответ"
            elif inside and text:
                return text
        return ""

    def has_participant(self, login: str) -> bool:
        return login.casefold() in (p.casefold() for p in self.participants)

    def _column(self, header: list[str], login: str) -> int:
        names = [name.casefold() for name in header]
        if login.casefold() not in names:
            raise Refused(f"no {login} column")
        return names.index(login.casefold())

    def cell(self, login: str) -> str:
        header, row = _table(self.lines)
        cells = _cells(_body(self.lines[row])[0])
        index = self._column(header, login)
        if index >= len(cells):
            raise Refused(f"row too short for the {login} column")
        return cells[index].strip()

    def set_cell(self, login: str, text: str) -> None:
        header, row = _table(self.lines)
        body, ending = _body(self.lines[row])
        start, end = body.index("|"), body.rindex("|")
        cells = _cells(body)
        index = self._column(header, login)
        if index >= len(cells):
            raise Refused(f"row too short for the {login} column")
        cells[index] = f" {text} "
        self.lines[row] = body[:start] + "|" + "|".join(cells) + "|" + body[end + 1 :] + ending

    def set_status(self, status: str) -> None:
        for i in range(1, self.fm_end):
            body, ending = _body(self.lines[i])
            if re.match(r"status:", body):
                self.lines[i] = f"status: {status}{ending}"
                self.fields["status"] = status
                return
        raise Refused("no status line")

    def add_objection(self, line: str) -> None:
        ending = _body(self.lines[0])[1] or "\n"
        start = next(
            (i for i, l in enumerate(self.lines) if _body(l)[0].strip() == "## Возражения"), None
        )
        if start is None:
            raise Refused("no ## Возражения section")
        end = next(
            (
                i
                for i in range(start + 1, len(self.lines))
                if _body(self.lines[i])[0].startswith("## ")
            ),
            len(self.lines),
        )
        filled = [i for i in range(start + 1, end) if _body(self.lines[i])[0].strip()]
        if len(filled) == 1 and _body(self.lines[filled[0]])[0].strip().lower() == "нет":
            self.lines[filled[0]] = line + _body(self.lines[filled[0]])[1]
        elif filled:
            self.lines.insert(filled[-1] + 1, line + ending)
        else:
            self.lines.insert(start + 1, ending + line + ending)

    def save(self) -> None:
        with self.path.open("w", encoding="utf-8", newline="") as handle:
            handle.write("".join(self.lines))


def _decision_files(directory: Path) -> list[Path]:
    return [
        p
        for p in sorted(directory.glob("*.md"))
        if p.name not in SERVICE_FILES and not SHARD_NAME.fullmatch(p.name)
    ]


def _status_problem(status: str) -> str | None:
    """Why a status that is not `proposed` may be one all the same; None for any other word, since
    the repo's README names its own statuses."""
    if not status:
        return "no status"
    if difflib.get_close_matches(status.casefold(), ["proposed"], cutoff=0.85):
        return f"unknown status '{status}', is it 'proposed'?"
    return None


def awaiting(directory: Path, login: str) -> tuple[list[Decision], list[str]]:
    """Proposed decisions whose `login` cell is empty, oldest first, and skip notes."""
    found, skipped = [], []
    for path in _decision_files(directory):
        try:
            decision = Decision(path)
        except Refused as error:
            skipped.append(f"skip {path}: {error}")
            continue
        if decision.status != "proposed":
            problem = _status_problem(decision.status)
            if problem:
                skipped.append(f"skip {path}: {problem}")
            continue
        if not decision.participants:
            skipped.append(f"skip {path}: no participants")
            continue
        if not decision.has_participant(login):
            continue
        try:
            if decision.cell(login):
                continue
        except Refused as error:
            skipped.append(f"skip {path}: {error}")
            continue
        found.append(decision)
    found.sort(key=lambda d: (str(d.fields.get("date", "")), str(d.fields.get("slug", ""))))
    return found, skipped


def cmd_list(args: argparse.Namespace) -> int:
    if not Path(args.dir).is_dir():
        print(f"no such directory: {args.dir}", file=sys.stderr)
        return 1
    found, skipped = awaiting(Path(args.dir), args.login)
    for note in skipped:
        print(note, file=sys.stderr)
    shown = found[: args.cap]
    for d in shown:
        print(f"{d.fields.get('date', '')}\t{d.fields.get('slug', '')}\t{d.answer()}")
    print(f"-- {len(shown)} of {len(found)} awaiting {args.login}")
    return 0


def _check_cell(text: str) -> str | None:
    if "\n" in text or "\r" in text:
        return "the cell is one line: join the quote's lines with ' / '"
    if not QUOTE.match(text.strip()):
        return "the cell opens with the person's verbatim quote in «…»"
    if not DATE.search(text):
        return "the cell needs the date the person said it (YYYY-MM-DD)"
    return None


def _load_proposed(paths: list[str], login: str) -> list[Decision]:
    decisions, errors = [], []
    for name in paths:
        try:
            d = Decision(Path(name))
            if d.status != "proposed":
                raise Refused(f"status is {d.status or 'missing'}, not proposed")
            if not d.has_participant(login):
                raise Refused(f"{login} is not in participants")
            decisions.append(d)
        except Refused as error:
            errors.append(f"{name}: {error}")
    if errors:
        raise Refused("\n".join(errors))
    return decisions


def cmd_confirm(args: argparse.Namespace) -> int:
    problem = _check_cell(args.cell)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    text = args.cell.replace("|", "\\|")
    try:
        decisions = _load_proposed(args.files, args.login)
        errors = []
        for d in decisions:  # every edit in memory first; nothing is saved while any file refuses
            try:
                if d.cell(args.login):
                    raise Refused(f"{args.login} cell already filled")
                d.set_cell(args.login, text)
                if all(d.cell(login) for login in d.participants):
                    d.set_status("confirmed")
            except Refused as error:
                errors.append(f"{d.path}: {error}")
        if errors:
            raise Refused("\n".join(errors))
    except Refused as error:
        print(error, file=sys.stderr)
        return 1
    for d in decisions:
        d.save()
        print(f"{d.path}\t{d.status}")
    return 0


def cmd_dispute(args: argparse.Namespace) -> int:
    if "\n" in args.point or "\r" in args.point:
        print("the objection is one line", file=sys.stderr)
        return 2
    try:
        decisions = _load_proposed(args.files, args.login)
        for d in decisions:
            d.add_objection(f"возражение: {args.login} — {args.point}")
            d.set_status("disputed")
    except Refused as error:
        print(error, file=sys.stderr)
        return 1
    for d in decisions:
        d.save()
        print(f"{d.path}\t{d.status}")
    return 0


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("list")
    p.add_argument("dir")
    p.add_argument("--login", required=True)
    p.add_argument("--cap", type=int, default=CAP)
    p.set_defaults(run=cmd_list)
    p = sub.add_parser("confirm")
    p.add_argument("--login", required=True)
    p.add_argument("--cell", required=True)
    p.add_argument("files", nargs="+")
    p.set_defaults(run=cmd_confirm)
    p = sub.add_parser("dispute")
    p.add_argument("--login", required=True)
    p.add_argument("--point", required=True)
    p.add_argument("files", nargs="+")
    p.set_defaults(run=cmd_dispute)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
