"""The `gh` a hook should run: the REST shim in a cloud session, the real gh everywhere else.

A cloud Claude Code session refuses GitHub GraphQL, so `gh pr view`, `gh pr list` and the other
porcelain a hook runs to look a PR up fail there. Bash commands in a cloud
session find `scripts/gh_rest/gh` first on PATH (`cloud-session.py` writes it to `CLAUDE_ENV_FILE`),
but hooks run in Claude Code's own environment, which that file does not reach: they ask here.

Outside a cloud session (`CLAUDE_CODE_REMOTE` is not `"true"`, which covers every local session)
this is `shutil.which("gh")`, exactly what the hooks did before.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

SHIM = Path(__file__).resolve().parent.parent / "scripts" / "gh_rest" / "gh"


def shim() -> str | None:
    """The shim's path when it can run, making it executable if the install dropped the bit."""
    if not SHIM.is_file():
        return None
    if not os.access(SHIM, os.X_OK):
        try:
            SHIM.chmod(SHIM.stat().st_mode | 0o111)
        except OSError:
            return None
    return str(SHIM)


def gh_path() -> str | None:
    if os.environ.get("CLAUDE_CODE_REMOTE") == "true":
        found = shim()
        if found and shutil.which("gh"):  # the shim needs the real gh behind it
            return found
    return shutil.which("gh")
