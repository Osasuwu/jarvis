"""Frontier mode for /triage: bucket every open issue of a repo by what can move now.

Read-only. One paginated GraphQL query fetches every open issue with its labels, body,
milestone, native `blockedBy` edges and open closing PRs; `bucket()` sorts them; the report
goes to stdout. Nothing is written to GitHub: the only call is `gh api graphql` with QUERY,
and `run_query()` refuses any document that is not a `query`. Procedure and bucket rules:
FRONTIER.md.

    python frontier.py <owner>/<repo> [--json]

Exit 0: report printed. Exit 2: usage error, or `gh` failed or returned something that is not
the expected JSON - never a partial report.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Callable

# The readiness vocabulary (Osasuwu/jarvis#2073): the default label names of these skills. A repo
# that has no status: label gets a warning, not a silent "nothing is ready".
READY = "status:ready"
IN_FLIGHT_STATUS = ("status:in-progress", "status:review", "status:rework-in-progress")
HUMAN_ONLY = "afk:3-human"
# The AFK class (/triage §1a, /to-tickets §3a): a label where the repo has it, else an
# `AFK class: N` body line. Only class 1 and 2 may go to an unattended agent;
# an issue with no class is unclassified (Osasuwu/jarvis docs/decisions/2026-Q4.md D6), never
# agent-ready.
CLASS_LABELS = {"afk:1-auto": 1, "afk:2-plan": 2, HUMAN_ONLY: 3}
_CLASS_LINE = re.compile(r"^[ \t>*_\-]*AFK class:[*_ \t]*([123])\b", re.IGNORECASE | re.MULTILINE)
# The Q4 "yes" owner-confirmation marker /to-tickets §3a names: no class, but for the user.
UNSAFE_FOR_AFK = "unsafe-for-afk"
# The state where the repo uses no status: label at all (no open issue carries one): the
# "startable now" test of /file-issue step 5, an `## Acceptance criteria` section with a
# checkbox line, or for a bug a Repro section and an Expected section.
_HEADING = re.compile(r"^\s*(#{1,6})\s+(.*?)\s*#*\s*$")
_CHECKBOX = re.compile(r"^\s*[-*]\s+\[[ xX]\](?:\s|$)")
# Any indent: a fence inside a list item sits 4+ spaces in, and stripping too much is the safe side.
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
# An HTML comment, one line or several; an unclosed one runs to the end (the safe side).
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
NEEDS_HUMAN = "needs-human"
# needs-* label -> where the node goes next. Any other needs-* label is still a decision node.
ROUTES = {
    "needs-grill": "/grill",
    "needs-research": "/research",
    "needs-prd": "/to-spec",
    "needs-prototype": "a /prototype session",
    "needs-plan": "the planner (/implement step 2a)",
    "needs-triage": "/triage",
    "needs-info": "the reporter",
}

BUCKETS = (
    "frontier",
    "unclassified",
    "blocked",
    "needs_human",
    "decision",
    "in_flight",
    "not_ready",
    "prose_blocked",
)

PAGE_SIZE = 50
EDGE_PAGE = 50
LABEL_PAGE = 50
PR_PAGE = 10

QUERY = f"""
query($owner: String!, $name: String!, $cursor: String) {{
  repository(owner: $owner, name: $name) {{
    issues(states: OPEN, first: {PAGE_SIZE}, after: $cursor, orderBy: {{field: CREATED_AT, direction: ASC}}) {{
      pageInfo {{ hasNextPage endCursor }}
      nodes {{
        number
        title
        createdAt
        body
        milestone {{ title }}
        labels(first: {LABEL_PAGE}) {{ totalCount nodes {{ name }} }}
        blockedBy(first: {EDGE_PAGE}) {{
          totalCount
          nodes {{ number state title repository {{ nameWithOwner }} }}
        }}
        closedByPullRequestsReferences(first: {PR_PAGE}, includeClosedPrs: false) {{
          totalCount
          nodes {{ number state isDraft repository {{ nameWithOwner }} }}
        }}
      }}
    }}
  }}
}}
"""


class FetchError(RuntimeError):
    pass


def gh_graphql(args: list[str]) -> str:
    """Run `gh api graphql <args>` and return stdout. Text mode, so no stray `\\r` reaches JSON."""
    r = subprocess.run(
        ["gh", "api", "graphql", *args], capture_output=True, text=True, encoding="utf-8"
    )
    if r.returncode != 0:
        raise FetchError(f"gh api graphql failed (exit {r.returncode}): {r.stderr.strip()}")
    return r.stdout


def run_query(
    document: str, variables: dict[str, str], gh: Callable[[list[str]], str] = gh_graphql
) -> dict:
    """Send one GraphQL document. Anything but a `query` is refused before `gh` runs."""
    if not re.match(r"\s*query\b", document):
        raise FetchError(
            "refusing a GraphQL document that is not a query: frontier mode is read-only"
        )
    args = ["-f", f"query={document}"]
    for key, value in variables.items():
        args += ["-f", f"{key}={value}"]
    out = gh(args)
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        raise FetchError(f"gh returned non-JSON output: {out[:200]!r}") from exc
    if data.get("errors"):
        raise FetchError(f"GraphQL errors: {data['errors']}")
    return data


def fetch(repo: str, gh: Callable[[list[str]], str] = gh_graphql) -> list[dict]:
    """Every open issue of `repo`, oldest first, across all pages."""
    owner, _, name = repo.partition("/")
    if not owner or not name:
        raise FetchError(f"expected <owner>/<repo>, got {repo!r}")
    issues: list[dict] = []
    cursor = None
    while True:
        variables = {"owner": owner, "name": name}
        if cursor:
            variables["cursor"] = cursor
        data = run_query(QUERY, variables, gh)
        repository = (data.get("data") or {}).get("repository")
        if repository is None:
            raise FetchError(f"repository {repo} not found or not readable")
        page = repository["issues"]
        issues.extend(page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            return issues
        cursor = page["pageInfo"]["endCursor"]


REST_NOTE = (
    "read over REST (GitHub GraphQL is refused in cloud sessions): open closing PRs are the open PRs "
    "whose body names the issue with a closing keyword; a PR linked only in the sidebar is not seen"
)
CLOSING = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+"
    r"(?:(?:https://github\.com/)?([\w.-]+/[\w.-]+)(?:#|/issues/))?#?(\d+)\b",
    re.IGNORECASE,
)


def gh_rest_get(path: str) -> str:
    """`gh api <path>` (GET only) and its stdout."""
    r = subprocess.run(
        ["gh", "api", "-X", "GET", path], capture_output=True, text=True, encoding="utf-8"
    )
    if r.returncode != 0:
        raise FetchError(f"gh api {path} failed (exit {r.returncode}): {r.stderr.strip()}")
    return r.stdout


def _rest_pages(path: str, get: Callable[[str], str]) -> list[dict]:
    out: list[dict] = []
    page = 1
    while True:
        sep = "&" if "?" in path else "?"
        try:
            items = json.loads(get(f"{path}{sep}per_page=100&page={page}") or "[]")
        except json.JSONDecodeError as exc:
            raise FetchError(f"gh returned non-JSON output for {path}") from exc
        if not isinstance(items, list):
            raise FetchError(f"expected a list from {path}, got {type(items).__name__}")
        out.extend(items)
        if len(items) < 100:
            return out
        page += 1


def _repo_of(api_url: str, default: str) -> str:
    m = re.search(r"/repos/([^/]+/[^/]+)", api_url or "")
    return m.group(1) if m else default


def fetch_rest(repo: str, get: Callable[[str], str] = gh_rest_get) -> list[dict]:
    """The same nodes as fetch(), read with REST GETs: the open issues, each issue's `blocked_by`
    dependencies, and the open PRs (for closing references). For a session where GraphQL is refused."""
    owner, _, name = repo.partition("/")
    if not owner or not name:
        raise FetchError(f"expected <owner>/<repo>, got {repo!r}")
    raw = [
        i
        for i in _rest_pages(f"repos/{repo}/issues?state=open&sort=created&direction=asc", get)
        if not i.get("pull_request")
    ]
    closing: dict[int, list[dict]] = {}
    for pr in _rest_pages(f"repos/{repo}/pulls?state=open", get):
        for m in CLOSING.finditer(pr.get("body") or ""):
            if m.group(1) and m.group(1).lower() != repo.lower():
                continue
            refs = closing.setdefault(int(m.group(2)), [])
            if all(r["number"] != pr["number"] for r in refs):
                refs.append(
                    {
                        "number": pr["number"],
                        "state": "OPEN",
                        "isDraft": bool(pr.get("draft")),
                        "repository": {"nameWithOwner": repo},
                    }
                )
    issues = []
    for i in raw:
        blockers = _rest_pages(f"repos/{repo}/issues/{i['number']}/dependencies/blocked_by", get)
        labels = [{"name": lab.get("name", "")} for lab in i.get("labels") or []]
        prs = closing.get(i["number"], [])
        issues.append(
            {
                "number": i["number"],
                "title": i.get("title", ""),
                "createdAt": i.get("created_at"),
                "body": i.get("body"),
                "milestone": {"title": i["milestone"]["title"]} if i.get("milestone") else None,
                "labels": {"totalCount": len(labels), "nodes": labels},
                "blockedBy": {
                    "totalCount": len(blockers),
                    "nodes": [
                        {
                            "number": b["number"],
                            "state": (b.get("state") or "").upper(),
                            "title": b.get("title", ""),
                            "repository": {
                                "nameWithOwner": _repo_of(b.get("repository_url", ""), repo)
                            },
                        }
                        for b in blockers
                    ],
                },
                "closedByPullRequestsReferences": {"totalCount": len(prs), "nodes": prs},
            }
        )
    return issues


_HEADING_BLOCKER = re.compile(r"^\s*#{1,6}\s*blocked\s+(?:by|on)\b[\s:*_]*(.*)$", re.IGNORECASE)
_LINE_BLOCKER = re.compile(r"^[ \t>*_\-]*blocked\s+(?:by|on)\b[\s:*_]*(.*)$", re.IGNORECASE)
_NONE = re.compile(r"^[\s>*_\-:.]*(?:none|nothing|n/?a)\b", re.IGNORECASE)


def prose_blocker(body: str | None) -> str | None:
    """The body line that states a blocker in prose, or None.

    Counts a `Blocked by/on` line ("Blocked on: X", "**Blocked by:** X") and a `## Blocked by`
    heading with something under it. "None" in either place is not a blocker.
    """
    lines = [line.strip() for line in (body or "").splitlines()]
    for i, line in enumerate(lines):
        match = _HEADING_BLOCKER.match(line) or _LINE_BLOCKER.match(line)
        if not match:
            continue
        content = match.group(1).strip()
        if not content:
            content = next((later for later in lines[i + 1 :] if later), "")
            if re.match(r"#{1,6}\s", content):
                continue  # the next thing is another heading: an empty section
        if content and not _NONE.match(content):
            return line if match.group(1).strip() else f"{line} {content}"
    return None


def _unfenced(body: str | None) -> list[str]:
    """The body's lines outside fenced code blocks: a quoted template or example is not the issue's own."""
    out, fence = [], None
    for line in (body or "").splitlines():
        match = _FENCE.match(line)
        if fence:
            # CommonMark: closed only by the same character, at least as long, and nothing after it
            if (
                match
                and match.group(1)[0] == fence[0]
                and len(match.group(1)) >= len(fence)
                and not match.group(2).strip()
            ):
                fence = None
        elif match:
            fence = match.group(1)
        else:
            out.append(line)
    return out


def afk_classes(labels: list[str], body: str | None) -> set[int]:
    """Every AFK class the issue states, by label and by `AFK class:` body line."""
    found = {CLASS_LABELS[label] for label in labels if label in CLASS_LABELS}
    found.update(int(m.group(1)) for m in _CLASS_LINE.finditer("\n".join(_unfenced(body))))
    return found


def _sections(body: str | None) -> dict[str, list[str]]:
    """Lowercased heading -> its lines, a section ending at the next heading of its level or higher."""
    sections: dict[str, list[str]] = {}
    open_: list[tuple[int, str]] = []
    for line in _unfenced(body):
        heading = _HEADING.match(line)
        if heading:
            level = len(heading.group(1))
            open_ = [(lv, name) for lv, name in open_ if lv < level]
            open_.append((level, heading.group(2).strip().lower()))
            sections.setdefault(open_[-1][1], [])
            continue
        for _, name in open_:
            sections[name].append(line)
    return sections


def startable(body: str | None) -> bool:
    """/file-issue step 5's "startable now": an acceptance-criteria checkbox, or a filled Repro + Expected
    pair (the form /file-issue writes for a bug). An HTML comment, on one line or several, fills nothing."""
    sections = _sections(body)
    criteria = [lines for name, lines in sections.items() if name.startswith("acceptance criteria")]
    if any(_CHECKBOX.match(line) for lines in criteria for line in lines):
        return True

    def filled(prefix: str) -> bool:
        return any(
            _COMMENT.sub("", "\n".join(lines)).strip()
            for name, lines in sections.items()
            if name.startswith(prefix)
        )

    return filled("repro") and filled("expected")


def _ref(node: dict, repo: str) -> str:
    other = node["repository"]["nameWithOwner"]
    return f"#{node['number']}" if other == repo else f"{other}#{node['number']}"


def _labels(issue: dict) -> list[str]:
    return [label["name"] for label in issue["labels"]["nodes"]]


def bucket(issues: list[dict], repo: str) -> dict:
    """Sort open issues into buckets. Pure: raw GraphQL nodes in, plain data out.

    Precedence, first match wins (FRONTIER.md): in-flight, decision node, needs-human label,
    open native blocker, not ready, prose blocker without a native edge, class 3, no class 1
    or 2 (unclassified), frontier. Not ready is "no status:ready" where an open issue carries a
    status: label, else not startable (no acceptance-criteria checkbox, no Repro + Expected).
    """
    issues = sorted(issues, key=lambda i: (i.get("createdAt") or "", i["number"]))
    # ref -> open refs it is blocked by. Only open issues of this repo have known blockers; an
    # open blocker outside the fetched set (another repo) is a node with none.
    open_blockers = {
        f"#{i['number']}": [_ref(b, repo) for b in i["blockedBy"]["nodes"] if b["state"] == "OPEN"]
        for i in issues
    }
    warnings: list[str] = []
    # A repo whose open issues carry no status: label at all does not use the state labels: there
    # the state is /file-issue's "startable now" test. Any status label, an in-flight one included,
    # means the repo uses them.
    uses_ready = any(label.startswith("status:") for i in issues for label in _labels(i))

    def heads(ref: str) -> list[str]:
        found, seen, stack = set(), set(), list(open_blockers.get(ref, []))
        while stack:
            node = stack.pop()
            if node in seen:
                continue
            seen.add(node)
            above = open_blockers.get(node, [])
            if above:
                stack.extend(above)
            else:
                found.add(node)
        return sorted(found, key=_sort_key)

    buckets: dict[str, list[dict]] = {name: [] for name in BUCKETS}
    no_milestone = []
    for issue in issues:
        ref = f"#{issue['number']}"
        labels = _labels(issue)
        for field, noun in (
            ("blockedBy", "edges"),
            ("labels", "labels"),
            ("closedByPullRequestsReferences", "closing PRs"),
        ):
            shown, total = len(issue[field]["nodes"]), issue[field].get("totalCount", 0)
            if total > shown:
                warnings.append(
                    f"#{issue['number']}: {field} shows {shown} of {total} {noun}; the rest were not read"
                )
        blocked_on = open_blockers[ref]
        chain_heads = heads(ref) if blocked_on else []
        blocked_text = (
            f"blocked on {', '.join(blocked_on)}; chain head {', '.join(chain_heads) or '(cycle)'}"
            if blocked_on
            else ""
        )
        prose = None if issue["blockedBy"]["nodes"] else prose_blocker(issue.get("body"))
        statuses = [label for label in labels if label.startswith("status:")]
        in_flight = [label for label in labels if label in IN_FLIGHT_STATUS]
        open_prs = [
            _ref(pr, repo)
            for pr in issue["closedByPullRequestsReferences"]["nodes"]
            if pr["state"] == "OPEN"
        ]
        needs = [label for label in labels if label.startswith("needs-") and label != NEEDS_HUMAN]
        classes = afk_classes(labels, issue.get("body"))

        if in_flight or open_prs:
            name, reason = "in_flight", "; ".join(in_flight + [f"open PR {pr}" for pr in open_prs])
        elif needs:
            routes = [
                f"{label} → {ROUTES.get(label, 'the route in the repo rules file')}"
                for label in needs
            ]
            name, reason = "decision", "; ".join(routes + ([blocked_text] if blocked_text else []))
        elif NEEDS_HUMAN in labels or any(label.lower() == UNSAFE_FOR_AFK for label in labels):
            marker = (
                NEEDS_HUMAN
                if NEEDS_HUMAN in labels
                else next(l for l in labels if l.lower() == UNSAFE_FOR_AFK)
            )
            name, reason = (
                "needs_human",
                "; ".join([marker] + ([blocked_text] if blocked_text else [])),
            )
        elif blocked_on:
            name, reason = "blocked", blocked_text
        elif uses_ready and (READY not in statuses or len(statuses) > 1):
            other = [s for s in statuses if s != READY]
            name, reason = "not_ready", ", ".join(other) if other else f"no {READY}"
        elif not uses_ready and not startable(issue.get("body")):
            name, reason = "not_ready", "no acceptance-criteria checkbox, no Repro + Expected"
        elif prose:
            name, reason = "prose_blocked", f"prose blocker, no native edge: {prose}"
        elif 3 in classes:
            via = HUMAN_ONLY if HUMAN_ONLY in labels else "AFK class: 3"
            name, reason = "needs_human", f"{via}: ready, but for a human"
        elif len(classes) != 1:
            why = (
                "conflicting AFK classes " + "/".join(map(str, sorted(classes)))
                if classes
                else "no AFK class"
            )
            name, reason = "unclassified", f"{why} → /triage §1a"
        else:
            name, reason = "frontier", ""
        flags = (
            [f"prose blocker, no native edge: {prose}"] if prose and name != "prose_blocked" else []
        )
        milestone = (issue.get("milestone") or {}).get("title")
        buckets[name].append(
            {
                "number": issue["number"],
                "title": issue["title"],
                "milestone": milestone,
                "reason": reason,
                "blocked_on": blocked_on,
                "heads": chain_heads,
                "flags": flags,
            }
        )
        if milestone is None:
            no_milestone.append({"number": issue["number"], "bucket": name})

    if not uses_ready:
        warnings.append(
            "no open issue carries a status: label: this repo may not use the state labels, so ready is read as "
            "an ## Acceptance criteria checkbox, or a bug's Repro + Expected (FRONTIER.md)"
        )
    return {
        "repo": repo,
        "buckets": buckets,
        "no_milestone": no_milestone,
        "chains": _chains(open_blockers),
        "warnings": warnings,
    }


def _sort_key(ref: str) -> tuple:
    repo, _, number = ref.rpartition("#")
    return (repo, int(number))


def _chains(open_blockers: dict[str, list[str]]) -> list[dict]:
    """The longest open dependency chain from each head that holds at least one open issue."""
    below: dict[str, list[str]] = {}
    for blocked, blockers in open_blockers.items():
        for blocker in blockers:
            below.setdefault(blocker, []).append(blocked)
    roots = [ref for ref in below if not open_blockers.get(ref)]

    def longest(ref: str, path: frozenset) -> list[str]:
        best: list[str] = []
        for child in sorted(below.get(ref, []), key=_sort_key):
            if child in path:
                continue  # a cycle: stop here rather than loop
            candidate = longest(child, path | {child})
            if len(candidate) > len(best):
                best = candidate
        return [ref, *best]

    def held(ref: str) -> int:
        seen, stack = set(), list(below.get(ref, []))
        while stack:
            node = stack.pop()
            if node not in seen:
                seen.add(node)
                stack.extend(below.get(node, []))
        return len(seen)

    chains = [{"chain": longest(root, frozenset({root})), "holds": held(root)} for root in roots]
    return sorted(chains, key=lambda c: (-len(c["chain"]), _sort_key(c["chain"][0])))


TITLES = {
    "frontier": ("Frontier — ready now, safe to take unattended", "frontier"),
    "unclassified": ("Unclassified — ready, but no AFK class: /triage §1a first", "unclassified"),
    "blocked": ("Blocked — open native edge", "blocked"),
    "needs_human": ("Needs a human", "needs-human"),
    "decision": ("Decision nodes — route to their skill", "decision"),
    "in_flight": ("In flight", "in-flight"),
    "not_ready": ("Not ready", "not-ready"),
    "prose_blocked": ("Prose blocker without a native edge", "prose-blocked"),
}


def _line(item: dict) -> str:
    where = item["milestone"] or "no milestone"
    tail = "; ".join(filter(None, [item["reason"], *item["flags"]]))
    return f"- #{item['number']} {item['title']} ({where})" + (f" — {tail}" if tail else "")


def render(result: dict) -> str:
    buckets = result["buckets"]
    counts = ", ".join(f"{len(buckets[name])} {TITLES[name][1]}" for name in BUCKETS)
    out = [f"# Frontier — {result['repo']}: {counts}", ""]
    for name in BUCKETS:
        out.append(f"## {TITLES[name][0]} ({len(buckets[name])})")
        out.extend(_line(item) for item in buckets[name])
        out.append("")
    by_number = {i["number"]: i for items in buckets.values() for i in items}
    out.append(f"## No milestone ({len(result['no_milestone'])})")
    out.extend(
        f"- #{entry['number']} {by_number[entry['number']]['title']} — {TITLES[entry['bucket']][1]}"
        for entry in result["no_milestone"]
    )
    out.append("")
    out.append(f"## Critical path ({len(result['chains'])})")
    out.extend(
        f"- {' → '.join(c['chain'])} (holds {c['holds']} open issues)" for c in result["chains"]
    )
    out.append("")
    if result["warnings"]:
        out.append("## Warnings")
        out.extend(f"- {warning}" for warning in result["warnings"])
        out.append("")
    out.append("Decision nodes are not implementation work: never dispatch one as-is.")
    return "\n".join(out)


def main(
    argv: list[str],
    gh: Callable[[list[str]], str] = gh_graphql,
    rest_get: Callable[[str], str] = gh_rest_get,
) -> int:
    args = [a for a in argv if a != "--json"]
    if len(args) != 1:
        print("usage: python frontier.py <owner>/<repo> [--json]", file=sys.stderr)
        return 2
    try:
        if (
            os.environ.get("CLAUDE_CODE_REMOTE") == "true"
        ):  # a cloud session: GraphQL is refused there
            result = bucket(fetch_rest(args[0], rest_get), args[0])
            result["warnings"].append(REST_NOTE)
        else:
            result = bucket(fetch(args[0], gh), args[0])
    except (FetchError, KeyError, TypeError) as exc:
        print(f"frontier: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=1, ensure_ascii=False) if "--json" in argv else render(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
