"""Contract fixture for /implement's "Shell on this machine" block (Osasuwu/jarvis#2072).

Workers in the 2026-10-16 overnight run kept tripping hook blocks on the same mechanical shell
habits (whole-tree `git add`, heredoc bodies, `sleep`, cp1251 prints, jq escaping). The hooks
exist; the skill has to state the positive rule so each run stops rediscovering it. And the skill
itself must not seed the habit: its old "git add --renormalize ." line did.

Two checks: the block exists with each of its five rules and stays short, and no file under
skills/implement/ tells the worker to stage the whole tree.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "implement"
SKILL = SKILL_DIR / "SKILL.md"

HEADING = "### Shell on this machine"
MAX_BULLETS = 6

# One regex per rule in the issue's acceptance criteria; each must match inside the block.
RULES = {
    "stage named paths": r"git add <paths>",
    "pr body via file": r"--body-file",
    "no sleep": r"never `sleep`",
    "python utf-8": r"python -X utf8",
    "jq in a script file": r"jq-heavy filtering in a script file",
}

# `git add` followed, in the same code span or line, by a bare `.`, `-A` or `--all` argument.
WHOLE_TREE_ADD = re.compile(r"git add\b[^`\n]*?\s(?:\.|-A|--all)(?=[\s`]|$)", re.MULTILINE)


def _block(text: str) -> str:
    start = text.find(HEADING)
    assert start != -1, f"section missing: {HEADING}"
    rest = text[start + len(HEADING) :]
    nxt = re.search(r"^#{1,3} ", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


def test_shell_block_states_each_rule_and_stays_short() -> None:
    block = _block(SKILL.read_text(encoding="utf-8"))
    bullets = [ln for ln in block.splitlines() if ln.startswith("- ")]

    missing = [name for name, pattern in RULES.items() if not re.search(pattern, block)]
    assert not missing, f"shell block lost rules: {missing}"
    assert len(bullets) <= MAX_BULLETS, f"shell block grew to {len(bullets)} bullets"


def test_no_skill_file_tells_the_worker_to_stage_the_whole_tree() -> None:
    files = sorted(SKILL_DIR.rglob("*.md"))
    assert SKILL in files, "the lint must walk SKILL.md"

    offenders: list[str] = []
    for path in files:
        text = path.read_text(encoding="utf-8")
        block = _block(text) if path == SKILL else ""
        for match in WHOLE_TREE_ADD.finditer(text):
            line_start = text.rfind("\n", 0, match.start()) + 1
            line = text[line_start : text.find("\n", match.end())]
            # The one sanctioned mention is the prohibition itself, inside the shell block.
            if line in block and re.search(r"\bnever\b", line[: line.find(match.group(0))]):
                continue
            offenders.append(f"{path.name}: {line.strip()}")
    assert not offenders, f"whole-tree git add instructions: {offenders}"
