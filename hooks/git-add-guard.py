"""PreToolUse guard for Bash|PowerShell|terminal: refuse `git add -A` / `--all` / `.`.

A bulk add stages untracked scratch files with the change. The rule is the one the grep in
`hooks.json` held before: a `git add` (after `git`'s own options, `-C dir` included) whose first
argument is `-A`, `--all` or `.`.

Parse, then match. The grep matched the text of the
whole hook input, so a `grep` for the string, a commit message or a file's content that held it was
denied too: 14 of the 19 denials an audit read. The command is read with `shell_read.py` and the
rule runs on each simple command's words, so only a `git add` the shell would run is refused, in any
spelling (`git a""dd -A`), at any depth (`$(git add -A)`), and in the body of a heredoc that feeds a
shell.

A command that cannot be parsed (an unclosed quote) is matched as text, as the grep did. Hook input
that cannot be read passes: nothing can be staged by a command that is not there. A `shell_read.py`
that cannot be loaded blocks, since no command could be read then.

Exit 2 blocks the tool call and shows stderr to Claude.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import shell_read  # noqa: E402
except Exception as exc:  # an unhandled exit 1 lets the call through
    print(
        f"BLOCKED (git-add-guard): shell_read.py cannot be loaded ({type(exc).__name__}: {exc}), so the command "
        "cannot be read. Repair the plugin's hooks folder.",
        file=sys.stderr,
    )
    sys.exit(2)

BLOCKED = (
    "BLOCKED: git add -A / --all / . stages untracked scratch files with the change. "
    "Stage named paths, or git add -u for tracked files only."
)
BULK = ("-A", "--all", ".")
# git's own options that take their value as the next word
GIT_VALUE_GLOBALS = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--super-prefix",
    "--config-env",
}
# words a shell allows before the command of a simple command
BEFORE_COMMAND = {"do", "then", "else", "time", "command", "!", "{"}
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
# the text rule, for a command that cannot be parsed
AS_TEXT = re.compile(r"(?:^|[;&|(\n])\s*git(?:\s+-C\s+\S+)?\s+add\s+(?:-A|--all|\.)(?:[^\w./-]|$)")


def bulk_add(words: list[str]) -> bool:
    """Whether a simple command is `git [options] add` with `-A`, `--all` or `.` as its first argument."""
    i = 0
    while i < len(words) and (words[i] in BEFORE_COMMAND or ASSIGNMENT.match(words[i])):
        i += 1
    if i >= len(words) or re.split(r"[\\/]", words[i])[-1].lower() not in ("git", "git.exe"):
        return False
    i += 1
    while i < len(words) and words[i].startswith("-"):
        i += 2 if words[i] in GIT_VALUE_GLOBALS else 1
    return words[i : i + 1] == ["add"] and words[i + 1 : i + 2] in ([b] for b in BULK)


def verdict(command: str, powershell: bool = False) -> bool:
    readings = shell_read.read(command, powershell)
    if readings is None:
        return any(AS_TEXT.search(text) for text in (command, *shell_read.loose(command)))
    return any(bulk_add(words) for commands in readings for _, words in commands)


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        command = (data.get("tool_input") or {}).get("command") or ""
    except (ValueError, AttributeError):
        return 0
    if isinstance(command, str) and any(
        verdict(command, ps) for ps in shell_read.shells(data.get("tool_name"))
    ):
        print(BLOCKED, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
