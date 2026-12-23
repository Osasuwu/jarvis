"""Test suite for /grill Phase 1/2 reshape (issue #1413).

Reverses the one-question-at-a-time cadence adopted in #1148
with dependency-gated frontier rounds, and reshapes Phase 1 from an
assumption-verbalization confirmation gate into a short session-parameter gate.

Phase 3/4 CRITIC machinery is explicitly out of scope — see
test_grill_critic_subagent.py for that coverage. Third-person reviewer framing and
the anti-sycophancy note (#689) are
unaffected by this issue and remain covered by test_grill_skill_structure.py.
"""

import re
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).parent.parent
SKILL_MD = REPO_ROOT / "skills" / "grill" / "SKILL.md"


def _read(path: Path) -> str:
    assert path.exists(), f"Required file not found: {path}"
    return path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def skill_md() -> str:
    return _read(SKILL_MD)


@pytest.fixture(scope="module")
def phase1_section(skill_md: str) -> str:
    """Isolate Phase 1's body: from its heading up to the next '### Phase' heading."""
    match = re.search(
        r"###\s*Phase\s*1[^\n]*\n(.*?)(?=\n###\s*Phase\s*2|\Z)",
        skill_md,
        re.IGNORECASE | re.DOTALL,
    )
    assert match is not None, "Phase 1 section must exist in SKILL.md"
    return match.group(1)


def _paragraph(section: str, opening: str) -> str:
    """The one paragraph of a section that starts with `opening`."""
    paras = [p for p in section.split("\n\n") if p.lstrip().startswith(opening)]
    assert len(paras) == 1, f"expected one paragraph starting {opening!r}, found {len(paras)}"
    return paras[0]


@pytest.fixture(scope="module")
def phase2_section(skill_md: str) -> str:
    """Isolate Phase 2's body: from its heading up to the next '### Phase 3' heading."""
    match = re.search(
        r"###\s*Phase\s*2[^\n]*\n(.*?)(?=\n###\s*Phase\s*3|\Z)",
        skill_md,
        re.IGNORECASE | re.DOTALL,
    )
    assert match is not None, "Phase 2 section must exist in SKILL.md"
    return match.group(1)


class TestPhase1:
    """Phase 1 is the frame; it runs no assumption-confirmation gate."""

    def test_phase1_no_longer_named_assumption_verbalization(self, skill_md: str):
        assert not re.search(r"###\s*Phase\s*1[^\n]*assumption", skill_md, re.IGNORECASE), (
            "Phase 1 heading must no longer be 'Assumption Verbalization'"
        )

    def test_phase1_does_not_cite_deleted_competence_profile(self, phase1_section: str):
        assert not re.search(r"owner_competence_profile", phase1_section), (
            "owner_competence_profile was deleted with the Supabase memory stack; "
            "Phase 1 must not source expertise from it"
        )

    def test_phase1_no_confirmation_gate_language(self, phase1_section: str):
        assert not re.search(r"confirm|off base|wrong about", phase1_section, re.IGNORECASE), (
            "Phase 1 must not run a confirm/correct assumption-verbalization gate"
        )


