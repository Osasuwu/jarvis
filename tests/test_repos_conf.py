"""Tests for the shared config/repos.conf parser (scripts/repos_conf.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import repos_conf
from scripts.repos_conf import find_repos_conf, parse_repos_conf_entries


def test_parse_repos_conf_entries_skips_comments_and_blanks():
    entries = parse_repos_conf_entries("# comment\n\nOsasuwu/jarvis\n  # indented\nacme/widgets\n")
    assert [e.name for e in entries] == ["Osasuwu/jarvis", "acme/widgets"]


def test_parse_repos_conf_entries_parses_known_tokens():
    raw = "Osasuwu/jarvis project=3 releases=weekly lang=ru,en\n"
    entries = parse_repos_conf_entries(raw)
    assert len(entries) == 1
    assert entries[0].name == "Osasuwu/jarvis"
    assert entries[0].tokens == {"project": "3", "releases": "weekly", "lang": "ru,en"}


def test_parse_repos_conf_entries_bare_line_has_empty_tokens():
    entries = parse_repos_conf_entries("Osasuwu/jarvis\n")
    assert entries[0].tokens == {}


def test_parse_repos_conf_entries_unknown_key_warns_not_raises(capsys):
    entries = parse_repos_conf_entries("acme/widgets inactive=true\n")
    assert entries[0].name == "acme/widgets"
    assert entries[0].tokens == {"inactive": "true"}
    captured = capsys.readouterr()
    assert "unknown" in captured.err.lower()


def test_parse_repos_conf_entries_bad_value_of_known_key_raises():
    with pytest.raises(ValueError, match="releases"):
        parse_repos_conf_entries("acme/widgets releases=weeekly\n")


def test_parse_repos_conf_entries_bad_project_value_raises():
    with pytest.raises(ValueError, match="project"):
        parse_repos_conf_entries("Osasuwu/jarvis project=notanumber\n")


def test_parse_repos_conf_entries_class_special_parsed():
    entries = parse_repos_conf_entries("acme/widgets class=special\n")
    assert entries[0].tokens == {"class": "special"}


def test_parse_repos_conf_entries_bad_class_value_raises():
    with pytest.raises(ValueError, match="class"):
        parse_repos_conf_entries("acme/widgets class=owned\n")


def test_parse_repos_conf_entries_lang_requires_nonempty_tokens():
    with pytest.raises(ValueError, match="lang"):
        parse_repos_conf_entries("Osasuwu/jarvis lang=ru,,en\n")


CONFIG = Path(__file__).resolve().parents[1] / "config"


@pytest.mark.parametrize("path", sorted(CONFIG.glob("repos.conf*")), ids=lambda p: p.name)
def test_parse_repos_conf_entries_shipped_lists_have_no_warnings(capsys, path):
    # #2269: a shipped list or example uses only keys the parser knows,
    # so a weekly-release run parses it without a forward-compat warning.
    # Before the fix one line's `experiments=` key warned on every run.
    entries = parse_repos_conf_entries(path.read_text(encoding="utf-8"))
    assert entries
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "value",
    ["", "experiments/,,reports/", "experiments/,"],
    ids=["empty", "empty-middle-prefix", "trailing-comma"],
)
def test_parse_repos_conf_entries_experiments_rejects_empty_prefix(value):
    # #2269: an empty prefix in `experiments=` is rejected like `lang=ru,,en`,
    # not kept unvalidated.
    with pytest.raises(ValueError, match="for key 'experiments'"):
        parse_repos_conf_entries(f"acme/widgets experiments={value}\n")


def test_the_example_documents_every_key_the_parser_knows():
    example = (CONFIG / "repos.conf.example").read_text(encoding="utf-8")
    assert [k for k in repos_conf._KNOWN_KEYS if f"#   {k}=" not in example] == []


@pytest.mark.parametrize("value", ["0.1", "next", "v1.2.3-rc1"])
def test_first_takes_a_release_version_only(value):
    assert parse_repos_conf_entries("o/r first=v0.1.0\n")[0].tokens == {"first": "v0.1.0"}
    with pytest.raises(ValueError, match="for key 'first'"):
        parse_repos_conf_entries(f"o/r first={value}\n")


def test_the_list_beside_the_code_wins_and_the_operators_folder_is_the_fallback(
    tmp_path, monkeypatch
):
    plugin, home = tmp_path / "plugin", tmp_path / "home"
    (plugin / "config").mkdir(parents=True)
    monkeypatch.setattr(repos_conf, "REPO_ROOT", plugin)
    assert find_repos_conf(home) == home / "config" / "repos.conf"
    (plugin / "config" / "repos.conf").write_text("o/r\n", encoding="utf-8")
    assert find_repos_conf(home) == plugin / "config" / "repos.conf"
