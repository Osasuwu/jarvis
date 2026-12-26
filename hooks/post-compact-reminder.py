#!/usr/bin/env python3
"""SessionStart[compact] hook: post-compaction re-check list.

Registered in hooks.json with matcher "compact", so Claude Code runs it only after a compaction
(Hooks reference: SessionStart matchers startup|resume|clear|compact|fork). The `source` check
below is a second guard, not the filter. Emits the reminder as
`hookSpecificOutput.additionalContext`.

The reminder names what a compaction actually loses. An audit of session transcripts
found the post-compaction error rate flat in the compaction
number; the errors that did occur came from stale
world state the summary carried as fact (a PR already merged, a background task already dead),
deferred-tool schemas that are not re-injected, and drafted answers never sent. So the hook
lists those, and no longer keeps a per-session counter that told the agent to hand off from the
4th compaction on: the count predicted nothing, and the counter also miscounted subagent
compactions as the parent's.

Dependency-free (stdlib only). A broken reminder must never block a session: any internal
error exits 0 with no output.
"""

import json
import os
import sys
from pathlib import Path

SEARCH = Path(__file__).resolve().parent.parent / "skills" / "transcript-search" / "search.py"
OWN_WORDS = (
    "- The task's own words: the summary retells them. `python -X utf8 "
    '"{search}" show {session} --role user --first 1` prints them.'
)
REMINDER = "\n".join(
    [
        "Post-compaction: premises carried by the summary (paths, literals, symbols, issue/PR "
        "states) are hypotheses, not facts.",
        "Before the first mutating action (Edit/Write, commit, push, `gh issue|pr` write), "
        "re-check against the source:",
        "- Background tasks and agents the summary names: still running? Read their output "
        "before relying on it.",
        "- PR, branch and working-tree state: already merged, closed, pushed, staged? Check "
        "`gh` and `git status`, not the summary.",
        "- Deferred tools loaded with ToolSearch are unloaded now: reload a schema before "
        "calling the tool.",
        "- An answer or message the summary calls drafted or pending: send it, or say it was "
        "dropped, before wrapping up.",
        "- Ordering rules the summary records (/grill first, agree the plan first, ask before "
        "X) still bind.",
        "The number of compactions is no reason to hand off; hand off at a task boundary.",
    ]
)


def main() -> None:
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace"))
    if not isinstance(payload, dict) or payload.get("source") != "compact":
        return
    lines = REMINDER.split("\n")
    # A cloud session keeps no transcript here, and the public copy of the plugin has no such skill.
    if os.environ.get("CLAUDE_CODE_REMOTE") != "true" and SEARCH.is_file():
        lines.insert(
            -1,
            OWN_WORDS.format(
                search=SEARCH.as_posix(), session=payload.get("session_id") or "<session id>"
            ),
        )
    out = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "\n".join(lines),
        }
    }
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
