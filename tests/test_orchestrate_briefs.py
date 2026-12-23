"""Contract fixture: what an /orchestrate brief makes a worker do first.

A retro found three brief defects, each costing a worker run:
- a brief that named the task as a bare `/implement <repo>#N` in prose never loaded the skill, so
  every rule /implement enforces and the brief did not restate was skipped silently; a brief that
  said to call the skill did load it;
- a parallel brief made the full local test suite a Done criterion while sibling workers shared
  the machine, so it took many times what CI needs;
- workers were sent to issues already fixed or with an overlapping open PR.

The literals are the contract: the Skill tool call the worker makes, the brief fields the PM
fills, the ledger column the pre-dispatch search writes and the `gh` calls that fill it.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "orchestrate"
SKILL = SKILL_DIR / "SKILL.md"
WORKER_RULES = SKILL_DIR / "WORKER-RULES.md"
LEDGER = SKILL_DIR / "LEDGER.md"
LEDGER_PY = SKILL_DIR / "ledger.py"
# § 3's search commands and the row write moved from SKILL.md to DISPATCH.md § 1.
DISPATCH = SKILL_DIR / "DISPATCH.md"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    start = text.find(heading)
    assert start != -1, f"section missing: {heading}"
    level = len(heading) - len(heading.lstrip("#"))
    rest = text[start + len(heading) :]
    nxt = re.search(rf"^#{{1,{level}}} ", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


def _flat(block: str) -> str:
    return " ".join(block.split())


def _between(block: str, start: str, end: str) -> str:
    i = block.find(start)
    assert i != -1, f"missing: {start}"
    j = block.find(end, i + len(start))
    assert j != -1, f"missing after {start}: {end}"
    return block[i:j]


def _brief_template() -> list[str]:
    # Not _section(): the template's own `# Brief` line would end the section inside the fence.
    text = _text(WORKER_RULES)
    start = text.find("## Brief template")
    assert start != -1, "WORKER-RULES.md has no § Brief template"
    fence = re.search(r"```markdown\n(.*?)\n```", text[start:], re.DOTALL)
    assert fence, "WORKER-RULES.md § Brief template has no ```markdown block"
    return fence.group(1).splitlines()


def test_brief_template_loads_the_skill_with_the_skill_tool_first() -> None:
    lines = _brief_template()
    bare = [x for x in lines if re.match(r"\s*/\w", x)]
    assert bare == [], f"a bare slash command in a brief never loads the skill: {bare}"
    first = [x for x in lines if "Skill tool" in x]
    assert len(first) == 1, f"the template needs one Skill-tool line, has {first}"
    step = first[0]
    assert step.startswith("First step:"), "the Skill call must be the worker's first step"
    assert "`jarvis:implement`" in step, "the skill name the Skill tool lists"
    assert "`<owner/repo>#<N>`" in step, "the issue goes in as the skill's args"
    # The Skill line comes before the fields, so it is read before anything else is done.
    fields = next(i for i, x in enumerate(lines) if x.startswith("- "))
    assert lines.index(step) < fields


def test_dispatch_step_writes_the_skill_tool_line_not_a_slash_command() -> None:
    block = _flat(_section(_text(SKILL), "## 3. Dispatch"))
    brief = _between(block, "**Brief.**", "**Record, in this same turn:**")
    # The Skill-tool line moved to the template §3.4 writes the brief from.
    assert "WORKER-RULES.md § Brief template" in brief, "§3's brief step must name its template"
    template = "\n".join(_brief_template())
    assert "Skill tool" in template and "`jarvis:implement`" in template, (
        "§3's brief step must name the issue through the Skill-tool line"
    )
    assert "Name the issue as `/implement" not in brief, "the bare slash-command convention is back"


def test_brief_template_scopes_local_tests_to_the_diff() -> None:
    fields = [x for x in _brief_template() if x.startswith("- Local tests:")]
    assert len(fields) == 1, "the template needs one Local tests field"
    field = fields[0]
    assert "the tests your diff adds or touches" in field, "local scope is the diff's tests"
    assert "the full suite is PR CI evidence, not a local Done criterion" in field


def test_pre_dispatch_prior_work_search_is_a_gate_written_to_the_row() -> None:
    block = _flat(_section(_text(SKILL), "## 3. Dispatch"))
    gates = _between(block, "**Gates, before each dispatch:**", "**Concurrency:**")
    i = gates.find("**Prior work.**")
    assert i != -1, "§3's gates have no prior-work search"
    step = gates[i:]
    assert "[DISPATCH.md](DISPATCH.md) § 1. Prior work" in step, "the gate must point at its search"
    search = _flat(_section(_text(DISPATCH), "## 1. Prior work"))
    for call in (
        "gh pr list --repo <r> --state merged --search",
        "gh search commits --repo <r>",
        "gh pr list --repo <r> --state open --limit 200 --json number,title,files",
    ):
        assert call in search, f"prior-work search lost: {call}"
    assert 'row "<issue>" "Prior work=' in search, "the result goes in the row's Prior work cell"
    # A §4.4 re-dispatch continues on the run's own PR; the gate must not queue it behind itself.
    assert "A PR or commit from this run's own ledger rows does not count" in search
    # A queue behind an outside PR that never closes must surface, not sit silently.
    assert re.search(r"open PR touches the same files[^;]*packet item naming #Y", step), (
        "an overlap queue needs a packet item"
    )


def test_prior_work_cell_exists_in_the_ledger_template(tmp_path: Path) -> None:
    # ledger.py refuses a column the table lacks (exit 2): run it as the PM would.
    path = tmp_path / "LEDGER.md"
    path.write_bytes(LEDGER.read_bytes())
    r = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(LEDGER_PY),
            str(path),
            "row",
            "Osasuwu/jarvis#2662",
            "--new",
            "Prior work=merged #2769 mentions it",
            "State=refused: done by #2769",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert r.returncode == 0, r.stderr
    rows = [x for x in _section(_text(path), "## Dispatch").splitlines() if x.startswith("|")]
    header = [c.strip() for c in rows[0].strip("|").split("|")]
    row = [c.strip() for c in rows[-1].strip("|").split("|")]
    assert row[header.index("Prior work")] == "merged #2769 mentions it"
