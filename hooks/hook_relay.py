"""A SessionStart hook message, in both channels (Osasuwu/jarvis#2172, #2181).

The desktop app does not show a SessionStart `systemMessage` (the local view and the Remote Control
host view drop it), and the CLI drops it at times. So a message goes to the user (`systemMessage`)
and, wrapped in the caller's instruction between `<tag>` markers, to the agent (`additionalContext`),
which repeats it verbatim. No branch on CLAUDE_CODE_ENTRYPOINT (undocumented): a CLI user may read the
line twice. Stop has no such channel: there `additionalContext` continues the turn, so a Stop hook
keeps `systemMessage` alone.

Callers are hook scripts in this directory, run as `python <file>`; each puts this directory on
`sys.path` itself, so the import holds under `python -P` or PYTHONSAFEPATH too.
"""

from __future__ import annotations

import re


def session_start_output(message: str, *, tag: str, instruction: str) -> dict:
    """The hook's JSON for `message`. Marker text inside the message (a quoted log line, git or gh
    stderr) becomes `[tag]` / `[/tag]` in the agent's copy only, so it cannot end the user's text
    early; the user's copy stays as written."""
    marker = re.compile(rf"<\s*(/?)\s*{re.escape(tag)}\s*>", re.IGNORECASE)
    inner = marker.sub(rf"[\1{tag}]", message)
    relay = f"{instruction}\n<{tag}>\n{inner}\n</{tag}>"
    return {
        "systemMessage": message,
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": relay},
    }
