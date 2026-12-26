"""Checks for a /research report (v7 format): its structure, and its quotes.

Run by the auditor and by the /research skill on a draft before it is saved under
docs/research/, and imported by tests/test_research_skill_structure.py. One file for every
caller — the rules cannot drift apart.

    python check_artifact.py <report.md> [<report.md> ...]
    python check_artifact.py --quotes <report.md> [<report.md> ...]
    python check_artifact.py --disposition <report.md> [<report.md> ...]
    python check_artifact.py --gate <report.md> [<report.md> ...]

Exit 0: every report passes. Exit 1: at least one problem (listed on stdout).
Exit 2: usage error or a file that cannot be read — never a pass.

The structural check (no flag): the frontmatter names the topic, a status and an audit; the
`## Audit` table has a verdict for every claim ID that appears in the report; a claim the
audit removed is really gone; the frontmatter status is the auditor's label verdict; a report
whose status is `open` says what is still open. For a report audited on or after
RECOMMENDATIONS_FROM: in `## Recommendations` (the table # | Recommendation | State | Decided
by) every row's State is the auditor's, `holds`, `needs-experiment`, `needs-decision` or
`open`; a row that does not hold names what it waits on; an `answered` report has no `open`
row; and `--disposition` requires the section.

The disposition check (`--disposition`) is the structural check plus `## Disposition`, the
table the main thread appends at Save, after the audit, in the columns Recommendation | State
| Where. State is `landed` (Where names the carrier), `deferred` (Where names an issue as
`owner/repo#N`, `#N` at the start, or an issue URL, or says `unfiled: <why>`) or `dropped`
(Where gives the reason). A report with no recommendation says `No recommendations: <why>`
instead. Where may not be a placeholder (`-`, `n/a`, `tbd`), a recommendation may not have two
rows, and there is one `## Disposition` section, outside any code fence (an example inside a
fence is not the section). It is opt-in because the auditor runs the plain check before the
section exists. jarvis#2129.

What it cannot check: whether the audit table was written by an independent auditor or typed
in by hand, and whether the text of a claim was edited after its verdict was given. For the
Disposition table, it cannot check that every recommendation in the Summary has a row, or that
`No recommendations:` is true: the Summary is free prose with no recommendation ids to map, so
that stays the main thread's job at Save. Known limits besides: rows written as a bullet list
are not rows, and the section's position in the report is not checked. It is a check on
structure, not on truth.

The quote check (`--quotes`) covers part of that gap without trusting anyone's table: for
every claim labelled `quoted` it fetches the cited `[S<n>]` source and looks
for the quote, verbatim. Each claim gets one verdict:

- `found` — the quote is in a cited source.
- `NOT FOUND` — a cited source was fetched and the quote is not in it.
- `unfetchable` — no cited source could be fetched as text, or each came back near-empty
  (a script-rendered page, a bot check, a PDF on a machine without `pdftotext`). The reason stands
  after each URL. Check by hand; `HTTP 404` may be a URL that never existed.
- `no source` — the line has no readable quote and `[S<n>]`, or `## Sources` has no URL for it.

It exits 1 on `NOT FOUND` and only then: a source that cannot be read never fails the run. Its last
line says how many of the report's claims are labelled `quoted`: the others were not looked at.
It checks wording only — whether the claim says more than the quote does stays the auditor's
job. A checker that looks for a link in the quote's own paragraph cannot be used on these
reports: a v7 claim line cites `[S<n>]`.

The gate check (`--gate`) is what the research-pass gates of `/to-spec` and
`/improve-codebase-architecture` run on the candidate reports they found (jarvis#1939). Exit 0
when at least one candidate passes, 1 when none does (every candidate's reasons are listed). A
candidate passes when it passes the structural check, its status is `answered` (`open` means
the question is still open, so the gate does not pass), and it is at most GATE_MAX_AGE_DAYS old by
the date in its file name. `audit:` that is empty or a placeholder fails the structural check
already.

Sources are fetched over plain HTTP. Where `gh` is installed, a GitHub file that plain HTTP
cannot read and every issue or pull request thread are read through it; where `pdftotext` is
installed, a PDF is read through it. Without them the verdicts are the plain-HTTP ones.

Standard library only.
"""

from __future__ import annotations

import html
import http.client
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import zipfile
import zlib
from datetime import date, timedelta
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

STATUSES = ("answered", "open")
VERDICTS = ("SUPPORTED", "PARTIAL", "UNSUPPORTED", "UNCHECKABLE")
DISPOSITION_STATES = ("landed", "deferred", "dropped")
RECOMMENDATION_STATES = ("holds", "needs-experiment", "needs-decision", "open")
REQUIRED_FIELDS = ("topic", "status", "audit")

# Research-pass gate (`--gate`).
GATE_MAX_AGE_DAYS = 60

# `## Recommendations` (a state per recommendation, set by the auditor) is required at Save
# for a report audited on or after this date; older reports were written without it.
RECOMMENDATIONS_FROM = date(2026, 12, 8)

