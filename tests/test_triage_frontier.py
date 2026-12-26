"""Tests for /triage frontier mode: `skills/triage/frontier.py` (Osasuwu/jarvis#2073).

The fixture is a trimmed real response: 18 of the 46 open Osasuwu/jarvis issues, captured on
2026-10-17 with `frontier.fetch()`, bodies cut to their first line plus any "Blocked by/on"
line, and edited for the test. The expected buckets below are a manual read of those 18 issues against the bucket
rules in `skills/triage/FRONTIER.md`, not the output of the code. Cases the live data did not
hold on that day (a ready issue with a prose blocker, a needs-human label, a cross-repo
blocker) are built from a fixture issue with one field changed.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "skills" / "triage" / "frontier.py"
FIXTURE = REPO_ROOT / "tests" / "fixtures" / "frontier_jarvis_open_issues.json"
REPO = "Osasuwu/jarvis"


@pytest.fixture(scope="module")
def frontier():
    spec = importlib.util.spec_from_file_location("triage_frontier", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def issues():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def one(issues, number):
    return next(i for i in issues if i["number"] == number)


def classify(issues, number, label="afk:1-auto"):
    """Give a fixture issue an AFK class label: the real fixture's ready issues mostly carry none."""
    labels = one(issues, number)["labels"]
    labels["nodes"].append({"name": label})
    labels["totalCount"] = len(labels["nodes"])


def numbers(result):
    return {name: [item["number"] for item in items] for name, items in result["buckets"].items()}


def item(result, number):
    return next(i for items in result["buckets"].values() for i in items if i["number"] == number)


def where(result, number):
    return next(
        name
        for name, items in result["buckets"].items()
        if any(i["number"] == number for i in items)
    )


# --- bucketing over the real fixture -------------------------------------------------------


def test_fixture_buckets_match_a_manual_read(frontier, issues):
    assert numbers(frontier.bucket(issues, REPO)) == {
        # status:ready, no open native edge, no open closing PR, no prose blocker, class 1 or 2:
        # #2013 is afk:2-plan, and its four edges are all closed.
        "frontier": [2013],
        # the same, but no AFK class label and no `AFK class:` line, so unclassified (D6) and not
        # agent-ready. #1935's only edge (#1964) is closed.
        "unclassified": [1318, 1681, 1935],
        # #2014 waits on #2013, #2015 and #2104 on #2014.
        "blocked": [2014, 2015, 2104],
        # status:ready but afk:3-human; its one edge (#1806) is closed.
        "needs_human": [1809],
        # needs-grill / needs-research. #2105 also has an open edge, but a decision node is a
        # decision node first.
        "decision": [1076, 1672, 2105],
        # status:review with an open closing PR (#1945, #2048); status:in-progress (#2073).
        "in_flight": [1945, 2048, 2073],
        # no status label at all. #1938 and #1961 also carry a prose blocker.
        "not_ready": [1336, 1573, 1938, 1961],
        "prose_blocked": [],
    }


def test_milestone_less_issues_are_listed_in_their_own_group(frontier, issues):
    result = frontier.bucket(issues, REPO)
    assert result["no_milestone"] == [
        {"number": 1573, "bucket": "not_ready"},
        {"number": 1681, "bucket": "unclassified"},
        {"number": 1961, "bucket": "not_ready"},
    ]


def test_blocked_issue_reports_what_it_waits_on_and_the_chain_head(frontier, issues):
    result = frontier.bucket(issues, REPO)
    assert (item(result, 2015)["blocked_on"], item(result, 2015)["heads"]) == (["#2014"], ["#2013"])
    assert (item(result, 2104)["blocked_on"], item(result, 2104)["heads"]) == (["#2014"], ["#2013"])
    assert item(result, 2015)["reason"] == "blocked on #2014; chain head #2013"


def test_critical_path_is_the_longest_open_chain_from_each_head(frontier, issues):
    # #2013 holds #2014, which holds both #2015 and #2104; #2104 holds #2105. The longest
    # path wins over the #2015 branch.
    assert frontier.bucket(issues, REPO)["chains"] == [
        {"chain": ["#2013", "#2014", "#2104", "#2105"], "holds": 4},
    ]


