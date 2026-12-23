"""Golden-text regression test for the exploratory-slice rules (#1752; moved by jarvis#1961).

Exploratory work (hypothesis + pre-registered acceptance criterion) is classified by task type,
never by repo path. AFK-eligibility for such slices is gated on an objective machine-checkable
oracle drawn from a named vocabulary (a selection from Kanewala & Bieman, arXiv:1804.01954), and a
negative result must still be recorded. The rules live in the `experiment` skill's *Experiment
tickets* section, and /to-tickets and /implement link there. That section is in
`TICKETS.md` beside the skill's SKILL.md, which keeps the heading and a pointer, so this reads
TICKETS.md. This is the runnable check for that prose: it fails if the section
regresses to a repo-path dispatch, drops the oracle vocabulary, or drops the negative-result rule.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT_TICKETS = REPO_ROOT / "skills" / "experiment" / "TICKETS.md"

HEADING = "## Experiment tickets"

# Oracle vocabulary: the five-term selection from arXiv:1804.01954.
ORACLE_TERMS = (
    "pseudo-oracle",
    "analytical solution",
    "metamorphic relation",
    "property invariant",
    "golden run",
)

# The only paths and repo names the section may hold: dispatch is by task type, so a path of some
# repo has no place in it. `experiments/exp.toml` is the layer's own settings file.
ALLOWED_PATHS = {"experiments/exp.toml", "../to-tickets/SKILL.md"}


def _normalise(text: str) -> str:
    """Collapse whitespace so markdown line-wrapping cannot break a match."""
    return re.sub(r"\s+", " ", text)


def _section(text: str, heading: str) -> str:
    """Return the body of `heading` up to the next same-or-higher-level heading."""
    start = text.find(heading)
    assert start != -1, f"section missing: {heading}"
    level = len(heading) - len(heading.lstrip("#"))
    rest = text[start + len(heading) :]
    nxt = re.search(rf"^#{{1,{level}}} ", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


@pytest.fixture(scope="module")
def skill_text() -> str:
    assert EXPERIMENT_TICKETS.exists(), f"experiment TICKETS.md missing: {EXPERIMENT_TICKETS}"
    return EXPERIMENT_TICKETS.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def exploratory_section(skill_text: str) -> str:
    return _section(skill_text, HEADING)


class TestExploratoryTasksSectionExists:
    """Exactly one section, dispatched by task type, zero repo-specific paths."""

    def test_heading_present_exactly_once(self, skill_text: str) -> None:
        assert skill_text.count(HEADING) == 1, (
            "experiment TICKETS.md must have exactly one '## Experiment tickets' section"
        )

    def test_dispatch_is_by_task_type_not_path(self, exploratory_section: str) -> None:
        normalised = _normalise(exploratory_section).lower()
        assert "task type" in normalised or "type of task" in normalised, (
            "dispatch trigger must be stated as task type"
        )

    def test_hypothesis_and_preregistered_criterion_named(self, exploratory_section: str) -> None:
        normalised = _normalise(exploratory_section).lower()
        assert "hypothesis" in normalised, "section must name the hypothesis framing"
        assert re.search(r"pre-?registered", normalised), (
            "section must require the acceptance criterion be pre-registered before the run"
        )

    def test_no_repo_specific_paths(self, exploratory_section: str) -> None:
        # A word, a slash, and more: a path or owner/repo. A bare `/implement` is a skill's name.
        found = set(re.findall(r"[\w.-]+/[\w./-]*", exploratory_section))
        assert found - ALLOWED_PATHS == set(), "section must stay issue-agnostic: it names a path"


class TestAfkFitOracleCriterion:
    """AFK-eligible ⇔ objective machine-checkable oracle; vocabulary listed."""

    def test_afk_eligible_iff_objective_oracle_statement(self, exploratory_section: str) -> None:
        normalised = _normalise(exploratory_section).lower()
        assert re.search(
            r"afk[- ]eligible.{0,80}(objective|machine[- ]check)",
            normalised,
        ), "section must state AFK-eligible ⇔ objective machine-checkable oracle"

    @pytest.mark.parametrize("term", ORACLE_TERMS)
    def test_oracle_vocabulary_term_present(self, exploratory_section: str, term: str) -> None:
        # A vocabulary entry is a bullet; the term merely mentioned in prose is not one.
        assert re.search(rf"^- \*\*{re.escape(term)}\*\*", exploratory_section, re.MULTILINE), (
            f"oracle vocabulary must list as a bullet: {term}"
        )

    def test_no_oracle_from_vocabulary_means_interactive(self, exploratory_section: str) -> None:
        normalised = _normalise(exploratory_section).lower()
        assert re.search(r"no oracle.{0,80}interactive", normalised), (
            "section must state that a slice with no oracle from the vocabulary is interactive"
        )


def _sentences(text: str) -> list[str]:
    """Split normalised prose into sentences (on `.`, `:` or `;` followed by a space)."""
    return re.split(r"(?<=[.:;])\s+", _normalise(text))


class TestRunTimeYesIsNotAfk:
    """An oracle alone does not make a slice AFK-eligible: a run that waits for the
    user's yes at step 3 (paid external API, shared compute host, robot) is interactive, and each
    outcome names the `afk:*` label it maps to."""

    def test_afk_eligibility_requires_no_run_time_yes(self, exploratory_section: str) -> None:
        normalised = _normalise(exploratory_section).lower()
        statement = re.search(r"afk[- ]eligible\*?\*? if and only if[^.]*\.", normalised)
        assert statement, "section must state the AFK-eligible if-and-only-if rule"
        assert re.search(r"oracle and its run can start without the user", statement.group(0)), (
            "the AFK-eligible rule must require both an oracle and a run that starts without the user"
        )

    def test_paid_cluster_and_robot_runs_are_interactive_whatever_the_oracle(
        self, exploratory_section: str
    ) -> None:
        hits = [
            s
            for s in _sentences(exploratory_section)
            if "interactive" in s.lower() and "whatever its oracle" in s.lower()
        ]
        assert hits, (
            "section must class a run that needs the user's yes interactive, whatever its oracle"
        )
        # The condition is the part before "whatever its oracle"; the reason after it may repeat
        # the same words, so it must not satisfy the check.
        condition = hits[0].lower().split("whatever its oracle")[0]
        for term in ("paid", "cluster", "robot"):
            assert term in condition, f"the run-time-yes interactive rule must name the {term} run"

    def test_afk_eligible_outcome_maps_to_afk_1_auto(self, exploratory_section: str) -> None:
        assert re.search(
            r"^- \*\*AFK-eligible\*\* → class 1, `afk:1-auto`", exploratory_section, re.MULTILINE
        ), "the AFK-eligible outcome must name the afk:1-auto label"

    def test_interactive_outcome_maps_to_afk_3_human(self, exploratory_section: str) -> None:
        assert re.search(
            r"^- \*\*Interactive\*\* → class 3, `afk:3-human`", exploratory_section, re.MULTILINE
        ), "the interactive outcome must name the afk:3-human label"


class TestNegativeResultJournalRule:
    """Negative result → journal entry is mandatory."""

    def test_negative_result_journal_rule_stated(self, exploratory_section: str) -> None:
        normalised = _normalise(exploratory_section).lower()
        assert re.search(
            r"negative result.{0,120}(must|mandatory|required).{0,60}(journal|log|record)",
            normalised,
        ) or re.search(
            r"(must|mandatory|required).{0,60}(journal|log|record).{0,120}negative result",
            normalised,
        ), "section must mandate a journal/log entry for a negative experimental result"