_FILENAME_RE = re.compile(r"^(?P<slug>[a-z0-9][a-z0-9-]*)-(?P<date>\d{4}-\d{2}-\d{2})\.md$")
_FIELD_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*)$")
_DATE_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\b")
_FENCE_RE = re.compile(r"^\s*(```|~~~)")
_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_CLAIM_DEF_RE = re.compile(r"\*\*C(\d+)\*\*")
_BRACKET_RE = re.compile(r"\[([^\[\]]*)\]")
_CLAIM_LIST_RE = re.compile(r"^C\d+(\s*,\s*C\d+)*$")
_CLAIM_ID_RE = re.compile(r"^C\d+$")
_SEPARATOR_CELL_RE = re.compile(r"^:?-+:?$")
_LABEL_VERDICT_RE = re.compile(
    r"^\s*[*_]*Label verdict[*_]*\s*:\s*[*_]*\s*([A-Za-z]+)", re.IGNORECASE
)
# An issue reference: owner/repo#N, an issue URL, `#N` opening the cell, or "issue #N". A bare
# "#2" elsewhere ("see step #2") or a bare number is not one.
_ISSUE_REF_RE = re.compile(r"[\w.-]+/[\w.-]+#\d+|/issues/\d+|^#\d+|\bissues?\s+#\d+", re.IGNORECASE)
_PLACEHOLDERS = frozenset(
    {"", "-", "--", "—", "–", "?", "...", "…", "n/a", "na", "none", "tbd", "todo"}
)
_UNFILED_RE = re.compile(r"^unfiled\s*:\s*\S", re.IGNORECASE)
_NO_RECOMMENDATIONS_RE = re.compile(r"^no recommendations?\s*:\s*\S", re.IGNORECASE)
_SUBQUESTION_RE = re.compile(r"^###\s+Q\d+\b")
_SUBQUESTION_STATUS_RE = re.compile(
    r"[—–-]\s*(answered with a gap|answered|open)\s*$", re.IGNORECASE
)


def _split_frontmatter(text: str) -> tuple[dict[str, str] | None, list[str]]:
    """Return (fields, body lines). fields is None when there is no frontmatter block."""
    lines = text.lstrip("﻿").splitlines()
    if not lines or lines[0].strip() != "---":
        return None, lines
    for end in range(1, len(lines)):
        if lines[end].strip() == "---":
            break
    else:
        return None, lines
    fields: dict[str, str] = {}
    for line in lines[1:end]:
        match = _FIELD_RE.match(line)
        if match:
            fields[match.group(1)] = match.group(2).strip().strip("\"'")
    return fields, lines[end + 1 :]


def _blank_code_fences(lines: list[str]) -> list[str]:
    """Blank out fenced code blocks: an example claim line inside one is not a claim."""
    out: list[str] = []
    in_fence = False
    for line in lines:
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            out.append("")
        else:
            out.append("" if in_fence else line)
    return out


def _split_audit_section(lines: list[str]) -> tuple[list[str], list[str] | None]:
    """Return (lines outside `## Audit`, lines inside it or None when it is absent)."""
    start = None
    for index, line in enumerate(lines):
        heading = _H2_RE.match(line)
        if heading and heading.group(1).strip().lower() == "audit":
            start = index
            break
    if start is None:
        return lines, None
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if _H2_RE.match(lines[index]):
            end = index
            break
    return lines[:start] + lines[end:], lines[start + 1 : end]


def _claim_ids_mentioned(lines: list[str]) -> set[str]:
    """Claim IDs defined (`**C1**`) or referenced (`[C1]`, `[C1, C2]`) in the given lines."""
    found: set[str] = set()
    for line in lines:
        for number in _CLAIM_DEF_RE.findall(line):
            found.add(f"C{number}")
        for inner in _BRACKET_RE.findall(line):
            inner = inner.strip()
            if _CLAIM_LIST_RE.match(inner):
                found.update(part.strip() for part in inner.split(","))
    return found


def _sort_key(claim_id: str) -> int:
    return int(claim_id[1:])


def _open_questions(lines: list[str]) -> list[str]:
    """Lines under `## Open questions` that say something ('None.' and blanks do not)."""
    found: list[str] = []
    inside = False
    for line in lines:
        heading = _H2_RE.match(line)
        if heading:
            inside = heading.group(1).strip().lower() == "open questions"
            continue
        if inside and line.strip("-*_. \t").lower() not in ("", "none", "n/a"):
            found.append(line.strip())
    return found


def _section_lines(lines: list[str], name: str) -> list[str] | None:
    """Lines under the first `## <name>` heading, or None when the section is absent."""
    for index, line in enumerate(lines):
        heading = _H2_RE.match(line)
        if heading and heading.group(1).strip().lower() == name:
            end = len(lines)
            for later in range(index + 1, len(lines)):
                if _H2_RE.match(lines[later]):
                    end = later
                    break
            return lines[index + 1 : end]
    return None


