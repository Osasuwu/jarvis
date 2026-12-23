"""Shared command reader for the shell guard hooks (Bash, PowerShell, the Terminal-panel tool) (Osasuwu/jarvis#2145).

Parse, then match: a guard reads a command the way the shell will run it and matches its rule
against the words, not the text. Quotes and escapes are gone from each word (`mer""ge`, `me''rge`,
`mer\\ge`, `$'\\x6derge'`, PowerShell's ``mer`ge`` all read `merge`), continuation lines are joined,
and the body of a heredoc that only feeds a program data is left out. The reader is
merge-push-guard's (`merge-push-guard.py` beside this file), so the guards share one.

`read` answers None when the command cannot be parsed: an unclosed quote, a lexer error, or the
reader missing or raising. A guard then fails closed: it matches `loose` readings of the whole text
and never allows a command because its parse failed. Not read: words built by an expansion at run
time (`$X`, `$(...)`); each guard decides what an unreadable word means for its rule.

Stdlib only; imported by the shell guards beside it.
"""

from __future__ import annotations

import importlib.util
import re
import shlex
import sys
from pathlib import Path

_READER = None

# The desktop app's Terminal-panel tool: its command runs in PowerShell on Windows and in the host's
# zsh, bash or sh over SSH, and the hook cannot tell which (Osasuwu/jarvis#2145 AC2).
TERMINAL = re.compile(r"mcp__.*__run_in_terminal")


def shells(tool_name: object) -> tuple[bool, ...]:
    """The readings a guard gives a tool's command, as `powershell` flags: (True,) for the PowerShell
    tool, (True, False) for the terminal tool, whose shell is unknown, and (False,) for the rest. A
    guard blocks when any reading does."""
    if tool_name == "PowerShell":
        return (True,)
    if isinstance(tool_name, str) and TERMINAL.fullmatch(tool_name):
        return (True, False)
    return (False,)


def command_dir(data: dict) -> tuple[bool, str | None]:
    """(known, directory) a hook event's command starts in: merge-push-guard's `command_dir`. The
    Terminal-panel tool's `tool_input.cwd` for a new tab, unknown for a reused `tab_id`. Raises when
    the reader cannot be loaded; a guard then treats the directory as unknown."""
    return reader().command_dir(data)


def reader():
    """merge-push-guard.py, loaded as a module (its `main` does not run)."""
    global _READER
    if _READER is None:
        spec = importlib.util.spec_from_file_location(
            "merge_push_guard", Path(__file__).with_name("merge-push-guard.py")
        )
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        _READER = module
    return _READER


def _lexes(piece: str, powershell: bool) -> bool:
    lexer = shlex.shlex(piece, posix=True, punctuation_chars="();&|")
    lexer.whitespace_split = True
    lexer.commenters = ""
    if powershell:
        lexer.escape = ""
    try:
        list(lexer)
    except ValueError:
        return False
    return True


def read(
    command: str, powershell: bool = False, grammar: bool = False
) -> list[list[tuple[int, list[str]]]] | None:
    """Every reading of `command` as a list of simple commands, each `(depth, words)`: depth 0 for a
    command of its own, more for one inside a substitution or group. None when it cannot be parsed.

    Bash gives two readings, because a backslash before a letter is an escape (`mer\\ge`) or a Windows
    path separator (`C:\\Users\\x\\gh.exe`) and the text cannot tell which; PowerShell gives one.

    `grammar` (Bash only): a `case` subject and its patterns are no commands
    (what they substitute is), and a `( … )` subshell's commands are read as commands; grammar the reader
    cannot follow gives None. Off, every guard reads as before."""
    try:
        mpg = reader()
        text = "\n".join(mpg.command_lines(command, powershell))
        flat, bodies, closed = mpg.extract_substitutions(text, powershell, grammar)
        if not closed or not all(_lexes(piece, powershell) for piece in [flat, *bodies]):
            return None
        readings = []
        for windows_paths in (True,) if powershell else (True, False):
            depth, commands = 0, []
            for item in mpg.split_command(command, windows_paths, powershell, grammar):
                if item == "(":
                    depth += 1
                elif item == ")":
                    depth -= 1
                elif isinstance(item, list):
                    commands.append((depth, item))
            readings.append(commands)
        return readings
    except (
        Exception
    ):  # a reader bug must not decide the verdict: the caller reads the text loosely instead
        return None


def loose(command: str) -> list[str]:
    """The text of a command that cannot be parsed, read so that no spelling hides a word: quotes and
    backticks deleted, and backslashes once deleted (`mer\\ge`) and once turned into spaces
    (`C:\\x\\gh.exe`)."""
    bare = command.translate({ord(c): None for c in "\"'`"})
    return [bare.replace("\\", ""), bare.replace("\\", " ")]


def unreadable(word: str, powershell: bool = False) -> bool:
    """Whether a read word still holds an expansion the shell fills in at run time."""
    try:
        return reader().unreadable(word, powershell)
    except Exception:
        return "$" in word or "`" in word or word.startswith("@")
