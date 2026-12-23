"""/decision-retro reads a team journal's format from that repo's `docs/decisions/README.md`.

The fields, body sections, review comment and check command a team journal uses are the repo's:
its README lists what the retro reads in one section (`## Что читает /decision-retro`). The skill
points there and names no team repo of its own.
"""

from __future__ import annotations

from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "decision-retro"
REPO_JOURNAL = SKILL_DIR / "REPO-JOURNAL.md"


def _before_step_1(text: str) -> str:
    return text[: text.index("## Step 1")]


def test_the_format_is_read_from_the_readme_section_before_any_step() -> None:
    head = _before_step_1(REPO_JOURNAL.read_text(encoding="utf-8"))
    assert "«Что читает `/decision-retro`»" in head, (
        "the README section the retro reads is named before Step 1"
    )
    assert "it wins over the names below" in head, (
        "the README, not this file, decides a name that differs"
    )


def test_the_check_command_is_the_one_the_readme_names() -> None:
    text = REPO_JOURNAL.read_text(encoding="utf-8")
    assert "the check command that section names" in text