def _check_disposition(lines: list[str]) -> list[str]:
    """Problems in the `## Disposition` section (the lines under its heading, None = absent)."""
    section = _section_lines(lines, "disposition")
    if section is None:
        return [
            "no-disposition: there is no `## Disposition` section; add one row per "
            "recommendation (landed / deferred / dropped) or `No recommendations: <why>`"
        ]
    problems: list[str] = []
    headings = sum(
        1
        for line in lines
        if (h2 := _H2_RE.match(line)) and h2.group(1).strip().lower() == "disposition"
    )
    if headings > 1:
        problems.append(
            f"duplicate-disposition-section: {headings} `## Disposition` sections; only the "
            "first is a table the check reads, so keep one"
        )
    rows = 0
    seen: set[str] = set()
    says_none = any(_NO_RECOMMENDATIONS_RE.match(line.strip()) for line in section)
    for line in section:
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if all(_SEPARATOR_CELL_RE.match(cell) for cell in cells if cell):
            continue
        if cells[0].lower() == "recommendation":
            continue
        if len(cells) < 3 or not cells[0]:
            problems.append(
                "unreadable-disposition-row: need Recommendation | State | Where, "
                f"all three filled in: {stripped!r}"
            )
            continue
        rows += 1
        recommendation, state, where = cells[0], cells[1].strip("*` ").lower(), cells[2]
        key = " ".join(recommendation.lower().split())
        if key in seen:
            problems.append(
                f"duplicate-disposition-row: {recommendation!r} has more than one row; "
                "one recommendation lands, is deferred or is dropped, not two of those"
            )
        seen.add(key)
        if state not in DISPOSITION_STATES:
            problems.append(
                f"bad-disposition-state: {recommendation!r} has state {cells[1]!r}; "
                f"allowed: {', '.join(DISPOSITION_STATES)}"
            )
        elif where.strip("*`_ ").lower() in _PLACEHOLDERS:
            problems.append(
                f"disposition-without-detail: {recommendation!r} is {state} but Where is empty "
                f"or a placeholder ({where!r}) "
                "(landed: the carrier; deferred: the issue; dropped: the reason)"
            )
        elif state == "deferred" and not (_ISSUE_REF_RE.search(where) or _UNFILED_RE.match(where)):
            problems.append(
                f"deferred-without-issue: {recommendation!r} is deferred but Where names no "
                "issue (#N, owner/repo#N, an issue URL, or `unfiled: <why>`)"
            )
    if rows == 0 and not says_none:
        problems.append(
            "empty-disposition: `## Disposition` has no recommendation rows and no "
            "`No recommendations: <why>` line"
        )
    return problems


def _check_recommendations(section: list[str], status: str | None) -> list[str]:
    """Problems in `## Recommendations`: every row carries the auditor's state."""
    problems: list[str] = []
    rows = 0
    for line in section:
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if all(_SEPARATOR_CELL_RE.match(cell) for cell in cells if cell):
            continue
        if (
            cells[0].strip("*# ").lower() in ("", "id")
            and len(cells) > 1
            and cells[1].lower() == "recommendation"
        ):
            continue
        if len(cells) < 4 or not cells[0] or not cells[1]:
            problems.append(
                "unreadable-recommendation-row: need # | Recommendation | State | Decided by: "
                f"{stripped!r}"
            )
            continue
        rows += 1
        rec_id, state, decided_by = cells[0], cells[2].strip("*` ").lower(), cells[3]
        if state not in RECOMMENDATION_STATES:
            problems.append(
                f"bad-recommendation-state: {rec_id} has state {cells[2]!r}; the auditor sets "
                f"one of: {', '.join(RECOMMENDATION_STATES)}"
            )
        elif state != "holds" and decided_by.strip("*`_ ").lower() in _PLACEHOLDERS:
            problems.append(
                f"recommendation-without-reason: {rec_id} is {state} but Decided by does not "
                "say which open question it waits on"
            )
        elif state == "open" and status == "answered":
            problems.append(
                f"answered-with-open-recommendation: status is 'answered' but {rec_id} is "
                "open; a report whose recommendation needs more reading is not answered"
            )
    if rows == 0 and not any(_NO_RECOMMENDATIONS_RE.match(line.strip()) for line in section):
        problems.append(
            "empty-recommendations: `## Recommendations` has no rows and no "
            "`No recommendations: <why>` line"
        )
    return problems


