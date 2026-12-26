#!/usr/bin/env python3
"""PreToolUse guard for Bash|PowerShell|terminal: no `gh pr merge --delete-branch` on the root of a PR stack.

Deleting the head branch of a stack root deletes the branch its child PRs target: GitHub closes
the children and refuses to reopen them, because their base no longer exists. That happened at
least three times (Osasuwu/jarvis#1926). So for every
`gh pr merge ... --delete-branch` / `-d` in the command (any flag order, `-sd`-style bundles,
`--repo`/`-R`), this resolves the PR's head branch and repo with `gh pr view`, lists the open
PRs whose base is that branch with `gh pr list`, and blocks (exit 2, reason on stderr) when
there are any. A merge without --delete-branch, or a PR with no dependents, passes silently.

The command is parsed before it is matched (`shell_read.py`, merge-push-guard's reader), so every
spelling the shell reads as `merge` is one: `mer""ge`, `me''rge`, `mer\\ge`, `$'\\x6derge'`,
PowerShell's ``mer`ge``, a flag on a continuation line. It fails closed (Osasuwu/jarvis#2145): a
command that cannot be parsed (an unclosed quote) and names both `gh` and `merge` is blocked, and
so is a delete-branch merge whose PR or `--repo` is an expansion (`$N`, `$(...)`) or that has a
second argument the hook cannot read (it may be `-d`) - the hook cannot look up a PR it cannot read.

The lookup runs in the directory the command starts in (`shell_read.command_dir`): for the
Terminal-panel tool that is the new tab's `tool_input.cwd`. A reused tab (`tab_id`) is a shell whose
directory is unknown, so there a delete-branch merge that names no repo (`--repo`, a PR URL) is
blocked instead of looked up from the session's directory, which may be another repo.

Fail-open trade-off, on the lookup only: if `gh` is missing, fails, times out or answers
something unparseable, the merge is allowed, and the user and the agent are told it went unchecked
(JSON on stdout, with no permission decision; stderr at exit 0 reaches only the debug log). A merge
blocked by a network outage is worse than the rare stacked case slipping through. Nothing else fails
open: hook input that cannot be read is blocked, a command is blocked when a script beside this one
cannot be loaded, and the settings.json command blocks a delete-branch merge when this script is not
installed.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import gh_cloud  # noqa: E402
    import shell_read  # noqa: E402
except Exception as exc:  # an unhandled exit 1 lets the call through
    print(
        f"BLOCKED (stack-merge-guard): a script beside it cannot be loaded ({type(exc).__name__}: {exc}), so "
        "the command cannot be read. Repair the plugin's hooks folder.",
        file=sys.stderr,
    )
    sys.exit(2)

LOOKUP_TIMEOUT = 20  # seconds per gh call

# gh pr merge flags that take a value (gh 2.87 `gh pr merge --help`, plus inherited -R/--repo).
VALUE_LONG = {
    "--author-email",
    "--body",
    "--body-file",
    "--match-head-commit",
    "--subject",
    "--repo",
}
VALUE_SHORT = set("AbFtR")
FALSE_WORDS = {"0", "f", "false"}
GH_WORD = re.compile(r"\bgh\b")
MERGE_WORD = re.compile(r"\bmerge\b")


class LookupError_(Exception):
    """gh could not answer; the guard allows the merge."""


class Unreadable(Exception):
    """The command may hold a delete-branch merge the hook cannot read; the guard blocks it."""


def _is_gh(token: str) -> bool:
    return (
        re.fullmatch(r"gh(\.exe|\.cmd|\.bat)?", re.split(r"[\\/]", token)[-1].lower()) is not None
    )


def _names_a_merge(command: str) -> bool:
    texts = shell_read.loose(command)
    return any(GH_WORD.search(t) for t in texts) and any(MERGE_WORD.search(t) for t in texts)


def delete_merges(command: str, powershell: bool = False) -> list[tuple[str | None, str | None]]:
    """(selector, repo) for each `gh pr merge` in the command that deletes the branch. Raises
    Unreadable when the command cannot be parsed and names a merge, or a delete-branch merge holds
    a word the hook cannot read."""
    readings = shell_read.read(command, powershell)
    if readings is None:
        if _names_a_merge(command):
            raise Unreadable(
                "cannot parse this command (an unclosed quote?) and it names `gh` and `merge`, so a "
                "`gh pr merge --delete-branch` on a stack root cannot be ruled out. Fix the quoting."
            )
        return []
    found: list[tuple[str | None, str | None]] = []
    for commands in readings:
        for _, tokens in commands:
            for i, tok in enumerate(tokens):
                if _is_gh(tok) and tokens[i + 1 : i + 3] == ["pr", "merge"]:
                    parsed = _parse_merge_args(tokens[i + 3 :], powershell)
                    if parsed is not None and parsed not in found:
                        found.append(parsed)
                    break
    return found


def _parse_merge_args(
    args: list[str], powershell: bool = False
) -> tuple[str | None, str | None] | None:
    selector = repo = None
    delete = False
    extra: list[str] = []  # positionals after the selector: one that is an expansion may be -d
    it = iter(args)
    for arg in it:
        if arg == "--":
            selector = selector or next(it, None)
            break
        if arg.startswith("--"):
            name, eq, value = arg.partition("=")
            if name == "--delete-branch":
                delete = not (eq and value.lower() in FALSE_WORDS)
            elif name in VALUE_LONG:
                value = value if eq else next(it, None)
                if name == "--repo":
                    repo = value
        elif arg.startswith("-") and len(arg) > 1:
            for j, ch in enumerate(arg[1:], start=1):
                if ch in VALUE_SHORT:
                    value = arg[j + 1 :].lstrip("=") or next(it, None)
                    if ch == "R":
                        repo = value
                    break
                if ch == "d":
                    delete = True
        elif selector is None:
            selector = arg
        else:
            extra.append(arg)
    if any(shell_read.unreadable(a, powershell) for a in extra):
        raise Unreadable(
            "a `gh pr merge` argument is an expansion the hook cannot read; it may be --delete-branch. "
            "Spell the arguments out."
        )
    if not delete:
        return None
    if any(v is not None and shell_read.unreadable(v, powershell) for v in (selector, repo)):
        raise Unreadable(
            "the PR or --repo of this `gh pr merge --delete-branch` is an expansion the hook cannot read, "
            "so it cannot check for a stack root. Spell the PR number (and repo) out."
        )
    return selector, repo


def _gh(gh: str, args: list[str], cwd: str | None):
    try:
        proc = subprocess.run(
            [gh, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=cwd,
            timeout=LOOKUP_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LookupError_(f"gh {args[0]} {args[1]}: {exc}") from exc
    if proc.returncode != 0:
        raise LookupError_(
            f"gh {args[0]} {args[1]} exited {proc.returncode}: {proc.stderr.strip()[:200]}"
        )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise LookupError_(f"gh {args[0]} {args[1]} returned non-JSON output") from exc


def _repo_of(url: str) -> str:
    parsed = urlparse(url)
    parts = parsed.path.strip("/").split("/")
    if len(parts) < 4 or parts[2] != "pull":
        raise LookupError_(f"cannot read the repo from PR url {url!r}")
    repo = f"{parts[0]}/{parts[1]}"
    return repo if parsed.netloc == "github.com" else f"{parsed.netloc}/{repo}"


def _names_its_repo(selector: str | None) -> bool:
    """Whether the selector is a PR URL, which names its repo whatever the shell's directory."""
    try:
        return bool(selector) and bool(_repo_of(selector))
    except LookupError_:
        return False


