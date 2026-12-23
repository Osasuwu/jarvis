"""scripts/operator_conf.py: the one place that says which repo holds the operator's repos.conf."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import operator_conf  # noqa: E402


def write(tmp_path, text):
    path = tmp_path / "operator.json"
    path.write_text(text, encoding="utf-8")
    return path


def test_no_file_means_no_config_repo(tmp_path):
    assert operator_conf.config_repo(tmp_path / "operator.json") is None


def test_the_named_repo_is_read(tmp_path):
    assert (
        operator_conf.config_repo(write(tmp_path, '{"config_repo": "octo-org/conf"}'))
        == "octo-org/conf"
    )


@pytest.mark.parametrize(
    "text", ["{", "[]", "{}", '{"config_repo": 1}', '{"config_repo": "no-owner"}']
)
def test_a_broken_file_is_an_error_not_an_absent_one(tmp_path, text):
    with pytest.raises(operator_conf.ConfError):
        operator_conf.config_repo(write(tmp_path, text))


def test_the_users_own_file_wins_over_the_plugins(tmp_path, monkeypatch):
    monkeypatch.setattr(operator_conf.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        operator_conf, "PLUGIN_FILE", write(tmp_path, '{"config_repo": "octo-org/plugin"}')
    )
    assert operator_conf.config_repo() == "octo-org/plugin"
    (tmp_path / ".claude").mkdir()
    write(tmp_path / ".claude", '{"config_repo": "octo-org/own"}')
    assert operator_conf.config_repo() == "octo-org/own"


def test_no_file_exits_3_and_prints_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(operator_conf, "operator_file", lambda: tmp_path / "operator.json")
    assert operator_conf.main(["repos-conf"]) == 3
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(("code", "expected"), [(0, 0), (1, 1)])
def test_repos_conf_asks_the_named_repo_and_a_refused_read_fails(
    tmp_path, monkeypatch, capsys, code, expected
):
    path = write(tmp_path, '{"config_repo": "octo-org/conf"}')
    monkeypatch.setattr(operator_conf, "operator_file", lambda: path)
    asked = []

    def fake(cmd, **_):
        asked.append(cmd[2])
        return subprocess.CompletedProcess(cmd, code, b"octo-org/site\n", b"HTTP 404")

    monkeypatch.setattr(operator_conf.subprocess, "run", fake)
    assert operator_conf.main(["repos-conf"]) == expected
    assert asked == ["repos/octo-org/conf/contents/config/repos.conf"]
    assert capsys.readouterr().out == ("octo-org/site\n" if code == 0 else "")
