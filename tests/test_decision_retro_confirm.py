"""confirm.py: /decision-retro's confirmation pass over `proposed` repo decisions.

The repo journal's rule (its own `docs/decisions/README.md`): a
person's confirmation cell is filled only by that person, and through their agent only as a
verbatim quote with a date and a source. The script lists the files waiting on the running user,
fills only that user's cell, and moves a file to `confirmed` only when every participant's cell is
filled. Each test builds a throwaway `docs/decisions/` and runs the real script on it.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "decision-retro" / "confirm.py"

CELL = "«Yes, all» — ответ octo-lead на «Confirm all 2, except any you name?», чат с агентом 2026-09-10"


def decision(
    day: str,
    slug: str,
    participants: list[str],
    status: str = "proposed",
    cells: dict[str, str] | None = None,
    objections: str = "нет",
) -> str:
    cells = cells or {}
    header = "| # | Находка критика | Диспозиция | " + " | ".join(participants) + " |"
    rule = "|---|---|---|" + "---|" * len(participants)
    critic = "| 1 | finding | принято | " + " | ".join("" for _ in participants) + " |"
    whole = (
        "| — | **Решение целиком** | | " + " | ".join(cells.get(p, "") for p in participants) + " |"
    )
    return (
        f"---\ndate: {day}\nslug: {slug}\nreversibility: reversible\nconfidence: 0.8\n"
        f"participants: [{', '.join(participants)}]\ndecided_by: [{participants[0]}]\n"
        f"status: {status}\nsupersedes: []\norigin: grill\n---\n\n"
        f"## Ответ\n\nAnswer of {slug}.\n\n## Почему\n\nbecause\n\n## Альтернативы\n\n- x — отказ: y\n\n"
        f"## Возражения\n\n{objections}\n\n## Критики и подтверждения\n\n"
        f"{header}\n{rule}\n{critic}\n{whole}\n"
    )


def put(root: Path, day: str, slug: str, text: str) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{day}-{slug}.md"
    path.write_bytes(text.encode("utf-8"))
    return path


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_list_shows_files_waiting_on_the_login_oldest_first(tmp_path):
    d = tmp_path / "decisions"
    put(d, "2026-10-05", "newer", decision("2026-10-05", "newer", ["octo-lead"]))
    put(d, "2026-08-20", "older", decision("2026-08-20", "older", ["octo-lead", "octo-dev"]))
    put(
        d,
        "2026-09-01",
        "already-mine",
        decision(
            "2026-09-01", "already-mine", ["octo-lead", "octo-dev"], cells={"octo-lead": CELL}
        ),
    )
    put(d, "2026-09-02", "teammate-only", decision("2026-09-02", "teammate-only", ["octo-dev"]))
    put(
        d,
        "2026-09-03",
        "locked",
        decision("2026-09-03", "locked", ["octo-lead"], status="confirmed"),
    )
    put(
        d,
        "2026-09-04",
        "blocked-one",
        decision("2026-09-04", "blocked-one", ["octo-lead"], status="blocked"),
    )
    put(
        d,
        "2026-12-23",
        "by-the-agent",
        decision("2026-12-23", "by-the-agent", ["octo-lead"], status="accepted"),
    )
    (d / "README.md").write_text(
        decision("2026-09-29", "example-decision", ["octo-lead"]), encoding="utf-8"
    )

    result = run("list", str(d), "--login", "octo-lead")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        "2026-08-20\tolder\tAnswer of older.",
        "2026-10-05\tnewer\tAnswer of newer.",
        "-- 2 of 2 awaiting octo-lead",
    ]


def test_list_leaves_quarter_shards_to_shards_py(tmp_path):
    """jarvis keeps `<year>-Q<n>.md` shards beside any per-decision files."""
    d = tmp_path / "decisions"
    put(d, "2026-08-20", "older", decision("2026-08-20", "older", ["octo-lead"]))
    (d / "2026-Q4.md").write_text(
        "# Decision journal — 2026-Q4\n\n## 2026-11-30 — x\n", encoding="utf-8"
    )

    result = run("list", str(d), "--login", "octo-lead")

    assert result.stderr == ""
    assert result.stdout.splitlines() == [
        "2026-08-20\tolder\tAnswer of older.",
        "-- 1 of 1 awaiting octo-lead",
    ]


def test_list_stops_at_the_batch_cap_and_counts_the_rest(tmp_path):
    d = tmp_path / "decisions"
    for n in range(30):
        day = f"2026-08-{n + 1:02d}"
        put(d, day, f"d{n:02d}", decision(day, f"d{n:02d}", ["octo-lead"]))

    rows = run("list", str(d), "--login", "octo-lead").stdout.splitlines()

    assert len(rows) == 26
    assert rows[0].startswith("2026-08-01\td00\t")
    assert rows[24].startswith("2026-08-25\td24\t")
    assert rows[25] == "-- 25 of 30 awaiting octo-lead"


def test_list_skips_a_file_whose_row_has_no_cell_for_the_login(tmp_path):
    d = tmp_path / "decisions"
    put(d, "2026-08-20", "good", decision("2026-08-20", "good", ["octo-lead"]))
    short = put(
        d,
        "2026-08-21",
        "short",
        decision("2026-08-21", "short", ["octo-lead"]).replace(
            "| — | **Решение целиком** | |  |", "| — | **Решение целиком** | |"
        ),
    )

    result = run("list", str(d), "--login", "octo-lead")

    assert result.stdout.splitlines() == [
        "2026-08-20\tgood\tAnswer of good.",
        "-- 1 of 1 awaiting octo-lead",
    ]
    assert result.stderr.splitlines() == [f"skip {short}: row too short for the octo-lead column"]


def test_list_names_a_file_it_cannot_place_instead_of_counting_it_out(tmp_path):
    d = tmp_path / "decisions"
    put(d, "2026-08-20", "good", decision("2026-08-20", "good", ["octo-lead"]))
    nobody = put(
        d,
        "2026-08-21",
        "nobody",
        decision("2026-08-21", "nobody", ["octo-lead"]).replace("participants: [octo-lead]\n", ""),
    )
    typo = put(
        d, "2026-08-22", "typo", decision("2026-08-22", "typo", ["octo-lead"], status="propsed")
    )
    bare = put(
        d,
        "2026-08-23",
        "bare",
        decision("2026-08-23", "bare", ["octo-lead"]).replace("status: proposed\n", ""),
    )
    put(
        d,
        "2026-08-24",
        "own-word",
        decision("2026-08-24", "own-word", ["octo-lead"], status="superseded"),
    )

    result = run("list", str(d), "--login", "octo-lead")

    assert result.stdout.splitlines() == [
        "2026-08-20\tgood\tAnswer of good.",
        "-- 1 of 1 awaiting octo-lead",
    ]
    assert result.stderr.splitlines() == [
        f"skip {nobody}: no participants",
        f"skip {typo}: unknown status 'propsed', is it 'proposed'?",
        f"skip {bare}: no status",
    ]


def test_a_login_matches_in_any_case(tmp_path):
    d = tmp_path / "decisions"
    path = put(d, "2026-08-20", "mixed", decision("2026-08-20", "mixed", ["Octo-Lead"]))

    assert run("list", str(d), "--login", "octo-lead").stdout.splitlines() == [
        "2026-08-20\tmixed\tAnswer of mixed.",
        "-- 1 of 1 awaiting octo-lead",
    ]

    result = run("confirm", "--login", "octo-lead", "--cell", CELL, str(path))
    assert result.returncode == 0, result.stderr
    assert path.read_text(encoding="utf-8") == decision(
        "2026-08-20", "mixed", ["Octo-Lead"], status="confirmed", cells={"Octo-Lead": CELL}
    )


def test_list_of_a_directory_that_does_not_exist_is_not_an_empty_backlog(tmp_path):
    missing = tmp_path / "docs" / "decisions"
    result = run("list", str(missing), "--login", "octo-lead")
    assert (result.returncode, result.stdout, result.stderr) == (
        1,
        "",
        f"no such directory: {missing}\n",
    )


def test_confirm_fills_only_the_login_cell_and_confirms_once_everyone_has(tmp_path):
    d = tmp_path / "decisions"
    solo = put(d, "2026-08-20", "solo", decision("2026-08-20", "solo", ["octo-lead"]))
    joint = put(
        d, "2026-08-21", "joint", decision("2026-08-21", "joint", ["octo-lead", "octo-dev"])
    )
    done = put(
        d,
        "2026-08-22",
        "done",
        decision("2026-08-22", "done", ["octo-lead", "octo-dev"], cells={"octo-dev": "link"}),
    )

    result = run(
        "confirm", "--login", "octo-lead", "--cell", CELL, str(solo), str(joint), str(done)
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"{solo}\tconfirmed",
        f"{joint}\tproposed",
        f"{done}\tconfirmed",
    ]
    assert solo.read_text(encoding="utf-8") == decision(
        "2026-08-20", "solo", ["octo-lead"], status="confirmed", cells={"octo-lead": CELL}
    )
    assert joint.read_text(encoding="utf-8") == decision(
        "2026-08-21", "joint", ["octo-lead", "octo-dev"], cells={"octo-lead": CELL}
    )
    assert done.read_text(encoding="utf-8") == decision(
        "2026-08-22",
        "done",
        ["octo-lead", "octo-dev"],
        status="confirmed",
        cells={"octo-lead": CELL, "octo-dev": "link"},
    )


def test_confirm_keeps_crlf_and_escapes_a_pipe_in_the_quote(tmp_path):
    d = tmp_path / "decisions"
    path = put(
        d, "2026-08-20", "crlf", decision("2026-08-20", "crlf", ["octo-lead"]).replace("\n", "\r\n")
    )
    cell = "«yes | all» — ответ octo-lead, чат с агентом 2026-09-10"

    assert run("confirm", "--login", "octo-lead", "--cell", cell, str(path)).returncode == 0

    expected = decision(
        "2026-08-20",
        "crlf",
        ["octo-lead"],
        status="confirmed",
        cells={"octo-lead": "«yes \\| all» — ответ octo-lead, чат с агентом 2026-09-10"},
    ).replace("\n", "\r\n")
    assert path.read_bytes() == expected.encode("utf-8")


def test_confirm_writes_the_whole_decision_row_of_the_confirmation_table(tmp_path):
    d = tmp_path / "decisions"
    text = decision("2026-08-20", "decoys", ["octo-lead"])
    decoys = text.replace(
        "## Почему\n\nbecause\n",
        "## Почему\n\n| # | note | octo-lead |\n|---|---|---|\n| 1 | x | |\n",
    ).replace("| 1 | finding |", "| 1 | Решение целиком спорно |")
    path = put(d, "2026-08-20", "decoys", decoys)

    assert run("confirm", "--login", "octo-lead", "--cell", CELL, str(path)).returncode == 0

    expected = (
        decision(
            "2026-08-20", "decoys", ["octo-lead"], status="confirmed", cells={"octo-lead": CELL}
        )
        .replace(
            "## Почему\n\nbecause\n",
            "## Почему\n\n| # | note | octo-lead |\n|---|---|---|\n| 1 | x | |\n",
        )
        .replace("| 1 | finding |", "| 1 | Решение целиком спорно |")
    )
    assert path.read_text(encoding="utf-8") == expected


def test_confirm_writes_nothing_when_a_later_file_has_no_room_for_the_cell(tmp_path):
    d = tmp_path / "decisions"
    good = put(d, "2026-08-20", "good", decision("2026-08-20", "good", ["octo-lead"]))
    short = put(
        d,
        "2026-08-21",
        "short",
        decision("2026-08-21", "short", ["octo-lead"]).replace(
            "| — | **Решение целиком** | |  |", "| — | **Решение целиком** | |"
        ),
    )
    assert "| — | **Решение целиком** | |\n" in short.read_text(encoding="utf-8")
    before = good.read_bytes(), short.read_bytes()

    result = run("confirm", "--login", "octo-lead", "--cell", CELL, str(good), str(short))

    assert result.returncode == 1
    assert f"{short}: row too short for the octo-lead column" in result.stderr
    assert (good.read_bytes(), short.read_bytes()) == before


@pytest.mark.parametrize(
    "cell",
    [
        "octo-ann согласилась в чате 2026-09-10",
        "octo-ann согласна — ответ на «Confirm all?», 2026-09-10",
    ],
    ids=["no-quote", "paraphrase-with-quoted-question"],
)
def test_confirm_refuses_a_cell_without_a_verbatim_quote_and_writes_nothing(tmp_path, cell):
    d = tmp_path / "decisions"
    first = put(d, "2026-08-20", "first", decision("2026-08-20", "first", ["octo-lead"]))
    before = first.read_bytes()

    result = run("confirm", "--login", "octo-lead", "--cell", cell, str(first))

    assert result.returncode == 2
    assert "verbatim quote" in result.stderr
    assert first.read_bytes() == before


def test_confirm_refuses_a_cell_without_a_date_and_writes_nothing(tmp_path):
    d = tmp_path / "decisions"
    first = put(d, "2026-08-20", "first", decision("2026-08-20", "first", ["octo-lead"]))
    before = first.read_bytes()

    result = run(
        "confirm",
        "--login",
        "octo-lead",
        "--cell",
        "«Yes, all» — ответ octo-lead в чате",
        str(first),
    )

    assert result.returncode == 2
    assert "date" in result.stderr
    assert first.read_bytes() == before


def test_confirm_refuses_the_whole_batch_when_one_cell_is_already_filled(tmp_path):
    d = tmp_path / "decisions"
    fresh = put(d, "2026-08-20", "fresh", decision("2026-08-20", "fresh", ["octo-lead"]))
    filled = put(
        d,
        "2026-08-21",
        "filled",
        decision("2026-08-21", "filled", ["octo-lead", "octo-dev"], cells={"octo-lead": "old"}),
    )
    before = fresh.read_bytes(), filled.read_bytes()

    result = run("confirm", "--login", "octo-lead", "--cell", CELL, str(fresh), str(filled))

    assert result.returncode == 1
    assert f"{filled}: octo-lead cell already filled" in result.stderr
    assert (fresh.read_bytes(), filled.read_bytes()) == before


def test_dispute_adds_the_objection_and_leaves_every_cell(tmp_path):
    d = tmp_path / "decisions"
    path = put(
        d, "2026-08-20", "argued", decision("2026-08-20", "argued", ["octo-lead", "octo-dev"])
    )

    result = run("dispute", "--login", "octo-lead", "--point", "кэш вредит", str(path))

    assert result.returncode == 0, result.stderr
    assert path.read_text(encoding="utf-8") == decision(
        "2026-08-20",
        "argued",
        ["octo-lead", "octo-dev"],
        status="disputed",
        objections="возражение: octo-lead — кэш вредит",
    )


def test_dispute_appends_after_an_existing_objection(tmp_path):
    d = tmp_path / "decisions"
    path = put(
        d,
        "2026-08-20",
        "argued",
        decision(
            "2026-08-20",
            "argued",
            ["octo-lead", "octo-dev"],
            objections="возражение: octo-dev — дорого",
        ),
    )

    assert run("dispute", "--login", "octo-lead", "--point", "рано", str(path)).returncode == 0

    assert path.read_text(encoding="utf-8") == decision(
        "2026-08-20",
        "argued",
        ["octo-lead", "octo-dev"],
        status="disputed",
        objections="возражение: octo-dev — дорого\nвозражение: octo-lead — рано",
    )