def check_text(text: str, filename: str, require_disposition: bool = False) -> list[str]:
    """Return the problems found in one report, each as `<code>: <message>`; [] means pass.

    `require_disposition` adds the `## Disposition` check. Save asks for it; the auditor's own
    run happens before the section exists and does not.
    """
    problems: list[str] = []

    name_match = _FILENAME_RE.match(filename)
    if not name_match:
        problems.append(
            f"bad-filename: {filename!r} is not <topic-slug>-<YYYY-MM-DD>.md (lower-case slug)"
        )

    fields, body = _split_frontmatter(text)
    if fields is None:
        problems.append("no-frontmatter: the report does not start with a --- frontmatter block")
        fields = {}
    else:
        for field in REQUIRED_FIELDS:
            if not fields.get(field):
                problems.append(f"missing-field: frontmatter has no `{field}:` value")

    topic = fields.get("topic")
    if topic and name_match and topic != name_match.group("slug"):
        problems.append(
            f"topic-mismatch: topic {topic!r} is not the file name slug "
            f"{name_match.group('slug')!r}; the research gates look the report up by slug"
        )

    status = fields.get("status")
    if status and status not in STATUSES:
        problems.append(f"bad-status: status {status!r} is not one of {', '.join(STATUSES)}")

    audit_field = fields.get("audit")
    if audit_field and not _DATE_PREFIX_RE.match(audit_field):
        problems.append(
            f"bad-audit-field: audit {audit_field!r} does not start with the audit date "
            "(YYYY-MM-DD); a placeholder means the audit did not run"
        )

    body = _blank_code_fences(body)
    outside, audit = _split_audit_section(body)

    for line in outside:
        if _SUBQUESTION_RE.match(line) and not _SUBQUESTION_STATUS_RE.search(line):
            problems.append(
                "bad-subquestion-status: sub-question heading does not end with "
                f"'- answered', '- answered with a gap' or '- open': {line.strip()!r}"
            )

    mentioned = _claim_ids_mentioned(outside)

    if require_disposition:
        # `body` has its code fences blanked, on purpose: the example table inside a fence
        # (this skill's own template, quoted in a report) must not satisfy the check.
        problems.extend(_check_disposition(body))

    # Older reports are left alone: one of them has a prose section of the same name.
    recommendations = _section_lines(outside, "recommendations")
    under_the_rule = bool(
        audit_field
        and _DATE_PREFIX_RE.match(audit_field)
        and date.fromisoformat(audit_field[:10]) >= RECOMMENDATIONS_FROM
    )
    if under_the_rule and recommendations is not None:
        problems.extend(_check_recommendations(recommendations, status))
    elif under_the_rule and require_disposition:
        problems.append(
            "no-recommendations-section: there is no `## Recommendations` section; a report "
            f"audited from {RECOMMENDATIONS_FROM} lists each recommendation with its state"
        )

    if audit is None:
        problems.append("no-audit-section: there is no `## Audit` section")
        return problems

    verdicts: dict[str, str] = {}
    label_verdict = None
    for line in audit:
        stripped = line.strip()
        label_match = _LABEL_VERDICT_RE.match(stripped)
        if label_match:
            label_verdict = label_match.group(1).lower()
            continue
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if all(_SEPARATOR_CELL_RE.match(cell) for cell in cells if cell):
            continue
        claim_id = cells[0].strip("*[] ")
        if claim_id.lower() == "claim":
            continue
        if not _CLAIM_ID_RE.match(claim_id) or len(cells) < 2:
            problems.append(
                f"unreadable-audit-row: cannot read a claim ID and verdict: {stripped!r}"
            )
            continue
        verdict = cells[1].strip("*` ").upper()
        if verdict not in VERDICTS:
            problems.append(
                f"bad-verdict: {claim_id} has verdict {cells[1]!r}; allowed: {', '.join(VERDICTS)}"
            )
            continue
        if claim_id in verdicts:
            problems.append(f"duplicate-audit-row: {claim_id} has more than one audit row")
            continue
        verdicts[claim_id] = verdict

    if not verdicts:
        problems.append("empty-audit-table: the `## Audit` table has no readable claim rows")

    for claim_id in sorted(mentioned - set(verdicts), key=_sort_key):
        problems.append(
            f"claim-without-verdict: {claim_id} appears in the report but has no audit row "
            "(added or renumbered after the audit?)"
        )

    for claim_id in sorted(mentioned, key=_sort_key):
        if verdicts.get(claim_id) == "UNSUPPORTED":
            problems.append(
                f"unsupported-claim-present: {claim_id} is UNSUPPORTED in the audit but is "
                "still defined or cited in the report"
            )

    if label_verdict is None:
        problems.append("no-label-verdict: the `## Audit` section has no `Label verdict:` line")
    elif label_verdict not in STATUSES:
        problems.append(
            f"bad-label-verdict: label verdict {label_verdict!r} is not one of "
            f"{', '.join(STATUSES)}"
        )
    elif status in STATUSES and status != label_verdict:
        problems.append(
            f"label-verdict-mismatch: frontmatter status is {status!r} but the auditor's "
            f"label verdict is {label_verdict!r}"
        )

    if status == "answered" and verdicts:
        if not any(verdict in ("SUPPORTED", "PARTIAL") for verdict in verdicts.values()):
            problems.append(
                "answered-without-support: status is 'answered' but no claim is SUPPORTED "
                "or PARTIAL"
            )

    if status == "open" and not _open_questions(outside):
        problems.append(
            "open-without-open-question: status is 'open' but `## Open questions` is missing, "
            "empty or 'None' — the report does not say what is still open"
        )

    return problems


def check_file(path: str | Path, require_disposition: bool = False) -> list[str]:
    path = Path(path)
    return check_text(
        path.read_text(encoding="utf-8"), path.name, require_disposition=require_disposition
    )


def gate_problems(text: str, filename: str, today: date | None = None) -> list[str]:
    """Why one report does not satisfy a research-pass gate; [] means it does."""
    today = today or date.today()
    problems: list[str] = []
    name_match = _FILENAME_RE.match(filename)
    if name_match:
        report_date = date.fromisoformat(name_match.group("date"))
        if today - report_date > timedelta(days=GATE_MAX_AGE_DAYS):
            problems.append(
                f"stale: dated {report_date}, more than {GATE_MAX_AGE_DAYS} days before {today}"
            )
    problems.extend(check_text(text, filename))
    fields, _ = _split_frontmatter(text)
    if fields and fields.get("status") == "open":
        problems.append(
            "status-open: status is 'open', the question this report covers is not answered"
        )
    return problems


def _main_gate(paths: list[str]) -> int:
    passed = False
    for arg in paths:
        path = Path(arg)
        try:
            problems = gate_problems(path.read_text(encoding="utf-8"), path.name)
        except (OSError, UnicodeDecodeError) as error:
            print(f"ERROR {path}: cannot read ({error.__class__.__name__}) - not checked")
            return 2
        if problems:
            print(f"GATE FAIL {path}")
            for problem in problems:
                print(f"  - {problem}")
        else:
            print(f"GATE PASS {path}")
            passed = True
    return 0 if passed else 1


