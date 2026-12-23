"""Skill-contract test: /triage classifies an experiment ticket by the experiment skill's rule.

`/file-issue` skips `/to-tickets` §3a, so `/triage` §1a is where a filed issue gets its `afk:*`
class. Before that rule §1a ran the path lookup (Q1) and the Q2-Q4 judgement on every issue, an
experiment ticket included. The experiment skill's § Experiment tickets classes an
experiment ticket by its oracle and its run: a run that calls a paid external API or
needs the user to start it is interactive whatever its oracle, so it gets `afk:3-human`. Q1-Q4
never ask about the run, so such a ticket could leave `/triage` as `afk:1-auto` and reach an
unattended worker that then stalls at the experiment skill's step 3.

The rule is LLM-executed prose, so what is tested is the contract a run is given:

- §1a has one step for an experiment ticket, which links the experiment skill's section and sends
  the run there instead of Q1-Q4, and it comes before the Q1 step, so a run reads it first;
- that step maps the section's interactive outcome to `afk:3-human`, the label `/orchestrate`'s
  selection gate reads (the label-set rule's class-3 exception, tested in
  `tests/test_afk_fit_skill_docs.py`, makes it go on in every repo).

That the link resolves to a heading of `skills/experiment/TICKETS.md` is checked by
`tests/test_experiment_links.py`. Limit, stated plainly: this proves the instructions are present,
not that a model follows them.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TRIAGE = REPO_ROOT / "skills" / "triage" / "SKILL.md"

STEP_1A = "1a. **Classify AFK-fit"
STEP_1B = "1b. **"
EXPERIMENT_LINK = "`../experiment/TICKETS.md` § Experiment tickets"


def _step_1a() -> str:
    text = TRIAGE.read_text(encoding="utf-8")
    start = text.find(STEP_1A)
    assert start != -1, f"/triage SKILL.md has no step starting {STEP_1A!r}"
    end = text.find(STEP_1B, start)
    assert end != -1, "/triage SKILL.md: step 1b does not follow §1a"
    return text[start:end]


def _bullets(section: str) -> list[str]:
    """The section's top-level bullets, each with its wrapped lines joined."""
    return [re.sub(r"\s+", " ", b) for b in re.split(r"\n   - ", section)[1:]]


def _experiment_bullet(section: str) -> str:
    hits = [b for b in _bullets(section) if EXPERIMENT_LINK in b]
    assert len(hits) == 1, f"expected one §1a bullet linking {EXPERIMENT_LINK}, found {len(hits)}"
    return hits[0]


def test_experiment_ticket_is_classified_by_the_experiment_rule_before_q1():
    step_1a = _step_1a()
    bullet = _experiment_bullet(step_1a)
    # The step replaces Q1-Q4 for an experiment ticket: both halves of the checklist are skipped.
    assert "skip the Q1 lookup and the Q2-Q4 judgement" in bullet
    # A run reads the bullets in order: the experiment step must come before the Q1 step runs.
    q1 = [b for b in _bullets(step_1a) if "classify_static_paths" in b]
    assert len(q1) == 1, f"expected one Q1 bullet in §1a, found {len(q1)}"
    assert step_1a.index(EXPERIMENT_LINK) < step_1a.index("classify_static_paths"), (
        "the experiment step follows Q1, so a run classifies the ticket by paths first"
    )


def test_interactive_experiment_ticket_gets_afk_3_human():
    bullet = _experiment_bullet(_step_1a())
    # The section's two outcomes map to classes; interactive (no oracle, or a run that needs the
    # user, such as a paid API call) is class 3, the label `/orchestrate`'s gate reads.
    assert "AFK-eligible → class 1" in bullet
    assert "interactive → class 3, `afk:3-human`" in bullet
