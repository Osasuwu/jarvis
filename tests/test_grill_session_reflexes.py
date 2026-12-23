"""The /grill in-session reflexes keep their triggers in SKILL.md.

Their bodies live in skills/grill/DOMAIN.md, which is not re-attached after a compaction, so
SKILL.md § During the session names when each one fires. Without that, a session that compacts
mid-grill stops challenging glossary conflicts, checking claims against the code and asking the
Субстрат question, and nothing else in its context says to (#13 review round 2).
"""

import re
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent / "skills" / "grill" / "SKILL.md"


def _during_the_session() -> str:
    text = SKILL.read_text(encoding="utf-8")
    match = re.search(r"^## During the session\n(.*?)(?=^### )", text, re.MULTILINE | re.DOTALL)
    assert match, "grill SKILL.md: '## During the session' is gone"
    return re.sub(r"\s+", " ", match.group(1))


@pytest.mark.parametrize(
    "trigger",
    [
        "a term conflicting with the glossary is called out at once",
        "a vague term gets a precise one",
        "domain relationships get edge-case scenarios",
        "a claim about the code is checked against it",
        "a new standing rule gets **what substrate will this live on?** before defaulting to prose",
    ],
)
def test_each_reflex_keeps_its_trigger_in_skill_md(trigger):
    assert trigger in _during_the_session(), (
        f"SKILL.md § During the session lost the trigger {trigger!r}"
    )


def test_reflexes_fire_all_session_and_point_at_domain_md():
    section = _during_the_session()
    assert "[DOMAIN.md](DOMAIN.md)" in section
    assert "the in-session reflexes" in section
    assert "Each fires all session" in section


def test_must_not_skip_lists_the_reflexes():
    text = SKILL.read_text(encoding="utf-8")
    block = re.search(r"^\*\*Must not skip\*\*.*$", text, re.MULTILINE)
    assert block, "grill SKILL.md: the Must-not-skip block is gone"
    assert "the in-session reflexes" in block.group(0)