QUOTE_VERDICTS = ("found", "changed", "NOT FOUND", "unfetchable", "no source")
MIN_SOURCE_CHARS = 300
MIN_PIECE_WORDS = 2
MIN_LETTERS = 40
MIN_LETTERS_SHARE = 0.85

# - **C1** [quoted] <claim> — "<quote>" — [S1], <place>. The quote opens after a dash and runs
# to the last quote mark that a dash and a source reference follow, so a quoted word inside
# the claim or inside the quote does not cut it short.
_QUOTED_CLAIM_RE = re.compile(
    r"^\s*[-*]\s+\*\*C(?P<id>\d+)\*\*\s*\[quoted\].*?\s[—–-]+\s*[\"“](?P<quote>.+)[\"”]"
    r"\s*[—–-]+\s*(?P<refs>\[S\d+\].*)$"
)
_CLAIM_LINE_RE = re.compile(r"^\s*[-*]\s+\*\*C(\d+)\*\*")
_QUOTED_LABEL_RE = re.compile(r"^\s*[-*]\s+\*\*C(\d+)\*\*\s*\[quoted\]")
_SOURCE_REF_RE = re.compile(r"\[S(\d+)\]")
_SOURCE_ENTRY_RE = re.compile(r"^\s*[-*]\s+\[S(\d+)\]")
# A URL may hold a balanced pair of brackets: .../Rule_of_three_(statistics), .../[Version].pdf
_URL_RE = re.compile(r"https?://(?:\([^\s()]*\)|\[[^\s\[\]]*\]|[^\s()>\]`\"])+")
# Between two quotes on one claim line: "one" / "two", "one"; "two", "one" and "two".
_JOINED_QUOTES_RE = re.compile(r"[\"”]\s*(?:/|;|,|\+|and)?\s*[\"“]")
_MD_LINK_RE = re.compile(r"\[([^\]]*)\]\(((?:[^()\s]|\([^()\s]*\))+)(?:\s+\"[^\"]*\")?\)")
_ELLIPSIS_RE = re.compile(r"\s*(?:…|\.\.\.|\[…\]|\[\.\.\.\])\s*")
_TEXT_TYPES = ("text/", "json", "xml")


def normalize(text: str) -> str:
    """Fold what may differ between a quote and its page: case, spacing, quote marks, dashes."""
    # NFKC writes a PDF's "ﬃ" ligature as "ffi"; a quote copied with its line breaks
    # spelled out carries a literal "\n".
    text = unicodedata.normalize("NFKC", html.unescape(text))
    text = re.sub(r"\\[nt]", " ", text)
    text = _MD_LINK_RE.sub(r"\1", text)
    text = text.translate(
        {
            0x2018: "'",
            0x2019: "'",
            0x201C: '"',
            0x201D: '"',
            0x2013: "-",
            0x2014: "-",
            0x00A0: " ",
        }
    )
    # Square brackets go too: a link's text is quoted as "[text]" where the page has "text".
    text = re.sub(r"[*_`\\|\[\]]", "", text)
    text = text.replace('"', "")
    text = re.sub(r"\s+", " ", text)
    # HTML-to-text joins inline elements with spaces: "<code>x</code>)" becomes "x )".
    text = re.sub(r" (?=[).,;:!?])", "", text)
    text = re.sub(r"(?<=[(]) ", "", text)
    return text.strip().lower()


def _pieces_in(quote: str, haystack: str) -> bool:
    """True when the quote is in the normalized source; a quote with an ellipsis is checked
    piece by piece."""
    pieces = [normalize(piece).strip(" .,;:") for piece in _ELLIPSIS_RE.split(quote)]
    if len(pieces) > 1:
        pieces = [piece for piece in pieces if len(piece.split()) >= MIN_PIECE_WORDS]
    pieces = [piece for piece in pieces if piece]
    if not pieces:
        return False
    if all(piece in haystack for piece in pieces):
        return True
    letters = _letters(haystack)
    return all(piece in haystack or _same_letters(piece, letters) for piece in pieces)


def _letters(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text)


def _same_letters(piece: str, source_letters: str) -> bool:
    """True when a long piece is in the source letter for letter and digit for digit, with
    only symbols and spacing between them differing: a text extraction drops a Greek letter
    or a minus sign, and writes a formula's spacing its own way. A piece that is mostly not
    Latin letters is not judged this way."""
    letters = _letters(piece)
    return (
        len(letters) >= MIN_LETTERS
        and len(letters) >= MIN_LETTERS_SHARE * len(piece.replace(" ", ""))
        and letters in source_letters
    )


def quote_in_source(quote: str, source: str) -> bool:
    """True when the quote is in the source. A claim line that carries several quotes
    ("one" / "two") is found when each of them is."""
    haystack = normalize(source)
    if _pieces_in(quote, haystack):
        return True
    quotes = _JOINED_QUOTES_RE.split(quote)
    return len(quotes) > 1 and all(_pieces_in(one, haystack) for one in quotes)


