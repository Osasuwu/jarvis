"""Skill-contract test for /triage's `experiment` label.

The adoption measure of the experiment mechanism counts closed issues that
carry the `experiment` label, and its PR-close check finds experiment issues the same way.
`/file-issue` applies no `experiment` label, so an exploratory issue filed through it reaches the
label only through `/triage`. Before that rule `/triage` never applied it.

The rule is LLM-executed prose in `skills/triage/SKILL.md`, so what is tested is the contract a
run is given:

- the experiment step is its own step (1b), not a bullet of §1a: §1a runs only for an issue with
  no class label, and the label must go on whoever filed the issue, class label or not;
- the label goes on only where the repo has that exact label, and the step never creates it;
- the classification note names the rule the label came from, and step 2 hands the note over.

That step 1b's link to the `experiment` skill's *Experiment tickets* section resolves is checked
by `tests/test_experiment_links.py`, which walks every linking skill, /triage included.

Limit, stated plainly: this proves the instructions are present, not that a model follows them.
The note line is a literal the maintainer reads in the triage output, so it is pinned.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TRIAGE = REPO_ROOT / "skills" / "triage" / "SKILL.md"

STEP_1A = "1a. **Classify AFK-fit"
STEP_1B = "1b. **"
STEP_1C = "\n1c. **"
STEP_2 = "\n2. **Recommend.**"
CLASS_GATE = "If the issue carries no class label"
UNGATED_SCOPE = (
    "Every issue gets this step, whoever filed it and whatever class label it already carries."
)
LABEL_LOOKUP = """`gh label list --repo "$REPO" --search experiment --json name -q '.[].name'`"""
NOTE_LINE = "`experiment — exploratory: the outcome is a finding, not a change`"


def _triage() -> str:
    return TRIAGE.read_text(encoding="utf-8")


def _step(text: str, start_marker: str, end_marker: str) -> str:
    start = text.find(start_marker)
    assert start != -1, f"/triage SKILL.md has no step starting {start_marker!r}"
    end = text.find(end_marker, start + len(start_marker))
    assert end != -1, f"/triage SKILL.md: {end_marker!r} does not follow {start_marker!r}"
    return text[start:end]


def _step_1b(text: str) -> str:
    # Step 1c follows 1b and names the `experiment` label too, so 1b ends where 1c starts:
    # a window running on to step 2 would let 1c's wording keep 1b's checks green.
    return _step(text, STEP_1B, STEP_1C)


def test_experiment_step_runs_whatever_the_class_label():
    text = _triage()
    step_1a = _step(text, STEP_1A, STEP_1B)
    step_1b = _step_1b(text)
    # §1a is gated on "no class label"; the experiment label rule must not sit under that gate.
    # §1a may name experiment tickets (it classifies them there), but not apply the label.
    assert CLASS_GATE in step_1a
    assert "`experiment` label" not in step_1a, (
        "the experiment label rule moved back under §1a's gate"
    )
    assert LABEL_LOOKUP not in step_1a, "the experiment label lookup moved back under §1a's gate"
    assert CLASS_GATE not in step_1b
    assert "`experiment` label" in step_1b
    # The step states its scope as every issue, so no run reads it as gated by filer or class.
    assert UNGATED_SCOPE in step_1b


def test_label_goes_on_only_where_the_repo_has_it_and_is_never_created():
    step_1b = _step_1b(_triage())
    # Same exact-name rule as §1a's class labels: `--search` is fuzzy.
    assert LABEL_LOOKUP in step_1b
    assert "prints that exact name" in step_1b
    # The label is the repo's: no wording in the step creates it (unlike §1a's afk:3-human).
    assert re.search(r"\bcreat", step_1b, re.IGNORECASE) is None, "step 1b creates the label"


def test_classification_note_names_the_experiment_rule():
    text = _triage()
    # The note paragraph is shared by §1a, 1b and 1c and closes step 1c, so it is read
    # from 1b through to step 2.
    steps_1b_1c = _step(text, STEP_1B, STEP_2)
    assert NOTE_LINE in steps_1b_1c
    # The note reaches the maintainer: step 2's recommendation carries it.
    step_2 = _step(text, STEP_2, "\n3. **")
    assert "classification note" in step_2
