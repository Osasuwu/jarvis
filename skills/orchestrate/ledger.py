#!/usr/bin/env python3
"""Write one fact into a run's LEDGER.md, in the section it belongs to.

    ledger.py <ledger> event "<text>"
    ledger.py <ledger> decision "<text>"
    ledger.py <ledger> row "<issue>" [--new] [--verified] Column=value ...
    ledger.py <ledger> section "<heading>" --from-file <path>

`event` and `decision` stamp the line with UTC. `row` rewrites the named cells of a Dispatch row:
`--new` adds the row, `--verified` stamps its `Verified at`. A bare `N` or `#N` names the one row
whose issue ends in `#N`. `section` replaces a whole section's body (HANDOFF, Human queue) with
the file's text, keeping its heading. A shell append lands below HANDOFF, where §8 does not look
for it, and a `sed` over a table row fails silently when the cell moved on.

The file is left as it was, exit 2, on anything that cannot be placed: a section the ledger does
not have, an issue with no row or with several, a bare `N` with `--new`, a column the table does
not have, a section body that is empty, not UTF-8, or carries a `## ` heading of its own.
"""

from __future__ import annotations

import argparse
import datetime
import os
import re
import sys
import tempfile
from pathlib import Path

CELL = re.compile(r"(?<!\\)\|")
VERIFIED = "Verified at"
BARE = re.compile(r"#?\d+")


class LedgerError(ValueError):
    """The fact has no place in this ledger."""


def utc() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def one_line(text: str) -> str:
    if "\n" in text or "\r" in text:
        raise LedgerError("a ledger entry is one line")
    return text


def section(lines: list[str], name: str) -> tuple[int, int]:
    """Index of the section's heading and of the line where the section ends."""
    start = next(
        (i for i, x in enumerate(lines) if x == f"## {name}" or x.startswith(f"## {name} ")),
        None,
    )
    if start is None:
        raise LedgerError(f"no section '{name}' in this ledger")
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")),
        len(lines),
    )
    return start, end


def add_entry(lines: list[str], name: str, text: str) -> str:
    start, end = section(lines, name)
    entry = f"- {utc()} — {one_line(text)}"
    body = [x for x in lines[start + 1 : end] if not x.startswith("- <UTC>")]
    while body and not body[-1].strip():
        body.pop()
    lines[start:end] = [lines[start], *(body or [""]), entry, ""]
    return entry


def replace_section(lines: list[str], name: str, text: str) -> str:
    start, end = section(lines, name)
    body = text.replace("\r\n", "\n").split("\n")
    if heads := [x for x in body if x.startswith("## ")]:
        raise LedgerError(f"the file holds a '## ' line {heads}; it is the body of '{name}' only")
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    if not body:
        raise LedgerError(f"the body for '{name}' is empty; write 'none' to clear it")
    lines[start:end] = [lines[start], "", *body, ""]
    return lines[start]


def cells(line: str) -> list[str]:
    return [c.strip() for c in CELL.split(line.strip()[1:-1])]


def render(row: list[str]) -> str:
    return "| " + " | ".join(row) + " |"


def set_row(lines: list[str], issue: str, fields: dict[str, str], new: bool, verified: bool) -> str:
    start, end = section(lines, "Dispatch")
    table = [i for i in range(start + 1, end) if lines[i].startswith("|")]
    if len(table) < 2:
        raise LedgerError("the Dispatch section has no table")
    columns = cells(lines[table[0]])
    if verified:
        fields = {**fields, VERIFIED: utc()}
    if unknown := [k for k in fields if k not in columns]:
        raise LedgerError(f"no column {unknown}; the table has {columns}")
    rows = table[2:]
    if new and BARE.fullmatch(issue):
        raise LedgerError(f"a new row needs owner/repo#N, got {issue}")
    found = [i for i in rows if cells(lines[i])[0] == issue]
    if not found and BARE.fullmatch(issue):
        number = "#" + issue.lstrip("#")
        found = [i for i in rows if cells(lines[i])[0].endswith(number)]
        if len(found) > 1:
            names = [cells(lines[i])[0] for i in found]
            raise LedgerError(f"{issue} matches {len(found)} rows: {names}")
    if new and found:
        raise LedgerError(f"{issue} already has a row")
    if len(found) > 1:
        raise LedgerError(f"{issue} has {len(found)} rows")
    if not new and not found:
        known = [cells(lines[i])[0] for i in rows]
        raise LedgerError(f"no row for {issue}; rows: {known}; --new adds one")
    row = cells(lines[found[0]]) if found else [issue] + [""] * (len(columns) - 1)
    if len(row) != len(columns):
        raise LedgerError(f"the row for {issue} has {len(row)} cells, the table {len(columns)}")
    for key, value in fields.items():
        row[columns.index(key)] = CELL.sub(r"\\|", one_line(value))
    if found:
        lines[found[0]] = render(row)
    else:
        lines.insert(table[-1] + 1, render(row))
    return render(row)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("ledger", type=Path)
    sub = ap.add_subparsers(dest="command", required=True)
    for name in ("event", "decision"):
        sub.add_parser(name).add_argument("text")
    row = sub.add_parser("row")
    row.add_argument("issue")
    row.add_argument("--new", action="store_true")
    row.add_argument("--verified", action="store_true")
    row.add_argument("fields", nargs="*", metavar="Column=value")
    whole = sub.add_parser("section")
    whole.add_argument("heading")
    whole.add_argument("--from-file", type=Path, required=True)
    # Before Python 3.12 argparse stops taking Column=value after a flag and hands them back here.
    args, late = ap.parse_known_args(argv)
    if late and (args.command != "row" or any(x.startswith("-") for x in late)):
        ap.error(f"unrecognized arguments: {' '.join(late)}")
    if args.command == "row":
        args.fields += late

    try:
        raw = args.ledger.read_bytes().decode("utf-8")
        eol = "\r\n" if "\r\n" in raw else "\n"
        lines = raw.split(eol)
        if args.command == "event":
            written = add_entry(lines, "Events", args.text)
        elif args.command == "decision":
            written = add_entry(lines, "Decisions", args.text)
        elif args.command == "section":
            try:
                text = args.from_file.read_bytes().decode("utf-8-sig")
            except UnicodeDecodeError as e:
                raise LedgerError(f"{args.from_file} is not UTF-8: {e}") from e
            written = replace_section(lines, args.heading, text)
        else:
            pairs = [f.partition("=") for f in args.fields]
            if bad := [k for k, eq, _ in pairs if not eq]:
                raise LedgerError(f"expected Column=value, got {bad}")
            fields = {k: v for k, _, v in pairs}
            written = set_row(lines, args.issue, fields, args.new, args.verified)
    except (LedgerError, OSError) as e:
        print(f"ledger.py: {e}", file=sys.stderr)
        return 2

    fd, tmp = tempfile.mkstemp(dir=args.ledger.parent, prefix=".ledger-")
    with os.fdopen(fd, "wb") as f:
        f.write(eol.join(lines).encode("utf-8"))
    os.replace(tmp, args.ledger)
    print(written)
    return 0


if __name__ == "__main__":
    sys.exit(main())