class _TextExtractor(HTMLParser):
    _SKIP = {"script", "style", "noscript", "svg"}
    # MathML carries each formula twice: the rendered nodes and a TeX annotation.
    _MATH_COPY = {"annotation", "annotation-xml"}
    # A block element starts a line, so page_text.py's output reads and greps by line.
    _BLOCK = {
        "p",
        "div",
        "li",
        "tr",
        "br",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "pre",
        "section",
        "article",
        "table",
        "ul",
        "ol",
        "dt",
        "dd",
        "blockquote",
        "title",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.parts_without_math_copy: list[str] = []
        self.embedded: list[
            str
        ] = []  # the bodies of JSON script tags, where some sites keep the text
        self._skip = 0
        self._math_copy = 0
        self._json = False

    def handle_starttag(self, tag, attrs):
        if tag in self._BLOCK and not self._skip:
            self.parts.append("\n")
            self.parts_without_math_copy.append("\n")
        self._json = tag == "script" and "json" in (dict(attrs).get("type") or "")
        if tag in self._SKIP:
            self._skip += 1
        if tag in self._MATH_COPY:
            self._math_copy += 1

    def handle_endtag(self, tag):
        self._json = False
        if tag in self._SKIP and self._skip:
            self._skip -= 1
        if tag in self._MATH_COPY and self._math_copy:
            self._math_copy -= 1

    def handle_data(self, data):
        if self._json:
            self.embedded.append(data)
        if self._skip:
            return
        self.parts.append(data)
        if not self._math_copy:
            self.parts_without_math_copy.append(data)


def _run_tool(argv: list[str]) -> bytes | None:
    """The stdout of a local tool, or None when it is not installed, fails or hangs."""
    try:
        done = subprocess.run(argv, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


# Tests replace this, so that none of them depends on what the machine has installed.
run_tool = _run_tool


def _pdf_tools() -> list[str]:
    """`pdftotext`, and the copy Git for Windows ships, which is on PATH in Git Bash only."""
    git = shutil.which("git") if os.name == "nt" else None
    return ["pdftotext"] + [
        str(p)
        for up in (Path(git).parents if git else [])
        if (p := up / "mingw64" / "bin" / "pdftotext.exe").is_file()
    ][:1]


def _pdf_text(body: bytes) -> str:
    """The text of a PDF through `pdftotext`. Raises ValueError when the tool gives none."""
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "source.pdf"
        source.write_bytes(body)
        out = None
        for tool in _pdf_tools():
            if (out := run_tool([tool, "-enc", "UTF-8", "-q", str(source), "-"])) is not None:
                break
    if out is None:
        raise ValueError("a PDF, and pdftotext is not installed or failed")
    text = out.decode("utf-8", errors="replace")
    if not text.strip():
        raise ValueError("a PDF, and pdftotext gave no text")
    # A word broken at a line end is on the page as "exam-\nple"; offer it joined as well.
    return text + "\n" + re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "", text)


def _json_strings(text: str) -> str:
    """Every string value of a JSON body, one per line after a line break, so a quote finds
    an abstract as written ("café") where the raw body escapes it ("caf\\u00e9"). Empty
    when the body does not parse: the raw text then stands alone."""
    try:
        value = json.loads(text)
    except ValueError:
        return ""
    found: list[str] = []
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            found.append(item)
        elif isinstance(item, dict):
            stack.extend(reversed(list(item.values())))
        elif isinstance(item, list):
            stack.extend(reversed(item))
    return "".join("\n" + string for string in found)


_WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DOCX_MAX = 50_000_000  # bytes of document.xml: a zip can unpack to far more than it weighs


def _docx_text(body: bytes) -> str:
    """The paragraphs of a Word file, tables included, one per line. Raises ValueError when it is none."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            if archive.getinfo("word/document.xml").file_size > DOCX_MAX:
                raise ValueError("a Word file too large to read")
            xml = archive.read("word/document.xml")
        if b"<!DOCTYPE" in xml[:2000]:  # Word writes none; an entity bomb needs one
            raise ValueError("a Word file with a DOCTYPE")
        root = ElementTree.fromstring(xml)
    except (
        LookupError,
        zipfile.BadZipFile,
        zlib.error,
        EOFError,
        OSError,
        ElementTree.ParseError,
        RuntimeError,
    ):
        raise ValueError("a zip file that is no Word document") from None
    lines = []
    for paragraph in root.iter(f"{_WORD}p"):
        lines.append(
            "".join(
                "\t"
                if node.tag == f"{_WORD}tab"
                else "\n"
                if node.tag == f"{_WORD}br"
                else node.text or ""
                for node in paragraph.iter()
                if node.tag in (f"{_WORD}t", f"{_WORD}tab", f"{_WORD}br")
            )
        )
    return "\n".join(lines)


class ShellText(str):
    """What a page built by scripts holds before they run: its few words and the text of its JSON. It can
    show that a quote is on the page, not that it is missing."""


def page_text(body: bytes, content_type: str, shell: bool = False) -> str:
    """The text of a fetched page. `shell`: a web page with next to no text gives a ShellText when it
    carries JSON, and ValueError when it does not; without it the few words come back as they are. Raises ValueError for a body that is not text (an image, a
    PDF no tool here can read): decoded as text it would be long enough to look fetched and
    hold no quote."""
    kind = content_type.split(";", 1)[0].strip().lower()
    if "pdf" in kind or body[:5] == b"%PDF-":
        return _pdf_text(body)
    if body[:4] == b"PK\x03\x04":
        return _docx_text(body)
    if not any(marker in kind for marker in _TEXT_TYPES):
        raise ValueError(f"not a text page: {kind or 'no content type'}")
    text = body.decode("utf-8", errors="replace")
    if "json" in kind:
        return text + _json_strings(text)
    if "html" not in kind:
        return text
    parser = _TextExtractor()
    parser.feed(text)
    page = " ".join(parser.parts)
    if len(parser.parts_without_math_copy) != len(parser.parts):
        page += "\n" + " ".join(parser.parts_without_math_copy)
    if shell and len(normalize(page)) < MIN_SOURCE_CHARS:
        carried = "".join(_json_strings(data) for data in parser.embedded)
        if not carried.strip():
            raise ValueError(
                f"only {len(normalize(page))} characters of text, so probably built by scripts "
                f"({normalize(page)[:80]})"
            )
        return ShellText(page + carried)
    return page


_GITHUB_FILE_RE = re.compile(
    r"https://(?:github\.com/(?P<repo>[\w.-]+/[\w.-]+)/blob"
    r"|raw\.githubusercontent\.com/(?P<raw_repo>[\w.-]+/[\w.-]+))"
    r"/(?P<ref>[\w.-]+)/(?P<path>[^?]+)"
)
_GITHUB_THREAD_RE = re.compile(
    r"https://github\.com/(?P<repo>[\w.-]+/[\w.-]+)/(?P<kind>issues|pull)/(?P<number>\d+)"
)


def _github_file(match: re.Match, ref: str | None = None) -> str | None:
    """A repository file through `gh`, which reads what the login can and plain HTTP cannot."""
    repo = match.group("repo") or match.group("raw_repo")
    path = urllib.parse.quote(urllib.parse.unquote(match.group("path")))
    out = run_tool(
        [
            "gh",
            "api",
            "-H",
            "Accept: application/vnd.github.raw",
            f"repos/{repo}/contents/{path}?ref={ref or match.group('ref')}",
        ]
    )
    return out.decode("utf-8", errors="replace") if out else None


_COMMIT_REF_RE = re.compile(r"[0-9a-f]{7,40}")


def github_file_on(url: str, day: str) -> str | None:
    """A GitHub file as its last commit on or before `day` (YYYY-MM-DD) left it, through `gh`.
    None for any other URL, for a URL that already names a commit, and when `gh` gives
    nothing. A report quotes the file it read; a branch moves on after it."""
    match = _GITHUB_FILE_RE.match(url.split("#", 1)[0])
    if not match or _COMMIT_REF_RE.fullmatch(match.group("ref")):
        return None
    repo = match.group("repo") or match.group("raw_repo")
    path = urllib.parse.quote(urllib.parse.unquote(match.group("path")))
    listed = run_tool(
        [
            "gh",
            "api",
            f"repos/{repo}/commits?path={path}&until={day}T23:59:59Z&per_page=1",
            "--jq",
            ".[0].sha // empty",
        ]
    )
    commit = listed.decode("utf-8", errors="replace").strip() if listed else ""
    return _github_file(match, ref=commit) if commit else None


def _github_thread(match: re.Match) -> str | None:
    """Title, body and every comment of an issue or pull request through `gh`. The HTML page
    of a long thread holds only part of it."""
    repo, number = match.group("repo"), match.group("number")
    head = run_tool(["gh", "api", f"repos/{repo}/issues/{number}", "--jq", ".title, .body"])
    if not head:
        return None
    parts = [head]
    lists = [f"issues/{number}/comments"]
    if match.group("kind") == "pull":
        lists += [f"pulls/{number}/comments", f"pulls/{number}/reviews"]
    for endpoint in lists:
        out = run_tool(["gh", "api", "--paginate", f"repos/{repo}/{endpoint}", "--jq", ".[].body"])
        if out:
            parts.append(out)
    return "\n".join(part.decode("utf-8", errors="replace") for part in parts)


# What reading a source can fail with: the network, a body that is not text, and the AssertionError
# html.parser raises on markup it cannot parse. Anything else is a bug here and must not read as a page.
FETCH_ERRORS = (OSError, http.client.HTTPException, ValueError, AssertionError)


def _why_unread(error: Exception) -> str:
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    return " ".join(str(getattr(error, "reason", error)).split()) or type(error).__name__


def _http_text(url: str, shell: bool = False) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "research check_artifact"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return page_text(response.read(), response.headers.get("Content-Type", ""), shell)
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == 2:
                raise
            time.sleep(10 * (attempt + 1))
    raise AssertionError("unreachable")


def fetch_url(url: str, shell: bool = False) -> str:
    """The text of a source: over plain HTTP, and through `gh` for what GitHub shows only to
    a login (a private repository's file) or only in part (an issue or pull request thread)."""
    url = url.split("#", 1)[0]
    thread_match = _GITHUB_THREAD_RE.match(url)
    thread = _github_thread(thread_match) if thread_match else None
    file_match = _GITHUB_FILE_RE.match(url)
    blob = re.match(r"https://github\.com/([^/]+/[^/]+)/blob/(.+)", url)
    if blob:
        url = f"https://raw.githubusercontent.com/{blob.group(1)}/{blob.group(2)}"
    try:
        page = _http_text(url, shell) if shell else _http_text(url)
    except FETCH_ERRORS:
        page = _github_file(file_match) if file_match else None
        if page is None and thread is None:
            raise
    return "\n".join((page, thread)) if page and thread else page or thread or ""


def _source_urls(lines: list[str]) -> dict[str, str]:
    """`S<n>` -> the first URL of its entry under `## Sources`."""
    urls: dict[str, str] = {}
    inside = False
    for line in lines:
        heading = _H2_RE.match(line)
        if heading:
            inside = heading.group(1).strip().lower() == "sources"
            continue
        entry = _SOURCE_ENTRY_RE.match(line) if inside else None
        url = _URL_RE.search(line) if entry else None
        if url:
            urls.setdefault(f"S{entry.group(1)}", url.group(0).rstrip(".,;:"))
    return urls


_AUDIT_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def check_quotes_text(
    text: str, fetch=fetch_url, earlier=github_file_on
) -> list[tuple[str, str, str]]:
    """(claim ID, verdict, detail) for every claim labelled `quoted` in one report.

    A quote that is not in its source now is looked for in the source as it was on the
    report's audit date, where `earlier` can read that: `changed` says the quote was real
    and the source has moved on since."""
    meta, body = _split_frontmatter(text)
    audited = _AUDIT_DAY_RE.match((meta or {}).get("audit", ""))
    day = audited.group(0) if audited else None
    old: dict[str, str | None] = {}

    def was_in(quote: str, candidates: list[str]) -> str | None:
        for url in candidates if day else []:
            if url not in old:
                try:
                    old[url] = earlier(url, day)
                except Exception:  # as with a source read now: no crash, no verdict
                    old[url] = None
            if old[url] and quote_in_source(quote, old[url]):
                return url
        return None

    lines, _ = _split_audit_section(_blank_code_fences(body))
    urls = _source_urls(lines)
    cache: dict[str, str | None] = {}
    unread: dict[str, str] = {}  # URL -> why its source is "unfetchable"

    def source(url: str) -> str | None:
        if url not in cache:
            cache[url] = None
            try:
                page = fetch(url)
            except FETCH_ERRORS as error:
                unread[url] = _why_unread(error)
            else:
                if page and len(normalize(page)) >= MIN_SOURCE_CHARS:
                    cache[url] = page
                else:
                    unread[url] = f"under {MIN_SOURCE_CHARS} characters"
        return cache[url]

    results: list[tuple[str, str, str]] = []
    for line in lines:
        label = _QUOTED_LABEL_RE.match(line)
        if not label:
            continue
        claim_id = f"C{label.group(1)}"
        claim = _QUOTED_CLAIM_RE.match(line)
        if not claim:
            results.append((claim_id, "no source", 'no "<quote>" — [S<n>] on the claim line'))
            continue
        refs = [f"S{number}" for number in _SOURCE_REF_RE.findall(claim.group("refs"))]
        candidates = [urls[ref] for ref in refs if ref in urls]
        if not candidates:
            results.append((claim_id, "no source", f"no URL under Sources for {', '.join(refs)}"))
            continue
        pages = [page for page in (source(url) for url in candidates) if page is not None]
        tried = ", ".join(candidates)
        if any(quote_in_source(claim.group("quote"), page) for page in pages):
            results.append((claim_id, "found", tried))
            continue
        moved = was_in(claim.group("quote"), candidates)
        if moved:
            results.append((claim_id, "changed", f"in {moved} as of {day}, not in it now"))
        elif pages:
            results.append((claim_id, "NOT FOUND", f'"{claim.group("quote")}" is not in {tried}'))
        else:
            tried = ", ".join(f"{url} ({unread[url]})" for url in candidates)
            results.append((claim_id, "unfetchable", tried))
    return results


def claims_in(text: str) -> int:
    """How many claims the report states, whatever their label."""
    lines, _ = _split_audit_section(_blank_code_fences(_split_frontmatter(text)[1]))
    return len({m.group(1) for m in map(_CLAIM_LINE_RE.match, lines) if m})


def _main_quotes(paths: list[str], fetch) -> int:
    exit_code = 0
    for arg in paths:
        path = Path(arg)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            print(f"ERROR {path}: cannot read ({error.__class__.__name__}) - not checked")
            return 2
        results = check_quotes_text(text, fetch=fetch)
        counts = {verdict: 0 for verdict in QUOTE_VERDICTS}
        for claim_id, verdict, detail in results:
            counts[verdict] += 1
            if verdict != "found":
                print(f"  - {claim_id}: {verdict}: {detail}")
        if counts["NOT FOUND"]:
            exit_code = 1
        print(
            f"Quote check {path.name}: {len(results)} of {claims_in(text)} claims labelled quoted: "
            + ", ".join(f"{counts[verdict]} {verdict}" for verdict in QUOTE_VERDICTS)
        )
    return exit_code


def main(argv: list[str], fetch=fetch_url) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    quotes = argv[:1] == ["--quotes"]
    disposition = argv[:1] == ["--disposition"]
    gate = argv[:1] == ["--gate"]
    if quotes or disposition or gate:
        argv = argv[1:]
    if not argv:
        print(
            "usage: python check_artifact.py [--quotes | --disposition | --gate] "
            "<report.md> [<report.md> ...]"
        )
        return 2
    if gate:
        return _main_gate(argv)
    if quotes:
        return _main_quotes(argv, fetch)
    exit_code = 0
    for arg in argv:
        path = Path(arg)
        try:
            problems = check_file(path, require_disposition=disposition)
        except (OSError, UnicodeDecodeError) as error:
            print(f"ERROR {path}: cannot read ({error.__class__.__name__}) - not checked")
            return 2
        if problems:
            exit_code = 1
            print(f"FAIL {path}")
            for problem in problems:
                print(f"  - {problem}")
        else:
            print(f"OK {path}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
