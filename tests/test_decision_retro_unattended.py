"""`decision-retro` unattended mode.

A scheduled task runs `decision-retro` with nobody at the keyboard: it scores each project's
due entries into a report file per project in the memory store, opens no PR, posts nothing, and
leaves what needs the user as pending lines for the next attended run. These are pins on the
skill text, the only place that behaviour lives: each one goes red if its sentence is removed.
"""

from __future__ import annotations

import re
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "decision-retro"
SKILL = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
UNATTENDED_PATH = SKILL_DIR / "UNATTENDED.md"


def frontmatter() -> str:
    return SKILL.split("---")[1]


def unattended() -> str:
    assert UNATTENDED_PATH.is_file(), "UNATTENDED.md is missing"
    return UNATTENDED_PATH.read_text(encoding="utf-8")


def rules() -> str:
    m = re.search(r"\*\*Unattended, report files are the run's only writes\.\*\*[^\n]*", SKILL)
    assert m, "the unattended rules paragraph is missing"
    return m.group(0)


def section(text: str, heading: str) -> str:
    m = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert m, f"section {heading!r} is missing"
    return m.group(1)


def test_model_invocable_so_the_scheduler_can_reach_it():
    assert "disable-model-invocation" not in frontmatter()


def test_description_names_who_may_start_it():
    assert re.search(
        r"Invoke only when the user typed /decision-retro, or a scheduled task or the weekly "
        r"routine asks for it, never on your own initiative",
        frontmatter(),
    )


def test_unattended_mode_points_at_its_file():
    assert "[`UNATTENDED.md`](UNATTENDED.md)" in section(SKILL, "Modes")
    unattended()


def test_unattended_opens_no_pr_and_posts_nothing():
    r = rules()
    assert "It opens no PR and posts nothing" in r
    for surface in ("branch", "PR", "comment", "journal line", "commit"):
        assert re.search(rf"\b{surface}\b", r), surface


def test_unattended_asks_nothing_and_defers_to_pending():
    r = rules()
    assert "It asks nothing" in r
    assert "`- [ ]` line under `## Pending`" in r


def test_unattended_scores_every_store_project_into_its_own_report():
    text = unattended()
    projects = section(text, "Projects")
    assert "<store>/memory/<owner>/<repo>/" in projects
    assert "`decisions.md`" in projects
    assert "<memory dir>/decision-retro/<run date>.md" in section(text, "Step 5: the report")


def test_unattended_writes_no_review_line_and_no_confirmation():
    steps = section(unattended(), "Steps 6 and 7: nothing written")
    assert "writes no review line and posts no review comment" in steps
    assert "runs `confirm.py list` only" in steps
    # Only the read-only listing: the writing subcommands never appear in the unattended file.
    assert not re.search(r"confirm\.py (confirm|dispute)", unattended())


def test_pending_report_lines_cover_what_waits_for_the_user():
    text = unattended()
    # The report template holds its own `## ` headings, so cut by the next step's heading.
    report = text[text.index("## Step 5: the report") : text.index("## Steps 6 and 7")]
    for kind in ("verdict", "dispute", "finding", "confirm"):
        assert f"- [ ] {kind} ·" in report, kind


def test_attended_run_opens_pending_lines_first():
    assert 'grep -n "^- \\[ \\]" <memory dir>/decision-retro/*.md' in SKILL
    assert "Mark each pending line the user answered" in SKILL
