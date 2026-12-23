"""Frontier mode reads the AFK class and, in a repo without `status:ready`, the acceptance criteria.

A dispatcher picks unattended work from the frontier bucket only, so an issue reaches it only
when it is ready, unblocked and of class 1 or 2. The class comes from an `afk:*` label or, in a
repo that lacks the label, from the `AFK class: N` body line `/triage` §1a writes. A repo
may have no `status:*` labels at all; where no open issue carries one, "ready" is the "startable now"
test of `/file-issue` step 5: an acceptance-criteria checkbox, or a filled Repro + Expected pair. The issues here are built by hand: the expected buckets are read off FRONTIER.md's rules.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "triage" / "frontier.py"
REPO = "octo-org/service"
AC = "## What\n\nA change.\n\n## Acceptance criteria\n\n- [ ] it works\n"


@pytest.fixture(scope="module")
def frontier():
    spec = importlib.util.spec_from_file_location("triage_frontier_class", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def issue(number, labels=(), body=""):
    names = [{"name": name} for name in labels]
    return {
        "number": number,
        "title": f"issue {number}",
        "createdAt": f"2026-12-{number:02d}T00:00:00Z",
        "body": body,
        "milestone": {"title": "M"},
        "labels": {"totalCount": len(names), "nodes": names},
        "blockedBy": {"totalCount": 0, "nodes": []},
        "closedByPullRequestsReferences": {"totalCount": 0, "nodes": []},
    }


def placed(result, number):
    for name, items in result["buckets"].items():
        for item in items:
            if item["number"] == number:
                return name, item["reason"]
    raise AssertionError(f"#{number} is in no bucket")


# --- the class, in a repo that uses status:ready ----------------------------------------------


@pytest.mark.parametrize(
    "labels, body, expected",
    [
        (["afk:1-auto"], "", ("frontier", "")),
        (["afk:2-plan"], "", ("frontier", "")),
        # the body line where the repo lacks the label, as /triage §1a writes it
        ([], "## What\n\nx\n\nAFK class: 2 (Q3)\n", ("frontier", "")),
        ([], "**AFK class:** 1\n", ("frontier", "")),
        ([], "## What\n\nno class here", ("unclassified", "no AFK class → /triage §1a")),
        # a class written mid-sentence is not the body line
        ([], "This is not an AFK class: 1 line.", ("unclassified", "no AFK class → /triage §1a")),
        (
            ["afk:1-auto"],
            "AFK class: 2 (Q3)",
            ("unclassified", "conflicting AFK classes 1/2 → /triage §1a"),
        ),
        ([], "AFK class: 3 (hitl)", ("needs_human", "AFK class: 3: ready, but for a human")),
        # class 3 wins over any other class: the safe side
        (["afk:3-human"], "AFK class: 1", ("needs_human", "afk:3-human: ready, but for a human")),
        (["afk:1-auto"], "AFK class: 3", ("needs_human", "AFK class: 3: ready, but for a human")),
    ],
)
def test_only_class_1_or_2_reaches_the_frontier(frontier, labels, body, expected):
    result = frontier.bucket([issue(1, ["status:ready", *labels], body)], REPO)
    assert placed(result, 1) == expected


def test_report_names_the_unclassified_bucket_and_its_route(frontier):
    result = frontier.bucket(
        [issue(1, ["status:ready"]), issue(2, ["status:ready", "afk:1-auto"])], REPO
    )
    lines = frontier.render(result).splitlines()
    assert lines[0].startswith("# Frontier — octo-org/service: 1 frontier, 1 unclassified,")
    assert "## Unclassified — ready, but no AFK class: /triage §1a first (1)" in lines
    assert "- #1 issue 1 (M) — no AFK class → /triage §1a" in lines


# --- the state, in a repo without status labels ---------------------------------------------

NOT_STARTABLE = ("not_ready", "no acceptance-criteria checkbox, no Repro + Expected")


@pytest.mark.parametrize(
    "labels, body, expected",
    [
        (["afk:1-auto"], AC, ("frontier", "")),
        ([], AC + "\nAFK class: 2 (Q2)\n", ("frontier", "")),
        ([], AC, ("unclassified", "no AFK class → /triage §1a")),
        (["afk:1-auto"], AC.replace("\n", "\r\n"), ("frontier", "")),
        # a sub-heading inside the criteria keeps them criteria
        (
            ["afk:1-auto"],
            "## Acceptance criteria\n\n### Behaviour\n\n- [ ] works\n",
            ("frontier", ""),
        ),
        (["afk:1-auto"], "## Acceptance criteria\n\n- [ ]\n", ("frontier", "")),
        # a bug is startable by its Repro + Expected pair (/file-issue)
        (
            ["afk:1-auto", "bug"],
            "## Repro\n\n1. run it\n\n## Expected\n\nno crash\n",
            ("frontier", ""),
        ),
        (["afk:1-auto", "bug"], "## Repro\n\n1. run it\n", NOT_STARTABLE),
        (["afk:1-auto"], "## What\n\nno criteria", NOT_STARTABLE),
        # the heading alone, or a checkbox under another heading, is not a criterion
        (["afk:1-auto"], "## Acceptance criteria\n\nTBD\n", NOT_STARTABLE),
        (
            ["afk:1-auto"],
            "## Acceptance criteria\n\nTBD\n\n## Notes\n\n- [ ] later\n",
            NOT_STARTABLE,
        ),
        # a quoted template inside a fence is not the issue's own text
        (["afk:1-auto"], "## What\n\n```\n## Acceptance criteria\n- [ ] x\n```\n", NOT_STARTABLE),
        # a longer fence quoting a shorter one stays open until its own closer; ~~~ does not close ```
        (["afk:1-auto"], "````md\n```\n## Acceptance criteria\n- [ ] x\n````\n", NOT_STARTABLE),
        (["afk:1-auto"], "```\n~~~\n## Acceptance criteria\n- [ ] x\n```\n", NOT_STARTABLE),
        (
            ["afk:1-auto"],
            "```\nquoted\n```\n\n## Acceptance criteria\n\n- [ ] works\n",
            ("frontier", ""),
        ),
        # an unfilled template's placeholder comments fill nothing
        (
            ["afk:1-auto"],
            "## Repro\n\n<!-- steps -->\n\n## Expected\n\n<!-- what -->\n",
            NOT_STARTABLE,
        ),
        (
            ["afk:1-auto"],
            "## Repro\n\n<!--\nsteps\n-->\n\n## Expected\n\n<!--\nwhat\n-->\n",
            NOT_STARTABLE,
        ),
        (
            ["afk:1-auto", "bug"],
            "## Repro\n\n<!-- steps -->\n1. run it\n\n## Expected\n\nno crash\n",
            ("frontier", ""),
        ),
        # a line with an info string opens a fence but never closes one
        (["afk:1-auto"], "```\n```python\n## Acceptance criteria\n- [ ] x\n```\n", NOT_STARTABLE),
        # a fence inside a list item is indented 4+ spaces and is still a fence
        (
            ["afk:1-auto"],
            "- example:\n\n    ```\n    ## Acceptance criteria\n    - [ ] x\n    ```\n",
            NOT_STARTABLE,
        ),
    ],
)
def test_repo_without_status_labels_reads_ready_from_the_body(frontier, labels, body, expected):
    result = frontier.bucket([issue(1, labels, body)], REPO)
    assert placed(result, 1) == expected
    assert result["warnings"] == [
        "no open issue carries a status: label: this repo may not use the state labels, so ready is read as "
        "an ## Acceptance criteria checkbox, or a bug's Repro + Expected (FRONTIER.md)",
    ]


def test_repo_that_uses_the_ready_label_still_needs_it(frontier):
    # One open issue carries status:ready, so the repo uses the label: criteria alone are not ready.
    result = frontier.bucket(
        [issue(1, ["status:ready", "afk:1-auto"]), issue(2, ["afk:1-auto"], AC)], REPO
    )
    assert placed(result, 2) == ("not_ready", "no status:ready")
    assert result["warnings"] == []


@pytest.mark.parametrize(
    "body",
    [
        "```\nAFK class: 1\n```\n",  # a quoted template's class is not the issue's
        "AFK class:\n1. first step\n",  # the digit on the next line is not the class
        "- ex:\n\n    ```\n    AFK class: 1\n    ```\n",  # a template quoted inside a list item
    ],
)
def test_class_line_is_the_issues_own_line(frontier, body):
    result = frontier.bucket([issue(1, ["status:ready"], body)], REPO)
    assert placed(result, 1) == ("unclassified", "no AFK class → /triage §1a")


def test_unsafe_for_afk_marker_goes_to_the_human(frontier):
    # A /to-tickets Q4 "yes" carries the owner-confirmation marker and deliberately no class.
    result = frontier.bucket([issue(1, ["status:ready", "unsafe-for-AFK"])], REPO)
    assert placed(result, 1) == ("needs_human", "unsafe-for-AFK")