def stack_children(selector: str | None, repo: str | None, cwd: str | None):
    """(pr, repo, open PRs based on its head branch) — raises LookupError_ when gh cannot tell."""
    gh = gh_cloud.gh_path()
    if gh is None:
        raise LookupError_("gh not found on PATH")
    view = ["pr", "view"] + ([selector] if selector else [])
    view += ["--json", "number,headRefName,baseRefName,isCrossRepository,url"]
    view += ["--repo", repo] if repo else []
    try:
        pr = _gh(gh, view, cwd)
        if pr["isCrossRepository"]:  # a fork's branch is no base of this repo's PRs
            return pr, None, []
        pr_repo = _repo_of(pr["url"])
        head = pr["headRefName"]
        children = _gh(
            gh,
            [
                "pr",
                "list",
                "--repo",
                pr_repo,
                "--base",
                head,
                "--state",
                "open",
                "--json",
                "number,title,url",
                "--limit",
                "100",
            ],
            cwd,
        )
        children = [(int(c["number"]), str(c["title"])) for c in children]
    except (KeyError, TypeError, ValueError) as exc:
        raise LookupError_(f"unexpected gh output: {exc!r}") from exc
    return pr, pr_repo, children


def deny_reason(pr: dict, repo: str, children: list[tuple[int, str]]) -> str:
    listed = ", ".join(f"#{n} {title}" for n, title in children)
    retarget = "; ".join(
        f"gh pr edit {n} --repo {repo} --base {pr['baseRefName']}" for n, _ in children
    )
    return (
        f"PR #{pr['number']} in {repo} is the root of a stack. Its head branch `{pr['headRefName']}` "
        f"is the base of open PR(s) {listed}. --delete-branch would delete that branch, and GitHub "
        f"closes those PRs for good. Retarget them to `{pr['baseRefName']}` first ({retarget}), then "
        "merge with --delete-branch; or merge without --delete-branch and delete the branch once no "
        "open PR targets it."
    )


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        command = (data.get("tool_input") or {}).get("command") or ""
    except (ValueError, AttributeError) as exc:
        print(
            f"BLOCKED (stack-merge-guard): unreadable hook input ({exc}); cannot check for a stack root.",
            file=sys.stderr,
        )
        return 2
    if not isinstance(command, str):
        return 0
    try:
        known, cwd = shell_read.command_dir(data)
    except (
        Exception
    ):  # the reader cannot be loaded: a merge whose repo comes from the directory is blocked
        known, cwd = False, None
    try:
        merges = list(
            dict.fromkeys(
                m
                for powershell in shell_read.shells(data.get("tool_name"))
                for m in delete_merges(command, powershell)
            )
        )
    except Unreadable as exc:
        print(f"BLOCKED (stack-merge-guard): {exc}", file=sys.stderr)
        return 2
    except (
        Exception
    ) as exc:  # a bug here must not let a merge through unread: read the text loosely
        if _names_a_merge(command):
            print(
                f"BLOCKED (stack-merge-guard): unexpected error ({type(exc).__name__}: {exc}); cannot rule out a stack root.",
                file=sys.stderr,
            )
            return 2
        return 0
    unchecked = []
    for selector, repo in merges:
        if not known and repo is None and not _names_its_repo(selector):
            print(
                "BLOCKED (stack-merge-guard): this `gh pr merge --delete-branch` takes its repo from the shell's "
                "directory, and that is an unknown working directory (a reused Terminal-panel tab). A lookup "
                "from the session's directory could read the wrong repo. Add --repo <owner>/<repo> or the PR URL.",
                file=sys.stderr,
            )
            return 2
        try:
            pr, pr_repo, children = stack_children(selector, repo, cwd)
        except LookupError_ as exc:
            unchecked.append(
                f"stack-merge-guard: lookup failed, allowing the merge unchecked ({exc})"
            )
            continue
        if children:
            print(
                f"BLOCKED (stack-merge-guard): {deny_reason(pr, pr_repo, children)}",
                file=sys.stderr,
            )
            return 2
    if unchecked:
        note = "\n".join(unchecked)
        print(
            json.dumps(
                {
                    "systemMessage": note,
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "additionalContext": note,
                    },
                }
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
