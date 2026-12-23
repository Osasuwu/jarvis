"""The adoption count (`skills/experiment/exp_adoption.py`) over an explicit list of repos.

The share of closed `experiment` issues that link a record with a non-timeout verdict, counted over
every listed repo, whoever owns it. The tests call the script's `main` with a fake `gh` (`fake_gh.py`) run through this
interpreter, never GitHub: a `.cmd` launcher on Windows would split the listing's query string at
`&`. The missing-gh case runs the script as a subprocess with an empty PATH.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from exp_repo import EXP_DIR, clean_env

if str(EXP_DIR) not in sys.path:
    sys.path.insert(0, str(EXP_DIR))
import exp_adoption

SCRIPT = EXP_DIR / "exp_adoption.py"
FAKE_GH = Path(__file__).resolve().parent / "fake_gh.py"

JUDGED = "20261201T120000Z-a1b2c3"
TIMED_OUT = "20261202T120000Z-d4e5f6"
OFF_GIT = "20261203T120000Z-0a0b0c"
VIA_PR = "20261204T120000Z-111111"


class Gh:
    """A fake `gh`, called as `<python> fake_gh.py ...`; `calls` is what the script ran."""

    def __init__(self, tmp: Path, scenario: dict):
        self.log = tmp / "gh-calls.jsonl"
        self.state = tmp / "gh-state.json"
        self.state.write_text(json.dumps({**scenario, "log": str(self.log)}), encoding="utf-8")
        self.command = [sys.executable, str(FAKE_GH)]

    @property
    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [
            json.loads(line)["argv"] for line in self.log.read_text(encoding="utf-8").splitlines()
        ]


@pytest.fixture
def adopt(capsys, monkeypatch):
    """Run the count with this fake gh: (exit code, stdout lines, stderr)."""

    def call(gh: Gh, config: Path) -> tuple[int, list[str], str]:
        monkeypatch.setenv("FAKE_GH_STATE", str(gh.state))
        code = exp_adoption.main(["--config", str(config)], gh=gh.command)
        out = capsys.readouterr()
        return code, out.out.splitlines(), out.err

    return call


def write_config(tmp: Path, repos: list[tuple[str, str]]) -> Path:
    path = tmp / "adoption.toml"
    path.write_text(
        "".join(
            f'[[repo]]\nname = "{name}"\nruns_dir = "{runs_dir}"\n\n' for name, runs_dir in repos
        ),
        encoding="utf-8",
    )
    return path


def repo_api(name: str, branch: str = "main") -> dict:
    return {
        f"repos/{name}": json.dumps({"full_name": name, "default_branch": branch, "private": True})
    }


LISTING = "issues?labels=experiment&state=closed&per_page=100"


def labelled(name: str, pages: list[list[dict]]) -> dict:
    """The label and one answer per listing page, `&page=1` on; a page past these fails like a 404."""
    answers = {f"repos/{name}/labels/experiment": json.dumps({"name": "experiment"})}
    for number, page in enumerate(pages, 1):
        answers[f"repos/{name}/{LISTING}&page={number}"] = json.dumps(page)
    return answers


def pulls(first: int, n: int) -> list[dict]:
    """n pull requests, which the listing returns among the issues; they pad a page to its 100 items."""
    return [
        {"number": first + i, "state": "closed", "pull_request": {"url": "x"}} for i in range(n)
    ]


def record_api(name: str, runs_dir: str, run_id: str, record: dict, branch: str = "main") -> dict:
    return {
        f"repos/{name}/contents/{runs_dir}/{run_id}/record.json?ref={branch}": json.dumps(record)
    }


def closed(number: int, reason: str = "completed") -> dict:
    return {"number": number, "state": "closed", "state_reason": reason}


def test_counts_every_owner_and_names_an_unreadable_repo(tmp_path, adopt):
    """Every configured repo is named in the list; one gh cannot read is `unreadable` and the count is partial."""
    config = write_config(
        tmp_path,
        [
            ("octo-org/alpha", "experiments/runs"),
            ("other-org/beta", "experiments/runs"),
            ("octo-org/gone", "x"),
        ],
    )
    gh = Gh(
        tmp_path,
        {
            "api": {
                **repo_api("octo-org/alpha"),
                **labelled("octo-org/alpha", [[closed(1)]]),
                **record_api(
                    "octo-org/alpha",
                    "experiments/runs",
                    JUDGED,
                    {"verdict": {"value": "confirmed"}},
                ),
                **repo_api("other-org/beta", "master"),
                **labelled("other-org/beta", [[closed(9)]]),
                **record_api(
                    "other-org/beta",
                    "experiments/runs",
                    JUDGED,
                    {"verdict": {"value": "rejected"}},
                    "master",
                ),
            },
            "issues": {
                "octo-org/alpha#1": {
                    "body": f"run {JUDGED}",
                    "comments": [],
                    "closedByPullRequestsReferences": [],
                },
                "other-org/beta#9": {
                    "body": "",
                    "comments": [{"body": f"judged: {JUDGED}"}],
                    "closedByPullRequestsReferences": [],
                },
            },
        },
    )
    code, lines, err = adopt(gh, config)
    assert code == 1, (err, lines)
    assert (
        lines[0] == "exp adoption: repos configured: octo-org/alpha, other-org/beta, octo-org/gone"
    )
    assert "octo-org/alpha: counted closed=1 judged=1 unverifiable=0 not_completed=0" in lines
    assert "other-org/beta: counted closed=1 judged=1 unverifiable=0 not_completed=0" in lines
    gone = lines.index("octo-org/gone: unreadable closed=0 judged=0 unverifiable=0 not_completed=0")
    assert "HTTP 404" in lines[gone + 1] and lines[gone + 1].startswith("  octo-org/gone: ")
    assert lines[-1] == (
        "exp adoption: 2/2 closed experiment issues link a judged record"
        " (0 unverifiable, 0 not completed, 2 repos counted, 1 unreadable)"
    )


def test_judged_unjudged_unverifiable_and_not_completed(tmp_path, adopt):
    """Verdict counts, timeout does not; issues not closed as completed and unreadable records sit outside the
    share, PRs drop, and both listing pages are read."""
    name, runs = "octo-org/alpha", "experiments/runs"
    config = write_config(tmp_path, [(name, runs)])
    gh = Gh(
        tmp_path,
        {
            "api": {
                **repo_api(name),
                # a full first page (100 items, 97 of them PRs) and a short second one
                **labelled(
                    name,
                    [
                        [closed(1), closed(2), closed(3, "not_planned"), *pulls(100, 97)],
                        [
                            closed(4),
                            closed(5),
                            *pulls(6, 1),
                            closed(7, "duplicate"),
                            closed(8, None),
                        ],
                    ],
                ),
                **record_api(
                    name, runs, JUDGED, {"verdict": {"value": "confirmed"}, "timeout": None}
                ),
                **record_api(
                    name, runs, TIMED_OUT, {"verdict": None, "timeout": {"reason": "abandoned"}}
                ),
                **record_api(name, runs, VIA_PR, {"verdict": {"value": "inconclusive"}}),
            },
            "issues": {
                f"{name}#1": {
                    "body": f"answer in {JUDGED}",
                    "comments": [],
                    "closedByPullRequestsReferences": [],
                },
                f"{name}#2": {
                    "body": "",
                    "comments": [{"body": f"ran {TIMED_OUT}"}],
                    "closedByPullRequestsReferences": [],
                },
                f"{name}#4": {
                    "body": f"see {OFF_GIT}",
                    "comments": [],
                    "closedByPullRequestsReferences": [],
                },
                f"{name}#5": {
                    "body": "no id here",
                    "comments": [],
                    "closedByPullRequestsReferences": [
                        {
                            "number": 50,
                            "repository": {"name": "alpha", "owner": {"login": "octo-org"}},
                        }
                    ],
                },
            },
            "prs": {"50": {"body": f"Closes #5; verdict from {VIA_PR}"}},
        },
    )
    code, lines, err = adopt(gh, config)
    assert code == 0, (err, lines)
    assert lines == [
        "exp adoption: repos configured: octo-org/alpha",
        "octo-org/alpha: counted closed=7 judged=2 unverifiable=1 not_completed=3",
        f"  octo-org/alpha#2: unjudged: run {TIMED_OUT} has a timeout only (a status, not a verdict)",
        "  octo-org/alpha#3: closed as not_planned",
        (
            f"  octo-org/alpha#4: unverifiable: run {OFF_GIT}: no record at {runs}/{OFF_GIT}/record.json on main"
            " (HTTP 404)"
        ),
        "  octo-org/alpha#7: closed as duplicate",
        "  octo-org/alpha#8: closed with no state_reason",
        (
            "exp adoption: 2/3 closed experiment issues link a judged record"
            " (1 unverifiable, 3 not completed, 1 repos counted, 0 unreadable)"
        ),
    ]
    viewed = {call[2] for call in gh.calls if call[:2] == ["issue", "view"]}
    assert viewed == {"1", "2", "4", "5"}, (
        "the PRs and the issues not closed as completed (#3, #7, #8) are not read"
    )
    listing = [
        call for call in gh.calls if call[:1] == ["api"] and any("issues?" in arg for arg in call)
    ]
    assert listing == [
        ["api", f"repos/{name}/{LISTING}&page=1"],
        ["api", f"repos/{name}/{LISTING}&page=2"],
    ]


def test_a_missing_record_beside_a_read_one_without_a_verdict_is_unjudged(tmp_path, adopt):
    """One named record not on the branch does not hide another that was read and has no verdict."""
    name, runs = "octo-org/alpha", "experiments/runs"
    config = write_config(tmp_path, [(name, runs)])
    gh = Gh(
        tmp_path,
        {
            "api": {
                **repo_api(name),
                **labelled(name, [[closed(1), closed(2)]]),
                **record_api(name, runs, TIMED_OUT, {"verdict": None, "timeout": None}),
                f"repos/{name}/contents/{runs}/{VIA_PR}/record.json?ref=main": json.dumps(
                    ["not", "an", "object"]
                ),
            },
            "issues": {
                f"{name}#1": {
                    "body": f"first {OFF_GIT}, then {TIMED_OUT}",
                    "comments": [],
                    "closedByPullRequestsReferences": [],
                },
                f"{name}#2": {
                    "body": f"{OFF_GIT} and {VIA_PR}",
                    "comments": [],
                    "closedByPullRequestsReferences": [],
                },
            },
        },
    )
    code, lines, err = adopt(gh, config)
    assert code == 0, (err, lines)
    assert lines == [
        "exp adoption: repos configured: octo-org/alpha",
        "octo-org/alpha: counted closed=2 judged=0 unverifiable=1 not_completed=0",
        (
            f"  octo-org/alpha#1: unjudged: run {OFF_GIT}: no record at {runs}/{OFF_GIT}/record.json on main"
            f" (HTTP 404); run {TIMED_OUT} has no verdict"
        ),
        (
            f"  octo-org/alpha#2: unverifiable: run {OFF_GIT}: no record at {runs}/{OFF_GIT}/record.json on main"
            f" (HTTP 404); run {VIA_PR}: the record at {runs}/{VIA_PR}/record.json on main is not a JSON object"
        ),
        (
            "exp adoption: 0/1 closed experiment issues link a judged record"
            " (1 unverifiable, 0 not completed, 1 repos counted, 0 unreadable)"
        ),
    ]


def test_an_unreadable_closing_pr_makes_only_that_issue_unverifiable(tmp_path, adopt):
    """A closing PR gh cannot read leaves its issue unverifiable, unless what was read already judges it."""
    name, runs = "octo-org/alpha", "experiments/runs"
    config = write_config(tmp_path, [(name, runs)])
    gone_pr = [{"number": 40, "repository": {"name": "alpha", "owner": {"login": "octo-org"}}}]
    gh = Gh(
        tmp_path,
        {
            "api": {
                **repo_api(name),
                **labelled(name, [[closed(1), closed(2), closed(3)]]),
                **record_api(name, runs, JUDGED, {"verdict": {"value": "confirmed"}}),
                **record_api(name, runs, TIMED_OUT, {"verdict": None, "timeout": None}),
            },
            "issues": {
                f"{name}#1": {
                    "body": TIMED_OUT,
                    "comments": [],
                    "closedByPullRequestsReferences": gone_pr,
                },
                f"{name}#2": {"body": JUDGED, "comments": [], "closedByPullRequestsReferences": []},
                f"{name}#3": {
                    "body": JUDGED,
                    "comments": [],
                    "closedByPullRequestsReferences": gone_pr,
                },
            },
        },
    )
    code, lines, err = adopt(gh, config)
    assert code == 0, (err, lines)
    assert lines == [
        "exp adoption: repos configured: octo-org/alpha",
        "octo-org/alpha: counted closed=3 judged=2 unverifiable=1 not_completed=0",
        (
            f"  octo-org/alpha#1: unverifiable: closing PR {name}#40 could not be read"
            f" (gh pr view 40: no pull requests found for '40'); run {TIMED_OUT} has no verdict"
        ),
        (
            "exp adoption: 2/2 closed experiment issues link a judged record"
            " (1 unverifiable, 0 not completed, 1 repos counted, 0 unreadable)"
        ),
    ]


def test_a_record_gh_cannot_answer_makes_the_repo_unreadable(tmp_path, adopt):
    """Only a 404 makes an issue unverifiable; any other failed record read is a partial count."""
    name, runs = "octo-org/alpha", "experiments/runs"
    config = write_config(tmp_path, [(name, runs)])
    gh = Gh(
        tmp_path,
        {
            "api": {
                **repo_api(name),
                **labelled(name, [[closed(1)]]),
                f"repos/{name}/contents/{runs}/{JUDGED}/record.json?ref=main": "<html>rate limited</html>",
            },
            "issues": {
                f"{name}#1": {"body": JUDGED, "comments": [], "closedByPullRequestsReferences": []}
            },
        },
    )
    code, lines, err = adopt(gh, config)
    assert code == 1, (err, lines)
    assert lines[1] == "octo-org/alpha: unreadable closed=0 judged=0 unverifiable=0 not_completed=0"
    assert (
        lines[2].startswith("  octo-org/alpha: gh api repos/octo-org/alpha/contents/")
        and "no JSON" in lines[2]
    )


def test_repo_without_the_label_is_no_label(tmp_path, adopt):
    name = "other-org/beta"
    config = write_config(tmp_path, [(name, "experiments/runs")])
    gh = Gh(tmp_path, {"api": repo_api(name)})
    code, lines, err = adopt(gh, config)
    assert code == 0, (err, lines)
    assert lines == [
        "exp adoption: repos configured: other-org/beta",
        "other-org/beta: no-label closed=0 judged=0 unverifiable=0 not_completed=0",
        (
            "exp adoption: 0/0 closed experiment issues link a judged record"
            " (0 unverifiable, 0 not completed, 1 repos counted, 0 unreadable)"
        ),
    ]
    assert not any(call[:1] == ["api"] and "issues?" in " ".join(call) for call in gh.calls)


def test_config_error_and_missing_gh_exit_2(tmp_path, adopt):
    bad = tmp_path / "bad.toml"
    bad.write_text('[[repo]]\nname = "octo-org/alpha"\n', encoding="utf-8")  # no runs_dir
    gh = Gh(tmp_path, {"api": repo_api("octo-org/alpha")})
    code, _, err = adopt(gh, bad)
    assert code == 2
    assert "runs_dir" in err
    assert gh.calls == [], "a config error stops before any gh call"

    empty_bin = tmp_path / "no-gh"
    empty_bin.mkdir()
    good = write_config(tmp_path, [("octo-org/alpha", "experiments/runs")])
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--config", str(good)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=tmp_path,
        env={**clean_env(), "PYTHONUTF8": "1", "PATH": str(empty_bin)},
        timeout=60,
        check=False,
    )
    assert proc.returncode == 2
    assert "gh is not on PATH" in proc.stderr


def test_without_a_repo_list_nothing_is_counted_and_the_script_says_so(tmp_path, adopt):
    gh = Gh(tmp_path, {"api": repo_api("octo-org/alpha")})
    code, lines, err = adopt(gh, tmp_path / "adoption.toml")
    assert code == 2
    assert lines == [], "no share is printed"
    assert "nothing was counted: copy adoption.toml.example to it and name your repos" in err
    assert gh.calls == []


def test_the_example_repo_list_loads():
    repos = exp_adoption.load_config(EXP_DIR / "adoption.toml.example")
    assert [repo.name for repo in repos] == ["octo-org/parser-bench", "octo-org/service"]


def test_record_reads_ask_for_the_raw_file_and_the_listing_pages(tmp_path, adopt):
    """The record read asks the contents API for the raw file, and the issue listing asks page by page
    until a page comes back short (`--paginate` can stop after page one)."""
    name, runs = "octo-org/alpha", "experiments/runs"
    config = write_config(tmp_path, [(name, runs)])
    gh = Gh(
        tmp_path,
        {
            "api": {
                **repo_api(name),
                **labelled(name, [[closed(1), *pulls(2, 99)], []]),  # a full page, then none
                **record_api(name, runs, JUDGED, {"verdict": {"value": "confirmed"}}),
            },
            "issues": {
                f"{name}#1": {"body": JUDGED, "comments": [], "closedByPullRequestsReferences": []}
            },
        },
    )
    code, lines, err = adopt(gh, config)
    assert code == 0, (err, lines)
    record_calls = [
        call for call in gh.calls if call[:1] == ["api"] and "/contents/" in " ".join(call)
    ]
    assert record_calls == [
        [
            "api",
            f"repos/{name}/contents/{runs}/{JUDGED}/record.json?ref=main",
            "-H",
            "Accept: application/vnd.github.raw+json",
        ]
    ]
    listing = [
        call for call in gh.calls if call[:1] == ["api"] and any("issues?" in arg for arg in call)
    ]
    assert listing == [
        ["api", f"repos/{name}/{LISTING}&page=1"],
        ["api", f"repos/{name}/{LISTING}&page=2"],
    ]


def test_a_closing_pr_in_another_repo_is_read_from_that_repo(tmp_path, adopt):
    """A PR that closed the issue from another repo is viewed with --repo set to the PR's own repo."""
    name, runs = "octo-org/alpha", "experiments/runs"
    config = write_config(tmp_path, [(name, runs)])
    gh = Gh(
        tmp_path,
        {
            "api": {
                **repo_api(name),
                **labelled(name, [[closed(1)]]),
                **record_api(name, runs, JUDGED, {"verdict": {"value": "confirmed"}}),
            },
            "issues": {
                f"{name}#1": {
                    "body": "no id here",
                    "comments": [],
                    "closedByPullRequestsReferences": [
                        {
                            "number": 70,
                            "repository": {"name": "other", "owner": {"login": "other-org"}},
                        }
                    ],
                }
            },
            "prs": {"70": {"body": f"Closes octo-org/alpha#1; verdict in {JUDGED}"}},
        },
    )
    code, lines, err = adopt(gh, config)
    assert code == 0, (err, lines)
    assert [call for call in gh.calls if call[:2] == ["pr", "view"]] == [
        ["pr", "view", "70", "--repo", "other-org/other", "--json", "body"]
    ]
    assert lines[1] == f"{name}: counted closed=1 judged=1 unverifiable=0 not_completed=0"


