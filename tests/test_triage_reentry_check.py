"""Skill-contract test for the /triage out-of-scope re-entry check (Osasuwu/jarvis#2132).

The check is LLM-executed prose, not code, so what can be tested is the contract a run is given.
`skills/triage/SKILL.md` keeps the sweep's duty to run it, its read-only rule and its proposed-reopen
rule; the steps, the verdicts and the report table live in `skills/triage/OUT-OF-SCOPE.md`
§ Re-entry check, which the SKILL.md heading points at. This file pins the parts of that contract that a reader of the
sweep report depends on, per the acceptance criteria of jarvis#2132:

- a milestone sweep step exists and names the re-entry check;
- the report has one fixed verdict set: fired / not fired / cannot tell, plus a
  `no re-entry condition` verdict, so a record without a condition is reported, not skipped;
- a fired record produces a proposed reopen and the sweep never reopens by itself.

Limit, stated plainly: this proves the instructions are present, not that a model follows them.
The verdict words and the report-table header are literals a human reads in the sweep output,
so they are pinned; the surrounding wording is not.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "skills" / "triage" / "SKILL.md"
OUT_OF_SCOPE = REPO_ROOT / "skills" / "triage" / "OUT-OF-SCOPE.md"

SWEEP_HEADING = "Milestone sweep"
CHECK_HEADING = "Out-of-scope re-entry check"
STEPS_HEADING = "Re-entry check"
VERDICTS = ("fired", "not fired", "cannot tell", "no re-entry condition")
TABLE_HEADER = "| Record | Condition | Verdict | Evidence checked |"


def section(text: str, title: str) -> str:
    """Body of the heading `title`, up to the next heading of the same or a higher level."""
    lines = text.splitlines()
    start = level = None
    for i, line in enumerate(lines):
        m = re.match(r"^(#{1,6})\s+(.*?)\s*$", line)
        if m and m.group(2) == title:
            start, level = i + 1, len(m.group(1))
            break
    assert start is not None, f"no heading '{title}'"
    body = []
    for line in lines[start:]:
        m = re.match(r"^(#{1,6})\s", line)
        if m and len(m.group(1)) <= level:
            break
        body.append(line)
    return "\n".join(body)


def test_milestone_sweep_runs_the_reentry_check():
    sweep = section(SKILL.read_text(encoding="utf-8"), SWEEP_HEADING)
    assert "every milestone sweep runs the out-of-scope re-entry check" in sweep
    # the check is a sub-section of the sweep, not a free-floating heading
    assert f"### {CHECK_HEADING}" in sweep


def test_check_reports_every_verdict_in_a_fixed_table():
    check = section(OUT_OF_SCOPE.read_text(encoding="utf-8"), STEPS_HEADING)
    for verdict in VERDICTS:
        assert f"`{verdict}`" in check, f"verdict `{verdict}` missing from the check"
    assert TABLE_HEADER in check
    # a record without a condition is reported, never skipped
    assert "never skip the record silently" in check


def test_fired_record_is_proposed_not_reopened():
    check = section(SKILL.read_text(encoding="utf-8"), CHECK_HEADING)
    assert "proposed reopen, never an automatic one" in check
    # the rule stays in SKILL.md; its steps are one pointer away
    assert f"[OUT-OF-SCOPE.md](OUT-OF-SCOPE.md) § {STEPS_HEADING}" in check
    steps = section(OUT_OF_SCOPE.read_text(encoding="utf-8"), STEPS_HEADING)
    assert "proposed reopen, never an automatic one" in steps
    assert "/file-issue" in steps
    assert "never opens or reopens an issue" in steps
