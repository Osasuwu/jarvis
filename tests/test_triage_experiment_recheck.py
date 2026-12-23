"""Skill-contract test: /triage re-checks an experiment ticket that already carries a class.

`/triage` §1a classifies only an issue with no class label, so an experiment ticket that already
carried `afk:1-auto` (labelled by paths before anyone saw it was exploratory, or by hand) was never
checked against `../experiment/TICKETS.md` § Experiment tickets: a ticket whose run calls a paid API
kept its auto class and could reach an unattended worker. Step 1c closes that gap
for every class a ticket can carry, the label or the `AFK class:` body line, not only
`afk:1-auto`.

The rule is LLM-executed prose, so what is tested is the contract a run is given:

- step 1c sits after step 1b (which decides what is exploratory) and before step 2, and is not
  under §1a's "no class label" gate;
- it covers a class label and the body line alike, and classifies by the experiment section;
- a class the rule allows is left as it is (AC2); a class it does not allow is reported with the
  class the rule gives as a proposal, and nothing changes before the maintainer's direction (AC1);
- the classification note carries the proposal, and step 2 hands the note over.

Limit, stated plainly: this proves the instructions are present, not that a model follows them.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TRIAGE = REPO_ROOT / "skills" / "triage" / "SKILL.md"

STEP_1B = "1b. **"
STEP_1C = "1c. **Re-check an experiment ticket's class.**"
STEP_2 = "\n2. **Recommend.**"
CLASS_GATE = "If the issue carries no class label"
EXPERIMENT_LINK = "`../experiment/TICKETS.md` § Experiment tickets"
NOTE_LINE = "`afk:1-auto → afk:3-human proposed — experiment ticket: the run calls a paid API`"


def _text() -> str:
    return TRIAGE.read_text(encoding="utf-8")


def _find(text: str, marker: str, start: int = 0) -> int:
    at = text.find(marker, start)
    assert at != -1, f"/triage SKILL.md has no {marker!r}"
    return at


def _step_1c(text: str) -> str:
    start = text.find(STEP_1C)
    assert start != -1, f"/triage SKILL.md has no step {STEP_1C!r}"
    end = text.find(STEP_2, start)
    assert end != -1, "/triage SKILL.md: step 2 does not follow step 1c"
    return re.sub(r"\s+", " ", text[start:end])


def test_step_1c_follows_1b_and_is_not_under_the_no_class_gate():
    text = _text()
    # 1b decides which issues are exploratory, so the re-check must come after it.
    assert _find(text, STEP_1B) < _find(text, STEP_1C) < _find(text, STEP_2)
    step = _step_1c(text)
    assert CLASS_GATE not in step
    # Its scope is the tickets §1a skips: those that already carry a class.
    assert "Every experiment ticket that already carries a class gets this step" in step


def test_step_1c_reads_both_carriers_of_a_class():
    step = _step_1c(_text())
    # The label in a repo that has it, the body line in one that does not.
    for label in ("`afk:1-auto`", "`afk:2-plan`", "`afk:3-human`"):
        assert label in step, f"step 1c does not read {label}"
    assert "its `AFK class:` body line" in step


def test_step_1c_classifies_by_the_experiment_rule():
    step = _step_1c(_text())
    assert EXPERIMENT_LINK in step
    assert "never by the paths it touches" in step


def test_an_allowed_class_is_left_as_it_is():
    step = _step_1c(_text())
    assert "the class it carries is the one the rule gives → leave it as it is" in step


def test_a_disallowed_class_is_reported_and_proposed_not_applied():
    text = _text()
    step = _step_1c(text)
    assert (
        "the ticket carries two different classes, or the rule gives class 3 and the ticket "
        "carries class 1 or 2 → report the class it carries, the class the rule gives and the "
        "rule's reason, and propose that class in step 2"
    ) in step
    assert "change no label and no `AFK class:` line before the maintainer's direction" in step
    # The proposal reaches the maintainer through the classification note, which step 2 carries.
    assert NOTE_LINE in step
    start = _find(text, STEP_2)
    step_2 = text[start : _find(text, "\n3. **", start)]
    assert "classification note" in step_2


def test_an_applied_proposal_replaces_the_carried_class():
    # Applied by the label-set rule alone, the new class would sit beside the old one: two
    # classes, which the next run proposes to fix again, and `afk:3-human` beside `afk:1-auto`.
    step = _step_1c(_text())
    assert (
        "Applied, the proposal replaces the carried class: remove every `afk:*` class label and "
        "every `AFK class:` line the ticket carries, then write the new class by §1a's label-set rule"
    ) in step


def test_a_stricter_carried_class_is_kept_not_loosened():
    # The issue is a wrong class 1 reaching an unattended worker; a stricter class set on purpose
    # (Q4, a person) is not this step's to loosen.
    step = _step_1c(_text())
    assert "the rule gives class 1 and the ticket carries class 2 or 3 → leave it as it is" in step
    # Two classes, one of them stricter: the conflict is settled toward the stricter class too.
    assert (
        "for two classes, propose the stricter of the rule's class and the strictest class the "
        "ticket carries"
    ) in step
    assert "`afk:3-human kept — experiment ticket: the rule allows class 1`" in step


def test_1a_points_an_already_classified_experiment_ticket_to_1c():
    text = _text()
    step_1a = text[_find(text, "1a. **Classify AFK-fit") : _find(text, STEP_1B)]
    bullet = [b for b in re.split(r"\n   - ", step_1a) if EXPERIMENT_LINK in b]
    assert len(bullet) == 1
    assert "step 1c" in re.sub(r"\s+", " ", bullet[0])