def test_a_non_object_answer_makes_only_that_repo_unreadable(tmp_path, adopt):
    """gh answering an array, or a string where an object belongs, is an unreadable repo; the others are counted.
    A closing PR answered with a string is one unverifiable issue, not an unreadable repo."""
    runs = "experiments/runs"
    config = write_config(
        tmp_path,
        [
            ("octo-org/alpha", runs),
            ("octo-org/beta", runs),
            ("octo-org/gamma", runs),
            ("other-org/delta", runs),
        ],
    )
    gh = Gh(
        tmp_path,
        {
            "api": {
                **repo_api("octo-org/alpha"),
                **labelled("octo-org/alpha", [[closed(1)]]),
                **repo_api("octo-org/beta"),
                **labelled("octo-org/beta", [[closed(2)]]),
                **repo_api("octo-org/gamma"),
                **labelled("octo-org/gamma", [[closed(3)]]),
                **repo_api("other-org/delta"),
                **labelled("other-org/delta", [[closed(4)]]),
                **record_api("other-org/delta", runs, JUDGED, {"verdict": {"value": "confirmed"}}),
            },
            "issues": {
                "octo-org/alpha#1": ["not", "an", "object"],
                "octo-org/beta#2": {
                    "body": "",
                    "comments": [],
                    "closedByPullRequestsReferences": [
                        {"number": 20, "repository": "octo-org/beta"}
                    ],
                },
                "octo-org/gamma#3": {
                    "body": "",
                    "comments": [],
                    "closedByPullRequestsReferences": [
                        {
                            "number": 30,
                            "repository": {"name": "gamma", "owner": {"login": "octo-org"}},
                        }
                    ],
                },
                "other-org/delta#4": {
                    "body": JUDGED,
                    "comments": [],
                    "closedByPullRequestsReferences": [],
                },
            },
            "prs": {"30": "a string, not a PR"},
        },
    )
    code, lines, err = adopt(gh, config)
    assert code == 1, (err, lines)
    reasons = {
        "octo-org/alpha": "gh issue view 1: printed a JSON list, not an object",
        "octo-org/beta": "unexpected answer from gh (AttributeError: ",
    }
    for repo, reason in reasons.items():
        at = lines.index(f"{repo}: unreadable closed=0 judged=0 unverifiable=0 not_completed=0")
        assert lines[at + 1].startswith(f"  {repo}: {reason}"), lines
    assert lines[
        lines.index("octo-org/gamma: counted closed=1 judged=0 unverifiable=1 not_completed=0") + 1
    ] == (
        "  octo-org/gamma#3: unverifiable: closing PR octo-org/gamma#30 could not be read"
        " (gh pr view 30: printed a JSON str, not an object); no run id named in the issue, its comments or its"
        " closing PRs"
    )
    assert "other-org/delta: counted closed=1 judged=1 unverifiable=0 not_completed=0" in lines
    assert lines[-1] == (
        "exp adoption: 1/1 closed experiment issues link a judged record"
        " (1 unverifiable, 0 not completed, 2 repos counted, 2 unreadable)"
    )