# --- each frontier exclusion, one field changed on a real frontier issue -------------------


def test_ready_issue_with_an_open_closing_pr_is_in_flight(frontier, issues):
    one(issues, 1318)["closedByPullRequestsReferences"] = {
        "totalCount": 1,
        "nodes": [
            {
                "number": 45,
                "state": "OPEN",
                "isDraft": False,
                "repository": {"nameWithOwner": "octo-org/service"},
            }
        ],
    }
    result = frontier.bucket(issues, REPO)
    assert where(result, 1318) == "in_flight"
    assert item(result, 1318)["reason"] == "open PR octo-org/service#45"


def test_merged_closing_pr_does_not_hold_an_issue(frontier, issues):
    classify(issues, 1318)
    one(issues, 1318)["closedByPullRequestsReferences"] = {
        "totalCount": 1,
        "nodes": [
            {
                "number": 2000,
                "state": "MERGED",
                "isDraft": False,
                "repository": {"nameWithOwner": REPO},
            }
        ],
    }
    assert where(frontier.bucket(issues, REPO), 1318) == "frontier"


@pytest.mark.parametrize(
    "body, bucket",
    [
        ("Some text.\nBlocked on: the /research v7 PR in another repo.", "prose_blocked"),
        ("Some text.\n**Blocked by:** the `/implement` rewrite PR.", "prose_blocked"),
        ("## Blocked by\n\n- #2005 (intake job)\n\n## Acceptance criteria", "prose_blocked"),
        ("## Blocked by\n\nNone - can start immediately\n\n## Acceptance criteria", "frontier"),
        ("Blocked by: none.", "frontier"),
        ("- [ ] an issue that is blocked by another repo is reported as blocked", "frontier"),
    ],
)
def test_prose_blocker_without_a_native_edge_keeps_a_ready_issue_off_the_frontier(
    frontier, issues, body, bucket
):
    classify(issues, 1318)
    one(issues, 1318)["body"] = body
    assert where(frontier.bucket(issues, REPO), 1318) == bucket


def test_prose_blocker_is_quoted_in_the_reason(frontier, issues):
    one(issues, 1318)["body"] = "Some text.\r\nBlocked on: the /research v7 PR.\r\nMore."
    assert item(frontier.bucket(issues, REPO), 1318)["reason"] == (
        "prose blocker, no native edge: Blocked on: the /research v7 PR."
    )


def test_prose_blocker_next_to_a_native_edge_defers_to_the_edge(frontier, issues):
    # #1935's native edge (#1964) is closed: the edge is the single source of blocked state.
    classify(issues, 1935)
    one(issues, 1935)["body"] = "Blocked by #1964."
    assert where(frontier.bucket(issues, REPO), 1935) == "frontier"


def test_needs_human_label_routes_to_the_human(frontier, issues):
    one(issues, 1318)["labels"]["nodes"].append({"name": "needs-human"})
    result = frontier.bucket(issues, REPO)
    assert (where(result, 1318), item(result, 1318)["reason"]) == ("needs_human", "needs-human")


def test_status_other_than_ready_keeps_an_issue_off_the_frontier(frontier, issues):
    labels = one(issues, 1318)["labels"]["nodes"]
    labels[:] = [label for label in labels if label["name"] != "status:ready"] + [
        {"name": "status:rework-in-progress"}
    ]
    one(issues, 1318)["labels"]["totalCount"] = len(labels)
    assert where(frontier.bucket(issues, REPO), 1318) == "in_flight"


def test_decision_node_names_its_route(frontier, issues):
    result = frontier.bucket(issues, REPO)
    assert item(result, 1076)["reason"] == "needs-grill → /grill"
    assert (
        item(result, 2105)["reason"]
        == "needs-research → /research; blocked on #2104; chain head #2013"
    )


