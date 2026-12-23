"""Tests for /grill's step-by-step mechanism rule and the designated-critic limit (jarvis#1319).

Two gaps from docs/research/cognitive-biases-llm-failure-modes-2026-07-29.md (jarvis repo):

- G5: Phase 2 accepted a thesis as the answer to an explanatory question. Rozenblit & Keil
  (2002) — the illusion of explanatory depth collapses when the mechanism is demanded step by
  step, not when "why" is asked. AC: Phase 2 demands input -> steps -> result where a decision
  rests on an explanatory claim, rejects a thesis, and does so as a checkable step.
- G6: CRITIC.md did not name the limit of a designated critic. Nemeth (2001) — an assigned
  devil's advocate bolsters the opposed position; only authentic dissent stimulates divergent
  thinking. AC: an explicit section citing Nemeth (2001), saying the scrubbed context mitigates
  but does not remove the limit, and that the verdict is a structured objection, not an
  independent confirmation.

The rule text is the contract here: /grill is a prose skill, so the only artifact that can
carry the rule is SKILL.md / CRITIC.md, and these tests read those files. The rule's basis
(Rozenblit & Keil) moved to BASIS.md § Phase 2: step-by-step mechanism,
which keeps SKILL.md inside the post-compaction re-attach bound; its pin reads that section.
"""

import re
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).parent.parent
SKILL_MD = REPO_ROOT / "skills" / "grill" / "SKILL.md"
CRITIC_MD = REPO_ROOT / "skills" / "grill" / "CRITIC.md"
BASIS_MD = REPO_ROOT / "skills" / "grill" / "BASIS.md"
BASIS_SECTION = "## Phase 2: step-by-step mechanism"


def _read(path: Path) -> str:
    assert path.exists(), f"Required file not found: {path}"
    return path.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def mechanism_rule() -> str:
    """The step-by-step mechanism paragraph, isolated inside Phase 2."""
    skill_md = _read(SKILL_MD)
    phase2 = re.search(
        r"###\s*Phase\s*2[^\n]*\n(.*?)(?=\n###\s*Phase\s*3|\Z)",
        skill_md,
        re.IGNORECASE | re.DOTALL,
    )
    assert phase2 is not None, "Phase 2 section must exist in SKILL.md"
    para = re.search(
        r"^\*\*Step-by-step mechanism[^\n]*(?:\n(?!\n).*)*",
        phase2.group(1),
        re.MULTILINE,
    )
    assert para is not None, (
        "Phase 2 must carry a paragraph opening '**Step-by-step mechanism' (jarvis#1319 G5)"
    )
    return para.group(0)


@pytest.fixture(scope="module")
def mechanism_basis() -> str:
    """The mechanism rule's basis paragraph: its BASIS.md section, up to the next H2."""
    basis_md = _read(BASIS_MD)
    sec = re.search(
        rf"^{re.escape(BASIS_SECTION)}\n(.*?)(?=^##\s|\Z)",
        basis_md,
        re.MULTILINE | re.DOTALL,
    )
    assert sec is not None, f"BASIS.md must carry the section {BASIS_SECTION!r}"
    return sec.group(1)


@pytest.fixture(scope="module")
def limit_section() -> str:
    """The designated-critic limit section of CRITIC.md, up to the next H2 or rule."""
    critic_md = _read(CRITIC_MD)
    sec = re.search(
        r"^##\s[^\n]*designated critic[^\n]*\n(.*?)(?=^##\s|^---\s*$|\Z)",
        critic_md,
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    assert sec is not None, (
        "CRITIC.md must carry an H2 section naming the designated-critic limit (jarvis#1319 G6)"
    )
    return sec.group(1)


class TestPhase2StepByStepMechanism:
    def test_scoped_to_decisions_resting_on_an_explanatory_claim(self, mechanism_rule: str):
        assert re.search(r"explanatory claim", mechanism_rule, re.IGNORECASE), (
            "the rule must fire where a decision rests on an explanatory claim"
        )

    def test_demands_input_steps_result_chain(self, mechanism_rule: str):
        assert re.search(r"input\s*→.*steps?.*→\s*result", mechanism_rule, re.IGNORECASE), (
            "the rule must demand the mechanism as input → steps → result"
        )

    def test_thesis_is_not_accepted_as_the_answer(self, mechanism_rule: str):
        assert re.search(r"thesis is not an answer", mechanism_rule, re.IGNORECASE), (
            "the rule must state that a thesis is not accepted as the answer"
        )

    def test_check_blocks_the_round_until_the_chain_is_written(self, mechanism_rule: str):
        # Checkable, not a wish: the round's close is gated on the written chain.
        assert re.search(
            r"round (does not|cannot) close on (that|the) thread", mechanism_rule, re.IGNORECASE
        ), "the rule must gate the round's close on the written step chain"

    def test_cites_rozenblit_keil_2002(self, mechanism_rule: str, mechanism_basis: str):
        assert f"[BASIS.md](BASIS.md) § {BASIS_SECTION[3:]}" in mechanism_rule, (
            "the rule must point at its basis section in BASIS.md"
        )
        assert re.search(r"Rozenblit\s*&\s*Keil.*2002", mechanism_basis), (
            "the rule's basis must cite Rozenblit & Keil (2002)"
        )


class TestCriticDesignatedLimit:
    def test_cites_nemeth_2001(self, limit_section: str):
        assert re.search(r"Nemeth[^\n]*2001", limit_section), (
            "the limit section must cite Nemeth (2001)"
        )

    def test_scrubbed_context_mitigates_but_does_not_remove(self, limit_section: str):
        assert re.search(r"scrubbed context", limit_section, re.IGNORECASE), (
            "the limit section must name the scrubbed context as the mitigation"
        )
        assert re.search(r"mitigates[^.]*but does not remove", limit_section, re.IGNORECASE), (
            "the limit section must say the scrubbed context mitigates but does not remove the limit"
        )

    def test_verdict_is_structured_objection_not_independent_confirmation(self, limit_section: str):
        assert re.search(r"not an independent confirmation", limit_section, re.IGNORECASE), (
            "the limit section must say the verdict is not an independent confirmation"
        )
        assert re.search(r"structured objection", limit_section, re.IGNORECASE), (
            "the limit section must say the verdict is a structured objection"
        )
