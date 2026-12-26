"""Experiment rules elsewhere are one link to the `experiment` skill.

The general experiment rules live in `skills/experiment/SKILL.md`, and its
*Experiment tickets* section in `TICKETS.md` beside it; /grill,
/to-tickets, /implement, /diagnose and /research reach them through a relative link. A link whose
target moves or whose section is renamed sends the reader nowhere and stays green in every prose
test, so this walks each linking skill and resolves its links.

The `experiment` label is a literal another program reads: the adoption count (`exp_adoption.py`)
selects issues by it.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS = REPO_ROOT / "skills"
EXPERIMENT_SKILL = SKILLS / "experiment" / "SKILL.md"
EXPERIMENT_TICKETS = SKILLS / "experiment" / "TICKETS.md"

# The skills that send their reader to the experiment skill.
LINKING_SKILLS = ("grill", "to-tickets", "implement", "diagnose", "research", "triage")

# `../experiment/SKILL.md` or `../experiment/TICKETS.md`, optionally followed by `§ <section>`:
# group 1 is the file name, group 2 the rest of the line.
LINK_RE = re.compile(r"\.\./experiment/(SKILL|TICKETS)\.md(?:`?\s*§\s*([^\n]+))?")
LABEL = "experiment"


def _headings(text: str) -> set[str]:
    return {m.group(1).strip() for m in re.finditer(r"^#+\s+(.+)$", text, re.MULTILINE)}


def _names_heading(rest: str, headings: set[str]) -> bool:
    """The text after `§` opens with a heading, ended by punctuation or the line's end."""
    return any(re.match(rf"{re.escape(h)}(?:[,.;:)`*]|$)", rest.strip()) for h in headings)


def _section(text: str, heading: str) -> str:
    start = text.find(heading)
    assert start != -1, f"section missing: {heading}"
    level = len(heading) - len(heading.lstrip("#"))
    rest = text[start + len(heading) :]
    nxt = re.search(rf"^#{{1,{level}}} ", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


def test_each_skill_links_to_an_existing_experiment_section() -> None:
    """Every skill in the set links the experiment skill, and every `§` it names is a heading
    of the file the link names."""
    headings = {
        "SKILL": _headings(EXPERIMENT_SKILL.read_text(encoding="utf-8")),
        "TICKETS": _headings(EXPERIMENT_TICKETS.read_text(encoding="utf-8")),
    }
    problems = []
    for name in LINKING_SKILLS:
        text = (SKILLS / name / "SKILL.md").read_text(encoding="utf-8")
        links = list(LINK_RE.finditer(text))
        if not links:
            problems.append(f"{name}: no link to ../experiment/SKILL.md or TICKETS.md")
        problems += [
            f"{name}: links § {m.group(2)!r}, not a heading of experiment/{m.group(1)}.md"
            for m in links
            if m.group(2) and not _names_heading(m.group(2), headings[m.group(1)])
        ]
    assert not problems, "\n".join(problems)


def test_to_tickets_publish_applies_the_experiment_label_to_exploratory_slices() -> None:
    """The publish step labels an exploratory slice `experiment`."""
    text = (SKILLS / "to-tickets" / "SKILL.md").read_text(encoding="utf-8")
    publish = _section(text, "### 5. Publish the issues to the issue tracker")
    bullets = [b for b in re.findall(r"^- (.+)$", publish, re.MULTILINE) if "xploratory" in b]
    assert len(bullets) == 1, f"one publish bullet for exploratory slices, found {len(bullets)}"
    assert f"`{LABEL}`" in bullets[0], f"the exploratory-slice bullet must apply `{LABEL}`"


def test_experiment_tickets_section_names_the_label_literal() -> None:
    """The section names the label by the literal the adoption count reads.

    Only the literal is pinned; that the section tells the reader to apply it is checked by reading.
    """
    section = _section(EXPERIMENT_TICKETS.read_text(encoding="utf-8"), "## Experiment tickets")
    assert re.search(rf"`{LABEL}` label", section), f"the section must name the `{LABEL}` label"


def test_grill_sends_an_empirical_run_and_a_search_task_to_the_experiment_skill() -> None:
    """/grill keeps one paragraph for each and no copy of the rules. Each has its own link, so the
    file-wide test above stays green when one of them loses it."""
    text = (SKILLS / "grill" / "SKILL.md").read_text(encoding="utf-8")
    for opening, target in (
        ("**A plan that rests on an empirical run**", "../experiment/SKILL.md"),
        ("**A search task**", "../experiment/SEARCH-PLAN.md"),
    ):
        paragraph = next((p for p in text.split("\n\n") if p.startswith(opening)), "")
        assert f"]({target})" in paragraph, f"{opening}: no link to {target}"
        assert (SKILLS / "grill" / target).resolve().is_file()
