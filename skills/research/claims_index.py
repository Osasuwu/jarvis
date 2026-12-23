"""Build the claims index for a /research run from its sub-question ledgers.

The main thread synthesizes from this index, not from whole ledgers: reading five 39-57K-char
ledgers whole made one run compact again and again. Format, cap and why:
LEDGER.md.

    python claims_index.py <ledger> [<ledger> ...]

stdout: one line per claim, in ledger order: `<id> | <label> | <source> | <claim>`.
stderr: problems and warnings.

Exit 0: every claim line was read. Exit 1: at least one claim line could not be read, or a
claim ID appears twice; the index on stdout is incomplete, so fix the ledger and rebuild.
Exit 2: usage error or a ledger that cannot be read - never a pass.

A ledger over the cap is a warning, not a failure: the index is still complete. Declare it
under Coverage as an overrun.

A ledger line (LEDGER.md):

    C204 | quoted | <claim> | "<verbatim quote>" | <URL, with version for a paper> | <section>

The source is the rightmost field after the claim that holds a URL; a line with no URL (an
`inference`, `prior` or `measured` claim) takes its last field. A `quoted` or `snippet` claim
without a URL is a problem: its source was lost.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Per sub-question ledger, in characters. Derivation in LEDGER.md.
LEDGER_CAP_CHARS = 20_000

LABELS = ("quoted", "snippet", "inference", "prior", "measured")
NEEDS_URL = ("quoted", "snippet")

# A line that starts with a claim ID, with or without a list marker or bold. Every such line
# is a claim: it is either read or reported, never skipped.
_CLAIM_START_RE = re.compile(r"^\s*(?:[-*]\s+)?\**(C\d+)\**(?=[\s|]|$)")
_URL_RE = re.compile(r"https?://\S+")


def parse_line(line: str) -> tuple[str, str, str, str] | str | None:
    """`(id, label, source, claim)` for a claim line, a problem string, or None if no claim."""
    start = _CLAIM_START_RE.match(line)
    if not start:
        return None
    claim_id = start.group(1)
    rest = line[start.end() :].strip()
    if not rest.startswith("|"):
        return f"{claim_id}: not in ledger format (`<id> | <label> | <claim> | ...`)"
    fields = [field.strip() for field in rest[1:].split(" | ")]
    if len(fields) < 2 or not fields[0] or not fields[1]:
        return f"{claim_id}: needs at least a label and a claim"
    label, claim, after = fields[0], fields[1], fields[2:]
    if label not in LABELS:
        return f"{claim_id}: label {label!r} is not one of {', '.join(LABELS)}"
    with_url = [field for field in after if _URL_RE.search(field)]
    if with_url:
        source = with_url[-1]
    elif label in NEEDS_URL:
        return f"{claim_id}: a {label} claim with no URL"
    elif after:
        source = after[-1]
    else:
        source = "-"
    return claim_id, label, source, claim


def build_index(ledgers: list[tuple[str, str]]) -> tuple[list[str], list[str], list[str]]:
    """Index lines, problems and warnings for `(name, text)` ledgers, in the order given."""
    index: list[str] = []
    problems: list[str] = []
    warnings: list[str] = []
    seen: dict[str, str] = {}
    for name, text in ledgers:
        if len(text) > LEDGER_CAP_CHARS:
            warnings.append(f"over-cap: {name}: {len(text)} chars > {LEDGER_CAP_CHARS}")
        for number, line in enumerate(text.splitlines(), start=1):
            parsed = parse_line(line)
            if parsed is None:
                continue
            if isinstance(parsed, str):
                problems.append(f"unreadable-claim: {name}:{number}: {parsed}")
                continue
            claim_id, label, source, claim = parsed
            if claim_id in seen:
                problems.append(
                    f"duplicate-id: {name}:{number}: {claim_id} already in {seen[claim_id]}"
                )
                continue
            seen[claim_id] = f"{name}:{number}"
            index.append(f"{claim_id} | {label} | {source} | {claim}")
    return index, problems, warnings


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if not argv:
        print("usage: python claims_index.py <ledger> [<ledger> ...]", file=sys.stderr)
        return 2
    ledgers = []
    for arg in argv:
        try:
            ledgers.append((arg, Path(arg).read_text(encoding="utf-8-sig")))
        except (OSError, UnicodeDecodeError) as error:
            print(
                f"ERROR {arg}: cannot read ({error.__class__.__name__}) - no index", file=sys.stderr
            )
            return 2
    index, problems, warnings = build_index(ledgers)
    for line in index:
        print(line)
    for message in warnings + problems:
        print(message, file=sys.stderr)
    print(f"{len(index)} claims from {len(ledgers)} ledgers", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
