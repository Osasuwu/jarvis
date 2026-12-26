#!/usr/bin/env python3
"""PreToolUse[Bash|PowerShell|terminal] hook: code runs from a file, not from stdin or a multi-line `-c`.

The rule is "code runs from a file": a heredoc or `python -c`
through the shell rewrites backslashes and line endings, and an interpreter waiting on stdin can
hang the turn. One session ran `python - <<'EOF'` 47 times, with 4
"unexpected EOF" errors and 2 hangs, after the agent had written "avoid heredocs" into its own
summary. Prose did not hold the habit, so this hook does.

Denied:
- python (python3, python3.12, pythonw, py) or node reading its program from stdin: the
  interpreter gets `-` or no script at all, and its stdin is a heredoc (`<<`, `<<-`), a
  here-string (`<<<`) or a pipe (`cat x | python -`, PowerShell `@'...'@ | python -`);
- a `python -c` program that spans more than one line (a newline inside the argument, a `$'..\\n..'`
  in bash, a `` `n `` in a PowerShell double-quoted string).
Passes: a script file, `-m module`, a one-line `-c`, data piped into a script or a module, and a
heredoc into anything that is not an interpreter (`cat >> decisions.md <<'EOF'`, `git commit -F -`),
so text can still be appended to a file and a commit message still comes from a heredoc.

The command is split into simple commands outside quotes. Heredoc bodies, here-strings and quoted
text are data and are never read as commands. Leading `VAR=value` words, `env`, `timeout` and
`uv`/`poetry`/`pipenv run`, with their options, are skipped to find the program. Not modelled: a command inside a quoted string
(`bash -c "..."`, `powershell -Command "..."`), an interpreter named through a variable, nested
double quotes inside `"$(...)"`, `node -e`.

The refusal hands the program back as a file under the temp folder, so nothing is written twice: every
session kept typing heredocs, and each refusal cost the whole program again. Only a program the shell
would have passed on unchanged is saved (a quoted heredoc, a here-string, a `-c` text); for any other,
and when the write fails, the message asks for the Write tool as before.

Exit 2 blocks the call; stderr is shown to the agent. A guard that crashes, or an event it cannot
read, lets the call through: a broken seatbelt must not stop every command. The user and the agent are
told so (JSON on stdout, with no permission decision; stderr at exit 0 reaches only the debug log).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

# `t` is the free-threaded build (python3.13t).
INTERPRETER = re.compile(
    r"(?:.*[\\/])?(python(?:\d+(?:\.\d+)*t?)?|pythonw|py|node)(?:\.exe)?", re.IGNORECASE
)
# A bash heredoc operator and its delimiter; `<<<` is a here-string and has no body.
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\?([A-Za-z_][\w.-]*))")
# A redirection operator, read where `<` or `>` (or bash `&>`) starts outside quotes.
REDIRECT = re.compile(r"&>>?|[<>]&(?:\d+|-)?|<<<|<<-|<<|>>|>\||<>|<|>")
ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
PREFIX_WORDS = {
    "!",
    "{",
    "&",
    "then",
    "do",
    "else",
    "elif",
    "if",
    "while",
    "until",
    "time",
    "exec",
    "command",
    "nohup",
}
RUNNERS = {"uv", "poetry", "pipenv", "pdm", "hatch"}
# Options that take the next word as their value (the `--opt=value` form is one word anyway).
RUNNER_VALUE_OPTIONS = {
    "-p", "--python", "--with", "--with-editable", "--with-requirements", "--project", "--directory",
    "--package", "--extra", "--group", "--index", "--env-file",
}  # fmt: skip
ENV_VALUE_OPTIONS = {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"}
TIMEOUT_VALUE_OPTIONS = {"-k", "--kill-after", "-s", "--signal"}
NODE_VALUE_OPTIONS = {
    "-r",
    "--require",
    "--import",
    "--loader",
    "--experimental-loader",
    "-C",
    "--conditions",
}
NODE_CODE_OPTIONS = {"-e", "--eval", "-p", "--print", "-pe"}
# py launcher version selectors: -3, -3.12, -3.12-32, -V:3.12
PY_LAUNCHER_VERSION = re.compile(r"\d[\d.]*(?:-\d+)?|V:.*")

STDIN_REASON = "`{name}` reads its program from stdin (a heredoc, a here-string or a pipe)."
MULTILINE_REASON = "the `python -c` program spans more than one line."
ALTERNATIVE = (
    " Write the code to a file with the Write tool, then run the file (`python <path>.py`). Code passed"
    " through the shell gets its backslashes and line endings rewritten, and an interpreter waiting on"
    " stdin can hang the turn."
)
SAVED = (
    " The program is saved as `{path}`: run that file in place of the heredoc or the `-c` text, and do not"
    " write it again. Imports are then looked up from the file's folder, not the working one: set PYTHONPATH"
    " when a python program imports the repo's modules."
)


@dataclass
class Word:
    text: str = ""
    multiline: bool = False  # a quoted part of it holds a newline


@dataclass
class Simple:
    words: list[Word] = field(default_factory=list)
    fed: bool = False  # stdin is a heredoc, a here-string or a pipe


def strip_heredoc_bodies(command: str) -> str:
    """Drop every bash heredoc body with its terminator line; the operator line stays."""
    lines = command.split("\n")
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for m in HEREDOC.finditer(line):
            delim = m.group(2) or m.group(3) or m.group(4)
            j = i
            while j < len(lines):
                body_line = lines[j].rstrip("\r")
                if (body_line.lstrip("\t") if m.group(1) else body_line) == delim:
                    break
                j += 1
            if j == len(lines):  # no terminator: nothing to bound, keep the text as it is
                break
            i = j + 1
    return "\n".join(out)


def split_commands(command: str, powershell: bool) -> list[Simple]:
    """Split a Bash or PowerShell command line into simple commands, outside quotes."""
    s = command if powershell else strip_heredoc_bodies(command)
    esc = "`" if powershell else "\\"
    cmds = [Simple()]
    word: Word | None = None
    target = False  # the next word is a redirection's target, not an argument
    i, n = 0, len(s)

    def finish() -> None:
        nonlocal word, target
        if word is not None:
            if target:
                target = False
            else:
                cmds[-1].words.append(word)
        word = None

    def new_command(piped: bool) -> None:
        nonlocal target
        finish()
        target = False
        cmds.append(Simple(fed=piped))

    def add(text: str, multiline: bool = False) -> None:
        nonlocal word
        if word is None:
            word = Word()
        word.text += text
        word.multiline = word.multiline or multiline

    while i < n:
        c = s[i]
        if c == esc and i + 1 < n:
            if s[i + 1] == "\n":  # line continuation
                i += 2
                continue
            add(s[i + 1])
            i += 2
        elif c in " \t\r":
            finish()
            i += 1
        elif c == "\n" or c == ";" or c in "()" or (c == "`" and not powershell):
            new_command(False)
            i += 1
        elif c == "#" and word is None:  # a comment runs to the end of the line
            end = s.find("\n", i)
            i = n if end == -1 else end
        elif c == "|":
            if s.startswith("||", i):
                new_command(False)
                i += 2
            else:
                new_command(True)
                i += 2 if s.startswith("|&", i) else 1
        elif c == "&" and s.startswith("&&", i):
            new_command(False)
            i += 2
        elif c == "&" and not s.startswith("&>", i):
            if powershell:  # the call operator: `& 'C:\...\python.exe' -`
                finish()
                cmds[-1].words.append(Word("&"))
            else:  # background: the next command starts here
                new_command(False)
            i += 1
        elif c in "<>&":
            if word is not None and word.text.isdigit():  # an fd number: `2>&1`
                word = None
            finish()
            op = REDIRECT.match(s, i).group(0)
            if op in ("<<", "<<-", "<<<"):
                cmds[-1].fed = True
            target = not re.search(r"&(?:\d+|-)$", op)
            i += len(op)
        elif powershell and c == "@" and s.startswith(("@'\n", '@"\n', "@'\r\n", '@"\r\n'), i):
            quote = s[i + 1]
            start = s.index("\n", i) + 1
            end = s.find("\n" + quote + "@", start - 1)
            end = n if end == -1 else end
            add(s[start:end], True)
            i = min(n, end + 3)
        elif (
            c == "'"
            and not powershell
            and s.startswith("$'", i - 1)
            and word is not None
            and word.text.endswith("$")
        ):
            word.text = word.text[:-1]
            j, text = i + 1, ""
            while j < n and s[j] != "'":
                if s[j] == "\\" and j + 1 < n:
                    text += {"n": "\n", "t": "\t", "\\": "\\", "'": "'"}.get(
                        s[j + 1], "\\" + s[j + 1]
                    )
                    j += 2
                else:
                    text += s[j]
                    j += 1
            add(text, "\n" in text)
            i = j + 1
        elif c == "'":
            j, text = i + 1, ""
            while j < n:
                if s[j] == "'":
                    if powershell and s.startswith("''", j):
                        text += "'"
                        j += 2
                        continue
                    break
                text += s[j]
                j += 1
            add(text, "\n" in text)
            i = j + 1
        elif c == '"':
            j, text = i + 1, ""
            while j < n and s[j] != '"':
                if s[j] == esc and j + 1 < n:
                    nxt = s[j + 1]
                    if powershell:
                        text += {"n": "\n", "r": "\r", "t": "\t"}.get(nxt, nxt)
                    elif nxt != "\n":  # bash drops a backslash-newline inside double quotes
                        text += nxt if nxt in '$`"\\' else "\\" + nxt
                    j += 2
                elif powershell and s.startswith('""', j):
                    text += '"'
                    j += 2
                else:
                    text += s[j]
                    j += 1
            add(text, "\n" in text)
            i = j + 1
        else:
            add(c)
            i += 1
    finish()
    return cmds


def program_words(words: list[Word]) -> list[Word]:
    """The words from the program on: assignments, `env`, `timeout`, `uv run` and the like skipped."""
    i = 0
    while i < len(words):
        t = words[i].text
        if ASSIGNMENT.match(t) or t in PREFIX_WORDS:
            i += 1
        elif t == "env":
            i += 1
            while i < len(words) and (
                words[i].text.startswith("-") or ASSIGNMENT.match(words[i].text)
            ):
                i += 2 if words[i].text in ENV_VALUE_OPTIONS else 1
        elif t == "timeout":
            i += 1
            while i < len(words) and words[i].text.startswith("-"):
                i += 2 if words[i].text in TIMEOUT_VALUE_OPTIONS else 1
            i += 1  # the duration
        elif t in RUNNERS and i + 1 < len(words) and words[i + 1].text == "run":
            i += 2
            while i < len(words) and words[i].text.startswith("-"):
                i += 2 if words[i].text in RUNNER_VALUE_OPTIONS else 1
        else:
            break
    return words[i:]


def python_program(args: list[Word]) -> tuple[str, Word | None]:
    """Where python takes its program from: ("stdin"|"code"|"module"|"file", the -c argument)."""
    i = 0
    while i < len(args):
        t = args[i].text
        if t == "-":
            return "stdin", None
        if t.startswith("--"):
            i += 2 if t == "--check-hash-based-pycs" else 1
            continue
        if t.startswith("-") and len(t) > 1:
            body = t[1:]
            if PY_LAUNCHER_VERSION.fullmatch(body):
                i += 1
                continue
            for k, ch in enumerate(body):
                if ch == "c":  # `-c CODE`, `-cCODE`, `-Ic CODE`
                    if body[k + 1 :]:
                        return "code", Word(body[k + 1 :], args[i].multiline)
                    return "code", args[i + 1] if i + 1 < len(args) else Word()
                if ch == "m":
                    return "module", None
                if ch in "WX":  # takes a value: the rest of this word, else the next word
                    if not body[k + 1 :]:
                        i += 1
                    break
            i += 1
            continue
        return "file", None
    return "stdin", None


def node_program(args: list[Word]) -> str:
    i = 0
    while i < len(args):
        t = args[i].text
        if t == "-":
            return "stdin"
        if t in NODE_CODE_OPTIONS or t.startswith(("--eval=", "--print=")):
            return "code"
        if t == "--":
            return "file" if i + 1 < len(args) else "stdin"
        if t.startswith("-"):
            i += 2 if t in NODE_VALUE_OPTIONS else 1
            continue
        return "file"
    return "stdin"


# The desktop app's Terminal-panel tool runs its command in PowerShell on Windows and in the host's sh
# over SSH, so it is read both ways (Osasuwu/jarvis#2145 AC2); shell_read.TERMINAL is the same pattern.
TERMINAL = re.compile(r"mcp__.*__run_in_terminal")


# A PowerShell here-string and the command it is piped into.
PS_PROGRAM = re.compile(r"@'\r?\n(.*?)\r?\n'@[ \t]*\|([^|;\n]*)", re.DOTALL)


def program_text(command: str, powershell: bool, code: Word | None) -> str | None:
    """The refused program exactly as the interpreter would have got it, or None when that is not certain."""
    if code is not None:
        # The splitter drops the quotes, so what the shell would have expanded cannot be told apart.
        return None if re.search(r"[$`\\]|<<", code.text) or "`" in command else code.text
    if powershell:
        found = PS_PROGRAM.findall(command)
        if (
            len(found) != 1
            or command.count("\n'@") != 1
            or not reads_stdin(found[0][1], powershell=True)
        ):
            return None
        return found[0][0]
    openers = list(HEREDOC.finditer(command))
    if len(openers) != 1 or not (openers[0].group(2) or openers[0].group(3)):
        return None
    m = openers[0]
    # The heredoc is the program only when it feeds the interpreter itself, or `cat <<'X' | python -`.
    end_of_line = command.find("\n", m.end())
    before = re.split(r"[;|&\n]", command[: m.start()])[-1]
    own, _, piped = re.split(r";|&&|\|\|", command[m.end() : end_of_line])[0].partition("|")
    line = command[command.rfind("\n", 0, m.start()) + 1 : end_of_line].rstrip("\r")
    if (
        line.endswith("\\")
        or line.count("<") != 2
        or line.count('"') % 2
        or line.count("'") % 2
        or command[m.start() - 1 : m.start()].isdigit()
        or not re.match(r"[\s;|&)>]", command[m.end() : end_of_line + 1])
    ):
        return None
    cat = before.strip() == "cat" and not own.strip()
    if not reads_stdin(piped if cat else f"{before} {own}"):
        return None
    lines = command[end_of_line + 1 :].split("\n")
    if m.group(1):
        lines = [line.lstrip("\t") for line in lines]
    end = next(
        (i for i, line in enumerate(lines) if line.rstrip("\r") == (m.group(2) or m.group(3))), None
    )
    return None if end is None else "\n".join(lines[:end])


def reads_stdin(text: str, powershell: bool = False) -> bool:
    """The one command in `text` is an interpreter that takes its program from stdin."""
    words = program_words(split_commands(text, powershell=powershell)[0].words)
    match = INTERPRETER.fullmatch(words[0].text) if words else None
    if not match:
        return False
    return (
        node_program(words[1:])
        if match.group(1).lower() == "node"
        else python_program(words[1:])[0]
    ) == "stdin"


def save(program: str | None, suffix: str) -> str | None:
    if not (program or "").strip():
        return None
    try:
        data = (program.replace("\r\n", "\n") + "\n").encode("utf-8")
        path = (
            Path(tempfile.gettempdir())
            / "jarvis-stdin-code"
            / (hashlib.sha256(data).hexdigest()[:12] + suffix)
        )
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_bytes(data)
    except (OSError, ValueError):
        return None
    return path.as_posix()


def verdict(command: str, tool: str) -> tuple[str, str | None] | None:
    """Why the call is refused and the file its program is saved in, or None when it passes."""
    readings = (True, False) if TERMINAL.fullmatch(tool) else (tool == "PowerShell",)
    for powershell, cmd in (
        (p, c) for p in readings for c in split_commands(command, powershell=p)
    ):
        words = program_words(cmd.words)
        match = INTERPRETER.fullmatch(words[0].text) if words else None
        if not match:
            continue
        name = match.group(1).lower()
        if name == "node":
            source, code = node_program(words[1:]), None
        else:
            source, code = python_program(words[1:])
        if source == "stdin" and cmd.fed:
            program = program_text(command, powershell, None)
            return STDIN_REASON.format(name=name), save(program, ".js" if name == "node" else ".py")
        if source == "code" and code is not None and code.multiline:
            return MULTILINE_REASON, save(program_text(command, powershell, code), ".py")
    return None


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        tool_input = event.get("tool_input") or {}
        refusal = verdict(str(tool_input.get("command") or ""), str(event.get("tool_name") or ""))
    except Exception as exc:  # fail open: a guard that crashes must not block every command
        note = f"stdin-code-guard: hook error, call let through: {type(exc).__name__}: {exc}"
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
    if refusal:
        reason, path = refusal
        advice = SAVED.format(path=path) if path else ALTERNATIVE
        # Bytes, not text: a cp1252 stderr would raise on the section sign and exit 1, which does not block.
        sys.stderr.buffer.write(f"BLOCKED (stdin-code-guard): {reason}{advice}\n".encode("utf-8"))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