class TestPhase2FrontierRounds:
    """Phase 2's one-question-at-a-time rule replaced by dependency-gated frontier rounds."""

    def test_one_question_at_a_time_rule_removed(self, phase2_section: str):
        assert not re.search(r"one question at a time", phase2_section, re.IGNORECASE), (
            "Phase 2 must no longer state the one-question-at-a-time rule"
        )

    def test_frontier_rounds_named(self, phase2_section: str):
        assert re.search(r"frontier round", phase2_section, re.IGNORECASE), (
            "Phase 2 must name dependency-gated frontier rounds"
        )

    def test_frontier_recomputed_as_answers_land(self, phase2_section: str):
        assert re.search(r"frontier.*recomput|recomput.*frontier", phase2_section, re.IGNORECASE), (
            "Phase 2 must state the frontier is recomputed as answers land"
        )

    def test_questions_asked_together_in_numbered_round(self, phase2_section: str):
        assert re.search(
            r"numbered round|together in one round|one numbered round",
            phase2_section,
            re.IGNORECASE,
        ), (
            "Phase 2 must state prerequisite-settled questions are asked together in one numbered round"
        )

    def test_questions_tagged_design_forming_or_refining(self, phase2_section: str):
        assert "design-forming" in phase2_section, "Phase 2 must tag questions 'design-forming'"
        assert "refining" in phase2_section, "Phase 2 must tag questions 'refining'"
        assert re.search(r"every question in a round carries", phase2_section, re.IGNORECASE), (
            "Phase 2 must require every question in a round to carry a tag"
        )

    def test_why_is_prerequisite_of_how_within_branch(self, phase2_section: str):
        assert re.search(r"WHY.*prerequisite.*HOW", phase2_section, re.IGNORECASE), (
            "Phase 2 must declare WHY a prerequisite of HOW within a branch"
        )
        assert re.search(r"branch", phase2_section, re.IGNORECASE), (
            "Phase 2 must scope the WHY/HOW prerequisite rule to a branch"
        )

    def test_why_how_rule_names_the_within_branch_case_as_forbidden(self, phase2_section: str):
        # The rule's paragraph says which case it forbids: cross-branch rounds are fine, a
        # HOW/WHY ordering violation inside one branch is not (#13 review round 1).
        para = _paragraph(phase2_section, "**WHY is a prerequisite of HOW")
        assert "Cross-branch rounds are fine" in para
        assert "ordering violation within the same branch is not" in para, (
            "the WHY/HOW rule must say a within-branch ordering violation is not fine"
        )

    def test_decision_time_trigger_keeps_its_definitions_and_you_first_timing(
        self, phase2_section: str
    ):
        # The check's body is in CHECKS.md, which is not re-attached after a compaction, so the
        # Phase 2 line must still say what fires it and when it runs (#13 review round 1).
        para = _paragraph(phase2_section, "**Decision-time check")
        for wording in (
            "a merge gate, a required check, a guard hook, a review, a permission or tool grant",
            "a credential",
            "anything running that people or other systems depend on",
            "after the answer on a you-first one",
        ):
            assert wording in para, f"the decision-time trigger lost {wording!r}"

    def test_thin_design_forming_answer_triggers_followup(self, phase2_section: str):
        assert re.search(
            r"thin.*design-forming|design-forming.*thin", phase2_section, re.IGNORECASE
        ), "Phase 2 must state a thin/ambiguous design-forming answer triggers a follow-up"
        assert re.search(r"individual follow-?up", phase2_section, re.IGNORECASE), (
            "Phase 2 must state the follow-up is individual, before the round closes"
        )

    def test_terse_refining_answer_accepted(self, phase2_section: str):
        assert re.search(r"terse.*refining|refining.*terse", phase2_section, re.IGNORECASE), (
            "Phase 2 must state a terse refining answer is accepted as-is"
        )

    def test_bare_agreement_not_a_trigger(self, phase2_section: str):
        assert re.search(r"bare agreement", phase2_section, re.IGNORECASE), (
            "Phase 2 must state bare agreement with a recommended answer is legitimate"
        )
        assert re.search(
            r"not.*(itself\s+)?a\s+trigger|never.*trigger", phase2_section, re.IGNORECASE
        ), "Phase 2 must state bare agreement is not itself a follow-up trigger"

    def test_no_numeric_cap_design_forming_ordered_first(self, phase2_section: str):
        assert re.search(r"no numeric cap", phase2_section, re.IGNORECASE), (
            "Phase 2 must state there is no numeric cap on round size"
        )
        assert re.search(r"design-forming.*(ordered|first)", phase2_section, re.IGNORECASE), (
            "Phase 2 must state design-forming questions are ordered first when the frontier is large"
        )

    def test_recommended_answer_still_required(self, phase2_section: str):
        assert re.search(r"recommended answer", phase2_section, re.IGNORECASE), (
            "Phase 2 must still require each question to carry a recommended answer"
        )

    def test_round_summary_two_line_ceiling(self, phase2_section: str):
        assert re.search(r"two lines?", phase2_section, re.IGNORECASE), (
            "Phase 2 must cap the round-closing summary at two lines"
        )
        assert re.search(r"hard ceiling", phase2_section, re.IGNORECASE), (
            "Phase 2 must state the two-line cap is a hard ceiling"
        )
        assert re.search(r"settl", phase2_section, re.IGNORECASE) and re.search(
            r"next frontier", phase2_section, re.IGNORECASE
        ), "Phase 2 round summary must cover settled + next frontier"

    def test_two_line_ceiling_is_display_only(self, phase2_section: str):
        # Post-#1794 the decision record is a repo-local "decision-log entry"
        # (GLOSSARY.md / docs/decisions / docs/adr), not the retired memory-tool
        # record_decision(...) call — this test checks the new equivalent
        # invariant (still uncapped despite the display ceiling).
        assert re.search(r"display", phase2_section, re.IGNORECASE), (
            "Phase 2 must state the two-line ceiling is a display-only ceiling"
        )
        assert re.search(r"decision-log entry", phase2_section, re.IGNORECASE), (
            "Phase 2 must state the decision-log entry is uncapped despite the display ceiling"
        )
        assert re.search(r"inline `GLOSSARY\.md` capture", phase2_section), (
            "Phase 2 must state inline GLOSSARY.md capture is uncapped despite the display ceiling"
        )
        assert re.search(r"uncapped|not capped", phase2_section, re.IGNORECASE), (
            "Phase 2 must explicitly state decision-log entry/GLOSSARY.md capture stay uncapped"
        )
        # #1794 AC1: the retired record_decision literal must not reappear
        assert "record_decision" not in phase2_section, (
            "grill Phase 2 must not reintroduce a record_decision(...) call (issue #1794 AC1)"
        )

    def test_answer_conflict_reopens_earlier_question(self, phase2_section: str):
        assert re.search(r"contradict", phase2_section, re.IGNORECASE), (
            "Phase 2 must state a contradicting later answer triggers reopening"
        )
        assert re.search(r"reopen", phase2_section, re.IGNORECASE), (
            "Phase 2 must use the word 'reopen' for the answer-vs-answer conflict rule"
        )
        assert re.search(r"glossary", phase2_section, re.IGNORECASE) and re.search(
            r"code", phase2_section, re.IGNORECASE
        ), "Phase 2 must tie the conflict rule to the existing glossary/code contradiction reflexes"

    def test_co_presence_addresses_late_interdependence(self, phase2_section: str):
        assert re.search(r"co-presence", phase2_section, re.IGNORECASE), (
            "Phase 2 must name co-presence of answers in one message"
        )
        assert re.search(r"late interdependence", phase2_section, re.IGNORECASE), (
            "Phase 2 must name late interdependence as the problem co-presence addresses"
        )
        assert re.search(r"context-switch", phase2_section, re.IGNORECASE), (
            "Phase 2 must distinguish co-presence (late interdependence) from rounds (context-switching tax)"
        )

    def test_confirmation_gate_stays_per_phase_not_per_round(self, phase2_section: str):
        assert re.search(r"per[- ]phase", phase2_section, re.IGNORECASE), (
            "Phase 2 must state the confirmation gate is per-phase"
        )
        assert re.search(r"not per[- ]round|never per[- ]round", phase2_section, re.IGNORECASE), (
            "Phase 2 must explicitly state the confirmation gate is not per-round"
        )

    def test_facts_vs_decisions_split_present(self, phase2_section: str):
        assert re.search(r"[Ff]acts vs decisions split", phase2_section), (
            "Phase 2 must keep the facts-vs-decisions split"
        )

    def test_lookup_question_wastes_round_slot(self, phase2_section: str):
        assert re.search(r"wastes? a round slot|round slot", phase2_section, re.IGNORECASE), (
            "Phase 2 must note a lookup question wastes a round slot"
        )


class TestPhase3Phase4Unchanged:
    """Phase 3/4 CRITIC machinery must remain untouched by this issue."""

    def test_phase3_heading_present(self, skill_md: str):
        assert re.search(r"###\s*Phase\s*3", skill_md, re.IGNORECASE), (
            "Phase 3 heading must still be present"
        )

    def test_phase4_heading_present(self, skill_md: str):
        assert re.search(r"###\s*Phase\s*4", skill_md, re.IGNORECASE), (
            "Phase 4 heading must still be present"
        )
