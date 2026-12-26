"""`skills/grill/close_issue.py` writes a grill's result into its issue and takes `needs-grill` off.

`/implement` reads the decisions from the issue's `## Decisions` and `/orchestrate` refuses an issue
with the label, so what matters is what the issue holds afterwards and in which order it got there.
GitHub is a small stand-in that keeps the issue; the command line is what the script really sends.
"""

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "grill" / "close_issue.py"
spec = importlib.util.spec_from_file_location("close_issue", SCRIPT)
close_issue = importlib.util.module_from_spec(spec)
spec.loader.exec_module(close_issue)

RESULT = """## Decisions

- keep the pass — the user

## Acceptance criteria

- [ ] it runs by word
"""


class GitHub:
    """One issue behind `gh api`. `keeps` is what GitHub does to a body it is sent."""

    def __init__(self, body, labels=("needs-grill", "bug"), keeps=lambda body: body, refuses=""):
        self.body, self.labels, self.keeps, self.refuses = body, list(labels), keeps, refuses
        self.writes = []

    def __call__(self, args, stdin):
        method = args[args.index("-X") + 1] if "-X" in args else "GET"
        path = next(a for a in args if a.startswith("repos/"))
        if method == self.refuses:
            raise close_issue.GhError(f"{method} refused")
        if method == "GET":
            assert path == "repos/o/r/issues/7"
            return json.dumps({"body": self.body, "labels": [{"name": n} for n in self.labels]})
        self.writes.append(method)
        if method == "PATCH":
            assert path == "repos/o/r/issues/7" and args[-2:] == ["--input", "-"]
            self.body = self.keeps(json.loads(stdin)["body"])
        else:
            assert (method, path) == ("DELETE", "repos/o/r/issues/7/labels/needs-grill")
            self.labels.remove("needs-grill")
        return ""


@pytest.fixture
def close(tmp_path):
    def run(github, result=RESULT):
        file = tmp_path / "result.md"
        file.write_text(result, encoding="utf-8")
        return close_issue.main(["--repo", "o/r", "--issue", "7", "--file", str(file)], gh=github)

    return run


def test_a_bare_issue_gets_both_sections_after_its_text_and_loses_the_label(close):
    github = GitHub("The problem.\n\n## Context\n\nold")
    assert close(github) == 0
    assert github.body.strip() == (
        "The problem.\n\n## Context\n\nold\n\n## Decisions\n\n- keep the pass — the user\n\n"
        "## Acceptance criteria\n\n- [ ] it runs by word"
    )
    assert github.labels == ["bug"]
    assert github.writes == ["PATCH", "DELETE"]


def test_an_empty_issue_body_is_written_to(close):
    github = GitHub(None)
    assert close(github) == 0
    assert github.body.strip() == RESULT.strip()


def test_earlier_decisions_stay_and_the_old_criteria_go(close):
    github = GitHub(
        "intro\r\n\r\n## Decisions (first grill)\r\n\r\n- older one\r\n\r\n"
        "## Acceptance Criteria\r\n\r\n- [ ] stale\r\n\r\n## Plan\r\n\r\nlocked text"
    )
    assert close(github) == 0
    assert github.body.strip() == (
        "intro\n\n## Decisions (first grill)\n\n- older one\n- keep the pass — the user\n\n"
        "## Acceptance Criteria\n\n- [ ] it runs by word\n\n## Plan\n\nlocked text"
    )


def test_a_second_run_writes_nothing(close):
    github = GitHub("text")
    close(github)
    github.writes.clear()
    assert close(github) == 0
    assert github.writes == []


def test_a_heading_in_a_code_block_or_with_a_longer_name_is_not_the_section(close):
    before = "```md\n## Decisions\n\nexample\n```\n\n## Decisions taken while unattended\n\n- a run's own"
    github = GitHub(before)
    assert close(github) == 0
    assert github.body.startswith(before)
    assert github.body.removeprefix(before).startswith("\n\n## Decisions\n\n- keep the pass")


@pytest.mark.parametrize(
    "github",
    [
        GitHub("text", refuses="PATCH"),
        GitHub("text", keeps=lambda body: body[:20]),
    ],
    ids=["GitHub refuses the text", "GitHub cuts the text"],
)
def test_the_label_stays_when_the_issue_does_not_hold_the_result(close, github):
    assert close(github) == 1
    assert "needs-grill" in github.labels


@pytest.mark.parametrize(
    "result",
    [
        "## Acceptance criteria\n\n- [ ] x\n",
        "## Decisions\n\n- x\n",
        "## Decisions\n\n\n## Acceptance criteria\n\n- [ ] x\n",
        RESULT + "\n## Search plan\n\nboth\n",
        "Notes to self\n\n" + RESULT,
    ],
    ids=[
        "no decisions",
        "no criteria",
        "empty decisions",
        "criteria and a plan",
        "text outside the sections",
    ],
)
def test_a_result_with_a_part_missing_or_in_the_way_is_not_sent(close, result):
    github = GitHub("text")
    assert close(github, result) == 2
    assert (github.body, github.writes) == ("text", [])


def test_a_search_plan_stands_where_the_criteria_stand(close):
    github = GitHub("text")
    assert (
        close(github, "## Decisions\n\n- search\n\n## Search plan\n\n- **The pain**: slow\n") == 0
    )
    assert "## Search plan\n\n- **The pain**: slow" in github.body
    assert github.labels == ["bug"]