def test_cross_repo_open_blocker_is_the_chain_head(frontier, issues):
    one(issues, 1318)["blockedBy"] = {
        "totalCount": 1,
        "nodes": [
            {
                "number": 61,
                "state": "OPEN",
                "title": "a blocker elsewhere",
                "repository": {"nameWithOwner": "octo-org/service"},
            }
        ],
    }
    result = frontier.bucket(issues, REPO)
    assert where(result, 1318) == "blocked"
    assert item(result, 1318)["heads"] == ["octo-org/service#61"]


def test_truncated_edge_list_is_warned(frontier, issues):
    one(issues, 2015)["blockedBy"]["totalCount"] = 60
    assert frontier.bucket(issues, REPO)["warnings"] == [
        "#2015: blockedBy shows 1 of 60 edges; the rest were not read",
    ]


def test_repo_without_status_labels_is_warned(frontier, issues):
    # Every status: label gone, in-flight ones included: the repo reads as not using them. The
    # fixture bodies are cut to one line, so no issue is startable and nothing is frontier; the
    # rule itself is tested in test_triage_frontier_class.py.
    for issue in issues:
        kept = [l for l in issue["labels"]["nodes"] if not l["name"].startswith("status:")]
        issue["labels"] = {"totalCount": len(kept), "nodes": kept}
    result = frontier.bucket(issues, REPO)
    assert item(result, 2013)["reason"] == "no acceptance-criteria checkbox, no Repro + Expected"
    assert result["warnings"] == [
        "no open issue carries a status: label: this repo may not use the state labels, so ready is read as "
        "an ## Acceptance criteria checkbox, or a bug's Repro + Expected (FRONTIER.md)",
    ]


def test_an_in_flight_status_alone_means_the_repo_uses_status_labels(frontier, issues):
    # The last status:ready issue went in flight: the repo still uses the label, so an unlabelled
    # issue is not ready, whatever its body holds.
    for issue in issues:
        kept = [l for l in issue["labels"]["nodes"] if l["name"] != "status:ready"]
        issue["labels"] = {"totalCount": len(kept), "nodes": kept}
    one(issues, 2013)["body"] = "## Acceptance criteria\n\n- [ ] works"
    result = frontier.bucket(issues, REPO)
    assert item(result, 2013)["reason"] == "no status:ready"
    assert result["warnings"] == []


# --- the report ----------------------------------------------------------------------------


def test_report_lines_name_the_reason_and_the_guard(frontier, issues):
    lines = frontier.render(frontier.bucket(issues, REPO)).splitlines()
    assert (
        "- #2104 AFK lane: near-escalation log, then ask-delegate answer on needs-human (AFK orchestration) — blocked on #2014; chain head #2013"
        in lines
    )
    assert (
        "- #1681 PreToolUse hook backstop for interactive class-2 plan gate (no milestone) — no AFK class → /triage §1a"
        in lines
    )
    assert "Decision nodes are not implementation work: never dispatch one as-is." in lines
    assert "- #2013 → #2014 → #2104 → #2105 (holds 4 open issues)" in lines
    assert (
        lines[0]
        == "# Frontier — Osasuwu/jarvis: 1 frontier, 3 unclassified, 3 blocked, 1 needs-human, 3 decision, 3 in-flight, 4 not-ready, 0 prose-blocked"
    )


# --- fetch: one paginated read-only query --------------------------------------------------


def page(numbers_, has_next, cursor):
    return json.dumps(
        {
            "data": {
                "repository": {
                    "issues": {
                        "pageInfo": {"hasNextPage": has_next, "endCursor": cursor},
                        "nodes": [{"number": n} for n in numbers_],
                    }
                }
            }
        }
    )


def test_fetch_pages_through_every_issue_with_one_read_only_query(frontier):
    calls = []
    pages = iter([page([1, 2], True, "C1"), page([3], False, None)])

    def fake_gh(args):
        calls.append(args)
        return next(pages)

    assert [i["number"] for i in frontier.fetch(REPO, gh=fake_gh)] == [1, 2, 3]
    assert calls == [
        ["-f", f"query={frontier.QUERY}", "-f", "owner=Osasuwu", "-f", "name=jarvis"],
        [
            "-f",
            f"query={frontier.QUERY}",
            "-f",
            "owner=Osasuwu",
            "-f",
            "name=jarvis",
            "-f",
            "cursor=C1",
        ],
    ]
    assert frontier.QUERY.lstrip().startswith("query(")


