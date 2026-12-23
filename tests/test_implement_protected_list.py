"""Contract fixture: where /implement reads the protected-file list.

Claim: the list comes from the target repo's own rules. Jarvis `docs/security/agent-boundaries.md`
is jarvis's list and is used for Osasuwu/jarvis only, so every place SKILL.md names it scopes it
to that repo; an unscoped mention would make it every repo's list again.
"""

from __future__ import annotations

import re
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "implement" / "SKILL.md"


def _sentences(text: str) -> list[str]:
    prose = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    out: list[str] = []
    for line in prose.splitlines():
        out += [s for s in re.split(r"(?<=[.;])\s+", line.strip()) if s]
    return out


def test_agent_boundaries_is_named_for_jarvis_only() -> None:
    hits = [s for s in _sentences(SKILL.read_text(encoding="utf-8")) if "agent-boundaries.md" in s]
    assert len(hits) >= 2, f"SKILL.md lost its protected-file references: {hits}"
    unscoped = [s for s in hits if not re.search(r"Osasuwu/jarvis\b(?![-/])[^.;]*\bonly\b", s)]
    assert not unscoped, (
        f"agent-boundaries.md named for every repo, not for Osasuwu/jarvis only: {unscoped}"
    )


def test_step_3_reads_the_protected_list_from_the_target_repos_rules() -> None:
    text = SKILL.read_text(encoding="utf-8")
    bullet = [ln for ln in text.splitlines() if ln.startswith("- **Protected files**")]
    assert len(bullet) == 1, f"step 3 needs one Protected files bullet, has {len(bullet)}"
    assert "the target repo's rules file" in bullet[0], (
        f"step 3 must read the list from the target repo's rules: {bullet[0]!r}"
    )
