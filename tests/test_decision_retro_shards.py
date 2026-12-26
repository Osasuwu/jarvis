"""shards.py: /decision-retro reads a repo's quarter-shard journal.

Osasuwu/jarvis keeps its decisions in `docs/decisions/<year>-Q<n>.md`: `## <date> — <title>`
sections, each holding `### <title>` entries (or one entry directly) with `- **Answer:**`,
`- **Predicts:**`, `**Confidence:**` and `- **Revisits:**` bullets. The self-improve loop's
prediction lives there (2026-11-30 decision, D14). The retro picks its batch from the rows this
script prints, so each test builds a throwaway `docs/decisions/` and runs the real script on it.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "decision-retro"
SCRIPT = SKILL_DIR / "shards.py"

Q4 = """\
# Decision journal — 2026-Q4

Hand-written shard.

---

## 2026-11-20 — risk-tier thresholds locked (#1)

### Thresholds come from the backtest — the old ones are dropped

- **Answer:** lock them.
- **Why:** data.
- **Predicts:** the MEDIUM share of PRs merged 2026-12-01 – 2026-12-31 lies within
  10 points of 13 %. Checked by 2027-01-15.
- **Reversibility:** reversible. **Confidence:** 0.6.

### Two checks, the later one decides

- **Answer:** x.
- **Predicts:**
  - By 2026-12-31, no workflow is red three runs running.
  - By 2026-12-15, the send log holds four summaries.
- **Reversibility:** reversible.
  **Confidence:** 0.65.

### No deadline word

- **Answer:** y.
- **Predicts:** from merge to 2027-02-28, no PR is red on its lock.
- **Reversibility:** reversible. **Confidence:** 0.7.

### No prediction (confidence under 0.6)

- **Answer:** z.
- **Predicts:** none (a wording fix; judged by 2026-12-01 against the why).
- **Reversibility:** reversible.

## 2026-11-30 — a direct entry, no sub-heading

- **Answer:** w.
- **Predicts:** by 2026-12-14 the run is green.
- **Reversibility:** reversible. **Confidence:** 0.8.
"""

Q2_DUMP = """\
# Decision dump — 2026-Q2

## Decisions

### Use the memory service

- **When:** 2026-05-01
- **Reversibility:** reversible
- **Confidence:** 0.9
"""

PER_DECISION_FILE = """\
---
date: 2026-11-10
slug: one-file-per-decision
status: confirmed
---

## Ответ

- **Answer:** not a shard.
- **Predicts:** by 2026-11-20 nothing.
"""


def put(root: Path, name: str, text: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / name).write_bytes(text.encode("utf-8"))


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def rows(directory: Path) -> list[list[str]]:
    result = run(str(directory))
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    return [line.split("\t") for line in result.stdout.splitlines()]


def by_clause(directory: Path) -> dict[str, list[str]]:
    return {row[-1]: row for row in rows(directory)}


def test_each_entry_gives_its_date_by_date_confidence_and_place(tmp_path):
    d = tmp_path / "decisions"
    put(d, "2026-Q4.md", Q4)

    assert rows(d) == [
        [
            "2026-11-20",
            "2027-01-15",
            "0.6",
            "-",
            "-",
            "2026-Q4.md:9",
            "Thresholds come from the backtest",
        ],
        [
            "2026-11-20",
            "2026-12-31",
            "0.65",
            "-",
            "-",
            "2026-Q4.md:17",
            "Two checks, the later one decides",
        ],
        ["2026-11-20", "2027-02-28", "0.7", "-", "-", "2026-Q4.md:26", "No deadline word"],
        ["2026-11-20", "-", "-", "-", "-", "2026-Q4.md:32", "No prediction (confidence under 0.6)"],
        [
            "2026-11-30",
            "2026-12-14",
            "0.8",
            "-",
            "-",
            "2026-Q4.md:38",
            "a direct entry, no sub-heading",
        ],
    ]


def test_a_by_date_wins_over_a_later_date_the_prediction_names(tmp_path):
    # fields.py reads only `by <date>` in the memory journal; a later date in the same
    # prediction is its subject, not its deadline.
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        """\
# Decision journal — 2026-Q4

## 2026-11-25 — a deadline and a later subject date

- **Answer:** plan the migration.
- **Predicts:** by 2026-12-20 the plan names its 2027-03-31 cut-over date.
- **Reversibility:** reversible. **Confidence:** 0.7
""",
    )

    assert [row[1] for row in rows(d)] == ["2026-12-20"]


def test_only_quarter_shards_with_answer_entries_are_read(tmp_path):
    d = tmp_path / "decisions"
    put(d, "2026-Q2.md", Q2_DUMP)
    put(d, "2026-11-10-one-file-per-decision.md", PER_DECISION_FILE)
    put(d, "README.md", Q4)
    put(d / "grill", "2026-Q4.md", Q4)

    assert rows(d) == []


def test_a_directory_that_does_not_exist_is_named_on_stderr(tmp_path):
    missing = tmp_path / "docs" / "decisions"
    result = run(str(missing))
    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        "",
        f"no such directory: {missing}\n",
    )


def test_a_review_or_a_reversal_is_the_entrys_follow_up(tmp_path):
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        Q4.replace(
            "## 2026-11-30 — a direct entry",
            '### Old way — superseded 2026-11-25, see "New way"\n\n- **Answer:** old.\n'
            "- **Reversibility:** reversible.\n\n## 2026-11-30 — a direct entry",
        ),
    )
    put(
        d,
        "2027-Q1.md",
        """\
