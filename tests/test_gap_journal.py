"""The gap journal's format check.

A session that works around a missing capability appends one `gap` line to the store's
`memory/gaps.md`. `skills/retro/gaps.py check` tells a malformed entry from a good one, a literal
`$CLAUDE_CODE_SESSION_ID` in place of the id included. The format is the one in `gaps.py`'s docstring,
which a ledger's header repeats. A reader of the ledger skips a malformed line uncounted, so a line
the check passes is one the readers count. `append`'s own field rules are tested in
`test_retro_sweep.py`; here only that `check` applies them to a line already in the file.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GAPS = ROOT / "skills" / "retro" / "gaps.py"
CONFIG_REPO = "octo-org/my-claude-config"


def load():
    spec = importlib.util.spec_from_file_location("retro_gaps_check", GAPS)
    module = importlib.util.module_from_spec(spec)
    sys.modules["retro_gaps_check"] = module
    spec.loader.exec_module(module)
    return module


gp = load()


@pytest.fixture(autouse=True)
def home(tmp_path_factory, monkeypatch) -> Path:
    """A home folder whose operator.json names CONFIG_REPO, whoever runs the tests."""
    folder = tmp_path_factory.mktemp("home")
    (folder / ".claude").mkdir()
    (folder / ".claude" / "operator.json").write_text(
        json.dumps({"config_repo": CONFIG_REPO}), encoding="utf-8"
    )
    monkeypatch.setattr(Path, "home", lambda: folder)
    return folder


GOOD = [
    "- gap · 2026-12-03 · session · 0a1b2c3d · desk · Osasuwu/jarvis · transcript-search · grepped the transcript folder by hand for an earlier session",
    "- gap · 2026-12-04 · sweep · 1b2c3d4e · laptop · - · pdf-tables · copied a table out of a PDF by hand",
    "- proposed · transcript-search · octo-org/my-claude-config#246",
    "- declined · pdf-merge · one use in a year",
    "- built · transcript-search · jarvis:transcripts · a Skill call of jarvis:transcripts · no call in 8 weeks",
]

# Each bad line breaks exactly one rule of the header; the second item is the reason `check` gives.
BAD = [
    (
        "- gap - 2026-12-03 - session - 0a1b2c3d - desk - Osasuwu/jarvis - transcript-search - by hand",
        "kind: not `- <kind> · ` with ` · ` between fields",
    ),
    (
        "- Gap · 2026-12-03 · session · 0a1b2c3d · desk · Osasuwu/jarvis · transcript-search · by hand",
        "kind: not `- <kind> · ` with ` · ` between fields",
    ),
    (
        "- gap · 2026-12-03 · session · 0a1b2c3d · desk · Osasuwu/jarvis · transcript-search",
        "fields: 7, a gap line has 8",
    ),
    (
        "- gap · 2026-12-03 · session ·  · desk · Osasuwu/jarvis · transcript-search · by hand",
        "field 4: empty",
    ),
    (
        "- gap · 2026-13-03 · session · 0a1b2c3d · desk · Osasuwu/jarvis · transcript-search · by hand",
        "date: not YYYY-MM-DD",
    ),
    (
        "- gap · 2026-12-03 · manual · 0a1b2c3d · desk · Osasuwu/jarvis · transcript-search · by hand",
        "source: not session or sweep",
    ),
    (
        "- gap · 2026-12-03 · session · $CLAUDE_CODE_SESSION_ID · desk · Osasuwu/jarvis · transcript-search · by hand",
        "session id: an unexpanded variable or not one word",
    ),
    (
        "- gap · 2026-12-03 · session · ${CLAUDE_CODE_SESSION_ID} · desk · Osasuwu/jarvis · transcript-search · by hand",
        "session id: an unexpanded variable or not one word",
    ),
    (
        "- gap · 2026-12-03 · session · <session id> · desk · Osasuwu/jarvis · transcript-search · by hand",
        "session id: an unexpanded variable or not one word",
    ),
    (
        "- gap · 2026-12-03 · session · 0a1b2c3d · desk laptop · Osasuwu/jarvis · transcript-search · by hand",
        "device: not one word",
    ),
    # append's rules, reached through check: a quote in the sentence, a bad key, a bad project.
    (
        "- gap · 2026-12-03 · session · 0a1b2c3d · desk · Osasuwu/jarvis · transcript-search · ran `rg` by hand",
        "sentence: quote",
    ),
    (
        "- gap · 2026-12-03 · session · 0a1b2c3d · desk · Osasuwu/jarvis · Transcript-search · by hand",
        "key: not lowercase words joined by -",
    ),
    (
        "- gap · 2026-12-03 · session · 0a1b2c3d · desk · jarvis · transcript-search · by hand",
        "project: not owner/repo or -",
    ),
    ("- declined · Pdf-merge · one use in a year", "key: not lowercase words joined by -"),
    ("- proposed · transcript-search · #246", "issue: not octo-org/my-claude-config#N"),
    (
        "- built · transcript-search · transcripts · a Skill call · no call in 8 weeks",
        "skill: not jarvis:<name>",
    ),
]


def header() -> str:
    """A ledger's text above its entries, started as `gaps.py`'s docstring says."""
    template = gp.__doc__[gp.__doc__.index("    - gap · ") :]
    return (
        "# Gap ledger\n\nAn entry is one line, one of these:\n\n"
        + template.rstrip("\n")
        + "\n\n- `gap`: one workaround.\n"
    )


def test_the_header_the_docstring_gives_holds_no_entry_and_names_every_kind():
    assert gp.check_ledger(header()) == (0, [])
    templates = [
        line.strip()[2:].split(gp.SEP)
        for line in header().splitlines()
        if line.startswith("    - ")
    ]
    assert {fields[0]: len(fields) for fields in templates} == gp.FIELDS


def test_good_entries_under_the_header_pass():
    """The header's bullets and indented templates are not entries; each good kind passes."""
    good, bad = gp.check_ledger(header() + "\n".join(GOOD) + "\n")
    assert bad == []
    assert good == len(GOOD)


