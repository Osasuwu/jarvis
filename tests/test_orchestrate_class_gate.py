"""Skill-contract test: /orchestrate's selection gate requires an AFK class.

Before that the gate read only `afk:3-human` and `needs-*`, so an issue nobody classified went to
an unattended worker as if it were class 1 (Osasuwu/jarvis D6 says it is unclassified). Frontier
mode (`skills/triage/frontier.py`) keeps such an issue off the frontier too; this pins
the same rule in the other dispatcher. The rule is LLM-executed prose, so what is tested is the
contract a run is given: the gate in § 2 names both carriers of the class, refuses an unclassified
issue with a reason that routes it to /triage §1a, reads class 3 from the body line too, and no
skill still says that no gate refuses an unclassified issue. Limit: this proves the instruction is
present, not that a model follows it.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORCHESTRATE = ROOT / "skills" / "orchestrate" / "SKILL.md"
# The class carriers moved from SKILL.md § 2 to SELECT.md § The class.
SELECT = ROOT / "skills" / "orchestrate" / "SELECT.md"


def _select_section() -> str:
    text = ORCHESTRATE.read_text(encoding="utf-8")
    start = text.index("## 2. Select")
    return text[start : text.index("## 3. Dispatch", start)]


def _class_gate() -> str:
    lines = [
        line for line in _select_section().splitlines() if line.lstrip().startswith("- **A class**")
    ]
    assert len(lines) == 1, "§ 2 has exactly one class gate"
    return lines[0]


def _class_detail() -> str:
    """SELECT.md's class gate, which SKILL.md § 2's gate points at."""
    assert "[SELECT.md](SELECT.md) § The class" in _class_gate()
    text = SELECT.read_text(encoding="utf-8")
    section = text[text.index("## The class") :]
    lines = [line for line in section.splitlines() if line.lstrip().startswith("- **A class**")]
    assert len(lines) == 1, "SELECT.md § The class has exactly one class gate"
    return lines[0]


def test_class_gate_reads_both_carriers_of_classes_1_and_2():
    gate = _class_detail()
    for carrier in ("`afk:1-auto`", "`afk:2-plan`", "`AFK class: 1`", "`AFK class: 2`"):
        assert carrier in gate
    assert "outside code fences" in gate


def test_unclassified_issue_is_refused_and_routed_to_triage():
    gate = _class_gate()
    assert "`refused: unclassified → /triage §1a`" in gate
    assert "two different ones" in gate
    assert "never classify one to fill a slot" in gate


def test_class_3_from_any_carrier_waits_for_present_mode():
    gate = _class_detail()
    for carrier in ("`afk:3-human`", "`AFK class: 3`", "`unsafe-for-AFK`"):
        assert carrier in gate
    assert "`refused: needs the user present`" in gate
    # the old label-only gate is gone, so nothing reads class 3 from the label alone
    assert "`afk:3-human` only in `present` mode" not in _select_section()


def test_no_skill_says_an_unclassified_issue_passes_every_gate():
    for path in (ROOT / "skills").rglob("*.md"):
        text = path.read_text(encoding="utf-8")
        assert "No gate refuses an unclassified issue" not in text, path
        assert "selection gate reads only that label" not in text, path
