"""Lint: /implement never waits on a person.

Claim: the skill runs with nobody at the keyboard. Its caller (Claude Duet, a PM session, the
user) reads the terminal state line, and a caller's message arrives looking like the user's, so no
step may ask a question in chat, report to the user in chat, or treat an approval given in the
session as the user's. The lint walks every Markdown file of the skill, so a later edit to any of
them that reintroduces such a step goes red.
"""

from __future__ import annotations

import re
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "implement"

# Each construct is a step that waits on, or reports to, a person in the session.
BANNED = {
    "asks a question": re.compile(r"\b(?:stop and ask|ask it inline|ask the user)\b", re.I),
    "reports in chat": re.compile(
        r"\b(?:tell|tells|say|says|said|announce)\b[^.]*\bin chat\b", re.I
    ),
    "approval given in the session": re.compile(r"\buser's (?:explicit )?approval\b", re.I),
    "a merge ask left to the user": re.compile(r"\bask is the user's\b", re.I),
    "announces to a person": re.compile(r"\bannounc\w*\b", re.I),
    "a wait across turns": re.compile(
        r"\b(?:events wake the session|monitor woke|wait with `Monitor`)", re.I
    ),
}


def violations(text: str, name: str) -> list[str]:
    found = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for what, pattern in BANNED.items():
            if pattern.search(line):
                found.append(f"{name}:{lineno} {what}: {line.strip()[:120]}")
    return found


def test_no_step_of_the_skill_waits_on_a_person() -> None:
    files = sorted(SKILL_DIR.glob("*.md"))
    assert files, f"no Markdown files under {SKILL_DIR}"
    found: list[str] = []
    for f in files:
        found += violations(f.read_text(encoding="utf-8"), f.name)
    assert not found, "steps that wait on a person:\n" + "\n".join(found)


def test_the_lint_catches_each_construct() -> None:
    planted = {
        "asks a question": "the open question fits one message: ask it inline.",
        "reports in chat": "tell the user in chat that the PR waits for them.",
        "approval given in the session": "edit it only with the user's explicit approval.",
        "a merge ask left to the user": "a repo hook may ask; that ask is the user's to answer.",
        "announces to a person": "turn Auto-fix off before the message that announces the hold.",
        "a wait across turns": "once the monitor is set, its events wake the session.",
    }
    for what, line in planted.items():
        hits = violations(line, "planted")
        assert len(hits) == 1 and what in hits[0], f"{what!r} not caught in {line!r}: {hits}"