# Decision journal — 2027-Q1

## 2027-01-20 — decision-retro reviews

- 2027-01-20 — review of 2026-11-20 "Thresholds come from the backtest" — process sound · record sound · outcome held · deserved · lesson: x · by user
- 2027-01-20 — review of 2026-11-20 "Two checks" — process sound · record sound · outcome too-early recheck 2027-03-01 · lesson: y · by agent

## 2027-01-21 — a later decision

### Later

- **Answer:** v.
- **Revisits:** 2026-11-20 "No deadline word" — **reversed**; 2026-11-30 "a direct entry" — **held**.
- **Reversibility:** reversible.
""",
    )

    found = by_clause(d)

    assert {clause: row[3] for clause, row in found.items()} == {
        "Thresholds come from the backtest": "reviewed",
        "Two checks, the later one decides": "recheck 2027-03-01",
        "No deadline word": "reversed",
        "No prediction (confidence under 0.6)": "-",
        "Old way": "reversed",
        "a direct entry, no sub-heading": "-",
        "Later": "-",
    }


def test_a_follow_up_that_names_two_entries_of_its_date_resolves_neither(tmp_path):
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        Q4
        + """
## 2026-12-01 — later

### Later

- **Answer:** v.
- **Revisits:** 2026-11-20 "No" — **reversed**.
- **Reversibility:** reversible.
""",
    )

    found = by_clause(d)

    assert found["No deadline word"][3] == "-"
    assert found["No prediction (confidence under 0.6)"][3] == "-"


def test_a_clause_equal_to_one_entrys_first_clause_names_it_before_any_prefix_match(tmp_path):
    """jarvis numbers a grill's answers `D1 — …`, `D10 — …` under one date: a review of "D1" is D1's."""
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        """\
# Decision journal — 2026-Q4

## 2026-10-07 — AC-lock branch 1

### D1 — the bot identity

- **Answer:** a.

### D10 — the release role

- **Answer:** b.

## 2026-10-08 — AC-lock branch 2

### D2 — the trigger

- **Answer:** c.

## 2026-10-08 — AC-lock branch 3

### D2 — the intake

- **Answer:** d.

## 2026-12-01 — reviews

- 2026-12-01 — review of 2026-10-07 "D1" — process sound · record sound · outcome held · deserved · lesson: x · by user
- 2026-12-01 — review of 2026-10-08 "D2 — the intake" — process sound · record sound · outcome held · deserved · lesson: y · by user
""",
    )

    found = rows(d)

    assert [(row[3], row[6]) for row in found] == [
        ("reviewed", "D1"),
        ("-", "D10"),
        ("-", "D2 — the trigger"),
        ("reviewed", "D2 — the intake"),
    ]


def test_an_entry_under_a_self_improve_heading_or_naming_the_loop_is_marked_loop(tmp_path):
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        """\
# Decision journal — 2026-Q4

## 2026-11-30 — self-improve loop: a member registry in the weekly routine (#2276)

### Backtest the search chain first

- **Answer:** a.
- **Predicts:** by 2027-01-31 the backtest has surfaced ≥1 direction.
- **Reversibility:** reversible. **Confidence:** 0.55.

## 2026-11-30 — probes

### Probe isolation

- **Answer:** b.
- **Predicts:** by 2027-01-31 the self-improve loop's run records show settings unchanged.
- **Reversibility:** reversible.

### Unrelated

- **Answer:** c.
- **Why:** the self-improve loop asked for it.
- **Predicts:** by 2027-01-31 nothing.
- **Reversibility:** reversible.
""",
    )

    found = by_clause(d)

    assert {clause: row[4] for clause, row in found.items()} == {
        "Backtest the search chain first": "loop",
        "Probe isolation": "loop",
        "Unrelated": "-",
    }


def test_a_self_improve_entry_that_predicts_none_carries_no_loop_verdict(tmp_path):
    # A loop verdict grades the loop's own prediction; an entry with none is judged on its why.
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        """\
# Decision journal — 2026-Q4

## 2026-11-30 — self-improve loop: a member registry in the weekly routine (#2276)

### Merging relies on each repo's own gates

- **Answer:** a.
- **Predicts:** none. Judged against incidents in the run records.
- **Reversibility:** reversible. **Confidence:** 0.6.

### Registry of members