def test_run_query_refuses_a_mutation_before_gh_runs(frontier):
    calls = []
    with pytest.raises(frontier.FetchError, match="not a query"):
        frontier.run_query(
            "mutation { addLabelsToLabelable(input: {}) { clientMutationId } }", {}, gh=calls.append
        )
    assert calls == []


def test_main_exits_2_and_prints_no_report_when_gh_fails(frontier, monkeypatch, capsys):
    monkeypatch.delenv("CLAUDE_CODE_REMOTE", raising=False)  # in a cloud session main() reads REST

    def failing_gh(args):
        raise frontier.FetchError("gh api graphql failed (exit 1): HTTP 401")

    assert frontier.main([REPO], gh=failing_gh) == 2
    out, err = capsys.readouterr()
    assert out == ""
    assert "HTTP 401" in err


# --- the REST path for cloud sessions -----------------------------------


def as_rest(issues: list[dict]) -> dict[str, list]:
    """The fixture as the REST endpoints `fetch_rest` reads would serve it (path without query -> list)."""
    out: dict[str, list] = {f"repos/{REPO}/issues": [], f"repos/{REPO}/pulls": []}
    bodies: dict[int, list[str]] = {}
    for i in issues:
        out[f"repos/{REPO}/issues"].append(
            {
                "number": i["number"],
                "title": i["title"],
                "created_at": i["createdAt"],
                "body": i["body"],
                "milestone": i["milestone"],
                "labels": i["labels"]["nodes"],
            }
        )
        out[f"repos/{REPO}/issues/{i['number']}/dependencies/blocked_by"] = [
            {
                "number": b["number"],
                "state": b["state"].lower(),
                "title": b["title"],
                "repository_url": f"https://api.github.com/repos/{b['repository']['nameWithOwner']}",
            }
            for b in i["blockedBy"]["nodes"]
        ]
        for pr in i["closedByPullRequestsReferences"]["nodes"]:
            if pr["state"] == "OPEN":
                bodies.setdefault(pr["number"], []).append(f"Closes #{i['number']}")
    out[f"repos/{REPO}/issues"].append(
        {"number": 9999, "title": "a PR", "pull_request": {"url": "x"}}
    )
    out[f"repos/{REPO}/pulls"] = [
        {"number": n, "draft": False, "body": "\n".join(b)} for n, b in bodies.items()
    ]
    return out


def test_rest_fetch_buckets_the_fixture_as_the_graphql_fetch_does(frontier, issues):
    routes = as_rest(issues)
    assert (
        len(routes[f"repos/{REPO}/pulls"]) > 0
    )  # the fixture holds open closing PRs, so the PR path is exercised

    def get(path):
        return json.dumps(routes.get(path.split("?")[0], []) if "page=1" in path else [])

    assert frontier.bucket(frontier.fetch_rest(REPO, get), REPO) == frontier.bucket(issues, REPO)


def test_an_empty_answer_is_a_failed_read_not_an_unblocked_issue(frontier, issues):
    routes = as_rest(issues)

    def get(path):
        return (
            ""
            if path.split("?")[0].endswith("/blocked_by")
            else json.dumps(routes[path.split("?")[0]])
        )

    with pytest.raises(
        frontier.FetchError, match=r"gh returned non-JSON output for repos/.+/blocked_by$"
    ):
        frontier.fetch_rest(REPO, get)


def test_main_reads_rest_in_a_cloud_session_and_says_what_it_misses(
    frontier, issues, monkeypatch, capsys
):
    monkeypatch.setenv("CLAUDE_CODE_REMOTE", "true")
    routes = as_rest(issues)

    def no_graphql(args):
        raise AssertionError("GraphQL is refused in a cloud session")

    assert (
        frontier.main(
            [REPO, "--json"],
            gh=no_graphql,
            rest_get=lambda p: json.dumps(routes.get(p.split("?")[0], []) if "page=1" in p else []),
        )
        == 0
    )
    assert frontier.REST_NOTE in json.loads(capsys.readouterr().out)["warnings"]