@pytest.mark.parametrize(
    "line, reason", BAD, ids=[f"{i}-{r.split(':')[0]}" for i, (_, r) in enumerate(BAD)]
)
def test_a_malformed_entry_is_named_with_its_line_and_reason(line, reason):
    text = header() + GOOD[0] + "\n" + line + "\n"
    good, bad = gp.check_ledger(text)
    assert bad == [(len(text.splitlines()), reason)]
    assert good == 1


def store(tmp_path: Path, body: str) -> Path:
    (tmp_path / "memory").mkdir()
    (tmp_path / "memory" / "gaps.md").write_text(
        "# Gap ledger\n\n" + body, encoding="utf-8", newline="\n"
    )
    return tmp_path


def test_check_command_prints_each_malformed_line_and_exits_2(tmp_path, capsys):
    s = store(tmp_path, GOOD[0] + "\n" + BAD[6][0] + "\n")
    assert gp.main(["check", "--store", str(s)]) == 2
    assert capsys.readouterr().out.splitlines() == [
        f"malformed\t4\t{BAD[6][1]}",
        f"ledger\tchecked\t{s / 'memory' / 'gaps.md'}\t1 entries\t1 malformed",
    ]


def test_check_command_on_a_clean_ledger_exits_0(tmp_path, capsys):
    s = store(tmp_path, GOOD[0] + "\n")
    assert gp.main(["check", "--store", str(s)]) == 0
    assert capsys.readouterr().out.splitlines() == [
        f"ledger\tchecked\t{s / 'memory' / 'gaps.md'}\t1 entries\t0 malformed"
    ]


def test_check_command_on_an_absent_ledger_exits_3(tmp_path, capsys):
    assert gp.main(["check", "--store", str(tmp_path)]) == 3
    assert capsys.readouterr().out.splitlines() == [
        f"ledger\tabsent\t{tmp_path / 'memory' / 'gaps.md'}"
    ]


# --- the issue a `proposed` line names -----------------------------------------------------------


def test_with_no_config_repo_named_a_proposal_may_sit_in_any_repo(home, tmp_path, monkeypatch):
    # A plugin folder with no config/operator.json, as a stranger installs it.
    conf = tmp_path / "plugin" / "scripts" / "operator_conf.py"
    conf.parent.mkdir(parents=True)
    conf.write_bytes(gp.OPERATOR_CONF.read_bytes())
    monkeypatch.setattr(gp, "OPERATOR_CONF", conf)
    (home / ".claude" / "operator.json").unlink()
    assert gp.check_entry("- proposed · transcript-search · octo-org/service#12") is None
    assert gp.check_entry("- proposed · transcript-search · #12") == "issue: not OWNER/REPO#N"


def test_an_unreadable_config_is_named_and_never_read_as_none(home):
    (home / ".claude" / "operator.json").write_text("{", encoding="utf-8")
    reason = gp.check_entry("- proposed · transcript-search · octo-org/service#12")
    assert reason.startswith("issue: the config repo cannot be read: ")
    assert gp.check_entry(GOOD[0]) is None
