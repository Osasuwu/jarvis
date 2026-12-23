"""Contract fixture for the /implement test-diff gate (Osasuwu/jarvis#1317).

Reward-hacking guard: when a test goes red -> green, the test-file diff is shown apart from the
implementation diff, and a test edited after its red run is named with a reason. Prompt prose is
not a countermeasure, so the rule lives as a numbered gate step; this test goes red if that step,
the red-run snapshot it compares against, or the PR template slot it fills is cut from the skill.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "implement"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text)


@pytest.fixture(scope="module")
def testing_md() -> str:
    return _norm((SKILL_DIR / "TESTING.md").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def skill_md() -> str:
    return _norm((SKILL_DIR / "SKILL.md").read_text(encoding="utf-8"))


def _gate(testing: str) -> str:
    start = testing.find("## Before every push — the gate")
    assert start != -1, "pre-push gate section missing"
    end = testing.find("## After a CI run exists", start)
    return testing[start:end]


def test_gate_has_separate_test_diff_step(testing_md: str) -> None:
    gate = _gate(testing_md)
    assert "6. **Test diff, apart from the code diff.**" in gate
    # two distinct diffs: one restricted to test dirs, one excluding them
    assert "-- <test dirs>" in gate
    assert "-- . ':!<test dirs>'" in gate


def test_red_run_is_snapshotted_and_rechecked(testing_md: str) -> None:
    assert "git hash-object <test file> >> <scratch>/red.log" in testing_md
    gate = _gate(testing_md)
    assert "re-hash every path in `<scratch>/red.log`" in gate


def test_test_changed_after_red_is_named_with_reason_and_blocks(testing_md: str) -> None:
    gate = _gate(testing_md)
    assert "test changed after red — <path> — <why the test was wrong, not the code>" in gate
    assert "an unexplained entry blocks the push" in gate


def test_pr_template_carries_test_diff_section(skill_md: str) -> None:
    assert "## Test diff" in skill_md
    assert "test changed after red: none" in skill_md


# --- What runs locally -------------------------------------------
# A local run filled the skill's silence with the whole suite, for hours
# while CI runs it on every push. The rule's prose is checked by reading; these pin its contract
# only: the section SKILL.md links to, one terminal state per no-CI-result case, each a member of
# SKILL.md's closed set of blocked reasons, and the template line step 7 replaces.


def _sections(path: Path) -> dict[str, str]:
    """Raw file split on real `## ` heading lines, normalised per section."""
    out: dict[str, str] = {}
    head = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            head = line[3:].strip()
            out[head] = ""
        elif head is not None:
            out[head] += line + "\n"
    return {k: _norm(v) for k, v in out.items()}


def _blocked_reasons(skill: str) -> set[str]:
    m = re.search(r"STATE: blocked — \$REPO#<N> — <reason: ([^>]*)>", skill)
    assert m, "blocked terminal state line missing"
    return {r.strip() for r in m.group(1).split("|")}


def test_skill_links_to_the_what_runs_locally_section(skill_md: str) -> None:
    assert "What runs locally" in _sections(SKILL_DIR / "TESTING.md")
    assert "[TESTING.md](TESTING.md) § *What runs locally*" in skill_md


def test_each_missing_ci_result_case_ends_in_a_listed_blocked_state(skill_md: str) -> None:
    local = _sections(SKILL_DIR / "TESTING.md")["What runs locally"]
    _, _, rest = local.partition("**No CI job runs the tests**")
    no_ci, _, rest = rest.partition("**Pending**")
    pending, _, red = rest.partition("**Red**")
    assert no_ci and pending and red, "one of the three no-CI-result cases is missing"
    assert "`blocked — no CI result`" in no_ci
    assert "`blocked — no CI result`" in pending
    assert "`blocked — red check`" in red
    # a red non-test check keeps green_awaiting_human: one red check, one terminal state
    assert "`green_awaiting_human`" in red
    assert {"no CI result", "red check"} <= _blocked_reasons(skill_md)


def test_full_suite_template_line_starts_unread(skill_md: str) -> None:
    assert "- full suite: not read yet" in skill_md
