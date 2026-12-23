"""/grill has a search-task branch.

A search task is one where nobody can write acceptance criteria for the solution, only a
measure and a target. Its grill ends in a search plan, not a design. The contents of that
plan, its three stop points and the fresh-context check are a closed set fixed by the
2026-12-08 decision in Osasuwu/jarvis `docs/decisions/2026-Q4.md` ("search tasks are a
class of their own"; raw record `docs/decisions/grill/2026-12-08-search-task/`), so the
members are literals here. What the `experiment` skill holds (criterion, budget, what was
tried) is linked, not restated: the same decision.

Each check is scoped to the plan item or the sentence that carries the claim, since the
block repeats its key words ("measure", "envelope", "nothing further to gain") elsewhere.
"""

from __future__ import annotations

import re
from pathlib import Path

GRILL = Path(__file__).resolve().parents[1] / "skills" / "grill" / "SKILL.md"
BLOCK_HEADING = "### Search task"


def _text() -> str:
    return GRILL.read_text(encoding="utf-8")


def _description() -> str:
    match = re.search(r"^---\n(.*?)\n---\n", _text(), re.DOTALL)
    assert match, "grill: frontmatter is gone"
    line = re.search(r"^description:\s*(.+)$", match.group(1), re.MULTILINE)
    assert line, "grill: frontmatter has no description"
    return line.group(1)


def _raw_block() -> str:
    """The search-task block inside <what-to-do>, up to the next ### or higher heading."""
    text = _text()
    close = text.find("</what-to-do>")
    assert close != -1, "grill: closing </what-to-do> tag is gone"
    body = text[:close]
    begin = re.search(rf"^{re.escape(BLOCK_HEADING)}", body, re.MULTILINE)
    assert begin, f"grill: no '{BLOCK_HEADING}' block in <what-to-do>"
    rest = body[begin.end() :]
    end = re.search(r"^#{1,3} ", rest, re.MULTILINE)
    return rest[: end.start()] if end else rest


def _sentences() -> list[str]:
    block = re.sub(r"\s+", " ", _raw_block())
    return re.split(r"(?<=[.!?])\s+", block)


def _plan_items() -> dict[str, str]:
    """The plan's bullet list: bold label (lowercased) -> the whole bullet."""
    items = {
        m.group(1).lower(): m.group(0)
        for m in re.finditer(r"^- \*\*(.+?)\*\*.*$", _raw_block(), re.MULTILINE)
    }
    assert items, "the block has no '- **label**' plan list"
    return items


def _item(items: dict[str, str], label: str) -> str:
    hits = [bullet for name, bullet in items.items() if label in name]
    assert len(hits) == 1, f"expected one plan item labelled '{label}', found {len(hits)}"
    return hits[0]


def test_description_names_the_search_task_branch():
    description = _description()
    assert "search task" in description
    assert "search plan" in description


def test_block_gives_the_sign_as_no_acceptance_criteria_only_a_measure_and_target():
    sign = [
        s
        for s in _sentences()
        if "nobody can write acceptance criteria for the solution" in s
        and "only a measure and a target" in s
    ]
    assert sign, (
        "the block does not state the sign: no AC for the solution, only a measure and a target"
    )


def test_block_lists_every_item_of_the_search_plan():
    items = _plan_items()
    assert _item(items, "pain")
    measure = _item(items, "measure")
    label = next(name for name, bullet in items.items() if bullet == measure)
    for part in ("acceptance rule", "envelope"):
        assert part in label, f"the measure item's label lacks '{part}'"
    assert re.search(r"refinement[^.]*reason[^.]*issue", measure), (
        "the measure item does not say each refinement's reason is written into the issue"
    )
    assert _item(items, "families of solutions")
    step_0 = _item(items, "step 0 per family")
    for part in ("baseline", "noise floor", "ceiling"):
        assert part in step_0, f"the step 0 item lacks '{part}'"
    assert _item(items, "stop points")


def test_block_names_the_three_stop_points():
    stops = [s for s in _sentences() if "goes to the user at three points" in s]
    assert len(stops) == 1, "the block does not name where the agent goes to the user"
    missing = [
        point
        for point in (
            "the measure leaves the envelope",
            '"nothing further to gain"',
            "the budget runs out",
        )
        if point not in stops[0]
    ]
    assert not missing, f"stop points missing from the three-points sentence: {missing}"


def test_block_has_the_fresh_context_check_at_family_close():
    checks = [s for s in _sentences() if "fresh-context subagent" in s]
    assert len(checks) == 1, "the block has no fresh-context check"
    missing = [
        part
        for part in (
            "each family close",
            'before "nothing further to gain"',
            "reads only the issue",
            "the measure is the plan's",
            "follows from the records",
        )
        if part not in checks[0]
    ]
    assert not missing, f"the fresh-context check lacks: {missing}"


def test_block_links_experiment_for_criterion_budget_and_prior_runs():
    block = re.sub(r"\s+", " ", _raw_block())
    # A path, not a markdown link, until #285 lands the skill: test_grill_dispatch requires
    # every relative link in skills/grill to resolve.
    assert "`../experiment/SKILL.md`" in block, (
        "the block does not name the experiment skill's path"
    )
    linked = [
        s
        for s in _sentences()
        if "experiment" in s and "criterion" in s and "budget" in s and "tried" in s
    ]
    assert linked, "the block does not hand criterion, budget and what was tried to experiment"


def test_block_says_the_plan_stands_for_the_ac_lock():
    lock = [s for s in _sentences() if "AC-lock" in s and "needs-grill" in s]
    assert lock, "the block does not say the plan takes the AC-lock and the needs-grill removal"
    # The terminal step that removes the label must agree with the block.
    text = _text()
    start = text.find("### Remove `needs-grill` on success")
    assert start != -1, "grill: section 'Remove `needs-grill` on success' is gone"
    end = text.find("\n### ", start + 1)
    removal = re.sub(r"\s+", " ", text[start : end if end != -1 else len(text)])
    assert "search plan" in removal, (
        "the needs-grill removal step does not accept a written search plan"
    )
