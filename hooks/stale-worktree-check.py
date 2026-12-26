#!/usr/bin/env python3
"""SessionStart hook: warn when the checkout lags origin's default branch.

A long-lived worktree keeps loading the AGENTS.md / CLAUDE.md it was cut with, so a
session can state a retired process as the current one with nothing to tell it so
(seen once: a worktree far behind still described a bypass that was already removed). A rule in memory does not reach a session that already lives
in such a worktree, hence a hook. It fires on every source, compact included: the
rules text reloaded after a compaction is the same stale copy.

The hook only informs. It fetches the default branch, counts the commits HEAD lacks,
and when there are any injects that count plus the rules files changed since the
merge-base. Three-dot on purpose: a rules edit made on this branch is not staleness.

Known limit: when the fetch fails and the local ref shows no lag, nothing is said,
because a warning on every offline start would teach sessions to ignore it. A real
lag behind an unreachable origin goes unseen until a fetch succeeds. A count git fails
to give, or gives too late, is said: it is not a count of zero.

Dependency-free (stdlib only). A broken check must never block a session: any
internal error exits 0 with no output.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

FETCH_TIMEOUT_S = 6
GIT_TIMEOUT_S = 2
RULES_FILES = ("AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md")


def git(cwd, *args, timeout=GIT_TIMEOUT_S):
    """Run git in cwd; stdout on success, None on any failure."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        r = subprocess.run(
            ["git", *args],
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def default_branch(cwd):
    """origin's default branch name, from origin/HEAD or else master, then main."""
    head = git(cwd, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head and head.startswith("origin/"):
        return head[len("origin/") :]
    for name in ("master", "main"):
        if git(cwd, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{name}") is not None:
            return name
    return None


def build_message(branch, behind, changed, fetched):
    """`changed`: the rules files changed on origin, None when git could not say."""
    lines = [
        f"This checkout is {behind} commit(s) behind origin/{branch}: "
        "code and docs read here may be out of date."
    ]
    if not fetched:
        lines.append("The fetch failed, so the count is as of the last successful fetch.")
    if changed is None:
        lines.append(
            f"Whether its rules files ({', '.join(RULES_FILES)}) changed there could not be read."
        )
    if changed:
        names = ", ".join(changed)
        lines.append(
            f"Rules changed on origin/{branch} since this branch forked: {names}. "
            "The copy loaded into this session is stale. Before stating or applying "
            f"a process rule, check it against origin/{branch}, "
            f"for example: git show origin/{branch}:{changed[0]}"
        )
    return "\n".join(lines)


def main():
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace"))
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        return
    branch = default_branch(cwd)
    if branch is None:
        return
    fetched = git(cwd, "fetch", "--quiet", "origin", branch, timeout=FETCH_TIMEOUT_S) is not None
    ref = f"origin/{branch}"
    behind = git(cwd, "rev-list", "--count", f"HEAD..{ref}")
    if behind is None:
        message = f"Could not count how far this checkout is behind {ref}: code and docs read here may be out of date."
    elif int(behind) == 0:
        return
    else:
        specs = [f":(top){name}" for name in RULES_FILES]
        changed = git(cwd, "diff", "--name-only", f"HEAD...{ref}", "--", *specs)
        message = build_message(
            branch, int(behind), None if changed is None else changed.splitlines(), fetched
        )
    json.dump(
        {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}},
        sys.stdout,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
