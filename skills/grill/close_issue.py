"""Write a grill's result into its issue and take `needs-grill` off.

    python close_issue.py --repo OWNER/REPO --issue N --file RESULT.md

RESULT.md holds `## Decisions` and either `## Acceptance criteria` or `## Search plan`; nothing else
is sent. In the issue, lines of `## Decisions` that are not there yet are added under the ones that
are, so an earlier grill's decisions stay; the other section replaces the one of the same name. A
section the issue does not have goes to its end. The rest of the body is left as it was. A second run
with the same file changes nothing.

A script and not a step in prose, because the prose step did not happen: of 7 issues written by a
grill none had the `## Decisions` heading that `/implement` reads, and `needs-grill`, which keeps
`/orchestrate` away from the issue, was promised off and left on in 3 of 8.

Only `gh api` calls: `gh issue edit` does not run in cloud sessions. The label goes last, once the
body read back from GitHub holds the result, so an issue without the label always has the decisions.

Exit codes: 0 done; 1 GitHub refused or did not keep the text; 2 the file or the arguments are wrong.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

LABEL = "needs-grill"
DECISIONS = "decisions"
RESULTS = ("acceptance criteria", "search plan")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")

Gh = Callable[[list[str], "str | None"], str]


class GhError(Exception):
    pass


def gh_api(args: list[str], stdin: str | None = None) -> str:
    r = subprocess.run(
        ["gh", "api", *args], input=stdin, capture_output=True, text=True, encoding="utf-8"
    )
    if r.returncode != 0:
        raise GhError(f"gh api {' '.join(args)}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout


def sections(text: str) -> list[tuple[str, str]]:
    """(heading line, its text up to the next `#` or `##` heading). The first pair has no heading.

    A `## ` line inside a code fence is text."""
    out: list[tuple[str, list[str]]] = [("", [])]
    fence = ""
    for line in text.split("\n"):
        mark = FENCE.match(line)
        if mark and not fence:
            fence = mark.group(1)
        elif mark and mark.group(1).startswith(fence) and not line.strip().strip(fence[0]):
            fence = ""
        elif not fence and re.match(r"##? \S", line):
            out.append((line, []))
            continue
        out[-1][1].append(line)
    return [(head, "\n".join(body)) for head, body in out]


def title(head: str) -> str:
    return head.lstrip("#").strip().lower()


def is_named(head: str, name: str) -> bool:
    """`## Decisions (from the grill)` is the decisions section, as `/implement` reads it: by prefix.
    `## Decisions & Alternatives` and `## Decisions taken while unattended` are other sections."""
    rest = title(head).removeprefix(name)
    return (
        head.startswith("## ")
        and title(head).startswith(name)
        and (not rest or rest.lstrip()[0] in "(:—-")
    )


def read_result(text: str) -> dict[str, str]:
    """The two sections of the result, by name. ValueError says what is missing or in the way."""
    found: dict[str, str] = {}
    for head, body in sections(text):
        name = next((n for n in (DECISIONS, *RESULTS) if is_named(head, n)), None)
        if name is None:
            if head or body.strip():
                raise ValueError(
                    f"only the result goes into the issue, and this is not part of it: {head or body.strip()[:60]!r}"
                )
        elif name in found:
            raise ValueError(f"two sections named {name!r}")
        elif not body.strip():
            raise ValueError(f"the section {name!r} is empty")
        else:
            found[name] = body.strip("\n")
    if DECISIONS not in found:
        raise ValueError("no `## Decisions` section")
    if sum(name in found for name in RESULTS) != 1:
        raise ValueError(
            "one of `## Acceptance criteria` and `## Search plan` is needed, and not both"
        )
    return found


def merge(issue: str, result: dict[str, str]) -> str:
    """The issue's body with the result in it."""
    parts = sections(issue)
    for name, new in result.items():
        at = next((i for i, (head, _) in enumerate(parts) if is_named(head, name)), None)
        if at is None:
            parts[-1] = (parts[-1][0], parts[-1][1].rstrip("\n") + "\n")
            parts.append((f"## {name.capitalize()}", f"\n{new}\n"))
            continue
        head, old = parts[at]
        if name == DECISIONS:
            here = {line.strip() for line in old.split("\n")}
            added = "\n".join(
                line for line in new.split("\n") if line.strip() and line.strip() not in here
            )
            if not added:
                continue
            new = f"{old.strip(chr(10))}\n{added}" if old.strip() else added
        parts[at] = (head, f"\n{new}\n")
    return "\n".join(f"{head}\n{body}" if head else body for head, body in parts).lstrip("\n")


def main(argv: list[str] | None = None, gh: Gh = gh_api) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--issue", required=True, type=int)
    p.add_argument("--file", required=True, type=Path)
    a = p.parse_args(argv)
    try:
        result = read_result(a.file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        print(f"close_issue: {a.file}: {e}", file=sys.stderr)
        return 2

    path = f"repos/{a.repo}/issues/{a.issue}"
    try:
        issue = json.loads(gh([path], None))
        old = (issue["body"] or "").replace("\r\n", "\n")
        new = merge(old, result)
        if new.strip() != old.strip():
            gh(["-X", "PATCH", path, "--input", "-"], json.dumps({"body": new}))
            kept = (json.loads(gh([path], None))["body"] or "").replace("\r\n", "\n")
            if kept.strip() != new.strip():
                print(
                    f"close_issue: {a.repo}#{a.issue} does not hold the text that was sent; `{LABEL}` left on",
                    file=sys.stderr,
                )
                return 1
            print(f"{a.repo}#{a.issue}: wrote {', '.join(result)}")
        else:
            print(f"{a.repo}#{a.issue}: already holds {', '.join(result)}")
        if any(label["name"] == LABEL for label in issue["labels"]):
            gh(["-X", "DELETE", f"{path}/labels/{LABEL}"], None)
            print(f"`{LABEL}` is off")
    except GhError as e:
        print(f"close_issue: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