- **Answer:** b.
- **Reversibility:** reversible. **Confidence:** 0.7.
""",
    )

    found = by_clause(d)

    assert {clause: row[4] for clause, row in found.items()} == {
        "Merging relies on each repo's own gates": "-",
        "Registry of members": "-",
    }


def test_a_block_with_its_own_confidence_but_no_answer_bullet_is_an_entry(tmp_path):
    # Osasuwu/jarvis 2026-Q4.md:306 "Label contract (coupling point 4, final form)" is a table
    # with a confidence, and a later Revisits reverses it.
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        """\
# Decision journal — 2026-Q4

## 2026-10-06 — orchestration grill

Intro text, no decision here.

### Label contract (final form)

| Label | Meaning |
|---|---|
| `agent:dispatch` | run trigger |

- **Confidence:** 0.8.

## 2026-10-07 — later

### Labels simplified

- **Answer:** fewer labels.
- **Revisits:** 2026-10-06 "Label contract (final form)" — **reversed**.
- **Reversibility:** reversible. **Confidence:** 0.7.
""",
    )

    assert [(row[0], row[2], row[3], row[6]) for row in rows(d)] == [
        ("2026-10-06", "0.8", "reversed", "Label contract (final form)"),
        ("2026-10-07", "0.7", "-", "Labels simplified"),
    ]


def test_a_title_opening_with_a_quote_prints_a_clause_a_review_can_quote(tmp_path):
    # Osasuwu/jarvis 2026-Q4.md:1191 opens its title with "Guarded paths"; a review line quotes
    # the printed clause, and `"` inside the quotes would end it.
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        """\
# Decision journal — 2026-Q4

## 2026-11-16 — risk-tier path floor

### "Guarded paths" means the `guarded` bucket alone

- **Answer:** a.
- **Reversibility:** reversible. **Confidence:** 0.8.
""",
    )
    [row] = rows(d)
    assert row[6] == "Guarded paths means the `guarded` bucket alone"

    put(
        d,
        "2027-Q1.md",
        f"""\
# Decision journal — 2027-Q1

## 2027-01-20 — decision-retro reviews

- 2027-01-20 — review of 2026-11-16 "{row[6]}" — process sound · record sound · outcome held · deserved · lesson: x · by user
""",
    )
    assert rows(d)[0][3] == "reviewed"


def test_a_revisit_that_holds_its_entry_and_reverses_a_clause_of_it_leaves_it_standing(tmp_path):
    # Osasuwu/jarvis 2026-Q4.md:984: `"One hold check…": **held** …; its Hold clause … **reversed**`.
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        """\
# Decision journal — 2026-Q4

## 2026-11-04 — hold wording

### One hold check

- **Answer:** a.
- **Reversibility:** reversible. **Confidence:** 0.7.

## 2026-11-11 — later

### Hold clause narrowed

- **Answer:** b.
- **Revisits:** 2026-11-04 "One hold check" — **held** as a whole; its hold clause's two conditions are **reversed**.
- **Reversibility:** reversible. **Confidence:** 0.7.
""",
    )

    assert by_clause(d)["One hold check"][3] == "-"


def test_a_revisit_quoting_a_section_heading_names_its_sole_entry(tmp_path):
    # Osasuwu/jarvis 2026-Q4.md:2045 `2026-10-17 "AFK lane frozen": reversed.` quotes the
    # `## 2026-10-17 — AFK lane frozen; …` heading, whose one entry is "Freeze the lane".
    d = tmp_path / "decisions"
    put(
        d,
        "2026-Q4.md",
        """\
# Decision journal — 2026-Q4

## 2026-10-17 — AFK lane frozen; orchestrator session dispatches (session 0a1b2c3d)

### Freeze the lane

- **Answer:** a.
- **Reversibility:** reversible. **Confidence:** 0.6.

## 2026-10-18 — two answers in one grill

### First answer

- **Answer:** b.
- **Reversibility:** reversible.

### Second answer

- **Answer:** c.
- **Reversibility:** reversible.

## 2026-11-30 — the lane is deleted

### Delete the lane

- **Answer:** d.
- **Revisits:** 2026-10-17 "AFK lane frozen": reversed. 2026-10-18 "two answers in one grill": reversed.
- **Reversibility:** reversible.
""",
    )

    assert {clause: row[3] for clause, row in by_clause(d).items()} == {
        "Freeze the lane": "reversed",
        "First answer": "-",
        "Second answer": "-",
        "Delete the lane": "-",
    }


def test_the_skill_runs_the_script_the_way_it_reads(tmp_path):
    """SKILL.md step 1's command, run as written on a fixture, prints the shard rows."""
    skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    commands = re.findall(r"`python (<this skill's dir>/shards\.py [^`]*)`", skill)
    assert len(commands) == 1, commands
    d = tmp_path / "docs" / "decisions"
    put(d, "2026-Q4.md", Q4)
    argv = commands[0].replace("<this skill's dir>/shards.py", "").split()
    assert argv == ["docs/decisions"]

    result = subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), *argv],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=tmp_path,
    )

    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 5
