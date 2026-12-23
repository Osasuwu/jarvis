"""/diagnose Phase 1: a feedback loop before hypotheses (issue #1308).

Phase 1 closes on one command that produces the failure, and a failure that cannot be reproduced
is a finding, not a licence to move on.

Canonical source is this repo's `skills/` (jarvis#1923); the `jarvis` plugin ships it,
so the tested copy is the loaded copy.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DIAGNOSE_SKILL = REPO_ROOT / "skills" / "diagnose" / "SKILL.md"

# The path points at the canonical source with no mirror fallback: an edit that
# lands only in an installed plugin copy leaves these tests red (AC5).

PHASE_ONE_HEADING = "## Phase 1 — Build a feedback loop"
NO_LOOP_HEADING = "### When you genuinely cannot build a loop"


def _normalise(text: str) -> str:
    """Collapse whitespace so markdown line-wrapping cannot break a match."""
    return re.sub(r"\s+", " ", text)


def _sentence_with(text: str, *pattern_groups: tuple[str, ...]) -> bool:
    """True when one single sentence matches every pattern across all groups.

    Sentence scoping is what stops an accidental pass: two claims that happen to
    live in the same section say nothing about each other.
    """
    patterns = [p for group in pattern_groups for p in group]
    return any(
        all(re.search(p, sentence, re.IGNORECASE) for p in patterns)
        for sentence in re.split(r"(?<=[.!?])\s+|\n", text)
    )


def _section(text: str, heading: str) -> str:
    """Return the body of `heading` up to the next same-or-higher-level heading."""
    start = text.find(heading)
    assert start != -1, f"section missing: {heading}"
    level = len(heading) - len(heading.lstrip("#"))
    rest = text[start + len(heading) :]
    nxt = re.search(rf"^#{{1,{level}}} ", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


@pytest.fixture(scope="module")
def diagnose_text() -> str:
    assert DIAGNOSE_SKILL.exists(), f"canonical /diagnose source missing: {DIAGNOSE_SKILL}"
    return DIAGNOSE_SKILL.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def phase_one_section(diagnose_text: str) -> str:
    return _section(diagnose_text, PHASE_ONE_HEADING)


class TestDiagnosePhaseOneExit:
    """AC3 — Phase 1 closes on a reproducible make-it-fail, not on a hunch."""

    def test_make_it_fail_on_demand_is_the_exit(self, phase_one_section: str) -> None:
        assert re.search(r"make it fail on demand", phase_one_section, re.IGNORECASE), (
            "/diagnose Phase 1 must name 'make it fail on demand' as its exit"
        )

    def test_single_command_gates_phase_one_closure(self, phase_one_section: str) -> None:
        """Until one command produces the failure, Phase 1 is not closed."""
        normalised = _normalise(phase_one_section)
        assert re.search(r"single command", normalised, re.IGNORECASE), (
            "Phase 1 exit must be stated as a single command that produces the failure"
        )
        assert re.search(
            r"single command.{0,200}?Phase 1 is not closed",
            normalised,
            re.IGNORECASE,
        ), (
            "Phase 1 must state explicitly that it is not closed until a single "
            "command produces the failure"
        )


class TestDiagnoseUnreproducibleIsAFinding:
    """AC4 — no repro is a finding to record, not a licence to skip ahead."""

    @pytest.fixture(scope="class")
    def no_loop_section(self, diagnose_text: str) -> str:
        return _section(diagnose_text, NO_LOOP_HEADING)

    def test_named_as_a_finding(self, no_loop_section: str) -> None:
        assert re.search(r"\bfinding\b", no_loop_section, re.IGNORECASE), (
            "failure to reproduce must be named a finding, not just an obstacle"
        )

    def test_finding_is_recorded(self, no_loop_section: str) -> None:
        """Recording must attach to the finding — 'screen recording' is not it."""
        assert _sentence_with(
            no_loop_section,
            (r"\brecord\b", r"\bfinding\b"),
        ), "the section must say the finding is recorded, not merely that it exists"

    def test_not_a_licence_to_enter_phase_two(self, no_loop_section: str) -> None:
        """Tied to non-reproduction, not the generic 'need a loop first' gate."""
        assert _sentence_with(
            no_loop_section,
            (r"Phase 2", r"\breproduc|\bfinding\b"),
            (r"\bnot\b|\bnever\b",),
        ), "the section must state that failure to reproduce is not a reason to move on to Phase 2"
