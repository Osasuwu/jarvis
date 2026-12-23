"""fields.py gives /decision-retro each entry's own `predicts:` and `confidence` (Osasuwu/jarvis#2168).

The retro picks its batch by the predicted date and buckets calibration by confidence. An answer,
`why:` or `counter:` that quotes those words (the journal's own entries do: "Prediction
confidence 0.45", a backticked `predicts: … by <date>`) must not stand in for the entry's fields.
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "decision-retro" / "fields.py"


def load_fields():
    spec = importlib.util.spec_from_file_location("decision_retro_fields", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ENTRY = (
    "- 2026-10-13 — adopt R · why: w · counter: agent, at journaling — none raised"
    " · rejected: S (slow) · predicts: R lands by 2026-11-15 · reversible · confidence 0.7 · session 0a1b2c3d"
)


def test_an_entry_gives_its_own_predicts_date_and_confidence():
    assert load_fields().entries([ENTRY]) == [("2026-10-13", "2026-11-15", 0.7, "adopt R")]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("adopt R", "adopt R, Prediction confidence 0.45 (<0.6, flagged)"),
        ("adopt R", "adopt R, with `predicts: … by <date>` added to the journal format"),
        ("adopt R", "adopt R, with `· predicts: R by 2020-02-01 · confidence 0.2` as its example"),
        ("none raised", "the confidence stays 0.6 → kept"),
        ("S (slow)", 'S ("· predicts: S by 2020-02-01")'),
    ],
    ids=[
        "confidence-in-answer",
        "predicts-in-code-span",
        "field-shaped-pair-in-code-span",
        "confidence-in-counter",
        "field-shaped-predicts-in-rejected",
    ],
)
def test_words_quoted_in_an_earlier_field_change_neither_date_nor_confidence(old, new):
    line = ENTRY.replace(old, new, 1)
    [(day, by, confidence, _clause)] = load_fields().entries([line])
    assert (day, by, confidence) == ("2026-10-13", "2026-11-15", 0.7)


@pytest.mark.parametrize(
    "suffix",
    [
        ' · revisits 2026-09-01 "adopt Q · predicts: none · confidence 0.2": held',
        " · lesson: the old ` · predicts: R by 2027-06-01 · confidence 0.2` stays",
    ],
    ids=["fields-in-revisited-clause", "fields-in-code-span-in-lesson"],
)
def test_fields_quoted_in_a_later_field_change_neither_date_nor_confidence(suffix):
    [(day, by, confidence, _clause)] = load_fields().entries([ENTRY + suffix])
    assert (day, by, confidence) == ("2026-10-13", "2026-11-15", 0.7)


@pytest.mark.parametrize(
    "answer",
    [
        "adopt R, whose predicts: field gains a date by 2020-02-01",
        "adopt R, with `predicts: R by 2020-02-01` added",
        'adopt R, replacing " · predicts: R by 2020-01-01"',
        "adopt R, replacing ` · predicts: R by 2020-01-01`",
    ],
    ids=["prose", "code-span", "field-shaped-in-quotes", "field-shaped-in-code-span"],
)
def test_an_entry_without_its_own_predicts_has_no_date(answer):
    line = ENTRY.replace("adopt R", answer, 1).replace(" · predicts: R lands by 2026-11-15", "")
    [(_day, by, confidence, _clause)] = load_fields().entries([line])
    assert (by, confidence) == (None, 0.7)


def test_a_predicts_none_has_no_date_and_a_missing_confidence_is_none():
    line = ENTRY.replace(
        "R lands by 2026-11-15", "none (nothing to observe by 2026-12-01)"
    ).replace(" · confidence 0.7", "")
    assert load_fields().entries([line]) == [("2026-10-13", None, None, "adopt R")]


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        (
            "- 2026-09-08 — adopt L — why: n; confidence 0.55, flagged",
            ("2026-09-08", None, 0.55, "adopt L"),
        ),
        (
            "- 2026-09-08 — adopt L — why: t — confidence 0.75",
            ("2026-09-08", None, 0.75, "adopt L"),
        ),
        ("- 2026-10-08 — adopt L — why: s", ("2026-10-08", None, None, "adopt L")),
    ],
    ids=["semicolon-confidence", "dash-confidence", "no-confidence"],
)
def test_an_entry_from_before_the_field_format_is_a_subject_with_its_one_confidence(line, expected):
    """Entries written as `— why: … — confidence 0.75` predate the `·` fields: no quoted field can
    be told from an own one there, and none of them quotes a second confidence."""
    assert load_fields().entries([line]) == [expected]


def test_a_field_format_entry_without_its_own_confidence_takes_none_from_its_answer():
    line = ENTRY.replace("adopt R", "adopt R, Prediction confidence 0.45", 1).replace(
        " · confidence 0.7", ""
    )
    [(_day, _by, confidence, _clause)] = load_fields().entries([line])
    assert confidence is None


def test_lines_that_are_not_subjects_are_left_out():
    lines = [
        "- 2026-10-14 — claim — Osasuwu/jarvis#2168 — session 0a1b2c3d",
        "- 2026-10-15 — outcome success — Osasuwu/jarvis#2168 — PR #12 — lesson · why: w · confidence 0.9",
        '- 2026-10-16 — review of 2026-10-13 "adopt R" — process sound · outcome held · deserved',
        "not a journal line · why: w · predicts: X by 2020-01-01 · confidence 0.1",
        ENTRY,
    ]
    assert load_fields().entries(lines) == [("2026-10-13", "2026-11-15", 0.7, "adopt R")]


def test_the_script_prints_one_tab_separated_row_per_entry_across_files(tmp_path):
    archive = tmp_path / "decisions-archive.md"
    journal = tmp_path / "decisions.md"
    archive.write_text(ENTRY.replace("confidence 0.7", "confidence 0.55") + "\n", encoding="utf-8")
    journal.write_text(
        "See decisions-archive.md for older entries.\n"
        + ENTRY.replace("2026-10-13 — adopt R", "2026-10-20 — keep S").replace(
            " · predicts: R lands by 2026-11-15", ""
        )
        + "\n"
        + ENTRY.replace("2026-10-13 — adopt R", "2026-10-21 — drop T").replace(
            " · confidence 0.7", ""
        )
        + "\n",
        encoding="utf-8",
    )
    run = subprocess.run(
        [sys.executable, str(SCRIPT), str(archive), str(journal)],
        capture_output=True,
        encoding="utf-8",
    )
    assert run.returncode == 0, run.stderr
    assert run.stderr == ""
    assert run.stdout == (
        "2026-10-13\t2026-11-15\t0.55\tadopt R\n2026-10-20\t-\t0.7\tkeep S\n2026-10-21\t2026-11-15\t-\tdrop T\n"
    )


def test_a_journal_that_never_rotated_is_read_without_its_archive(tmp_path):
    archive, journal = tmp_path / "decisions-archive.md", tmp_path / "decisions.md"
    journal.write_text(ENTRY + "\n", encoding="utf-8")

    def run(*paths):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *map(str, paths)],
            capture_output=True,
            encoding="utf-8",
        )

    both = run(archive, journal)
    assert (both.returncode, both.stdout) == (0, "2026-10-13\t2026-11-15\t0.7\tadopt R\n")
    assert both.stderr == f"no such file, skipped: {archive}\n"
    assert (run(archive).returncode, run(archive).stdout) == (1, "")
