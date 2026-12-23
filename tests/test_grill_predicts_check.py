"""/grill asks the falsifiability question about `predicts:` at the lock.

A `predicts:` that comes true whether or not the choice was right leaves the outcome unscored.
The rule lived only in CLAUDE.md, read at journaling, after the lock. The check's label and
its trigger stay in SKILL.md Phase 2, where user-level CLAUDE.md points; its body moved to
CHECKS.md § Predicts check. Each pin is scoped to
its section; a phrase surviving elsewhere does not satisfy it.
"""

from __future__ import annotations

import re
from pathlib import Path

GRILL = Path(__file__).resolve().parents[1] / "skills" / "grill" / "SKILL.md"
CHECKS = GRILL.parent / "CHECKS.md"


def _phase_2() -> str:
    text = GRILL.read_text(encoding="utf-8")
    begin = re.search(r"^### Phase 2", text, re.MULTILINE)
    assert begin, "grill: heading '### Phase 2' is gone"
    end = re.search(r"^### Phase 3", text[begin.end() :], re.MULTILINE)
    assert end, "grill: heading '### Phase 3' is gone"
    return re.sub(r"\s+", " ", text[begin.start() : begin.end() + end.start()])


def _check_body() -> str:
    text = CHECKS.read_text(encoding="utf-8")
    begin = re.search(r"^## Predicts check$", text, re.MULTILINE)
    assert begin, "grill CHECKS.md: heading '## Predicts check' is gone"
    end = re.search(r"^## ", text[begin.end() :], re.MULTILINE)
    stop = begin.end() + end.start() if end else len(text)
    return re.sub(r"\s+", " ", text[begin.start() : stop])


def test_lock_asks_what_in_predicts_comes_out_false():
    phase = _phase_2()
    assert "**Predicts check — at the lock.**" in phase
    assert "[CHECKS.md](CHECKS.md) § Predicts check" in phase
    assert "what in `predicts:` comes out false" in _check_body()


def test_nothing_falsifiable_means_predicts_none():
    assert "`predicts: none (<why>)`" in _check_body()
