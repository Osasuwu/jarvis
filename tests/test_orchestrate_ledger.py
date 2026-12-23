"""ledger.py puts a fact in the section §8 reads it from, or leaves the ledger untouched.

Every test runs the script as the skill does, on a copy of the real LEDGER.md template: a template
change that breaks the helper goes red here, not in the middle of a run.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1] / "skills" / "orchestrate"
SCRIPT = SKILL / "ledger.py"
STAMP = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
ISSUE = "Osasuwu/jarvis#2155"


def ledger(*args: str, path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), str(path), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def section(path: Path, name: str) -> str:
    text = path.read_text(encoding="utf-8")
    start = re.search(rf"^## {name}.*$", text, re.M)
    end = re.compile(r"^## ", re.M).search(text, start.end())
    return text[start.end() : end.start() if end else len(text)]


def dispatch_rows(path: Path) -> list[str]:
    return [x for x in section(path, "Dispatch").splitlines() if x.startswith("|")][2:]


@pytest.fixture
def path(tmp_path: Path) -> Path:
    p = tmp_path / "LEDGER.md"
    p.write_bytes((SKILL / "LEDGER.md").read_bytes())
    return p


@pytest.fixture
def with_row(path: Path) -> Path:
    r = ledger("row", ISSUE, "--new", "Slug=svc-weekly", "State=dispatched", path=path)
    assert r.returncode == 0, r.stderr
    return path


def test_event_lands_in_events_not_below_handoff(path: Path) -> None:
    assert ledger("event", "kickoff", path=path).returncode == 0
    body = section(path, "Events")
    assert re.search(rf"^- {STAMP} — kickoff$", body, re.M)
    assert "<what happened" not in body
    assert "kickoff" not in section(path, "HANDOFF")


def test_events_keep_their_order(path: Path) -> None:
    ledger("event", "first", path=path)
    ledger("event", "second", path=path)
    body = section(path, "Events")
    assert body.index("first") < body.index("second")


def test_paragraphs_in_the_section_stay_apart(path: Path) -> None:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    path.write_bytes(raw.replace(b"## Events\n", b"## Events\n\none\n\ntwo\n"))
    assert ledger("event", "x", path=path).returncode == 0
    assert "one\n\ntwo" in section(path, "Events")


def test_decision_lands_in_decisions(path: Path) -> None:
    assert ledger("decision", "#1 — took A · rejected: B (slow)", path=path).returncode == 0
    assert "took A" in section(path, "Decisions")
    assert "took A" not in section(path, "Events")


def test_new_row_sits_in_the_table_above_the_states_note(with_row: Path) -> None:
    rows = dispatch_rows(with_row)
    assert len(rows) == 1
    assert rows[0].startswith(f"| {ISSUE} | svc-weekly |")
    body = section(with_row, "Dispatch")
    assert body.index(ISSUE) < body.index("Source: `named`")


def test_row_rewrites_only_the_named_cells(with_row: Path) -> None:
    assert ledger("row", ISSUE, "State=merged", "PR=jarvis#7 @abc", path=with_row).returncode == 0
    row = dispatch_rows(with_row)[0]
    assert "dispatched" not in row
    assert "| merged |" in row
    assert "| jarvis#7 @abc |" in row
    assert "| svc-weekly |" in row


def test_verified_stamps_its_column_and_no_other(with_row: Path) -> None:
    ledger("row", ISSUE, "--verified", path=with_row)
    assert re.search(rf"\| {STAMP} \|$", dispatch_rows(with_row)[0])


def test_pipe_in_a_value_stays_in_its_cell(with_row: Path) -> None:
    ledger("row", ISSUE, "State=held: a|b", path=with_row)
    assert ledger("row", ISSUE, "--verified", path=with_row).returncode == 0
    assert re.search(rf"\| held: a\\\|b \| {STAMP} \|$", dispatch_rows(with_row)[0])


@pytest.mark.parametrize("bare", ["2155", "#2155"])
def test_bare_number_names_the_one_row_it_ends(with_row: Path, bare: str) -> None:
    r = ledger("row", bare, "State=merged", path=with_row)
    assert r.returncode == 0, r.stderr
    assert dispatch_rows(with_row) == [f"| {ISSUE} | svc-weekly |  |  |  |  |  |  |  | merged |  |"]


@pytest.mark.parametrize(
    ("args", "why"),
    [
        (("row", "#9999", "State=merged"), "no row for #9999"),
        (("row", "155", "State=merged"), "no row for 155"),
        (("row", "2155", "--new", "State=x"), "a new row needs owner/repo#N"),
        (("row", ISSUE, "Stat=merged"), "no column"),
        (("row", ISSUE, "State"), "Column=value"),
        (("row", ISSUE, "--new", "State=x"), "already has a row"),
        (("event", "two\nlines"), "one line"),
    ],
)
def test_a_fact_with_no_place_leaves_the_file_as_it_was(
    with_row: Path, args: tuple[str, ...], why: str
) -> None:
    before = with_row.read_bytes()
    r = ledger(*args, path=with_row)
    assert r.returncode == 2
    assert why in r.stderr
    assert with_row.read_bytes() == before


def test_section_replaces_one_body_and_leaves_its_neighbours(path: Path, tmp_path: Path) -> None:
    before_events = section(path, "Events")
    before_handoff = section(path, "HANDOFF")
    new = tmp_path / "queue.md"
    new.write_text("1. **merge #7?** — rec: yes\n2. **close #8?** — rec: no\n", "utf-8")
    r = ledger("section", "Human queue", "--from-file", str(new), path=path)
    assert r.returncode == 0, r.stderr
    assert section(path, "Human queue") == (
        "\n\n1. **merge #7?** — rec: yes\n2. **close #8?** — rec: no\n\n"
    )
    assert section(path, "Events") == before_events
    assert section(path, "HANDOFF") == before_handoff


def test_section_rewrites_the_last_section_to_the_end_of_the_file(
    path: Path, tmp_path: Path
) -> None:
    new = tmp_path / "handoff.md"
    new.write_text("- **In flight:** none\n", "utf-8")
    assert ledger("section", "HANDOFF", "--from-file", str(new), path=path).returncode == 0
    assert path.read_text("utf-8").endswith("## HANDOFF\n\n- **In flight:** none\n")


def test_section_takes_the_ledgers_line_ends_not_the_files(path: Path, tmp_path: Path) -> None:
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    new = tmp_path / "handoff.md"
    new.write_bytes(b"- a\r\n- b\r\n")
    assert ledger("section", "HANDOFF", "--from-file", str(new), path=path).returncode == 0
    raw = path.read_bytes()
    assert raw.endswith(b"## HANDOFF\n\n- a\n- b\n")
    assert b"\r" not in raw


def test_section_drops_a_byte_order_mark(path: Path, tmp_path: Path) -> None:
    new = tmp_path / "handoff.md"
    new.write_bytes("﻿- a\n".encode("utf-8"))
    assert ledger("section", "HANDOFF", "--from-file", str(new), path=path).returncode == 0
    assert path.read_text("utf-8").endswith("## HANDOFF\n\n- a\n")


@pytest.mark.parametrize(
    ("body", "why"),
    [
        (b"## HANDOFF\n- x\n", "a '## ' line"),
        ("﻿## HANDOFF\n- x\n".encode("utf-8"), "a '## ' line"),
        (b"\n  \n", "is empty"),
        ("- Слово\n".encode("cp1251"), "not UTF-8"),
    ],
)
def test_section_body_that_cannot_be_placed_leaves_the_file_as_it_was(
    path: Path, tmp_path: Path, body: bytes, why: str
) -> None:
    new = tmp_path / "body.md"
    new.write_bytes(body)
    before = path.read_bytes()
    r = ledger("section", "HANDOFF", "--from-file", str(new), path=path)
    assert r.returncode == 2
    assert why in r.stderr
    assert path.read_bytes() == before


def test_bare_number_two_rows_end_with_is_refused(with_row: Path) -> None:
    other = "octo-org/service#2155"
    assert ledger("row", other, "--new", "Slug=svc2155", path=with_row).returncode == 0
    before = with_row.read_bytes()
    r = ledger("row", "2155", "State=merged", path=with_row)
    assert r.returncode == 2
    assert f"2155 matches 2 rows: ['{ISSUE}', '{other}']" in r.stderr
    assert with_row.read_bytes() == before


def test_run_wrapper_runs_the_marketplace_script_on_the_run_ledger(
    tmp_path: Path,
) -> None:
    """Kickoff copies `ledger` into $RUN; it must reach the marketplace checkout, which a
    plugin update moves forward in place, not a versioned cache dir that stays behind."""
    home = tmp_path / "home"
    current = home / ".claude/plugins/marketplaces/jarvis/skills/orchestrate"
    current.mkdir(parents=True)
    (current / "ledger.py").write_bytes(SCRIPT.read_bytes())
    run = tmp_path / "pm-runs" / "2026-11-10-x"
    run.mkdir(parents=True)
    (run / "LEDGER.md").write_bytes((SKILL / "LEDGER.md").read_bytes())
    wrapper = run / "ledger"
    wrapper.write_bytes((SKILL / "ledger").read_bytes())
    wrapper.chmod(0o755)  # SKILL.md kickoff: cp, then chmod +x
    r = subprocess.run(  # executed as a command, as SKILL.md calls it, so the shebang counts
        ["sh", "-c", '"$0" event kickoff', wrapper.as_posix()],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "HOME": home.as_posix()},
    )
    assert r.returncode == 0, r.stderr
    assert re.search(rf"^- {STAMP} — kickoff$", section(run / "LEDGER.md", "Events"), re.M)


def test_handwritten_ledger_without_the_section_is_refused(tmp_path: Path) -> None:
    p = tmp_path / "LEDGER.md"
    p.write_text("# Ledger\n\n## Mandate\n\nfree text\n", encoding="utf-8")
    r = ledger("event", "x", path=p)
    assert r.returncode == 2
    assert "Events" in r.stderr


def test_crlf_ledger_keeps_its_line_ends(path: Path) -> None:
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert ledger("event", "x", path=path).returncode == 0
    assert "— x" in section(path, "Events")
    assert b"\n" not in path.read_bytes().replace(b"\r\n", b"")
