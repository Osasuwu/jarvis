"""Tests for the shared config/repos.conf parser (scripts/repos_conf.py).

Two entry points, deliberately different strictness:
- ``parse_repos_conf`` — legacy, permissive, name-only. Existing consumers
  (status_gather.py, morning_gather.py) depend on this never raising and
  never validating trailing tokens (#1059 behavior, must not regress).
- ``parse_repos_conf_entries`` — new structured parser with per-token
  validation, for consumers that need repos.conf metadata (weekly-release
  skill).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import repos_conf
from scripts.repos_conf import find_repos_conf, parse_repos_conf, parse_repos_conf_entries


def test_parse_repos_conf_bare_lines():
    raw = "Osasuwu/jarvis\nacme/widgets\n"
    assert parse_repos_conf(raw) == ["Osasuwu/jarvis", "acme/widgets"]


def test_parse_repos_conf_ignores_project_token():
    raw = "Osasuwu/jarvis project=3\nacme/widgets project=1\n"
    assert parse_repos_conf(raw) == ["Osasuwu/jarvis", "acme/widgets"]


def test_parse_repos_conf_ignores_unknown_trailing_token():
    # Trailing tokens are discarded regardless of recognition — including
    # unknown ones (#1059, exercised historically as `inactive=true`).
    raw = "acme/widgets project=1 inactive=true\n"
    assert parse_repos_conf(raw) == ["acme/widgets"]


def test_parse_repos_conf_skips_comments_and_blanks():
    raw = "# comment\n\nOsasuwu/jarvis\n"
    assert parse_repos_conf(raw) == ["Osasuwu/jarvis"]


def test_parse_repos_conf_never_raises_on_malformed_known_key_value():
    # The legacy function must stay pure/permissive — validation lives only
    # in parse_repos_conf_entries. A malformed known-key value must not
    # break the name-only consumers.
    raw = "Osasuwu/jarvis project=notanumber releases=weeekly\n"
    assert parse_repos_conf(raw) == ["Osasuwu/jarvis"]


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
