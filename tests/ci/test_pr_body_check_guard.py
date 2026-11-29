"""Behaviour of `require-linked-issue` in .github/workflows/pr-body-check.yml.

Each test runs the job's real github-script body under node (tests/ci/run_github_script.js)
with recording stubs for `core` and `github.rest.issues.get`, then asserts what the run
reported: the failure messages, the bypass notices and the issues it looked up. Nothing here
re-implements the rule in Python (#1967; the mirror class is #1944).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import yaml

_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = _ROOT / ".github" / "workflows" / "pr-body-check.yml"
HARNESS = Path(__file__).resolve().parent / "run_github_script.js"
REPO = {"owner": "Osasuwu", "repo": "jarvis"}

NO_LINK = (
    'PR body must include a linked issue reference (e.g. "Closes #123" to auto-close, or '
    '"Refs #123" to link a partial-work PR without closing), a [no-issue] line for trivial '
    "fix-inline drive-bys (#428), or a priority:critical label applied by a human other than "
    "the PR author, for hotfixes (#2082)."
)
NOTICE_NO_ISSUE = "require-linked-issue bypassed: [no-issue] — fix-inline drive-by per #428."
PASSED_NO_LOOKUP = {"failed": [], "notices": [], "lookups": []}
BLOCKED = {"failed": [NO_LINK], "notices": [], "lookups": []}
# D14 (#2055): the lane's machine user gets no [no-issue] / refactor: bypass.
BOT_BLOCKED = {
    "failed": [
        "require-linked-issue: osasuwu-bot PRs get no [no-issue] or refactor: bypass "
        '(D14, #2055); link an issue with "Closes #N" or "Refs #N".'
    ],
    "notices": [],
    "lookups": [],
}


def _step() -> dict:
    doc = yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))
    return next(
        step
        for step in doc["jobs"]["require-linked-issue"]["steps"]
        if "script" in (step.get("with") or {})
    )


def _script() -> str:
    return _step()["with"]["script"]


def run(
    body: str = "",
    title: str = "feat: x",
    labels: tuple[str, ...] = (),
    author: str = "Osasuwu",
    issues: tuple[str, ...] = ("Osasuwu/jarvis#42",),
    step_env: dict | None = None,
    commits: tuple[str, ...] = (),
    closed: tuple[str, ...] = (),
    pulls: tuple[str, ...] = (),
    outages: tuple[str, ...] = (),
    events: tuple[dict, ...] = (),
    events_outage: bool = False,
    closing: tuple[str, ...] = (),
    closing_reads: tuple[tuple[str, ...], ...] = (),
    graphql_outage: bool = False,
    base: str = "main",
) -> dict:
    """`step_env` replaces the step's own `env:` (read from the workflow by default).

    `events` are the PR's issue events, oldest first, as `GET /issues/{n}/events` serves them.
    `closing` is the PR's `closingIssuesReferences` as GitHub parsed it (`owner/repo#N`);
    `closing_reads` serves successive reads instead, for the retry. The repo's default
    branch is `main`; `base` is the PR's base branch.
    """
    node = shutil.which("node")
    assert node, "node is not on PATH; the pytest job runs on ubuntu-latest, which ships it"
    payload = {
        "pull_request": {
            "body": body,
            "title": title,
            "labels": [{"name": n} for n in labels],
            "user": {"login": author},
            "number": 7000,
            "base": {"ref": base},
        },
        "repository": {"default_branch": "main"},
    }
    proc = subprocess.run(
        [node, str(HARNESS)],
        input=json.dumps(
            {
                "script": _script(),
                "repo": REPO,
                "payload": payload,
                "issues": list(issues),
                "commits": list(commits),
                "closed": list(closed),
                "pulls": list(pulls),
                "outages": list(outages),
                "events": list(events),
                "events_outage": events_outage,
                "closing_reads": [list(r) for r in (closing_reads or (closing,))],
                "graphql_outage": graphql_outage,
            }
        ),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
        env={
            **{k: v for k, v in os.environ.items() if k != "LANE_BOT_LOGIN"},
            **(_step().get("env") or {} if step_env is None else step_env),
            "LINK_PARSE_RETRY_MS": "0",  # the re-read waits 10 s in CI; not in a test
        },
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


# --- linkage -------------------------------------------------------------------------------


def test_every_github_closing_keyword_and_refs_links_the_issue():
    """AC3: GitHub's nine closing keywords, in any case and with `:`, plus refs/references.
    Each closing keyword is read as one: with nothing parsed it fails as unparsed (#2145), and
    on a PR into another branch its text links. `Refs` links on its own."""
    closing = [
        "close", "closes", "closed", "fix", "fixes", "fixed", "resolve", "resolves", "resolved",
    ]  # fmt: skip
    bodies = [f"{k} #42" for k in closing] + ["CLOSES #42", "Fixed: #42", "Resolves:#42"]
    refs = ["ref #42", "refs #42", "reference #42", "references #42", "Some prose.\n\nRefs #42\n"]
    unparsed = {"failed": [_unparsed(J42, 42)], "notices": [], "lookups": []}
    wrong = {b: r for b in bodies if (r := run(b)) != unparsed}
    for b in bodies:
        r = run(b, base="feat/stack-root")
        if {k: v for k, v in r.items() if k != "warnings"} != LINKED_42:
            wrong[f"{b} (other base)"] = r
    wrong |= {b: r for b in refs if (r := run(b)) != LINKED_42}
    assert wrong == {}


def test_cross_repo_and_url_references_look_up_the_named_repo():
    """AC3: `owner/repo#N` and the issue URL link, and the existence check asks that repo."""
    for body in ("Closes Other/proj#7", "Fixes https://github.com/Other/proj/issues/7"):
        result = run(body, issues=("Other/proj#7",))
        assert result == {"failed": [], "notices": [], "lookups": ["Other/proj#7"]}, body


def test_repeated_reference_is_looked_up_once():
    result = run("Closes #42\n\nRefs #42, see also fixes Osasuwu/jarvis#42", closing=(J42,))
    assert result == {"failed": [], "notices": [], "lookups": ["Osasuwu/jarvis#42"]}


def test_linked_issue_that_does_not_exist_fails():
    """A `Refs` line is read as text, so its issue is looked up (GitHub parses no missing
    issue as a closing reference: `Closes #999` fails as unparsed, #2145)."""
    assert run("Refs #999") == {
        "failed": ["Linked issue Osasuwu/jarvis#999 does not exist or is not accessible."],
        "notices": [],
        "lookups": ["Osasuwu/jarvis#999"],
    }


def test_keyword_inside_a_longer_word_does_not_link():
    """AC1: `prefixes #12` / `suffixes #12` are not `fixes #12`; prose verbs are not keywords."""
    bodies = [
        "prefixes #12", "suffixes #12", "discloses #12", "unresolved #12",
        "This PR refers to #42 for background.", "This is close to done.", "",
    ]  # fmt: skip
    wrong = {b: r for b in bodies if (r := run(b, issues=("Osasuwu/jarvis#12",))) != BLOCKED}
    assert wrong == {}


# --- #2145: a closing keyword counts only when GitHub parsed it -----------------------------

J42 = "Osasuwu/jarvis#42"
LINKED_42 = {"failed": [], "notices": [], "lookups": [J42]}


def _unparsed(key: str, number: int) -> str:
    return (
        f"require-linked-issue: the body closes {key}, but GitHub's parsed closing references "
        "for this PR do not include it, so merging will not close it. Check the number, or "
        f'link partial work with "Refs #{number}" (#2145).'
    )


def test_closing_keyword_github_did_not_parse_fails():
    """The text says it closes #42; GitHub's parsed field (re-read three times) says no."""
    assert run("Closes #42", closing=()) == {
        "failed": [_unparsed(J42, 42)],
        "notices": [],
        "lookups": [],
    }


def test_closing_reference_github_parsed_links_without_a_body_keyword():
    """A closing reference GitHub holds from a commit message or the Development sidebar."""
    assert run("Body names no issue.", closing=(J42,)) == LINKED_42


def test_parsed_field_read_late_is_re_read():
    """GitHub fills the field on its second read: the gate waits for it, up to three reads."""
    assert run("Closes #42", closing_reads=((), (J42,))) == LINKED_42
    late = run("Closes #42", closing_reads=((), (), (), (J42,)))
    assert late["failed"] == [_unparsed(J42, 42)]


def test_closing_reference_read_outage_fails_closed():
    assert run("Closes #42", closing=(J42,), graphql_outage=True) == {
        "failed": [
            "require-linked-issue: could not read the PR's closing references (HTTP 502); "
            "re-run the check."
        ],
        "notices": [],
        "lookups": [],
    }


def test_reference_inside_a_comment_or_code_does_not_link():
    """GitHub renders no link there, so the text read skips HTML comments and code."""
    bodies = [
        "<!-- Refs #42 -->",
        "<!--\nRefs #42",  # an unclosed comment hides the rest of the body
        "Use `Refs #42` for partial work.",
        "```\nRefs #42\n```",
        "~~~md\nRefs #42\n",  # an unclosed fence runs to the end
        "<!-- Closes #42 -->",
        "```md\n```js\nRefs #42\n```",  # a fence line with an info string closes nothing
    ]
    wrong = {b: r for b in bodies if (r := run(b)) != BLOCKED}
    assert wrong == {}


def test_reference_outside_comment_and_code_still_links():
    """The rejecting half's neighbour: the same lines with the reference outside them. A `<!--`
    in code or mid-line is text, not an unclosed comment, so it hides nothing after it."""
    bodies = [
        "<!-- note -->\nRefs #42",
        "`code`\n\nRefs #42",
        "```\nx\n```\nRefs #42",
        "Strips `<!--` comments.\n\nRefs #42",
        "```html\n<!--\n```\nRefs #42",
        "a <!-- b\n\nRefs #42",
    ]
    wrong = {b: r for b in bodies if (r := run(b)) != LINKED_42}
    assert wrong == {}


def test_base_off_the_default_branch_reads_closing_keywords_as_text():
    """GitHub parses no closing reference on a PR into another branch (a stacked PR)."""
    assert run("Closes #42", base="feat/stack-root") == {
        **LINKED_42,
        "warnings": [
            "require-linked-issue: base branch feat/stack-root is not the default branch main; "
            "GitHub parses no closing reference there, so the body's closing keywords are read "
            "as text."
        ],
    }


# --- bypasses (AC4: each one passes and names itself in a notice) ---------------------------


def test_bot_author_bypasses_with_notice():
    assert run("bump foo", author="dependabot[bot]") == {
        "failed": [],
        "notices": [
            "require-linked-issue bypassed: bot author — dependabot[bot] cannot author linked issues."
        ],
        "lookups": [],
    }


def test_other_labels_do_not_bypass():
    assert run("trivial change", labels=("priority:medium", "documentation")) == BLOCKED


def test_no_issue_on_its_own_body_line_bypasses_with_notice():
    """AC2 accepting half: the directive on a line of its own, any case, LF or CRLF."""
    bodies = ["Drive-by docs fix.\n\n[no-issue]\n", "Drive-by.\r\n\r\n  [NO-ISSUE]  \r\n"]
    expected = {"failed": [], "notices": [NOTICE_NO_ISSUE], "lookups": []}
    wrong = {b: r for b in bodies if (r := run(b)) != expected}
    assert wrong == {}


def test_no_issue_as_last_title_token_bypasses_with_notice():
    """AC2: the squash commit title carries the marker last, as the commit-msg hook expects."""
    assert run("", title="fix(tests): isolate env [no-issue]") == {
        "failed": [],
        "notices": [NOTICE_NO_ISSUE],
        "lookups": [],
    }


def test_no_issue_inside_prose_does_not_bypass():
    """AC2 rejecting half: the marker quoted or explained is not the directive."""
    cases = [
        ("This PR explains the [no-issue] marker.", "feat: x"),
        ("Use `[no-issue]` for drive-bys.", "feat: x"),
        ("[no-issue] inline doc fix", "feat: x"),
        ("", "docs: explain the [no-issue] escape"),
        ("There is no issue with this change.", "feat: x"),
    ]
    wrong = {c: r for c in cases if (r := run(c[0], title=c[1])) != BLOCKED}
    assert wrong == {}


def test_refactor_title_prefix_bypasses_with_notice():
    expected = {
        "failed": [],
        "notices": [
            "require-linked-issue bypassed: refactor: title prefix — "
            "structural cleanup without a parent issue."
        ],
        "lookups": [],
    }
    titles = ["refactor: split foo", "Refactor(security): narrow", "REFACTOR(api): x"]
    wrong = {t: r for t in titles if (r := run("", title=t)) != expected}
    assert wrong == {}


def test_refactor_outside_the_title_prefix_does_not_bypass():
    titles = ["Refactoring the auth module", "feat: include refactor: in description"]
    wrong = {t: r for t in titles if (r := run("body", title=t)) != BLOCKED}
    assert wrong == {}


# --- D14 (#2055): the lane bot links an issue, always ----------------------------------------


def test_lane_bot_gets_no_no_issue_or_refactor_bypass():
    """AC1-3: every bypass a human may use is refused to osasuwu-bot, in any login case."""
    cases = [
        ("Drive-by.\n\n[no-issue]\n", "fix: x", "osasuwu-bot"),
        ("", "fix(tests): isolate env [no-issue]", "osasuwu-bot"),
        ("", "refactor: split foo", "osasuwu-bot"),
        ("", "refactor(api): narrow", "Osasuwu-Bot"),
        ("No link at all.", "feat: x", "osasuwu-bot"),
    ]
    wrong = {c: r for c in cases if (r := run(c[0], title=c[1], author=c[2])) != BOT_BLOCKED}
    assert wrong == {}


def test_lane_bot_linking_an_issue_passes_without_a_bypass_notice():
    """AC4: the link is what passes it — the [no-issue] line and refactor: title are ignored."""
    result = run(
        "Closes #42\n\n[no-issue]\n", title="refactor: x", author="osasuwu-bot", closing=(J42,)
    )
    assert result == {"failed": [], "notices": [], "lookups": ["Osasuwu/jarvis#42"]}


def test_missing_lane_bot_login_fails_closed():
    """AC7: without the login the deny rule cannot apply, so no bypass is granted to anyone."""
    expected = {
        "failed": [
            "require-linked-issue: LANE_BOT_LOGIN is empty; the step must set it so the "
            "D14 deny rule (#2055) can apply."
        ],
        "notices": [],
        "lookups": [],
    }
    assert run("Drive-by.\n\n[no-issue]\n", step_env={}) == expected


# --- #2082: priority:critical counts only when a human other than the author applied it ------

CRITICAL = ("priority:critical",)


def _label_event(kind: str, login: str, actor_type: str = "User", label: str = "priority:critical"):
    return {"event": kind, "label": {"name": label}, "actor": {"login": login, "type": actor_type}}


def _critical_bypass(login: str) -> dict:
    return {
        "failed": [],
        "notices": [
            f"require-linked-issue bypassed: priority:critical — hotfix label applied by {login}."
        ],
        "lookups": [],
    }


def _refused(reason: str) -> str:
    return (
        f"require-linked-issue: priority:critical bypass refused — {reason}; only a label "
        "applied by a human other than the PR author counts (#2082)."
    )


def _blocked_refused(reason: str, failed: str = NO_LINK) -> dict:
    return {"failed": [failed], "notices": [], "lookups": [], "warnings": [_refused(reason)]}


def test_priority_critical_applied_by_another_human_bypasses_with_notice():
    """AC1 accepting half: the hotfix path stays for humans, on a human's PR and on the bot's."""
    cases = [("Osasuwu", "maintainer-x"), ("osasuwu-bot", "Osasuwu")]
    wrong = {}
    for author, labeller in cases:
        events = (_label_event("labeled", labeller),)
        result = run("urgent", labels=CRITICAL, author=author, events=events)
        if result != _critical_bypass(labeller):
            wrong[(author, labeller)] = result
    assert wrong == {}


def test_lane_bot_applied_priority_critical_does_not_bypass():
    """AC2: the bot labelling its own PR (the #2082 replay) or a human's PR gets no bypass."""
    bot_pr = run(
        "urgent", labels=CRITICAL, author="osasuwu-bot",
        events=(_label_event("labeled", "osasuwu-bot"),),
    )  # fmt: skip
    assert bot_pr == _blocked_refused(
        "applied by bot account osasuwu-bot", failed=BOT_BLOCKED["failed"][0]
    )
    human_pr = run("urgent", labels=CRITICAL, events=(_label_event("labeled", "Osasuwu-Bot"),))
    assert human_pr == _blocked_refused("applied by bot account Osasuwu-Bot")


def test_app_bot_applied_priority_critical_does_not_bypass():
    """AC1: a GitHub App (actor type Bot) is a bot account whatever its login."""
    event = _label_event("labeled", "github-actions[bot]", actor_type="Bot")
    assert run("urgent", labels=CRITICAL, events=(event,)) == _blocked_refused(
        "applied by bot account github-actions[bot]"
    )


def test_author_self_applied_priority_critical_does_not_bypass():
    """AC1: the PR author labelling their own PR is not a second human, in any login case."""
    event = _label_event("labeled", "osasuwu")
    assert run("urgent", labels=CRITICAL, author="Osasuwu", events=(event,)) == _blocked_refused(
        "applied by the PR author osasuwu"
    )


def test_most_recent_labeled_event_for_the_label_decides():
    """AC2: human-applied, removed, bot re-applied → refused; the reverse → bypass. Events for
    other labels do not count."""
    human_then_bot = (
        _label_event("labeled", "maintainer-x"),
        _label_event("unlabeled", "osasuwu-bot"),
        _label_event("labeled", "osasuwu-bot"),
    )
    assert run("urgent", labels=CRITICAL, events=human_then_bot) == _blocked_refused(
        "applied by bot account osasuwu-bot"
    )
    bot_then_human = (
        _label_event("labeled", "osasuwu-bot"),
        _label_event("unlabeled", "maintainer-x"),
        _label_event("labeled", "maintainer-x"),
        _label_event("labeled", "osasuwu-bot", label="documentation"),
    )
    assert run("urgent", labels=CRITICAL, events=bot_then_human) == _critical_bypass("maintainer-x")


def test_label_events_past_the_first_page_are_read():
    """AC2 pagination: the bot's re-apply sits on page 2 behind 120 other events."""
    filler = tuple(_label_event("labeled", "maintainer-x", label=f"l{i}") for i in range(120))
    events = (
        _label_event("labeled", "maintainer-x"),
        *filler,
        _label_event("unlabeled", "osasuwu-bot"),
        _label_event("labeled", "osasuwu-bot"),
    )
    assert run("urgent", labels=CRITICAL, events=events) == _blocked_refused(
        "applied by bot account osasuwu-bot"
    )


def test_label_events_outage_fails_closed():
    """AC2: an unreadable event list is no verified human labeller, so no bypass."""
    result = run(
        "urgent", labels=CRITICAL, events=(_label_event("labeled", "maintainer-x"),),
        events_outage=True,
    )  # fmt: skip
    assert result == _blocked_refused("could not read the PR's label events (HTTP 502)")


def test_label_with_no_labeled_event_does_not_bypass():
    """AC2: a label no `labeled` event accounts for has no verified labeller."""
    events = (_label_event("labeled", "maintainer-x", label="documentation"),)
    assert run("urgent", labels=CRITICAL, events=events) == _blocked_refused(
        "no labeled event names who applied it"
    )


def test_refused_priority_critical_still_passes_on_a_linked_issue():
    """A refused label only removes the bypass: a PR that links its issue stays green."""
    events = (_label_event("labeled", "osasuwu-bot"),)
    result = run("Closes #42", labels=CRITICAL, author="osasuwu-bot", events=events, closing=(J42,))
    assert result == {
        "failed": [],
        "notices": [],
        "lookups": ["Osasuwu/jarvis#42"],
        "warnings": [_refused("applied by bot account osasuwu-bot")],
    }


# --- absorbed slices (#1178): a `(#N)` commit headline the body does not link ----------------

INCIDENT_1173 = (
    "feat(agents): executor lane (#1169)",
    "feat(deslop): diff_gate (#1159)",
    "feat(skills): Fowler-12 self-review (#1155)",
)
INCIDENT_ISSUES = ("Osasuwu/jarvis#1169", "Osasuwu/jarvis#1159", "Osasuwu/jarvis#1155")
CLOSES_1169 = ("Osasuwu/jarvis#1169",)  # what GitHub parses from "Closes #1169" (#2145)


def _orphaned(*keys: str) -> str:
    return (
        "require-linked-issue: commit headlines reference open issue(s) the PR body does not "
        f"link: {', '.join(keys)}. If the PR ships an issue's whole scope, add a closing line "
        '("Closes #N") for it; if the reference is not an absorbed slice, link it with '
        '"Refs #N" (docs/reference/pr-issue-linkage.md, #1178).'
    )


def test_incident_1173_three_slices_one_closes_line_flags_the_other_two():
    """AC1/AC2/AC6: the #1173 shape — 3 slice commits, body closes 1 → 2 named as orphaned."""
    result = run("Closes #1169", commits=INCIDENT_1173, issues=INCIDENT_ISSUES, closing=CLOSES_1169)
    assert result == {
        "failed": [_orphaned("#1159", "#1155")],
        "notices": [],
        "lookups": ["Osasuwu/jarvis#1169", "Osasuwu/jarvis#1159", "Osasuwu/jarvis#1155"],
    }


def test_every_closing_keyword_in_the_body_covers_a_headline_ref():
    """AC1: each keyword variant counts as listing the slice. Read on a PR into another branch,
    so the body's text links and GitHub's parsed field cannot stand in for it (#2145)."""
    for kw in ("close", "closed", "fix", "fixed", "resolve", "resolved", "Resolves:"):
        body = f"Closes #1169\n{kw} #1159\n{kw} #1155"
        result = run(body, commits=INCIDENT_1173, issues=INCIDENT_ISSUES, base="feat/stack-root")
        assert result["failed"] == [], kw


def test_refs_line_is_the_escape_hatch_for_a_non_absorbed_ref():
    """AC3: `Refs #N` states the ref is not an absorbed slice, and the check accepts it."""
    body = "Closes #1169\nRefs #1159\nRefs #1155"
    result = run(body, commits=INCIDENT_1173, issues=INCIDENT_ISSUES, closing=CLOSES_1169)
    assert result["failed"] == []


def test_headline_ref_to_a_closed_issue_or_a_pull_request_passes():
    """AC4: back-references (closed issues, and PR numbers from squash titles) are not slices."""
    result = run(
        "Closes #1169",
        closing=CLOSES_1169,
        commits=INCIDENT_1173,
        issues=INCIDENT_ISSUES,
        closed=("Osasuwu/jarvis#1159",),
        pulls=("Osasuwu/jarvis#1155",),
    )
    assert result == {
        "failed": [],
        "notices": [],
        "lookups": ["Osasuwu/jarvis#1169", "Osasuwu/jarvis#1159", "Osasuwu/jarvis#1155"],
    }


def test_cross_repo_headline_ref_warns_and_does_not_fail():
    """AC5: `owner/other#N` in a headline is warned about, never failed on."""
    result = run("Closes #42", commits=("feat: port helper (Other/proj#9)",), closing=(J42,))
    assert result == {
        "failed": [],
        "notices": [],
        "lookups": ["Osasuwu/jarvis#42"],
        "warnings": [
            "require-linked-issue: commit headlines reference issue(s) in another repo: "
            "Other/proj#9. A closing keyword does not reliably close a foreign issue; close "
            "it by hand if this PR ships it (docs/reference/pr-issue-linkage.md)."
        ],
    }


def test_ref_only_in_a_commit_body_is_not_a_headline_ref():
    """AC1: only the headline (first line) is read — a body mention is not an absorbed slice."""
    commit = "feat: x (#42)\n\nfollow-up to (#1159)"
    result = run(
        "Closes #42",
        commits=(commit,),
        issues=("Osasuwu/jarvis#42", "Osasuwu/jarvis#1159"),
        closing=(J42,),
    )
    assert result == {"failed": [], "notices": [], "lookups": ["Osasuwu/jarvis#42"]}


def test_headline_ref_to_a_missing_issue_is_skipped():
    """A `(#N)` that resolves to nothing (404) is not a slice this PR can close."""
    result = run("Closes #42", commits=("feat: x (#9999)",), closing=(J42,))
    assert result == {
        "failed": [],
        "notices": [],
        "lookups": ["Osasuwu/jarvis#42", "Osasuwu/jarvis#9999"],
    }


def test_headline_ref_lookup_outage_fails_closed():
    """A non-404 lookup error is not evidence the ref is closed: the gate fails, not passes."""
    result = run(
        "Closes #42",
        closing=(J42,),
        commits=("feat: x (#1159)",),
        issues=("Osasuwu/jarvis#42", "Osasuwu/jarvis#1159"),
        outages=("Osasuwu/jarvis#1159",),
    )
    assert result == {
        "failed": [
            "require-linked-issue: could not read commit-headline issue #1159 (HTTP 502); "
            "re-run the check."
        ],
        "notices": [],
        "lookups": ["Osasuwu/jarvis#42", "Osasuwu/jarvis#1159"],
    }
