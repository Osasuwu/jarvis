"""/diagnose Phase 3 asks for 2-3 ranked hypotheses with distinguishing predictions (Osasuwu/jarvis#1318).

The count is a recorded decision (2026-10-20, user-approved in the issue's `## Decisions`), so the
literal is the contract: the floor of 2 is against anchoring / premature closure (Graber 2005),
the cap of 3 against filler and the backfire effect (Sanna, Schwarz & Stocker 2002). It replaced
"3-5", which sat partly above the cap that `docs/research/scientific-method-2026-07-28.md` (jarvis)
takes from Sanna 2002. A reader who sees "3-5" again has the conflict back.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DIAGNOSE_SKILL = REPO_ROOT / "skills" / "diagnose" / "SKILL.md"

PHASE_THREE_HEADING = "## Phase 3 — Hypothesise"
RANGE_DASH = (
    "[-\u2013\u2014]"  # hyphen, en dash, em dash: the count may be retyped with any of them
)


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _section(text: str, heading: str) -> str:
    start = text.find(heading)
    assert start != -1, f"section missing: {heading}"
    rest = text[start + len(heading) :]
    nxt = re.search(r"^## ", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


@pytest.fixture(scope="module")
def skill_text() -> str:
    assert DIAGNOSE_SKILL.exists(), f"canonical /diagnose source missing: {DIAGNOSE_SKILL}"
    return DIAGNOSE_SKILL.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def phase_three(skill_text: str) -> str:
    return _normalise(_section(skill_text, PHASE_THREE_HEADING))


def test_phase_three_asks_for_two_to_three_ranked_hypotheses(phase_three: str) -> None:
    counts = re.findall(rf"(\d+){RANGE_DASH}(\d+) ranked hypotheses", phase_three)
    assert counts == [("2", "3")], f"Phase 3 must state one count, 2-3; found {counts}"


def test_no_hypothesis_count_range_other_than_two_to_three_anywhere(skill_text: str) -> None:
    ranges = re.findall(rf"(\d+){RANGE_DASH}(\d+)(?: ranked)? hypothes", _normalise(skill_text))
    assert set(ranges) == {("2", "3")}, (
        f"/diagnose states hypothesis counts {ranges}, want only 2-3"
    )


def test_no_hypothesis_beyond_the_third_is_referenced(skill_text: str) -> None:
    # The user-facing example ("a change to #3") and Phase 4 must not assume a 4th or 5th hypothesis.
    refs = re.findall(r"(?:hypothes\w+ |#)([4-9])\b", skill_text)
    assert refs == [], f"/diagnose references hypothesis numbers above 3: {refs}"


def test_each_hypothesis_needs_a_distinguishing_prediction(phase_three: str) -> None:
    assert "each with a **distinguishing prediction**" in phase_three
    definition = (
        "A **distinguishing prediction** is an observation that comes out differently "
        "if this hypothesis is true than if the others are"
    )
    assert definition in phase_three
