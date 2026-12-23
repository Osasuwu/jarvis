#!/usr/bin/env python3
"""PreToolUse guard for Bash|PowerShell|terminal: merge and push policy (Osasuwu/jarvis#2006).

Two rules, one script, because they are one question: may an agent session do this irreversible
thing to a default branch without the user in the loop? They hold in every repo; a repo's own merge
rules (which PRs a person merges) are its rules file's, enforced by the repo's own hooks and checks.

1. `gh pr merge ... --admin` (any position, `--admin=<v>`) is denied. Admin-merge is a human act;
   the cases a repo's rules allow are run by the user, never by the agent. A `gh pr merge`
   argument the hook cannot read asks, since it may be `--admin`, a value attached to a short flag
   (`-R$R`) included. In PowerShell the merge is read both with and without its empty
   arguments (`''`, `""`), which Windows PowerShell 5.1 drops before calling gh, and a `--%` in it asks: the
   rest of the line reaches gh unparsed, with `%VAR%` filled in. A `%VAR%` after `--%`
   asks in every tool. Any other merge passes. The hook is registered for shell
   tools only.
2. `git push` whose destination is master or main (refspec forms, `--all`/`--mirror`, `git -C`, a cd
   earlier in the command, or no refspec with master checked out) is denied in every repo. In PowerShell a
   `git` command is also read without its empty arguments, which Windows PowerShell 5.1 drops (`-o '' -o master`
   reaches git as `-o -o master`), in a world of its own, so a checkout that reading makes holds there; a `--%` in
   a push asks there, and a `%VAR%` after `--%` asks in every tool. An argument of a push
   the hook cannot read (`-o $X`, `--$X`, `$SRC:x`) asks: empty it vanishes, split it may add a refspec or a flag.
   So does one in a checkout or switch of two names before a bare push (`git switch $null master; git push`).

Outputs: deny = exit 2 with `BLOCKED (merge-push-guard): ...` on stderr; ask = exit 0 with the
`permissionDecision: "ask"` JSON on stdout; pass = exit 0, nothing printed. Across one command the
strongest wins (deny over ask), and every certain deny is decided before any `gh` or `git` lookup runs.
Hook input that cannot be read is denied. Stdlib only.

A merge through `gh api` (a non-GET request to `.../pulls/<n>/merge`, or GraphQL `mergePullRequest`) is
denied like `--admin`; API auto-merge passes like `--auto` (`gh_api_merge`).

An approving review is denied too (`gh_approve`): `gh pr review --approve`, or an `APPROVE` event sent through
`gh api`. The approval on a PR is a person's own act.

The hook reads command text, so it is a seatbelt for commands an agent writes in good faith and no
security boundary: some routes to a merge or a push never pass through text it can read. The stop that
holds for every route is the branch protection of the repo itself; set it up first.

Every token of a command line is scanned for the `git push` / `gh pr merge` shape, so a wrapper
(`sudo`, `xargs`, `time`, `echo`) in front of it does not hide it. The price is deliberate:
`echo git push origin main` is denied although it only prints the text.

The push rule follows the shell's state through the command: a set of "worlds" (working directory,
checked-out branch, `git config` / alias writes of this command), each of which a `cd`, a checkout,
`&&` / `||`, `!`, `if` / `while` / `for`, a subshell or a background job keeps, drops or splits the way
the shell would. A `cd` or checkout that may not happen keeps the world it started from. More than 16
worlds are given up on: the directory is unknown and a push asks, also after a checkout the dropped worlds
held (the checkout stays on record as unknown); the session state the dropped worlds disagreed on (a
variable, an alias, `GIT_DIR`, the positional parameters) reads as unknown afterwards. A command no world reaches (behind `exit`, behind a `cd` or checkout
the model says cannot fail) is still read once in a world of unknown directory: `--admin` and an
explicit default-branch refspec deny, an implicit push (bare, `HEAD`) asks. `exit` ends the shell only
outside a `{ }` group; `return` ends nothing. A compound that runs in a subshell (backgrounded, piped
out of or into) drops its `cd` when it ends; a PowerShell `{ }` block may not run, so a `Set-Location`
in it leaves both directories possible; `Start-Process -WorkingDirectory` moves the directory;
`xargs` / `parallel` that may supply the subcommand of `gh` or `git` ask; a subcommand word the
hook cannot read (`git $P ...`, `git $(printf push) ...`, `gh $S merge ...`) asks, and denies when
`--admin` is also there; the remote word of a push that holds an expansion asks (it may hold a
refspec); `git push --tags` alone updates no branch and passes unless `remote.<name>.mirror` is set
(then it mirrors every ref and asks), `--no-tags` after it undoes it; `env` option clusters
(`-iC DIR`, `--chdir=`), a nested `env env -C DIR`, an `env -S 'STRING'` split into words and joined to
the arguments behind it (`env -S 'git push' origin master` is `git push origin master`) and `command -v` / `-V`
(which only look the command up) are read as the shell reads them; `GIT_DIR`, `GIT_WORK_TREE` and
`GIT_CONFIG_*` count as exported after `export`, `declare -x` / `typeset -x` / `local -x` and under
`set -a` / `set -o allexport`; `git --config-env=NAME=VAR` is read through `VAR` (a shell variable
that is not exported is over-read as visible to git); a function that merges in any state the cap
dropped counts as one at its call; an unquoted `eval cd DIR; ...` is followed like the `cd`.

A loop (`for` / `while` / `until` / `select`, PowerShell `foreach` / `ForEach-Object` / `while`) is run again with the
worlds its body ended in until no new world appears, so a `cd` or checkout late in the body reaches the push at its
top (`for i in 1 2; do git push; git checkout master; done` is denied); a body that keeps producing worlds is
given up on after LOOP_PASSES re-runs, as past the cap. A `trap 'ACTION' SIGNAL` action is run as a command in the
world it was set in and in the worlds the command ended in.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import unicodedata

LOOKUP_TIMEOUT = 20  # seconds per gh / git call
LOOKUP_BUDGET = (
    30  # seconds for all the calls of one hook run together (the hook's own timeout is 60)
)
PREFIX = "BLOCKED (merge-push-guard): "

DEFAULT_BRANCHES = ("master", "main")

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
GIT_VALUE_GLOBALS = {
    "-C",
    "-c",
    "--git-dir",
    "--work-tree",
    "--namespace",
    "--super-prefix",
    "--config-env",
    "--attr-source",
}
PUSH_VALUE_LONG = {"--repo", "--push-option", "--receive-pack", "--exec"}
DIR_COMMANDS = {"cd", "chdir", "pushd", "set-location", "sl", "push-location"}
POP_COMMANDS = {"popd", "pop-location"}
PATH_OPTS = ("-C", "--git-dir", "--work-tree")  # git global options whose value is a path
OPERATORS = set(";&|()")
WINDOWS = os.name == "nt"
# variables that, exported, change what the next git / gh call acts on
SESSION_VARS = ("GH_REPO", "GIT_DIR", "GIT_WORK_TREE")
BRACES = re.compile(r"\{([^{}]*,[^{}]*)\}")
# a heredoc or here-string body opened on a line that names one of these is run, not just read
SHELL_WORDS = {
    "bash",
    "sh",
    "zsh",
    "dash",
    "ksh",
    "fish",
    "pwsh",
    "powershell",
    "cmd",
    "source",
    "eval",
    "iex",
    "invoke-expression",
}

ADMIN_DENY = (
    "gh pr merge --admin is denied: it bypasses the merge gates. The two sanctioned cases "
    "(a review-blind PR, a false-failing gate) are run by the user, not the agent: post the exact "
    "command on the PR and stop."
)


class LookupFailed(Exception):
    """gh or git could not answer; the caller asks the user. `code` is the exit status of a command that ran."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class Verdict:
    def __init__(self) -> None:
        self.deny: list[str] = []
        self.ask: list[str] = []

    def add(self, kind: list[str], reason: str) -> None:
        if reason not in kind:
            kind.append(reason)


# --- tokenising ------------------------------------------------------------------------------


def heredoc_word(line: str, i: int) -> tuple[str, int]:
    """The word at line[i:] with its quotes and backslashes removed (a heredoc delimiter: `EO"F"` is
    `EOF`), and the index after it."""
    out: list[str] = []
    while i < len(line) and line[i] not in " \t;&|()<>":
        ch = line[i]
        if ch in "'\"":
            end = line.find(ch, i + 1)
            end = len(line) if end < 0 else end
            out.append(line[i + 1 : end])
            i = end + 1
        elif ch == "\\":
            out.append(line[i + 1 : i + 2])
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out), i


PS_SINGLE_QUOTES = (
    "'\u2018\u2019\u201a\u201b"  # PowerShell reads the typographic quotes as quotes too
)
PS_DOUBLE_QUOTES = '"\u201c\u201d\u201e'
PS_QUOTE_TABLE = {ord(c): "'" for c in PS_SINGLE_QUOTES} | {ord(c): '"' for c in PS_DOUBLE_QUOTES}
ANSI_SIMPLE = {
    "a": "\a",
    "b": "\b",
    "e": "\x1b",
    "E": "\x1b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
}
# where an `@` surely starts a token in PowerShell, so an `@'` / `@"` ending the line opens a here-string; after `=`,
# `+` and the like it depends on whether the parser is in expression or argument mode
PS_TOKEN_START = " \t(;{|,"


def ps_blank(ch: str) -> bool:
    """Whether PowerShell splits words on `ch` as on a space: tab, \\v, \\f, NBSP, U+0085 and every Unicode
    space, line or paragraph separator (its tokenizer's IsWhitespace). Only \\r and \\n end a line."""
    return ch in " \t\v\f\u00a0\u0085" or (
        ord(ch) > 255 and unicodedata.category(ch) in ("Zs", "Zl", "Zp")
    )


def ps_spaces(command: str) -> str:
    """`command` with every character PowerShell splits words on, other than tab, turned into a space."""
    return "".join(" " if ch != "\t" and ps_blank(ch) else ch for ch in command)


PS_WORD_END = " \t;|&(){},<>"  # a word ends at these, and the next one starts after them


def ps_stop_word(line: str, i: int) -> int | None:
    """The end of the word at line[i] when its value is `--%` (quoted, backtick-escaped or glued to `;` and the like,
    PowerShell takes it as the stop-parsing token), else None."""
    value: list[str] = []
    j, n = i, len(line)
    while j < n and line[j] not in PS_WORD_END and len(value) <= 3:
        ch = line[j]
        if ch == "`":
            value.append(line[j + 1 : j + 2])
            j += 2
        elif ch in PS_SINGLE_QUOTES + PS_DOUBLE_QUOTES:
            family = PS_SINGLE_QUOTES if ch in PS_SINGLE_QUOTES else PS_DOUBLE_QUOTES
            j += 1
            while j < n and line[j] not in family and len(value) <= 3:
                if line[j] == "`" and family == PS_DOUBLE_QUOTES:
                    j += 1
                value.append(line[j : j + 1])
                j += 1
            j += 1
        else:
            value.append(ch)
            j += 1
    return min(j, n) if "".join(value) == STOP_PARSING else None


def ps_verbatim(line: str, i: int) -> tuple[str, int]:
    """The stop-parsing text that starts at line[i], just after a `--%`, as the hook should read it, and the index
    it ends at.

    PowerShell hands the rest of the line to the native program as it is, up to a `|` outside double quotes (and, in
    PowerShell 7, a `&&` likewise): a quote, a backtick, a `<#`, a `#`, `;`, `$` or `@'` there is a plain character,
    and nothing carries over to the next line. The program then splits it by the C runtime's rules, where only `"`
    groups. So the groups stay, a typographic `"` written as `"`, and an unclosed group is closed at the end; a `'`,
    a `(` or `{` outside a group and a `$` inside one are wrapped as literals, because the reader would open a string,
    read a group as code or expand a `$( )`. Other characters the reader takes as grammar can only make it stricter:
    it finds the words of a merge or a push wherever they stand. How the program then reads a `\"` or a `""` in a
    group is not modelled: a `gh pr merge` or `git push` holding `--%` asks."""
    out: list[str] = []
    inq = False
    n = len(line)
    j = i
    while j < n:
        ch = line[j]
        if not inq and (ch == "|" or line.startswith("&&", j)):
            break
        if (
            ch in PS_DOUBLE_QUOTES
        ):  # PowerShell ends the text at the `|` by any of its double quotes, typographic too
            inq = not inq
            out.append('"')
        elif (
            inq
        ):  # a `'` and a backtick are plain text inside a `"` group; a `$` is not, to the reader
            out.append('"' + "'" + ch + "'" + '"' if ch == "$" else ch)
        elif ch in PS_SINGLE_QUOTES:
            out.append('"' + ch + '"')
        elif ch in "({":  # the reader would open a group here and read the words in it as code
            out.append("'" + ch + "'")
        else:
            out.append(ch)
        j += 1
    if inq:
        out.append('"')
    return "".join(out), j


def scan_line(
    line: str,
    powershell: bool = False,
    stack: list[str] | None = None,
    joined: bool = False,
    loose_here: bool = True,
) -> tuple[str, list[tuple[bool, str]], str, bool]:
    """`line` without its trailing comment (and, in PowerShell, its `<# #>` block comments), the
    heredocs it opens as (strip_tabs, delimiter), the quote of a PowerShell here-string it opens
    (`@'` or `@"` ending the line), else "", and whether the line ends in a continuation (an unescaped
    `\\` in Bash, a backtick in PowerShell, outside a comment and single quotes).

    Quote-aware: a `#` starts a comment only at the start of a word outside quotes, and `<<` opens a
    heredoc only outside quotes and outside `(( ))`, `$[ ]` and `${ }`, except inside `$( ... )`, where
    quoting starts afresh. Bash reads `$'...'` with `\\'` as an escaped quote, and a `#` straight after
    the `)` of `$( )`, `<( )`, `>( )` or `$(( ))` as part of the word. PowerShell reads quotes its own
    way: the typographic ones too, the backtick escapes, `\\` is literal, and `<<` is no heredoc. `stack`
    is the quote state: the caller passes the same list for every line of a command, so a quote or
    `<# #>` left open on one line is still open on the next. `joined` marks a line spliced onto the
    previous one, so its first character is not the start of a word."""
    if stack is None:
        stack = ["cmd"]
    heredocs: list[tuple[bool, str]] = []
    escape = "`" if powershell else "\\"
    squotes, dquotes = (PS_SINGLE_QUOTES, PS_DOUBLE_QUOTES) if powershell else ("'", '"')
    kept: list[str] = []  # the pieces of the line outside block comments
    start = 0
    glued = (
        escaped
    ) = (
        -1
    )  # the index straight after a `)` that closed a substitution; the character an escape skipped
    continued = False
    i, n = 0, len(line)

    def text(end: int) -> str:
        return " ".join(kept + ([line[start:end]] if stack[-1] != "bc" else []))

    def dollar(at: int) -> bool:
        return at > 0 and line[at - 1] == "$" and at - 1 != escaped

    while i < n:
        ch, top = line[i], stack[-1]
        if top == "bc":
            if line.startswith("#>", i):
                stack.pop()
                start = i + 2
                i += 1
        elif top == "sq":
            if (
                ch in squotes
            ):  # a PowerShell `''` closes and reopens the string, which reads the same
                stack.pop()
        elif top == "ansi":
            if ch == "\\":
                i += 1
            elif ch == "'":
                stack.pop()
        elif top in ("arith", "$arith"):
            if ch == ")":
                stack.pop()
                if line.startswith(")", i + 1):
                    i += 1
                if top == "$arith":
                    glued = i + 1
        elif top == "brack":
            if ch == "]":
                stack.pop()
        elif ch == escape:
            continued = i == n - 1
            escaped = i + 1
            i += 1
        elif top == "dq":
            if ch in dquotes:
                stack.pop()
            elif line.startswith("$(", i):
                stack.append("sub")
                i += 1
        elif top == "brace":
            if ch == "}":
                stack.pop()
            elif (
                not powershell and ch in squotes
            ):  # PowerShell's `${name}` is a name, not a word list
                stack.append("sq")
            elif not powershell and ch in dquotes:
                stack.append("dq")
            elif not powershell and line.startswith("$(", i):
                stack.append("sub")
                i += 1
        elif powershell and line.startswith("<#", i):
            kept.append(line[start:i])
            stack.append("bc")
            i += 1
        elif (
            powershell
            and ch in "-`" + squotes + dquotes
            and (i == 0 or (line[i - 1] in PS_WORD_END and i - 1 != escaped))
            and ps_stop_word(line, i)
        ):
            # the stop-parsing token, however it is spelled: the rest of the line goes to the native program as it is
            end = ps_stop_word(line, i)
            kept.append(line[start:end])
            verbatim, start = ps_verbatim(line, end)
            kept.append(verbatim)
            i = start - 1
        elif (
            powershell
            and ch in squotes + dquotes
            and line[i - 1 : i] == "@"
            and not line[i + 1 :].strip()
            and (loose_here or i == 1 or (line[i - 2] in PS_TOKEN_START and i - 2 != escaped))
        ):
            # an `@` inside a word (`a@'`) or after a backtick is a plain character and the quote opens an ordinary
            # string, so the strict reading (`loose_here` off) opens no here-string there; after `=` and
            # the like, whether it starts a token depends on the parser's mode, so the caller reads it both ways
            return text(n), heredocs, ch, False
        elif ch in squotes:
            stack.append("ansi" if not powershell and dollar(i) else "sq")
        elif ch in dquotes:
            stack.append("dq")
        elif ch == "{" and dollar(i):
            stack.append("brace")
        elif ch == "[" and dollar(i) and not powershell:
            stack.append("brack")
        elif ch == "(":
            if line.startswith("((", i):
                stack.append("$arith" if dollar(i) else "arith")
                i += 1
            else:
                stack.append(
                    "sub"
                    if not powershell and (dollar(i) or line[i - 1 : i] in ("<", ">"))
                    else "cmd"
                )
        elif ch == ")":
            if len(stack) > 1 and stack.pop() == "sub":
                glued = i + 1
        elif (
            ch == "#"
            and i != glued
            and ((i == 0 and not joined) or line[i - 1 : i] in tuple(" \t;&|()"))
        ):
            return text(i), heredocs, "", False
        elif not powershell and line.startswith("<<", i) and not line.startswith("<<<", i):
            j = i + 2
            strip_tabs = line.startswith("-", j)
            j += strip_tabs
            while j < n and line[j] in " \t":
                j += 1
            word, end = heredoc_word(line, j)
            if word:
                heredocs.append((strip_tabs, word))
                i = end - 1
        i += 1
    return text(n), heredocs, "", continued


# the text value of an option (`--title "fix sh quoting"`, `-m='x'`), unless it opens like a shell command
# (`env -S "bash -s"`): a title that names a shell is no shell word, so `gh pr create --title "…" <<'EOF'` stays text
OPTION_TEXT = re.compile(
    r"""(?<!\S)(-[^\s"']*)(?:\s+|=)(?!["']\s*(?:\S*[\\/])?(?:%s)\s+-)(?:"[^"]*"|'[^']*')"""
    % "|".join(sorted(SHELL_WORDS)),
    re.IGNORECASE,
)


# an option that takes prose, never a command: its quoted value is text even when it opens with a shell name
TEXT_OPTION_VALUE = re.compile(
    r"""(?<!\S)(--(?:title|body|message|subject)|-[tmb])(?:\s+|=)(?:"[^"]*"|'[^']*')""",
    re.IGNORECASE,
)


def runs_body(line: str) -> bool:
    """Whether the heredoc / here-string body that `line` opens is itself fed to a shell."""
    line = OPTION_TEXT.sub(r"\1", TEXT_OPTION_VALUE.sub(r"\1", line))
    return any(
        re.sub(r"\.exe$", "", basename(word.strip("\"'"))) in SHELL_WORDS
        for word in re.split(r"[\s;&|()=]+", line)
    )


HERE_STRING_UNREAD = (
    "$HERESTRING"  # a here-string the hook does not read: an expansion, so a merge or push asks
)


def here_string_word(body: list[str]) -> str:
    """The word a PowerShell here-string with these body lines stands for on its opening line.

    The body is an argument like any other: `gh pr merge 5 @'<NL>--admin<NL>'@` hands gh
    `--admin`, and an empty body is dropped by Windows PowerShell 5.1 like `''`. Only a reading that is certain is
    made, and everything else fails closed: an empty body is `''`, so the empty-argument reading covers it; a body of
    one line with no quote of either kind is that line single-quoted; any other body (more than one line, a quote,
    which 5.1 mangles in native arguments) is an expansion the hook cannot read. A `$` or backtick that a `@"` body
    expands needs no case here: the word keeps it, and `unreadable` reads any word holding one as an expansion."""
    if not body:
        return "''"
    if len(body) > 1 or any(c in body[0] for c in PS_SINGLE_QUOTES + PS_DOUBLE_QUOTES):
        return HERE_STRING_UNREAD
    return "'" + body[0] + "'"


def ps_subexpressions(body: str) -> list[str]:
    """The commands of each `$( … )` a PowerShell `@"` here-string body runs when it expands: an unescaped `$(` up to
    its matching `)`, quotes, backtick escapes and comments inside it honoured; an unclosed one runs to the end of
    the body."""
    found: list[str] = []
    i, n = 0, len(body)
    while i < n:
        if body[i] == "`":
            i += 2
            continue
        if not body.startswith("$(", i):
            i += 1
            continue
        j, depth, quote = i + 2, 1, ""
        while j < n and depth:
            ch = body[j]
            if ch == "`":
                j += 1
            elif not quote and body.startswith(
                "<#", j
            ):  # a comment hides a `)`: the subexpression runs on past it
                close = body.find("#>", j + 2)
                j = n - 1 if close < 0 else close + 1
            elif (
                not quote and ch == "#"
            ):  # read as a comment wherever it stands: at worst more is read as code
                close = body.find("\n", j)
                j = n - 1 if close < 0 else close
            elif quote:
                if (
                    ch == quote
                    or (quote == "'" and ch in PS_SINGLE_QUOTES)
                    or (quote == '"' and ch in PS_DOUBLE_QUOTES)
                ):
                    quote = ""
            elif ch in PS_SINGLE_QUOTES:
                quote = "'"
            elif ch in PS_DOUBLE_QUOTES:
                quote = '"'
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            j += 1
        found.append(body[i + 2 : j - 1] if not depth else body[i + 2 :])
        i = j
    return found


def command_lines(command: str, powershell: bool = False, loose_here: bool = True) -> list[str]:
    """The logical lines of `command`: continuations joined (never out of a comment), comments cut, and
    the bodies of heredocs and PowerShell here-strings dropped unless their opening line pipes them into
    a shell; the `$( … )` commands of a `@"` body are kept, since the body runs them as it expands.

    `loose_here`: an `@'` / `@"` after `=` and the like opens a here-string (see `scan_line`)."""
    # Bash ends a line at \n only, PowerShell at \r too; Python's splitlines also splits at \v, \f, \x1c-\x1e,
    # U+0085 and U+2028/9, which a `#` comment or a word holds
    raw = re.split(r"\r\n|\r|\n" if powershell else r"\r?\n", command)
    if raw[-1:] == [""]:
        raw.pop()
    lines: list[str] = []
    stack = ["cmd"]
    k = 0
    while k < len(raw):
        line, heredocs, here_quote, continued = scan_line(
            raw[k], powershell, stack, False, loose_here
        )
        k += 1
        while (
            continued and k < len(raw)
        ):  # the trailing escape splices the next line on: Bash drops the pair, PowerShell leaves a gap
            # `main\` + `#x` is one word, but `main \` + `# x` leaves a comment after the splice
            glued = not powershell and line[-2:-1] != "" and line[-2:-1] not in tuple(" \t;&|()")
            more, more_docs, here_quote, continued = scan_line(
                raw[k], powershell, stack, glued, loose_here
            )
            line = line[:-1] + (" " if powershell else "") + more
            heredocs += more_docs
            k += 1
        ends: list[tuple[int, int]] = []
        expanded: list[str] = []  # the `$( … )` commands of the `@"` bodies
        resume = k
        opening = line  # what decides whether the bodies run: the line with each here-string as an opaque word
        chained = False
        while here_quote:
            family = (
                PS_SINGLE_QUOTES if here_quote in PS_SINGLE_QUOTES else PS_DOUBLE_QUOTES
            )  # any quote of the family closes it
            end = next(
                (m for m in range(resume, len(raw)) if raw[m][1:2] == "@" and raw[m][0] in family),
                None,
            )
            if end is None:
                break
            # the command goes on after the closing `'@`: the whole here-string is one word of its opening line
            ends.append((resume, end))
            if family == PS_DOUBLE_QUOTES:
                for sub in ps_subexpressions("\n".join(raw[resume:end])):
                    expanded += command_lines(sub, True, loose_here)
            tail = raw[end][2:]
            rest, _, here_quote, _ = scan_line(tail, powershell, stack, False, loose_here)
            # text glued to the closer starts a new argument in PowerShell, and a here-string opened on the closing
            # line chains on: neither is read, so the here-strings involved fail closed
            glued = tail[:1] not in ("", " ", "\t", ";", "|", ")")
            chained = chained or bool(here_quote)
            word = HERE_STRING_UNREAD if glued or chained else here_string_word(raw[resume:end])
            gap = " " if glued else ""
            line = line.rstrip()[:-2] + word + gap + rest
            opening = opening.rstrip()[:-2] + "HERESTRING" + gap + rest
            resume = end + 1
        if not here_quote and not ends:
            pos = k
            for strip_tabs, delimiter in heredocs:
                end = next(
                    (
                        m
                        for m in range(pos, len(raw))
                        if (raw[m].lstrip("\t") if strip_tabs else raw[m]).rstrip("\r") == delimiter
                    ),
                    None,
                )
                if end is None:
                    break  # no terminator: the body is not skipped, so nothing is hidden
                ends.append((pos, end + 1))
                pos = resume = end + 1
        lines.append(line)
        lines += expanded
        if runs_body(
            opening
        ):  # a shell name inside a body read as a word does not make the body run
            for start, stop in ends:
                lines += raw[start:stop]
        k = resume
    return lines


PLACEHOLDER = re.compile(r"\x00(\d+)\x00")
GROUP = re.compile(
    r"\x02(\d+)\x02"
)  # a bare `( … )` group, marked apart from a substitution only when grammar is read
REDIRECT = "\x01"  # stands for a redirect operator; the word glued after it is its target
QUOTED = (
    "\x03"  # grammar: starts a word a quote or escape is part of, so it never reads as a keyword
)
MARKS = (
    "\x00",
    REDIRECT,
    "\x02",
    QUOTED,
)  # in grammar the command text must hold none: it would forge one
WORD_BREAKS = " \t\n;&|()<>" + REDIRECT
FD_PREFIX = re.compile(r"(?<![^\s;&|()])\d+$")
FD_PREFIX_POWERSHELL = re.compile(r"(?<![^\s;&|()])(?:\d+|\*)$")  # `*>` redirects every stream
REDIRECT_OPERATOR = re.compile(r"(?:&>>?|[<>]+[&|]?)[ \t]*")
PS_SPECIAL = set(" \t\"';&|()<>$#\\`")


ANSI_NUMERIC = re.compile(
    r"x[0-9A-Fa-f]{1,2}|u[0-9A-Fa-f]{1,4}|U[0-9A-Fa-f]{1,8}|[0-7]{1,3}|c.", re.DOTALL
)


def ansi_c(text: str, i: int) -> tuple[str, int, bool]:
    """The value of the body of a Bash `$'...'` string that starts at text[i] (just after the `$'`), the
    index after its closing quote and whether it closed. Reads the escapes Bash does: `\\n`, `\\xHH`,
    `\\NNN`, `\\uHHHH`, `\\UHHHHHHHH`, `\\cX`, `\\'`; the value stops at a NUL, as Bash's does."""
    out: list[str] = []
    cut = False
    while i < len(text):
        ch = text[i]
        if ch == "'":
            return "".join(out), i + 1, True
        piece = ch
        i += 1
        if ch == "\\" and i < len(text):
            nxt = text[i]
            numeric = ANSI_NUMERIC.match(text, i)
            if numeric:
                code = numeric.group()
                if code[0] == "c":
                    piece = chr(ord(code[1]) & 0x1F)
                elif code[0] in "xuU":
                    piece = chr(int(code[1:], 16))
                else:
                    piece = chr(int(code, 8) & 0xFF)
                i = numeric.end()
            elif nxt in ANSI_SIMPLE:
                piece, i = ANSI_SIMPLE[nxt], i + 1
            elif nxt in "\\'\"?":
                piece, i = nxt, i + 1
        if piece == "\0":
            cut = True
        if not cut:
            out.append(piece)
    return "".join(out), i, False


def extract_substitutions(
    text: str, powershell: bool, grammar: bool = False
) -> tuple[str, list[str], bool]:
    """`text` with every substitution cut out and replaced by a placeholder word: `$( )`, `( )`, `<( )`,
    `>( )` and, in Bash, backticks. Returns that text, the cut-out bodies (each holding placeholders for
    what it nests) and whether every quote closed. Outside quotes a newline becomes `;`, a `>&` redirect
    is dropped, any other redirect (`>`, `>>`, `2>`, `&>`, `<`, PowerShell's `*>`) becomes the REDIRECT
    mark glued to its target word so `tokenize` can leave both out of the command's own arguments, and
    (PowerShell) a backtick escapes the next character instead of opening a substitution. `grammar`
    (Bash only): a bare `( )` group gets the GROUP mark instead, so `tokenize` can read it as a subshell."""
    bodies: list[str] = []
    state = {"closed": True}
    escape = "`" if powershell else "\\"
    groups = grammar and not powershell
    if powershell:  # the typographic quotes quote exactly as the ASCII ones do, and any quote of a family closes one of it
        text = text.translate(PS_QUOTE_TABLE)
    braces: list[
        bool
    ] = []  # PowerShell: per open `{`, whether it is a script block (`;{;` / `;};`) or `@{` / `${`

    if groups and any(mark in text for mark in MARKS):
        raise GrammarError("a reader mark in the command text")

    def place(body: str, mark: str = "\x00") -> str:
        bodies.append(body)
        return f"{mark}{len(bodies) - 1}{mark}"

    def quoted(out: list[str]) -> list[str]:
        """`out` with the QUOTED mark at the start of its last word: a quote or escape starts there."""
        before = "".join(out)
        k = max(before.rfind(c) for c in WORD_BREAKS) + 1
        return [before if before[k:].startswith(QUOTED) else before[:k] + QUOTED + before[k:]]

    def scan(i: int, closer: str | None) -> tuple[str, int]:
        out: list[str] = []
        quote = ""
        brace = 0  # grammar: open `${` outside quotes; bash reads to its `}` as one word
        while i < len(text):
            ch = text[i]
            if (
                groups
                and not quote
                and (
                    ch in "'\""
                    or text.startswith(("$'", '$"'), i)
                    or (ch == "\\" and text[i + 1 : i + 2] != "\n")
                )
            ):
                out = quoted(out)  # a quoted word is never a keyword: `"case"` is a command name
            if quote == "'":
                out.append(ch)
                i += 1
                if ch == "'":
                    quote = ""
            elif ch == escape:
                nxt = text[i + 1 : i + 2]
                if powershell and nxt:
                    # an escaped character is a literal one: written in quotes the reader keeps as they are, since
                    # the reader's lexer has no escape (a `\\'` there opened a string)
                    if quote:
                        out.append('"\'"\'"' if nxt == '"' else nxt)
                    elif nxt == "'":
                        out.append('"\'"')
                    elif nxt == '"':
                        out.append("'\"'")
                    else:
                        out.append("\\" + nxt if nxt in PS_SPECIAL else nxt)
                else:
                    out.append(text[i : i + 2])
                i += 2
            elif quote == '"':
                if powershell and text.startswith(
                    '""', i
                ):  # an escaped quote, not a close and a reopen
                    out.append('"\'"\'"')
                    i += 2
                elif ch == '"':
                    quote = ""
                    out.append(ch)
                    i += 1
                elif text.startswith("$(", i):
                    body, i = scan(i + 2, ")")
                    out.append(place(body))
                elif ch == "`" and not powershell:
                    body, i = scan(i + 1, "`")
                    out.append(place(body))
                else:
                    out.append(ch)
                    i += 1
            elif not powershell and text.startswith(
                "$'", i
            ):  # ANSI-C quoting: the word is what the escapes spell
                word, i, closed_here = ansi_c(text, i + 2)
                if not closed_here:
                    state["closed"] = False
                if groups and any(mark in word for mark in MARKS):
                    raise GrammarError("a reader mark spelled by an ANSI-C string")
                out.append("'" + word.replace("'", "'\"'\"'") + "'")
            elif not powershell and text.startswith(
                '$"', i
            ):  # locale quoting reads as the plain double-quoted string
                i += 1
            elif groups and text.startswith("${", i):
                brace += 1
                out.append("${")
                i += 2
            elif groups and brace and ch == "}":
                brace -= 1
                out.append(ch)
                i += 1
            elif groups and brace and ch in ";&|()<> \t\n":
                raise GrammarError(
                    f"{ch!r} inside a ${{…}}"
                )  # bash keeps it in the word; the reader would split there
            elif ch in "'\"":
                quote = ch
                out.append(ch)
                i += 1
            elif text.startswith(("$(", "<(", ">("), i):
                body, i = scan(i + 2, ")")
                out.append(place(body))
            elif ch == "(":
                body, i = scan(i + 1, ")")
                if groups and not body.replace(";", "").strip() and not "".join(out).endswith("="):
                    raise GrammarError(
                        "a `()` function definition"
                    )  # `echo () { nc x 80; }` redefines echo
                out.append(place(body, "\x02" if groups else "\x00"))
            elif ch == ")" and closer == ")":
                return "".join(out), i + 1
            elif ch == "`" and not powershell:
                if closer == "`":
                    return "".join(out), i + 1
                body, i = scan(i + 1, "`")
                out.append(place(body))
            elif ch == "\n":
                out.append(
                    " ; " if groups else ";"
                )  # spaced, a newline never fuses with a `;;` into `;;;`
                i += 1
            elif powershell and ch == "{":
                literal = bool(out) and out[-1][-1:] in ("@", "$")
                braces.append(not literal)
                out.append(
                    "{" if literal else ";{;"
                )  # a block is a statement of its own: the runner decides whether it ran
                i += 1
            elif powershell and ch == "}":
                literal = bool(braces) and not braces.pop()
                out.append("}" if literal else ";};")
                i += 1
            elif text.startswith(">&", i):
                before = "".join(out)
                fd = (FD_PREFIX_POWERSHELL if powershell else FD_PREFIX).search(
                    before
                )  # `2>&1`: the 2 is part of the redirect
                out = [before[: fd.start()] if fd else before]
                i = re.compile(r">&-?[^\s;&|()<>`'\"]*").match(text, i).end()
            elif text.startswith("&>", i) or ch in "<>":
                before = "".join(out)
                fd = (FD_PREFIX_POWERSHELL if powershell else FD_PREFIX).search(before)
                out = [before[: fd.start()] if fd else before, REDIRECT]
                i = REDIRECT_OPERATOR.match(text, i).end()
            else:
                out.append(ch)
                i += 1
        if quote:
            state["closed"] = False
        if brace:
            raise GrammarError("an unclosed ${")
        return "".join(out), i

    flat, _ = scan(0, None)
    return flat, bodies, state["closed"]


MAX_EXPANSION = 64


def expand_braces(word: str) -> list[str]:
    """Bash brace expansion of one word (`--{admin,squash}` is two words). A word with whitespace or a
    double quote (JSON text) and an expansion past MAX_EXPANSION words stay as they are."""
    if any(ch in word for ch in ' \t"'):
        return [word]
    words = [word]
    while True:
        found = next((w for w in words if BRACES.search(w)), None)
        if found is None:
            return words
        match = BRACES.search(found)
        expanded = [
            found[: match.start()] + alt + found[match.end() :] for alt in match.group(1).split(",")
        ]
        words = [w for w in words if w is not found] + expanded
        if len(words) > MAX_EXPANSION:
            return [word]


OPERATOR_PIECE = re.compile(
    r"&&|\|\||;;|[;&|]"
)  # a stray parenthesis ends the command but is no operator

# Grammar mode (Bash only, opt-in by `grammar=True`): the operators then split
# with the parentheses and the `case` clause ends kept, so `tokenize` can read a `case` and a `( … )` subshell.
GRAMMAR_PIECE = re.compile(r";;&|;;|;&|&&|\|\||[;&|()]")
COMPOUND_START = {
    "!",
    "{",
    "then",
    "do",
    "else",
    "elif",
    "if",
    "while",
    "until",
}  # a command may follow them
TIME_PREFIXES = (
    [],
    ["time"],
)  # the words before a reserved word; `time -p` is left to the judge, which reads `-p` as the program
CASE_END = {";;", ";&", ";;&"}
COMPOUND_CLOSERS = {"}", "fi", "done"}  # may follow a closed `( … )` or `esac` with no `;` between


class GrammarError(ValueError):
    """Shell grammar `tokenize` cannot follow in grammar mode; the caller treats the command as unparsed."""


def tokenize(
    flat: str,
    bodies: list[str],
    windows_paths: bool,
    powershell: bool = False,
    grammar: bool = False,
) -> list[list[str] | str]:
    """The simple commands of `flat` (split at ; & | and a stray parenthesis) as token lists, with the operators
    between them as strings (`&&` `||` `|` `&` `;` `;;`). After each command come its substitutions' and
    groups' commands between the markers "(" and ")", so the caller can scope a cd to them.

    `grammar` (Bash only): a `case` is read, its subject and patterns are no commands (what they
    substitute is), and a `( … )` subshell in command position is its commands, not a word. What it cannot
    follow (an unclosed `case`, a `(pattern)` clause, a word after `esac` or a subshell, a stray `)` or
    `;;`) raises GrammarError, so a command is never judged by a reading the shell does not share."""
    grammar = grammar and not powershell
    if windows_paths:  # outside quotes shlex would eat the backslash of C:\Users\x\gh.exe (PowerShell keeps it, so the doubled one is harmless there)
        flat = re.sub(r"\\(?=[A-Za-z0-9_.])", r"\\\\", flat)
    lexer = shlex.shlex(flat, posix=True, punctuation_chars="();&|")
    lexer.whitespace_split = True
    lexer.commenters = ""
    if powershell:  # a backslash is a plain character there: `"C:\temp\"` closes at its quote, `echo C:\temp\` + newline ends the word
        lexer.escape = ""
    try:
        tokens = list(lexer)
    except ValueError:  # unbalanced quote: fall back to whitespace
        if grammar:
            raise GrammarError("unbalanced quote") from None
        tokens = flat.split()
    segments: list[list[str] | str] = []
    current: list[str] = []
    nested: list[int] = []
    raw: list[
        str
    ] = []  # grammar: the command's words as written, marks kept, so a quoted `time` is no keyword

    def flush() -> None:
        nonlocal current, nested, raw
        raw = []
        segments.append(current)
        for index in nested:
            segments.append("(")
            segments.extend(
                s for s in tokenize(bodies[index], bodies, windows_paths, powershell, grammar) if s
            )
            segments.append(")")
        current, nested = [], []

    def substituted(tok: str, kinds: tuple[re.Pattern, ...]) -> list[int]:
        return [
            int(m.group(1))
            for kind in kinds
            for m in kind.finditer(tok)
            if int(m.group(1)) < len(bodies)
        ]

    if grammar:
        # `cases` holds one state per open `case`: "word" (its subject next), "in", "pat0" (a pattern or
        # `esac` next), "pat" (a `|` or `)` next), "patn" (a pattern after `|`), "body" (commands).
        # `after`: a `( … )` or `esac` just closed, so only a redirect or a closing word may follow.
        cases: list[str] = []
        after = False
        for tok in tokens:
            state = cases[-1] if cases else "body"
            if tok and set(tok) <= OPERATORS:
                after = False
                for piece in GRAMMAR_PIECE.findall(tok):
                    if state in ("in", "pat0") and piece == ";":
                        continue  # a newline before `in` or between clauses
                    if state == "pat" and piece == "|":
                        state = cases[-1] = "patn"
                    elif state == "pat" and piece == ")":
                        flush()
                        state = cases[-1] = "body"
                    elif state != "body":
                        raise GrammarError(f"{piece!r} in a case {state}")
                    elif piece in CASE_END:
                        if not cases:
                            raise GrammarError(f"{piece!r} outside a case")
                        flush()
                        segments.append(";")
                        state = cases[-1] = "pat0"
                    elif piece in "()":
                        raise GrammarError(f"a stray {piece!r}")
                    else:
                        flush()
                        segments.append(piece)
                continue
            head = tok.split(REDIRECT)[0]
            subs = substituted(tok, (PLACEHOLDER, GROUP))
            if state == "word":
                nested += subs
                cases[-1] = "in"
            elif state == "in":
                if tok != "in":
                    raise GrammarError("a case subject of more than one word")
                cases[-1] = "pat0"
            elif state == "pat0" and head == "esac":
                nested += subs  # a redirect target's substitution
                cases.pop()
                after = True
            elif state in ("pat0", "patn"):
                if GROUP.fullmatch(head):
                    raise GrammarError("a `(pattern)` case clause")
                nested += subs  # the pattern is no command; what it substitutes runs
                cases[-1] = "pat"
            elif state == "pat":
                raise GrammarError("a case pattern of more than one word")
            elif cases and head == "esac" and not current:
                nested += subs
                cases.pop()
                after = True
            else:
                at_start = raw in TIME_PREFIXES  # where bash reads a reserved word
                if after:
                    if head in COMPOUND_CLOSERS:
                        flush()
                    elif head:
                        raise GrammarError(f"{head!r} after a closed compound command")
                if tok == "case" and at_start and not after:
                    if current or nested:
                        flush()
                    cases.append("word")
                elif GROUP.fullmatch(head) and at_start:
                    if current:
                        flush()
                    nested += (
                        subs  # a subshell: its commands, and any its redirect target substitutes
                    )
                    after = True
                elif tok in COMPOUND_START and at_start and not after:
                    continue  # `then x=1 cmd`, a lone `do`: the keyword is grammar, the rest a command
                else:
                    nested += subs
                    raw.append(tok)  # a redirect at the start too: `>f case` is no `case`
                    tok = GROUP.sub("$SUB", PLACEHOLDER.sub("$SUB", tok)).replace(QUOTED, "")
                    if REDIRECT in tok:
                        tok = tok.split(REDIRECT)[0]
                        if not tok:
                            continue
                    current += expand_braces(tok)
        if cases:
            raise GrammarError("an unclosed case")
        flush()
        return segments

    for tok in tokens:
        if tok and set(tok) <= OPERATORS:
            flush()
            for piece in OPERATOR_PIECE.findall(tok):
                if (
                    piece != "&" or not powershell
                ):  # `&` is the call operator in PowerShell, a background job in a shell
                    segments.append(piece)
        else:
            nested += [
                int(m.group(1)) for m in PLACEHOLDER.finditer(tok) if int(m.group(1)) < len(bodies)
            ]
            tok = PLACEHOLDER.sub("$SUB", tok)
            if (
                REDIRECT in tok
            ):  # the text before a redirect (`HEAD:main>log`) is the word's own; the redirect and its target are not
                tok = tok.split(REDIRECT)[0]
                if not tok:
                    continue
            current += [tok] if powershell else expand_braces(tok)
    flush()
    return segments


def split_command(
    command: str,
    windows_paths: bool = True,
    powershell: bool = False,
    grammar: bool = False,
    loose_here: bool = True,
) -> list[list[str] | str]:
    """Simple commands (split at newline and ; & |) as token lists, the operators between them as strings;
    each substitution's commands follow the command that holds it, between the markers "(" and ")". `windows_paths` keeps the backslashes
    of C:\\Users\\x\\gh.exe; off, they are shell escapes (`g\\it`). `grammar`: see `tokenize`; it raises
    GrammarError on shell grammar it cannot follow."""
    return split_text(
        "\n".join(command_lines(command, powershell, loose_here)),
        windows_paths,
        powershell,
        grammar,
    )


def split_text(
    text: str, windows_paths: bool, powershell: bool, grammar: bool = False
) -> list[list[str] | str]:
    flat, bodies, closed = extract_substitutions(text, powershell, grammar)
    if not closed and "\n" in text:  # a stray quote must not swallow the lines after it
        if grammar and not powershell:
            raise GrammarError("unclosed quote")
        return [
            seg for line in text.split("\n") for seg in split_text(line, windows_paths, powershell)
        ]
    return [s for s in tokenize(flat, bodies, windows_paths, powershell, grammar) if s]


def basename(token: str) -> str:
    return re.split(r"[\\/]", token)[-1].lower()


def is_gh(token: str) -> bool:
    return re.fullmatch(r"gh(\.exe|\.cmd|\.bat)?", basename(token)) is not None


def is_git(token: str) -> bool:
    return basename(token) in ("git", "git.exe")


ASSIGNMENT = re.compile(r"[A-Za-z_]\w*=")
PS_VARIABLE = re.compile(r"\$[A-Za-z_]\w*")


class Session:
    """The SESSION_VARS a command has set so far. `exported` reaches every later git / gh call; `local` is
    a shell variable that only becomes one by `export NAME`. Scoped like the working directory."""

    def __init__(
        self,
        exported: dict[str, str],
        local: dict[str, str] | None = None,
        config_set: bool = False,
    ) -> None:
        self.exported = exported
        self.local = local or {}
        self.config_set = (
            config_set  # the command exported GIT_CONFIG_COUNT / GIT_CONFIG_PARAMETERS
        )
        self.vars: dict[
            str, str
        ] = {}  # every variable the command assigned: filled into gh arguments and command words
        self.positionals: list[str] | None = (
            None  # $1 $2 ... ($@) after `set --` or inside a function; None when not known
        )
        self.git_aliases: dict[
            str, str
        ] = {}  # alias.<name> values a `git config` of this command wrote
        self.functions: dict[
            str, dict
        ] = {}  # shell functions the command defined: name -> {"merge": its body runs `gh pr merge`}
        self.allexport = (
            False  # `set -a` / `set -o allexport`: every assignment after it is exported
        )

    def copy(self) -> "Session":
        other = Session(dict(self.exported), dict(self.local), self.config_set)
        other.vars = dict(self.vars)
        other.positionals = None if self.positionals is None else list(self.positionals)
        other.git_aliases = dict(self.git_aliases)
        other.functions = dict(self.functions)
        other.allexport = self.allexport
        return other

    def key(self) -> tuple:
        return (
            tuple(sorted(self.exported.items())),
            tuple(sorted(self.local.items())),
            self.config_set,
            tuple(sorted(self.vars.items())),
            None if self.positionals is None else tuple(self.positionals),
            tuple(sorted(self.git_aliases.items())),
            tuple(sorted((name, body["merge"]) for name, body in self.functions.items())),
            self.allexport,
        )

    def apply(self, tokens: list[str], texts: list | None = None) -> None:
        first = tokens[0]
        if (
            first.startswith("$")
            and not first.lower().startswith("$env:")
            and PS_VARIABLE.fullmatch(first.partition("=")[0])
        ):
            name, eq, value = first.partition(
                "="
            )  # PowerShell: `$a='x'`, `$a = 'x'`, `$a=@('p','q')`
            if not eq and len(tokens) >= 3 and tokens[1] == "=":
                eq, value = "=", tokens[2]
            if eq:
                if (
                    value == "@$SUB" and texts and texts[0] and len(texts[0]) == 1
                ):  # an array literal: its items, comma-joined
                    value = texts[0][0]
                self.vars[name[1:]] = value
        elif first == "set":
            if tokens[1:2] == ["--"]:
                self.positionals = tokens[2:]
            else:
                self.set_options(tokens[1:])
        elif first == "shift":
            if self.positionals:
                self.positionals = self.positionals[1:]
        elif first in ("local", "declare", "typeset", "readonly"):
            exporting = False
            for word in tokens[1:]:
                if word.startswith(("-", "+")) and not ASSIGNMENT.match(word):
                    exporting = exporting or (
                        word[0] == "-" and "x" in word
                    )  # `declare -x` is `export`
                elif exporting:
                    self.export_word(word)
                elif ASSIGNMENT.match(word):
                    name, _, value = word.partition("=")
                    self.assign(name, value)
        elif first in ("read", "unset"):
            for word in tokens[1:]:
                self.vars.pop(word, None)
        elif first.lower().startswith("$env:"):
            name, eq, value = first[5:].partition("=")
            if not eq and len(tokens) == 3 and tokens[1] == "=":
                eq, value = "=", tokens[2]
            if eq and name.upper() in SESSION_VARS:
                self.exported[name.upper()] = value
            elif eq and name.upper() in CONFIG_VARS:
                self.config_set = True
        elif first == "export":
            for word in tokens[1:]:
                self.export_word(word)
        elif all(ASSIGNMENT.match(t) for t in tokens):
            for word in tokens:
                name, _, value = word.partition("=")
                self.assign(name, value)

    def export_word(self, word: str) -> None:
        """`export NAME[=value]`, also `declare -x NAME[=value]`."""
        name, eq, value = word.partition("=")
        if name in CONFIG_VARS:
            self.config_set = True
        if eq and ASSIGNMENT.match(word):
            self.vars[name] = value
        if name not in SESSION_VARS:
            return
        if eq:
            self.exported[name] = value
        elif name in self.local:
            self.exported[name] = self.local[name]
        else:
            self.exported.setdefault(
                name, ""
            )  # exported with no value yet: a later assignment keeps it exported

    def assign(self, name: str, value: str) -> None:
        """`NAME=value` as a variable: exported when it already is, or under `set -a`; else a shell variable only `export NAME` publishes."""
        self.vars[name] = value
        if self.allexport and name in CONFIG_VARS:
            self.config_set = True
        if name in self.exported or (
            self.allexport and name in SESSION_VARS
        ):  # assigning an exported variable keeps it exported
            self.exported[name] = value
        elif name in SESSION_VARS:
            self.local[name] = value

    def set_options(self, words: list[str]) -> None:
        """`set -a` / `set -o allexport` turn allexport on, `+a` / `+o allexport` off; clusters (`-ea`) and `-o NAME` are read."""
        k = 0
        while k < len(words):
            word = words[k]
            k += 1
            if len(word) < 2 or word[0] not in "-+" or word == "--":
                break
            on = word[0] == "-"
            for letter in word[1:]:
                if letter == "a":
                    self.allexport = on
                elif letter == "o":
                    name = words[k] if k < len(words) else ""
                    k += 1
                    if name == "allexport":
                        self.allexport = on

    def value(self, tokens: list[str], i: int, name: str) -> str | None:
        """`name` for the command at tokens[i]: a `NAME=v` word before it (`GH_REPO=o/r gh ...`), else the exported value."""
        for tok in reversed(tokens[:i]):
            if tok.startswith(name + "="):
                return tok[len(name) + 1 :]
        return self.exported.get(name)

    def config_env(self, tokens: list[str], i: int) -> bool:
        """Whether the git call at tokens[i] runs with GIT_CONFIG_COUNT / GIT_CONFIG_PARAMETERS the command set."""
        return self.config_set or any(
            tok.startswith(tuple(v + "=" for v in CONFIG_VARS)) for tok in tokens[:i]
        )

    def config_env_opts(self, tokens: list[str], i: int, opts: list[str]) -> list[str]:
        """`--config-env=NAME=ENVVAR` as the `-c NAME=value` it means, ENVVAR read from the command's inline assignments, its
        variables or the hook's own environment (a variable that is not set reads as empty, as git fails on it)."""
        out: list[str] = []
        k = 0
        while k < len(opts):
            opt = opts[k]
            if opt == "--config-env" and k + 1 < len(opts):
                pair, k = opts[k + 1], k + 2
            elif opt.startswith("--config-env="):
                pair, k = opt.partition("=")[2], k + 1
            else:
                out.append(opt)
                k += 1
                continue
            name, _, env = pair.rpartition("=")  # git splits at the last `=`
            value = self.value(tokens, i, env)
            if value is None:
                value = self.vars.get(env, os.environ.get(env))
            out += [
                "-c",
                f"{name}={value or ''}",
            ]  # set nowhere: git fails on it, so nothing is pushed
        return out

    def git_opts(self, tokens: list[str], i: int) -> list[str]:
        """GIT_DIR / GIT_WORK_TREE as the global options that mean the same."""
        opts = []
        for name, flag in (("GIT_DIR", "--git-dir"), ("GIT_WORK_TREE", "--work-tree")):
            value = self.value(tokens, i, name)
            if value:
                opts.append(f"{flag}={value}")
        return opts


def native_path(path: str, windows: bool | None = None) -> str:
    """`/c/Users/x` (a Git Bash drive path) as `C:/Users/x` on Windows, where Python cannot open the former."""
    if windows is None:
        windows = WINDOWS
    found = re.fullmatch(r"/([A-Za-z])(/.*)?", path)
    if windows and found:
        return f"{found.group(1).upper()}:{found.group(2) or '/'}"
    return path


COMMAND_PREFIXES = {
    "builtin",
    "command",
    "eval",
    "time",
}  # run the word after them (and its own options) as it is
LEADING_WORDS = COMMAND_PREFIXES | {
    "{",
    "then",
    "do",
    "else",
    "elif",
    "if",
    "while",
    "until",
    "!",
}  # shell syntax in front of a command


def resolve_dir(cwd: str | None, target: str | None) -> str | None:
    """`target` as a directory that exists, relative to `cwd`; None when it cannot be told."""
    if not target or target == "-" or any(ch in target for ch in "$%`"):
        return None
    target = native_path(os.path.expanduser(target))
    if not os.path.isabs(target):
        if cwd is None:
            return None
        target = os.path.join(cwd, target)
    target = os.path.normpath(target)
    return target if os.path.isdir(target) else None


ENV_COMMAND = re.compile(r"env(\.exe)?")


def env_walk(words: list[str]) -> tuple[str | None, list[str] | None, list[str]]:
    """(the `-C` / `--chdir` directory, the words after one `env`'s options and NAME=value words, the options and
    NAME=value words themselves without their `-S` strings); the words are None when an `-S` string is an expansion.
    An `-S` string is split and read as more of the arguments, as env does."""
    chdir = None
    kept: list[str] = []
    k = 0
    while k < len(words):
        arg = words[k]
        start = k
        k += 1
        if arg in ("-", "--"):  # GNU env reads options up to the first word that is not one
            kept.append(arg)
            break
        if not arg.startswith("-"):
            k -= 1
            break
        split = None
        if arg.startswith("--"):
            name, eq, value = arg.partition("=")
            if "--chdir".startswith(name) or "--split-string".startswith(
                name
            ):  # getopt_long takes any unique prefix: --chd, --ch, --sp
                value = value if eq else (words[k] if k < len(words) else None)
                k += 0 if eq else 1
                if "--chdir".startswith(name):
                    chdir = value
                else:
                    split = value
            elif "--unset".startswith(name) and not eq:
                k += 1
        else:
            for n, letter in enumerate(
                arg[1:], 2
            ):  # a cluster: -vC DIR, -iuFOO, -ivCDIR; a value letter takes the rest or the next word
                if letter in "CuSa":
                    value = arg[n:]
                    if not value:
                        value = words[k] if k < len(words) else None
                        k += 1
                    if letter == "C":
                        chdir = value
                    elif letter == "S":
                        split = value
                    break
        if split is None:
            kept += words[start:k]
            continue
        if "$" in split:
            return chdir, None, kept
        try:
            words = shlex.split(split) + words[k:]
        except ValueError:
            return chdir, None, kept
        k = 0
    while k < len(words) and ASSIGNMENT.match(words[k]):
        kept.append(words[k])
        k += 1
    return chdir, words[k:], kept


def env_options(words: list[str]) -> tuple[str | None, list[str] | None]:
    """(the `-C` / `--chdir` directory, the words after one `env`'s options and NAME=value words); None when an `-S` string is an expansion."""
    chdir, rest, _ = env_walk(words)
    return chdir, rest


def env_joined(words: list[str]) -> list[str]:
    """The words after an `env` with each `-S` string split into the words it stands for and joined to the arguments behind it
    (`-S 'git push' origin master` is `git push origin master`), through a nested `env` too. An `-S` string the hook cannot
    split (an expansion, an unclosed quote) leaves the words as they are."""
    chdir, rest, kept = env_walk(words)
    if rest is None:
        return words
    if rest and ENV_COMMAND.fullmatch(basename(rest[0])):
        rest = [rest[0]] + env_joined(rest[1:])
    return kept + rest


def env_dir(tokens: list[str], i: int, cwd: str | None) -> str | None:
    """The directory the command at tokens[i] runs in: `cwd`, unless the `env -C DIR` / `--chdir DIR` before it moves it
    (a nested `env env -C DIR` too, each directory relative to the one before)."""
    for e, tok in enumerate(tokens[:i]):  # noqa: B007 - read after the loop
        if ENV_COMMAND.fullmatch(basename(tok)):
            break
    else:
        return cwd
    where = cwd
    words = tokens[e + 1 : i]
    while True:
        chdir, words = env_options(words)
        if words is None:
            return None
        if chdir is not None:
            where = resolve_dir(where, chdir)
        if not words or not ENV_COMMAND.fullmatch(basename(words[0])):
            return where
        words = words[1:]


def head_command(tokens: list[str]) -> list[str]:
    """`tokens` from the command itself on: `{ cd d; }`, `then cd d`, `time cd d`, `command -- cd d` run `cd`."""
    k = 0
    prefix = None  # the command prefix whose options are being skipped
    while k < len(tokens) - 1:
        tok = tokens[k]
        if tok in COMMAND_PREFIXES:
            prefix = tok
        elif prefix and tok.startswith("-"):
            if prefix == "command" and re.fullmatch(r"-[A-Za-z]*[vV][A-Za-z]*", tok):
                return ["command"]  # `command -v cd` looks `cd` up; it does not run it
        elif tok in LEADING_WORDS:
            prefix = None
        else:
            break
        k += 1
    return tokens[k:]


def next_dir(cwd: str | None, tokens: list[str]) -> str | None:
    """The working directory after this segment; None when it cannot be told."""
    tokens = head_command(tokens)
    name = basename(tokens[0])
    if name in POP_COMMANDS:
        return None
    if name not in DIR_COMMANDS:
        return cwd
    target = None
    args = tokens[1:]
    k = 0
    while k < len(args):
        arg = args[k]
        if arg.lower() in ("-path", "-literalpath"):
            target = args[k + 1] if k + 1 < len(args) else None
            break
        if (arg.startswith("-") and arg != "-") or arg.lower() == "/d":
            k += 1
            continue
        target = arg
        break
    return resolve_dir(cwd, target)


# --- gh pr merge -----------------------------------------------------------------------------


class Merge:
    def __init__(self) -> None:
        self.admin = False
        self.disable_auto = False
        self.unknown = False  # an argument is an expansion the hook cannot read: it may be --admin


def unreadable(arg: str, powershell: bool = False) -> bool:
    """Whether a word still holds an expansion (`$x`, `$(..)` as `$SUB`, a backtick, a PowerShell `@splat`) after resolving."""
    return "$" in arg or "`" in arg or (powershell and re.match(r"@\w", arg) is not None)


def unread_by_gh(arg: str, powershell: bool = False) -> bool:
    """`unreadable`, or (PowerShell) a word holding a double quote: Windows PowerShell 5.1 hands it to the native
    program as a quote, which the program's own parsing then strips, so `'"--admin"'` reaches gh as `--admin` and
    `'"push"'` git as `push`. This guard's own reading only: the other guards keep `unreadable`."""
    return unreadable(arg, powershell) or (powershell and '"' in arg)


STOP_PARSING = "--%"
CMD_VARIABLE = re.compile(r"%[^%]+%")
STOP_PARSING_ASK = (
    "after `--%` PowerShell hands gh the rest of the line as it is (quotes, `;` and `%VAR%` included), "
    "which the hook cannot read; confirm the merge"
)


ARGUMENT_PUSH_ASK = (
    "an argument of this `git push` is an expansion the hook cannot read; empty it vanishes (`-o $X -o master` "
    "reaches git as `-o -o master`), split or as a flag (`--all`) it may push master/main too, confirm"
)
STOP_PARSING_PUSH_ASK = (
    "after `--%` PowerShell hands git the rest of the line as it is (quotes, `;` and `%VAR%` included), "
    "which the hook cannot read; cannot rule out master/main, confirm"
)
PERCENT_PUSH_ASK = "a `%VAR%` after `--%` is filled in from the environment in PowerShell, so it may name master/main; confirm"


def stop_parsing_vars(tokens: list[str], i: int) -> list[str]:
    """`tokens` with each `%NAME%` after a `--%` word behind tokens[i] marked as an expansion (`$%NAME%`).

    After PowerShell's stop-parsing token the rest of the line reaches the native program as it is, except that
    `%NAME%` is filled in from the environment: `gh pr merge 5 --% %X%` with X=--admin is an --admin merge.
    In a POSIX shell `--%` is an ordinary word that gh rejects as an unknown flag; the
    mark is kept there too, so such a merge asks in every tool."""
    if STOP_PARSING not in tokens[i + 1 :]:
        return tokens
    k = tokens.index(STOP_PARSING, i + 1)
    return tokens[: k + 1] + [
        CMD_VARIABLE.sub(lambda m: "$" + m.group(0), t) for t in tokens[k + 1 :]
    ]


API_MERGE_DENY = (
    "a merge through `gh api` is denied: a raw PUT to .../pulls/<n>/merge or a GraphQL mergePullRequest "
    "skips gh's merge-state check, which is what `--admin` does (D12). Merge with `gh pr merge` (in a cloud "
    "session the jarvis plugin's gh shim serves it over REST, with that check; scripts/gh_rest)."
)
API_MERGE_PATH = re.compile(r"(?:^|/)repos/[^/\s]+/[^/\s]+/pulls/[^/\s]+/merge/?(?:[?#].*)?$")
API_VALUE_FLAGS = {
    "-X",
    "--method",
    "-H",
    "--header",
    "-f",
    "--raw-field",
    "-F",
    "--field",
    "--input",
    "-q",
    "--jq",
    "-t",
    "--template",
    "--hostname",
    "--cache",
    "-p",
    "--preview",
}
API_BODY_FLAGS = {"-f", "--raw-field", "-F", "--field", "--input"}


def gh_api_merge(tokens: list[str], i: int) -> bool:
    """Whether the `gh` at tokens[i] is `gh api` merging a PR: a non-GET request to .../pulls/<n>/merge, or a
    GraphQL document that calls mergePullRequest. Auto-merge (`ccr/auto_merge`,
    enablePullRequestAutoMerge) waits for the requirements like `gh pr merge --auto`, so it is not one."""
    j = gh_first_word(tokens, i)
    if tokens[j : j + 1] != ["api"]:
        return False
    method, body, endpoint, texts = None, False, None, []
    k = j + 1
    while k < len(tokens):
        word = tokens[k]
        name, eq, value = word.partition("=") if word.startswith("--") else (word, "", "")
        if (
            word.startswith("-")
            and len(word) > 1
            and not eq
            and word[:2] in API_VALUE_FLAGS
            and len(word) > 2
            and not word.startswith("--")
        ):
            name, value, eq = (
                word[:2],
                word[2:],
                "=",
            )  # an attached short value: `-XPUT`, `-fquery=...`
        if name in API_VALUE_FLAGS:
            if not eq:
                k += 1
                value = tokens[k] if k < len(tokens) else ""
            if name in ("-X", "--method"):
                method = value.upper()
            if name in API_BODY_FLAGS:
                body = True
                texts.append(value)
        elif endpoint is None and not word.startswith("-"):
            endpoint = word
        k += 1
    if endpoint is None:
        return False
    if endpoint.strip("/") == "graphql":
        return any(re.search(r"\bmergePullRequest\b", t) for t in texts)
    method = method or ("POST" if body else "GET")
    return method not in ("GET", "HEAD") and API_MERGE_PATH.search(endpoint) is not None


APPROVE_DENY = (
    "an approving review is denied: the approval on a PR is the user's own press on GitHub. "
    "Leave the PR waiting for it; a comment or a change request passes."
)
API_REVIEW_PATH = re.compile(r"(?:^|/)pulls/[^/\s]+/reviews(?:/[^/\s]+/events)?/?(?:[?#].*)?$")


def gh_approve(tokens: list[str], i: int) -> bool:
    """Whether the `gh` at tokens[i] approves a PR, with `gh pr review` or a review `gh api` sends."""
    j = gh_first_word(tokens, i)
    rest = tokens[j + 1 :]
    if tokens[j : j + 1] == ["pr"]:
        k = gh_first_word(tokens, j)
        return tokens[k : k + 1] == ["review"] and any(
            t.split("=")[0] == "--approve" or re.match(r"-[cr]*a", t) for t in tokens[k + 1 :]
        )
    if tokens[j : j + 1] != ["api"]:
        return False
    if "graphql" in rest:
        return any(re.search(r"\b(?:add|submit)PullRequestReview\b", t) for t in rest) and any(
            re.search(r"\bAPPROVE\b", t) for t in rest
        )
    return any(API_REVIEW_PATH.search(t) for t in rest) and any(
        re.search(r"(?:^|=|^-[fF])event=['\"]?APPROVE\b", t) for t in rest
    )


def gh_merge_args(tokens: list[str], i: int) -> list[str] | None:
    """The args of the `gh pr merge` that tokens[i] starts: the flags before `pr` and `merge`, then those after `merge`."""

    def skip_flags(j: int) -> int:
        while j < len(tokens) and tokens[j].startswith("-"):
            j += (
                2 if tokens[j] in ("-R", "--repo") else 1
            )  # the value of -R / --repo is not a subcommand
        return j

    j = skip_flags(i + 1)  # gh takes -R/--repo before the subcommand as well
    if tokens[j : j + 1] != ["pr"]:
        return None
    k = skip_flags(j + 1)
    if tokens[k : k + 1] != ["merge"]:
        return None
    # the flags before `merge` are read like the ones after it: an expansion there may be --admin too
    return tokens[i + 1 : j] + tokens[j + 1 : k] + tokens[k + 1 :]


def parse_merge(args: list[str], powershell: bool = False) -> Merge:
    merge = Merge()
    it = iter(args)
    for arg in it:
        if arg == "--":
            selector = next(it, None)
            merge.unknown = merge.unknown or (
                selector is not None and unread_by_gh(selector, powershell)
            )
            break
        if arg.startswith("--"):
            name, eq, value = arg.partition("=")
            if (
                name == "--admin"
            ):  # `--admin=<anything>` is denied, whatever its value (`--% --admin=%X%`)
                merge.admin = True
            elif unread_by_gh(name, powershell) or (eq and unread_by_gh(value, powershell)):
                merge.unknown = True
            elif name == "--disable-auto":
                merge.disable_auto = True
            elif name in VALUE_LONG and not eq:
                value = next(
                    it, None
                )  # the flag's value is not an argument of its own, but may be --admin unquoted
                merge.unknown = merge.unknown or (
                    value is not None and unread_by_gh(value, powershell)
                )
        elif arg.startswith("-") and len(arg) > 1:
            for j, ch in enumerate(arg[1:], start=1):
                if ch in "$`":
                    merge.unknown = True
                    break
                if ch in VALUE_SHORT:
                    value = arg[j + 1 :]  # an attached value (`-R$R`, `-R=$R`) is this word's rest
                    if len(value) > 1 and value.startswith("="):
                        value = value[
                            1:
                        ]  # gh (pflag) strips one `=` only when something follows: `-b=` has the value `=`
                    if not value:
                        value = next(it, None)  # the flag's value is the next word
                    # unquoted, a value may split into `o/r --admin`, attached or not
                    merge.unknown = merge.unknown or (
                        value is not None and unread_by_gh(value, powershell)
                    )
                    break
        else:
            if unread_by_gh(arg, powershell):
                merge.unknown = True
    return merge


DEADLINE: list[float] = []  # [monotonic time by which every lookup of this hook run must be over]


def run(args: list[str], cwd: str | None, env: dict | None = None) -> str:
    if not DEADLINE:
        DEADLINE.append(time.monotonic() + LOOKUP_BUDGET)
    remaining = DEADLINE[0] - time.monotonic()
    if remaining <= 0:
        raise LookupFailed(f"{args[0]} {args[1]}: the {LOOKUP_BUDGET}s lookup budget is spent")
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            cwd=cwd,
            env=env,
            timeout=min(LOOKUP_TIMEOUT, remaining),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LookupFailed(f"{args[0]} {args[1]}: {exc}") from exc
    if proc.returncode != 0:
        raise LookupFailed(
            f"{args[0]} {args[1]} exited {proc.returncode}: {proc.stderr.strip()[:200]}",
            proc.returncode,
        )
    return proc.stdout


# --- git push --------------------------------------------------------------------------------


SWEEPING_OPTIONS = ("--all", "--mirror", "--branches")
CONFIG_VARS = (
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM",
)  # GIT_CONFIG alone: git ignores it for a push
CONFIG_READS = ("-l", "--list")
PUSH_CONFIG_KEY = re.compile(
    r"remote\..*\.(?:push|mirror)|push\.default|branch\..*\.(?:merge|remote)|include\.path|includeif\..*\.path",
    re.IGNORECASE,
)
BRANCH_UPSTREAM_OPTIONS = (
    "-u",
    "--set-upstream",
    "--unset-upstream",
)  # prefixes: `-uorigin/x`, `--set-upstream-to=x`
FALSE_VALUES = ("", "false", "no", "off", "0")  # what git reads as a boolean that is off
UNKNOWN = "?"  # a branch the command checks out but whose name cannot be read from the text


class Push:
    def __init__(
        self, opts: list[str], cwd: str | None, mode: str, names: list[str] | None = None
    ) -> None:
        self.opts = opts
        self.cwd = cwd
        self.mode = mode  # "head" (HEAD as a refspec), "bare" (no refspec), "tags" (--tags, no refspec) or "named" (a branch name without a destination)
        # the sources of a "named" push that push.default=upstream maps onto their upstreams (a `+` refspec is not mapped)
        self.names = names or []
        # (cwd, opts, branch) of every checkout / switch earlier in the same command
        self.checkouts: list[tuple[str | None, list[str], str]] = []
        # the command changed a setting that decides where a push goes before this push ran
        self.config_changed = False


def git_args(tokens: list[str], i: int) -> tuple[list[str], str | None, list[str]]:
    """(global options, subcommand, args after it) of the git invocation at tokens[i]."""
    j = i + 1
    opts: list[str] = []
    while j < len(tokens) and tokens[j].startswith("-"):
        if tokens[j] in GIT_VALUE_GLOBALS:
            opts += tokens[j : j + 2]
            j += 2
        else:
            opts.append(tokens[j])
            j += 1
    sub = tokens[j] if j < len(tokens) else None
    return opts, sub, tokens[j + 1 :]


def deny_push(verdict: Verdict, dest: str) -> None:
    verdict.add(
        verdict.deny, f"direct push to {dest} is denied - push a feature branch and open a PR"
    )


def writes_push_config(args: list[str]) -> bool:
    """Whether a `git config` with these args sets a key that decides where `git push` goes."""
    positionals: list[str] = []
    it = iter(args)
    for arg in it:
        if arg in CONFIG_READS or arg.startswith(("--get", "--list")):
            return False
        if arg in ("-f", "--file", "--blob", "--type", "--default"):
            next(it, None)
        elif not arg.startswith("-"):
            positionals.append(arg)
    if positionals and positionals[0] == "set":  # `git config set key value`
        positionals = positionals[1:]
    return bool(positionals) and PUSH_CONFIG_KEY.fullmatch(positionals[0]) is not None


def push_segment(
    verdict: Verdict,
    pushes: list[Push],
    opts: list[str],
    args: list[str],
    cwd: str | None,
    powershell: bool = False,
) -> None:
    sweeping = delete = tags = False
    positionals: list[str] = []
    it = iter(args)
    for arg in it:
        if arg == "--":
            positionals += list(it)
            break
        if arg.startswith("--"):
            name = arg.partition("=")[0]
            if any(
                option.startswith(name) for option in SWEEPING_OPTIONS
            ):  # git takes any prefix of a long option
                sweeping = True
            elif len(name) >= 4 and "--tags".startswith(name):
                tags = True
            elif name.startswith("--no-") and "--no-tags".startswith(
                name
            ):  # `--no-tags` (or a prefix of it) undoes an earlier `--tags`
                tags = False
            elif name == "--delete":
                delete = True
            elif name in PUSH_VALUE_LONG and "=" not in arg:
                next(it, None)
        elif arg.startswith("-") and len(arg) > 1:
            for j, ch in enumerate(arg[1:], start=1):
                if ch == "o":
                    if j == len(arg) - 1:
                        next(it, None)
                    break
                if ch == "d":
                    delete = True
        else:
            positionals.append(arg)
    if sweeping:
        deny_push(verdict, "every branch (--all/--mirror/--branches), the default branch included,")
        return
    refspecs = positionals[
        1:
    ]  # git takes --repo only when no positional is given, so the first positional is always the remote
    head = named = computed = False
    names: list[str] = []
    for spec in refspecs:
        forced = spec.startswith("+")
        spec = spec.lstrip("+")
        dest = spec.split(":", 1)[1] if ":" in spec else spec
        name = re.sub(r"^(refs/)?heads/", "", dest)
        full = dest if dest.startswith("refs/") else "refs/heads/" + re.sub(r"^heads/", "", dest)
        if spec == ":":
            deny_push(verdict, "every matching branch (`:`), the default branch included,")
            return
        if (
            ":" not in spec and name.upper() in ("HEAD", "@")
        ):  # git reads HEAD in any case on Windows; a substitution that prints the branch arrives as HEAD
            head = True
        elif any(fnmatch.fnmatchcase(f"refs/heads/{branch}", full) for branch in DEFAULT_BRANCHES):
            deny_push(verdict, "master/main" if "*" in name else name)
            return
        elif re.search(r"[$`]", dest):
            computed = True  # a destination computed at run time: only a later literal master/main can still deny
        elif ":" not in spec and not delete:
            named = True  # git applies remote.<name>.push to a refspec without a destination
            if not forced:  # and push.default=upstream sends a branch name to its upstream
                names.append(name)
    if computed:
        verdict.add(
            verdict.ask,
            "a `git push` destination is an expansion the hook cannot read; cannot rule out master/main, confirm",
        )
    elif not (positionals and "$" in positionals[0]) and any(
        unreadable(a, powershell) for a in args
    ):
        # an option, its value or a refspec's source the hook cannot read: empty, it vanishes from the argv (a PowerShell
        # `$null` always, an empty variable unquoted in a shell or in Windows PowerShell 5.1), so `-o $X -o master` hands
        # git `-o -o master`; split or as a flag (`--$X` = `--all`) it changes the push the same way
        verdict.add(verdict.ask, ARGUMENT_PUSH_ASK)
    if (
        positionals and "$" in positionals[0]
    ):  # unquoted, it splits into the remote and a refspec: `R="origin master"; git push $R`
        verdict.add(
            verdict.ask,
            "the remote of this `git push` is an expansion the hook cannot read; it may hold a refspec for master/main too, confirm",
        )
    if not refspecs:
        # `git push --tags` without a refspec sends tags only, no branch (unless a remote is a mirror: push_verdict)
        pushes.append(Push(opts, cwd, "tags" if tags else "bare"))
    elif head:
        pushes.append(Push(opts, cwd, "head"))
    elif named:
        pushes.append(Push(opts, cwd, "named", names))


def git_cwd(cwd: str | None, opts: list[str], fallback: str | None) -> tuple[bool, str | None]:
    if cwd is not None:
        return True, cwd
    native = native_opts(opts)
    values = [native[k + 1] for k, o in enumerate(native[:-1]) if o in PATH_OPTS]
    values += [o.partition("=")[2] for o in native if o.startswith(("--git-dir=", "--work-tree="))]
    return (True, fallback) if any(os.path.isabs(v) for v in values) else (False, None)


def native_opts(opts: list[str], windows: bool | None = None) -> list[str]:
    """`opts` with the value of each -C, --git-dir and --work-tree run through native_path."""
    out = []
    for k, o in enumerate(opts):
        if k and opts[k - 1] in PATH_OPTS:
            o = native_path(o, windows)
        elif o.startswith(("--git-dir=", "--work-tree=")):
            flag, _, value = o.partition("=")
            o = f"{flag}={native_path(value, windows)}"
        out.append(o)
    return out


def git_out(opts: list[str], args: list[str], cwd: str | None) -> str:
    git = shutil.which("git")
    if git is None:
        raise LookupFailed("git not found on PATH")
    return run([git, *native_opts(opts), *args], cwd).strip()


def repo_id(cwd: str | None, opts: list[str], fallback: str | None) -> str | None:
    """The git directory of the repository a git call at `cwd` with `opts` works in, None when unreadable.
    Git itself reports the canonical path, whatever junction, link or drive-letter case reached it."""
    ok, where = git_cwd(cwd, opts, fallback)
    if not ok:
        return None
    try:
        return git_out(opts, ["rev-parse", "--absolute-git-dir"], where)
    except LookupFailed:
        return None


def assumed_branch(push: Push, fallback: str | None) -> str | None:
    """The branch the latest checkout / switch earlier in the command left checked out in the push's
    repository, whatever `cd` or `-C` reached it. A checkout whose repository cannot be read counts as
    the push's, so one that cannot be placed never hides it."""
    here = repo_id(push.cwd, push.opts, fallback)
    for cwd, opts, branch in reversed(push.checkouts):
        other = repo_id(cwd, opts, fallback)
        if here is None or other is None or here == other:
            return branch
    return None


def branch_after(sub: str, args: list[str]) -> str | None:
    """The branch a `git checkout|switch|branch|rebase|symbolic-ref` leaves checked out: its name, UNKNOWN
    when the text does not give it, None when the command does not move HEAD to a branch (paths, `-- file`)."""
    if sub == "branch":
        if not any(a in ("-m", "-M", "--move") for a in args):
            return None
        names = [a for a in args if not a.startswith("-")]
        return names[0] if len(names) == 1 and not re.search(r"[$%`*?]", names[0]) else UNKNOWN
    if sub == "rebase":
        # `git rebase [options] <upstream> <branch>` checks <branch> out first; `--root <branch>` has no upstream
        names = []
        it = iter(args)
        root = False
        for arg in it:
            if arg == "--root":
                root = True
            elif arg in (
                "--onto",
                "-s",
                "--strategy",
                "-X",
                "--strategy-option",
                "-x",
                "--exec",
                "-C",
            ):
                next(it, None)
            elif not arg.startswith("-"):
                names.append(arg)
        if len(names) < (1 if root else 2):
            return None
        if names[-1].upper() in ("HEAD", "@"):
            return None
        return names[-1] if not re.search(r"[$%`*?]|@\{", names[-1]) else UNKNOWN
    if sub == "symbolic-ref":
        names = []
        it = iter(args)
        for arg in it:
            if arg == "-m":
                next(it, None)
            elif not arg.startswith("-"):
                names.append(arg)
        if len(names) != 2 or names[0] != "HEAD":  # one name is a read
            return None
        target = names[1]
        if not target.startswith("refs/heads/") or re.search(r"[$%`*?]", target):
            return UNKNOWN
        return target[len("refs/heads/") :]
    if sub not in ("checkout", "switch"):
        return None
    positionals: list[str] = []
    tracking = pathspec = False
    it = iter(args)

    def new_name(name: str | None) -> str:
        return name if name and not re.search(r"[$%`*?]", name) else UNKNOWN

    for arg in it:
        if arg == "--":
            pathspec = (
                next(it, None) is not None
            )  # `main --` switches; `main -- file` restores a file
            break
        if arg == "--track" or arg.startswith("--track="):
            tracking = True
        elif arg in ("--create", "--force-create", "--orphan"):
            return new_name(next(it, None))
        elif arg.startswith(("--create=", "--force-create=", "--orphan=")):
            return new_name(arg.partition("=")[2])
        elif arg == "--detach" or arg.startswith("--detach="):
            return UNKNOWN
        elif arg.startswith("--"):
            if arg in ("--conflict", "--pathspec-from-file", "--unified"):
                next(it, None)
        elif arg.startswith("-") and arg != "-":
            for j, ch in enumerate(
                arg[1:], start=1
            ):  # a cluster of short options: `-fbmain` is -f -b main
                if ch in "bBcC":
                    return new_name(arg[j + 1 :] or next(it, None))
                if ch == "d":
                    return UNKNOWN
                if ch == "t":
                    tracking = True
                if ch == "U":
                    if j == len(arg) - 1:
                        next(it, None)
                    break
        else:
            positionals.append(arg)
    if (
        not pathspec
        and len(positionals) > 1
        and any(re.search(r"[$%`]|^@\w", p) for p in positionals)
    ):
        # an expansion may vanish (an empty `$X`, a PowerShell `$null` or empty `@splat`): `git switch $null master`
        # reaches git as `switch master`
        return UNKNOWN
    if (
        pathspec or not positionals or positionals[0] == "." or len(positionals) > 1
    ):  # `<tree> <path>...` restores files
        return None
    target = positionals[0]
    if target.upper() in ("HEAD", "@"):  # stays on the branch it is on
        return None
    if target == "-" or re.search(r"[$%`*?]|@\{", target):
        return UNKNOWN
    if tracking:  # `--track origin/x` creates a local branch `x`
        remote_branch = re.sub(r"^refs/remotes/", "", target).partition("/")[2]
        return remote_branch or UNKNOWN
    return target


def configured_upstream(push: Push, branch: str, cwd: str | None) -> str:
    """The branch `branch.<name>.merge` names (`master` for `refs/heads/master`), "" when unset. `@{push}` cannot
    resolve it when the remote is a path or URL, yet push.default=upstream still sends the push there."""
    try:
        merged = git_out(push.opts, ["config", "--get", f"branch.{branch}.merge"], cwd)
    except LookupFailed:
        return ""
    return re.sub(r"^refs/heads/", "", merged)


def mirror_ask(verdict: Verdict, push: Push, cwd: str | None) -> None:
    """A remote.<name>.mirror that is on makes a push without a refspec (`--tags` alone included) mirror every ref."""
    try:
        mirrors = git_out(push.opts, ["config", "--get-regexp", r"^remote\..*\.mirror$"], cwd)
    except LookupFailed:
        mirrors = ""
    for line in mirrors.splitlines():
        _, space, value = line.partition(" ")  # a key without a value is a boolean that is on
        if not space or value.strip().lower() not in FALSE_VALUES:
            verdict.add(
                verdict.ask,
                "a remote.<name>.mirror setting makes `git push` mirror every ref, master/main included",
            )
            break


def push_verdict(verdict: Verdict, push: Push, fallback_cwd: str | None) -> None:
    if (
        push.mode == "tags"
    ):  # `git push --tags` without a refspec sends tags, unless a mirror remote turns it into a mirror push
        ok, cwd = git_cwd(push.cwd, push.opts, fallback_cwd)
        if ok:
            mirror_ask(verdict, push, cwd)
        else:
            verdict.add(
                verdict.ask,
                "cannot tell whether a remote.<name>.mirror setting makes this `git push --tags` mirror every ref (unknown working directory)",
            )
        return
    named = (
        push.mode == "named"
    )  # a branch name without a destination: remote.<name>.push or push.default=upstream can send it to master
    assumed = assumed_branch(push, fallback_cwd)
    if not named:
        if assumed in DEFAULT_BRANCHES:
            deny_push(verdict, assumed)
            return
        if assumed == UNKNOWN:
            verdict.add(
                verdict.ask,
                "cannot tell which branch `git push` updates after a checkout or switch in the same command",
            )
            return
    ok, cwd = git_cwd(push.cwd, push.opts, fallback_cwd)
    if not ok:
        if not named:
            verdict.add(
                verdict.ask,
                "cannot tell which branch `git push` updates (unknown working directory)",
            )
        return
    if not named:
        try:
            branch = assumed or git_out(push.opts, ["symbolic-ref", "--short", "-q", "HEAD"], cwd)
        except LookupFailed as exc:
            verdict.add(verdict.ask, f"cannot tell which branch `git push` updates ({exc})")
            return
        if branch in DEFAULT_BRANCHES:
            deny_push(verdict, branch)
            return
    if push.mode == "bare":
        try:
            default = git_out(push.opts, ["config", "--get", "push.default"], cwd)
        except LookupFailed:
            default = ""
        if default.lower() == "matching":
            deny_push(
                verdict, "master/main (push.default=matching updates every same-named branch)"
            )
            return
        try:
            upstream = f"{assumed}@{{push}}" if assumed else "@{push}"
            target = git_out(
                push.opts, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", upstream], cwd
            )
        except LookupFailed:
            target = ""
            if assumed and default.lower() in ("upstream", "tracking"):
                # a branch the command made has no upstream to read yet, and this setting pushes to it
                verdict.add(
                    verdict.ask,
                    f"push.default={default} pushes to the upstream of a branch created in this command; cannot rule out master/main",
                )
            elif (
                default.lower() in ("upstream", "tracking")
                and (merged := configured_upstream(push, branch, cwd)) in DEFAULT_BRANCHES
            ):
                deny_push(verdict, merged)
                return
        if "/" in target and target.split("/", 1)[1] in DEFAULT_BRANCHES:
            deny_push(verdict, target.split("/", 1)[1])
            return
        mirror_ask(verdict, push, cwd)
    if named and push.names:
        try:
            default = git_out(push.opts, ["config", "--get", "push.default"], cwd)
        except LookupFailed:
            default = ""
        if default in (
            "upstream",
            "tracking",
        ):  # git sends `git push origin feature` to feature's upstream (it rejects other spellings)
            for name in push.names:
                try:
                    git_out(push.opts, ["rev-parse", "--verify", "-q", name], cwd)
                except (
                    LookupFailed
                ):  # nothing by that name yet: the command may be about to create the branch
                    verdict.add(
                        verdict.ask,
                        f"push.default={default} pushes to the upstream of a branch created in this command; cannot rule out master/main",
                    )
                    continue
                try:
                    target = git_out(
                        push.opts,
                        ["rev-parse", "--abbrev-ref", "--symbolic-full-name", f"{name}@{{push}}"],
                        cwd,
                    )
                except LookupFailed:  # a tag, or a branch without an upstream: git has nothing to map it to; or a remote that is a path
                    upstream = configured_upstream(push, name, cwd)
                    if upstream in DEFAULT_BRANCHES:
                        deny_push(verdict, upstream)
                        return
                    continue
                if "/" in target and target.split("/", 1)[1] in DEFAULT_BRANCHES:
                    deny_push(verdict, target.split("/", 1)[1])
                    return
    try:
        configured = git_out(push.opts, ["config", "--get-regexp", r"^remote\..*\.push$"], cwd)
    except LookupFailed:
        configured = ""
    if configured:
        verdict.add(
            verdict.ask,
            "a remote.<name>.push refspec decides what `git push` updates; cannot rule out master/main",
        )
    if push.config_changed:
        verdict.add(
            verdict.ask,
            "a setting that decides what `git push` updates was changed earlier in this command; cannot rule out master/main",
        )


# --- entry -----------------------------------------------------------------------------------


def analyze_shell(
    command: str, base_cwd: str | None, env: dict, verdict: Verdict, powershell: bool = False
) -> None:
    if powershell:
        command = ps_spaces(command)
        if command_lines(command, True, False) != command_lines(command, True, True):
            # an `@'` / `@"` after `=` and the like may open a here-string or an ordinary string, as the parser's mode
            # decides: both readings run, and what either finds stands
            strict = Verdict()
            analyze_variant(command, base_cwd, env, strict, True, True, False)
            for reason in strict.deny:
                verdict.add(verdict.deny, reason)
            for reason in strict.ask:
                verdict.add(verdict.ask, reason)
    analyze_variant(command, base_cwd, env, verdict, True, powershell)
    if split_command(command, False, powershell) != split_command(command, True, powershell):
        # a backslash before a letter is a Windows path or a shell escape (`mer\ge`); only a deny of the
        # escape reading is kept, so a path never turns into a prompt
        escaped = Verdict()
        analyze_variant(command, base_cwd, env, escaped, False, powershell)
        for reason in escaped.deny:
            verdict.add(verdict.deny, reason)


# --- analysis: each command of a tool call, in every state the shell can be in when it runs ---------


MAX_WORLDS = (
    16  # past this many distinct states the analysis gives up on the directory, so every push asks
)
GH_BUILTIN = {
    "accessibility",
    "actions",
    "agent-task",
    "alias",
    "api",
    "attestation",
    "auth",
    "browse",
    "cache",
    "codespace",
    "completion",
    "config",
    "copilot",
    "extension",
    "gist",
    "gpg-key",
    "help",
    "issue",
    "label",
    "licenses",
    "org",
    "pr",
    "preview",
    "project",
    "release",
    "repo",
    "ruleset",
    "run",
    "search",
    "secret",
    "ssh-key",
    "status",
    "variable",
    "version",
    "workflow",
}  # gh 2.87 `gh --help`: a first word outside this set may be a user alias
GIT_BUILTIN = {
    "add",
    "am",
    "apply",
    "archive",
    "bisect",
    "blame",
    "branch",
    "bundle",
    "cat-file",
    "checkout",
    "cherry-pick",
    "clean",
    "clone",
    "commit",
    "commit-tree",
    "config",
    "count-objects",
    "credential",
    "describe",
    "diff",
    "diff-index",
    "diff-tree",
    "difftool",
    "fetch",
    "for-each-ref",
    "format-patch",
    "fsck",
    "gc",
    "grep",
    "gui",
    "hash-object",
    "help",
    "init",
    "log",
    "ls-files",
    "ls-remote",
    "ls-tree",
    "maintenance",
    "merge",
    "merge-base",
    "mergetool",
    "mktree",
    "mv",
    "name-rev",
    "notes",
    "pack-refs",
    "pull",
    "push",
    "range-diff",
    "read-tree",
    "rebase",
    "reflog",
    "remote",
    "repack",
    "request-pull",
    "reset",
    "restore",
    "rev-parse",
    "revert",
    "rm",
    "send-pack",
    "shortlog",
    "show",
    "show-ref",
    "sparse-checkout",
    "stash",
    "status",
    "submodule",
    "subtree",
    "switch",
    "symbolic-ref",
    "tag",
    "update-ref",
    "var",
    "version",
    "whatchanged",
    "worktree",
    "write-tree",
}  # a git alias cannot shadow these; any other subcommand may be one
WRAPPERS = {
    "sudo",
    "doas",
    "env",
    "xargs",
    "parallel",
    "time",
    "command",
    "builtin",
    "nohup",
    "exec",
    "nice",
    "timeout",
    "stdbuf",
    "setsid",
}
SUB_WORD = re.compile(r"\$SUB(\d+)")  # a substitution, numbered by number_subs
VAR_WORD = re.compile(r"\$\{?([A-Za-z_]\w*)\}?")
PS_SPLAT = re.compile(r"@([A-Za-z_]\w*)")
ECHO_OPTION = re.compile(r"-[neE]+")
PS_START_VALUES = {
    "-filepath",
    "-argumentlist",
    "-args",
    "-arg",
    "-workingdirectory",
    "-verb",
    "-redirectstandardinput",
    "-redirectstandardoutput",
    "-redirectstandarderror",
    "-windowstyle",
    "-credential",
    "-environment",
}


class Cmd:
    """A simple command: its words, and the units of each substitution / group in them, in order."""

    def __init__(self, tokens: list[str], subs: list[list]) -> None:
        self.tokens = tokens
        self.subs = subs


class World:
    """One state the shell can be in when a command runs: working directory, the branches the command checked
    out, whether it changed a push setting, its variables. Never changed once returned; `copy()` first."""

    def __init__(
        self, cwd: str | None, session: Session, checkouts: tuple = (), config_changed: bool = False
    ) -> None:
        self.cwd = cwd
        self.session = session
        self.checkouts = checkouts  # (cwd, opts, branch) of every checkout / switch so far
        self.config_changed = config_changed

    def copy(self) -> "World":
        return World(self.cwd, self.session.copy(), self.checkouts, self.config_changed)

    def key(self) -> tuple:
        return (self.cwd, self.checkouts, self.config_changed, self.session.key())


VARIES = "$?"  # the value of a variable the dropped worlds disagree on: unreadable, so whatever reads it asks
VARIES_ALIAS = "?"  # a git alias the dropped worlds disagree on


def merge_sessions(sessions: list[Session]) -> Session:
    """One session standing for all of them: what every one agrees on is kept, what they differ in reads as unknown."""
    merged = sessions[0].copy()
    for attr, unknown in (
        ("exported", VARIES),
        ("local", VARIES),
        ("vars", VARIES),
        ("git_aliases", VARIES_ALIAS),
    ):
        values: dict[str, set] = {}
        for session in sessions:
            for name in getattr(session, attr):
                values.setdefault(name, set())
        for name in values:
            seen = {
                getattr(session, attr).get(name) for session in sessions
            }  # None where a session lacks the name
            getattr(merged, attr)[name] = seen.pop() if len(seen) == 1 else unknown
    merged.config_set = any(session.config_set for session in sessions)
    if any(session.positionals != merged.positionals for session in sessions):
        merged.positionals = None
    merged.allexport = any(session.allexport for session in sessions)
    for name in {
        name for session in sessions for name in session.functions
    }:  # a merge body in any world is one at the call
        merged.functions[name] = {
            "merge": any(session.functions.get(name, {}).get("merge") for session in sessions)
        }
    return merged


def trap_action(args: list[str]) -> str:
    """The command `trap [-p | -l] [--] ACTION SIGNAL...` sets, else ''. Bare `trap` and `trap -p` only list the traps."""
    while args and args[0] in ("-p", "-l", "--"):
        args = args[1:]
    return args[0] if len(args) >= 2 else ""


LOOP_PASSES = (
    4  # re-runs of a loop body before the worlds its iterations start in stand as one unknown world
)


def collapse(worlds: list[World]) -> list[World]:
    """One world of unknown directory standing for all of `worlds`."""
    unknown_checkout = (
        ((None, (), UNKNOWN),) if any(w.checkouts for w in worlds) else ()
    )  # a push still asks after a checkout the cap dropped
    session = merge_sessions(
        [w.session for w in worlds]
    )  # GIT_DIR, an alias or a variable one dropped world set stays in play
    return [World(None, session, unknown_checkout, any(w.config_changed for w in worlds))]


def dedupe(worlds: list[World]) -> list[World]:
    seen: dict[tuple, World] = {}
    for world in worlds:
        seen.setdefault(world.key(), world)
    out = list(seen.values())
    return collapse(out) if len(out) > MAX_WORLDS else out


def with_checkout(checkouts: tuple, made: tuple) -> tuple:
    """`checkouts` plus the checkout `made`. An earlier one in the same repository can no longer decide a push
    (`assumed_branch` reads the latest), so it is dropped: a loop that checks out again each time ends in the same world."""
    return tuple(c for c in checkouts if c[:2] != made[:2]) + (made,)


def parse_units(items: list) -> list:
    """`split_command`'s stream as Cmd objects (each with the units of its substitutions) and operator strings."""
    units: list = []
    k = 0
    while k < len(items):
        item = items[k]
        k += 1
        if isinstance(item, str):
            if item not in ("(", ")"):
                units.append(item)
            continue
        subs = []
        while k < len(items) and items[k] == "(":
            depth, j = 1, k + 1
            while j < len(items) and depth:
                depth += (items[j] == "(") - (items[j] == ")")
                j += 1
            subs.append(parse_units(items[k + 1 : j - 1]))
            k = j
        units.append(Cmd(item, subs))
    return units


def split_statements(units: list) -> list[tuple[list, str]]:
    """(units, terminator) per statement; a statement is cut at `;`, `;;` and `&`."""
    statements: list[tuple[list, str]] = []
    current: list = []
    for unit in units:
        if isinstance(unit, str) and unit in (";", ";;", "&"):
            statements.append((current, unit))
            current = []
        else:
            current.append(unit)
    if current:
        statements.append((current, ";"))
    return statements


def strip_first(units: list) -> list:
    """`units` without the first word (a shell keyword) of its first command."""
    first = units[0]
    if first.tokens[1:]:
        return [Cmd(first.tokens[1:], first.subs)] + units[1:]
    rest = units[1:]
    while rest and isinstance(rest[0], str):
        rest = rest[1:]
    return rest


PIPED_OPENERS = ("{", "while", "until", "if", "for", "select")


def split_openers(statements: list[tuple[list, str]]) -> list[tuple[list, str]]:
    """The statements with `do`, `then` and `else` apart from a compound that opens right behind them
    (`do for j in 1 2`, `then if x`), so that compound opens its own frame."""
    out = []
    for units, term in statements:
        first = units[0] if units else None
        if (
            isinstance(first, Cmd)
            and len(first.tokens) > 1
            and first.tokens[0] in ("do", "then", "else")
            and first.tokens[1] in COMPOUND_OPENERS
        ):
            out.append(([Cmd(first.tokens[:1], [])], ";"))
            units = [Cmd(first.tokens[1:], first.subs)] + units[1:]
        out.append((units, term))
    return out


COMPOUND_OPENERS = ("if", "while", "until", "for", "select", "{")
PS_LOOP_WORDS = ("foreach", "for", "while", "do", "foreach-object", "%")


def ps_loop_head(units: list) -> bool:
    """Whether the PowerShell statement `units` opens a loop whose `{` block follows (`foreach (...)`, `... | ForEach-Object`, `do`)."""
    cmds = [u for u in units if isinstance(u, Cmd)]
    return bool(cmds) and cmds[-1].tokens[0].lower() in PS_LOOP_WORDS


def piped_opener(units: list) -> int | None:
    """The index of a compound's first command when the statement pipes into it (`echo x | { cd d; }`, `a | while read l`)."""
    for n in range(2, len(units)):
        if (
            isinstance(units[n], Cmd)
            and isinstance(units[n - 1], str)
            and units[n - 1] == "|"
            and units[n].tokens[0] in PIPED_OPENERS
        ):
            return n
    return None


def subshell(frame: dict, units: list, term: str) -> bool:
    """Whether the compound that the closing keyword `units[0]` ends ran in a subshell: it was piped into,
    or it is backgrounded (`done &`) or piped out of (`fi | cat`)."""
    piped_out = len(units) > 1 and isinstance(units[1], str) and units[1] == "|"
    return bool(frame.get("sub")) or term == "&" or piped_out


def group_opens(units: list) -> int:
    """How many `{` groups the statement opens (a `{` behind `&&`, `|`, `then`, `!` counts: it may run in a pipeline)."""
    opened = 0
    for unit in units:
        if isinstance(unit, Cmd):
            for tok in unit.tokens:
                if tok not in LEADING_WORDS:
                    break
                opened += tok == "{"
    return opened


def number_subs(tokens: list[str]) -> list[str]:
    """`$SUB` placeholders as `$SUB0`, `$SUB1`, ... in word order, so each names its substitution."""
    count = 0
    out = []
    for tok in tokens:
        parts = tok.split("$SUB")
        word = parts[0]
        for part in parts[1:]:
            word += f"$SUB{count}{part}"
            count += 1
        out.append(word)
    return out


def sole(units: list) -> list[str] | None:
    """The words of a substitution that is one simple command, else None."""
    return list(units[0].tokens) if len(units) == 1 and isinstance(units[0], Cmd) else None


def is_branch_idiom(body: list[str] | None) -> bool:
    """Whether a substitution prints the current branch: `git branch --show-current`, `git rev-parse --abbrev-ref HEAD`,
    `git symbolic-ref [--short] HEAD`."""
    for i, tok in enumerate(body or []):
        if is_git(tok):
            _, sub, rest = git_args(body, i)
            if sub == "branch":
                return rest == ["--show-current"]
            if sub == "rev-parse":
                return "--abbrev-ref" in rest and rest[-1].upper() in ("HEAD", "@")
            if sub == "symbolic-ref":
                return [a for a in rest if not a.startswith("-")] == ["HEAD"]
            return False
    return False


def idiom_head(arg: str, texts: list) -> str:
    found = SUB_WORD.fullmatch(arg)
    if found and int(found.group(1)) < len(texts) and is_branch_idiom(texts[int(found.group(1))]):
        return "HEAD"
    return arg


def start_process(tokens: list[str]) -> list[str]:
    """`Start-Process [-FilePath] gh [-ArgumentList] 'pr merge ...'` as the command it starts."""
    file = args = None
    workdir = "."
    positional: list[str] = []
    k = 1
    while k < len(tokens):
        tok = tokens[k]
        if tok.startswith("-") and len(tok) > 1:
            name, colon, inline = tok.partition(":")
            low = name.lower()
            takes = low in PS_START_VALUES
            value = inline if colon else (tokens[k + 1] if takes and k + 1 < len(tokens) else None)
            if low == "-filepath":
                file = value
            elif low in ("-argumentlist", "-args", "-arg"):
                args = value
            elif low == "-workingdirectory":
                workdir = value
            k += 1 if colon or not takes else 2
        else:
            positional.append(tok)
            k += 1
    if file is None and positional:
        file = positional.pop(0)
    if args is None and positional:
        args = positional.pop(0)
    if file is None:
        return tokens
    started = [file] + [a for a in re.split(r"[\s,]+", args or "") if a]
    return ["env", "-C", workdir] + started  # `env -C` is how the judged directory is moved


def command_word_index(tokens: list[str]) -> int:
    """The index of the word that names the command: after `then`, `time`, `command --` and `NAME=value` words."""
    k = len(tokens) - len(head_command(tokens))
    while k < len(tokens) - 1 and ASSIGNMENT.match(tokens[k]):
        k += 1
    return k


def command_position(tokens: list[str], i: int) -> bool:
    """Whether tokens[i] is the command (or sits behind only wrappers, options and assignments)."""
    return all(
        ASSIGNMENT.match(t)
        or t in LEADING_WORDS
        or t.startswith("-")
        or t.isdigit()
        or basename(t) in WRAPPERS
        for t in tokens[:i]
    )


def gh_first_word(tokens: list[str], i: int) -> int:
    """The index of gh's subcommand word, after the -R/--repo flags that may precede it."""
    j = i + 1
    while j < len(tokens) and tokens[j].startswith("-"):
        j += 2 if tokens[j] in ("-R", "--repo") else 1
    return j


def read_gh_aliases(env: dict, cwd: str | None) -> dict[str, str]:
    gh = shutil.which("gh")
    if gh is None:
        raise LookupFailed("gh not found on PATH")
    aliases: dict[str, str] = {}
    for line in run([gh, "alias", "list"], cwd, env).splitlines():
        found = re.match(r"\s*([^\s:]+):?\s+(.*)", line)
        if found:
            value = found.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            aliases[found.group(1)] = value
    return aliases


def creation_kind(args: list[str]) -> str | None:
    """ "new" for a checkout / switch that creates its branch (`-b`, `-c`), "force" when it may overwrite one (`-B`, `-C`)."""
    for arg in args:
        if arg == "--":
            break
        if arg in ("--create", "--orphan") or arg.startswith(("--create=", "--orphan=")):
            return "new"
        if arg == "--force-create" or arg.startswith("--force-create="):
            return "force"
        if arg.startswith("-") and not arg.startswith("--") and arg != "-":
            for ch in arg[1:]:
                if ch in "bc":
                    return "new"
                if ch in "BC":
                    return "force"
                if ch == "U":
                    break
    return None


class Runner:
    def __init__(self, base_cwd: str | None, env: dict, verdict: Verdict, powershell: bool) -> None:
        self.base_cwd = base_cwd
        self.env = env
        self.verdict = verdict
        self.powershell = powershell
        self.pushes: list[Push] = []
        self.merges: list[Merge] = []
        self.merge_commands = (
            0  # gh pr merge commands met so far (a function body that holds one is noted)
        )
        self.upstream: list[str] = []  # the words of the pipeline elements before the one that runs
        self.gh_aliases: dict[str, str] | None = None
        self.group_depth = (
            0  # `{` groups open around the statement: `exit` in one may only end a pipeline element
        )
        self.entry: World | None = (
            None  # an unknown-directory world, where a command no world reaches is scanned
        )
        self.traps: list[
            tuple[str, World]
        ] = []  # (action, world it was set in) of every `trap 'action' SIGNAL` met

    def ask(self, reason: str) -> None:
        self.verdict.add(self.verdict.ask, reason)

    # statements and control flow

    def run_units(self, units: list, worlds: list[World]) -> list[World]:
        return self.run_statements(split_statements(units), worlds)

    def run_traps(self, final: list[World], windows_paths: bool) -> None:
        """Run every trap action as a command, in the world it was set in and in the worlds the command ended in: it fires
        when the shell exits or a signal arrives, after whatever the rest of the command did. An action may set a trap; its
        text is shorter than the action that set it, so the list ends."""
        done = 0
        while done < len(self.traps):
            action, world = self.traps[done]
            done += 1
            self.group_depth, self.upstream = 0, []
            self.run_units(
                parse_units(split_command(action, windows_paths, False)), dedupe([world] + final)
            )

    def run_statements(
        self, statements: list[tuple[list, str]], worlds: list[World], loop_out: list | None = None
    ) -> list[World]:
        """The worlds after the statements. `if` / `while` / `until` / `for` keep the worlds of every branch they can take.
        A loop is run again with the worlds its body ended in until no new one appears (`settle_loop`); `loop_out` marks that
        re-run: the loop that opens `statements` reports its body's final worlds and its exit worlds there instead of settling."""
        statements = split_openers(statements)
        cur = dedupe(worlds)
        frames: list[dict] = []
        k = 0
        while k < len(statements):
            units, term = statements[k]
            k += 1
            units = list(units)
            while units and isinstance(units[0], str):
                units.pop(0)
            if not units:
                continue
            piped_in = False
            if not self.powershell:
                opener = piped_opener(units)
                if (
                    opener is not None
                ):  # `a | { ...; }`, `a | while ...`: the compound runs in a subshell of the pipeline
                    cur = self.run_piped_prefix(units[: opener - 1], cur)
                    units, piped_in = units[opener:], True
            first_word = units[0].tokens[0]
            depth = self.group_depth  # what a re-run of this statement starts from
            self.group_depth = max(0, self.group_depth - (first_word == "}")) + group_opens(units)
            # PowerShell has no `then` / `do` / `fi`: only its blocks (`{` and `}` statements) are frames there
            word = first_word if not self.powershell or first_word in ("{", "}") else ""
            top = frames[-1] if frames else None
            kind = top["kind"] if top else None
            if word in ("if", "while", "until"):
                rest = strip_first(units)
                frame = {
                    "kind": word,
                    "entry": cur,
                    "out": [],
                    "cond": True,
                    "sub": piped_in,
                    "at": k - 1,
                    "depth": depth,
                }
                frame["S"], frame["F"] = self.eval_andor(rest, cur) if rest else (cur, [])
                frames.append(frame)
                continue
            if word == "elif" and kind == "if":
                top["out"] = top["out"] + cur
                rest = strip_first(units)
                top["S"], top["F"] = self.eval_andor(rest, top["F"]) if rest else (top["F"], [])
                top["cond"] = True
                continue
            if word == "then" and kind == "if":
                top["cond"] = False
                cur = top["S"]
                units = strip_first(units)
            elif word == "else" and kind == "if":
                top["out"] = top["out"] + cur
                cur, top["F"], top["cond"] = top["F"], [], False
                units = strip_first(units)
            elif word == "fi" and kind == "if":
                frames.pop()
                cur = (
                    top["entry"]
                    if subshell(top, units, term)
                    else dedupe(top["out"] + cur + top["F"])
                )
                units = strip_first(
                    units
                )  # `fi && cmd`, `fi | cmd`: what follows the keyword still runs
                if not units:
                    continue
            elif word == "do" and kind in ("while", "until", "for"):
                top["cond"] = False
                cur = top["S"] if kind == "while" else top["F"] if kind == "until" else top["entry"]
                units = strip_first(units)
            elif word == "done" and kind in ("while", "until", "for"):
                frames.pop()
                exits = dedupe(
                    (top["F"] if kind == "while" else top["S"] if kind == "until" else top["entry"])
                    + cur
                )
                exits = self.close_loop(statements, k, units[0], top, cur, exits, loop_out)
                cur = top["entry"] if subshell(top, units, term) else exits
                units = strip_first(units)
                if not units:
                    continue
            elif top is not None and top.get("cond"):  # a further command of the condition
                top["S"], top["F"] = self.eval_andor(units, dedupe(top["S"] + top["F"]))
                continue
            elif word == "{":
                loop = self.powershell and k >= 2 and ps_loop_head(statements[k - 2][0])
                frames.append(
                    {
                        "kind": "group",
                        "entry": cur,
                        "cond": False,
                        "sub": piped_in,
                        "loop": loop,
                        "at": k - 1,
                        "depth": depth,
                    }
                )
                units = strip_first(units)
            elif word == "}":
                if kind == "group":
                    frames.pop()
                    if (
                        self.powershell
                    ):  # the block may not have run (`if ($false) { ... }`, a function body, a job)
                        exits = dedupe(top["entry"] + cur)
                        cur = (
                            self.close_loop(statements, k, units[0], top, cur, exits, loop_out)
                            if top["loop"]
                            else exits
                        )
                    elif subshell(top, units, term):
                        cur = top["entry"]
                units = strip_first(units)
            elif word in ("for", "select"):
                frames.append(
                    {
                        "kind": "for",
                        "entry": cur,
                        "cond": False,
                        "sub": piped_in,
                        "at": k - 1,
                        "depth": depth,
                    }
                )
            if not units:
                continue
            definition = self.definition(units)
            if definition is not None:
                name, first_units = definition
                body, k = self.take_body(first_units, statements, k)
                cur = self.define(name, body, cur)
                continue
            succeeded, failed = self.eval_andor(units, cur)
            if term != "&":  # a background job runs in a subshell: nothing it does is left behind
                cur = dedupe(succeeded + failed)
        return cur

    def close_loop(
        self,
        statements: list,
        k: int,
        closing: Cmd,
        frame: dict,
        body_exit: list[World],
        exits: list[World],
        loop_out: list | None,
    ) -> list[World]:
        """The worlds after a loop whose closing keyword `closing` is statements[k - 1], `exits` being those after one pass over its
        body that ended in `body_exit`. Inside a re-run of the loop that opens `statements` it reports both in `loop_out` instead."""
        if loop_out is not None and frame["at"] == 0:
            loop_out += [body_exit, exits]
            return exits
        settled = self.settle_loop(
            statements[frame["at"] : k - 1] + [([closing], ";")],
            frame["entry"],
            body_exit,
            frame["depth"],
        )
        return exits if settled is None else settled

    def settle_loop(
        self, block: list, entry: list[World], body_exit: list[World], depth: int
    ) -> list[World] | None:
        """The loop `block` (its head to its closing keyword) run again with the worlds an iteration ended in added to the ones it
        started in, until no new world appears: a push early in the body sees what a later statement of the iteration before did.
        Returns the worlds after the loop, None when one pass already was the fixpoint. A body that is still changing the state
        after LOOP_PASSES re-runs starts from one world of unknown directory, where a push asks."""
        start, exits = entry, None
        for n in range(LOOP_PASSES + 1):
            grown = dedupe(start + body_exit)
            if n == LOOP_PASSES:
                grown = collapse(grown)
            elif {w.key() for w in grown} <= {w.key() for w in start}:
                break
            start = grown
            report: list = []
            saved, self.group_depth = self.group_depth, depth
            self.run_statements(block, start, report)
            self.group_depth = saved
            body_exit, exits = report if report else (start, start)
        return exits

    def run_piped_prefix(self, head: list, worlds: list[World]) -> list[World]:
        """The worlds after the commands that come before the `|` that pipes into a compound. What an and-or list
        ahead of the pipeline did stays (`cd d && echo x | { ...; }`); the pipeline's own elements ran in subshells."""
        cut = max(
            (n for n, unit in enumerate(head) if isinstance(unit, str) and unit in ("&&", "||")),
            default=-1,
        )
        lead, pipe = head[:cut] if cut >= 0 else [], head[cut + 1 :]
        if any(isinstance(unit, Cmd) for unit in lead):
            succeeded, failed = self.eval_andor(lead, worlds)
            worlds = dedupe(succeeded + failed)
        if any(isinstance(unit, Cmd) for unit in pipe):
            self.run_pipeline(pipe, worlds)
        return worlds

    def definition(self, units: list) -> tuple[str, list] | None:
        """(name, the units of the body's first statement) when `units` starts a shell function definition."""
        first, tokens = units[0], units[0].tokens
        if len(tokens) >= 2 and tokens[1] == "{" and re.fullmatch(r"[\w.:-]+\$SUB", tokens[0]):
            name, start = tokens[0][: -len("$SUB")], 2
        elif tokens[0] == "function" and len(tokens) >= 3 and tokens[2] == "{":
            name, start = re.sub(r"\$SUB$", "", tokens[1]), 3
        else:
            return None
        used = sum(tok.count("$SUB") for tok in tokens[:start])
        rest = ([Cmd(tokens[start:], first.subs[used:])] if tokens[start:] else []) + units[1:]
        while rest and isinstance(rest[0], str):
            rest = rest[1:]
        return name, rest

    def take_body(self, first_units: list, statements: list, k: int) -> tuple[list, int]:
        """The statements of a function body: `first_units`, then those up to the `}` that closes it."""
        body = [(first_units, ";")] if first_units else []
        depth = 2 if first_units and first_units[0].tokens[0] == "{" else 1
        while k < len(statements):
            units, term = statements[k]
            k += 1
            lead = units[0].tokens[0] if units and isinstance(units[0], Cmd) else ""
            if lead == "}":
                depth -= 1
                if depth == 0:
                    break
            elif lead == "{":
                depth += 1
            body.append((units, term))
        return body, k

    def define(self, name: str, body: list, worlds: list[World]) -> list[World]:
        """Analyse the body once with unknown arguments (`"$1"` and `"$@"` stay unreadable) and note whether it merges."""
        before = self.merge_commands
        for world in worlds:
            probe = world.copy()
            probe.session.positionals = None
            self.run_statements(body, [probe])
        out = []
        for world in worlds:
            defined = world.copy()
            defined.session.functions[name] = {"merge": self.merge_commands > before}
            out.append(defined)
        return dedupe(out)

    # and-or lists and pipelines

    def eval_andor(self, units: list, worlds: list[World]) -> tuple[list[World], list[World]]:
        """(worlds after a success, worlds after a failure) of `a && b || c ...`."""
        pipes: list[tuple[str | None, list]] = []
        op: str | None = None
        current: list = []
        for unit in units:
            if isinstance(unit, str) and unit in ("&&", "||"):
                pipes.append((op, current))
                op, current = unit, []
            else:
                current.append(unit)
        pipes.append((op, current))
        succeeded, failed = worlds, []
        for op, pipe in pipes:
            if not any(isinstance(u, Cmd) for u in pipe):
                continue
            if op is None:
                succeeded, failed = self.run_pipeline(pipe, worlds)
            elif op == "&&":
                more_ok, more_failed = self.run_pipeline(pipe, succeeded)
                succeeded, failed = more_ok, failed + more_failed
            else:
                more_ok, more_failed = self.run_pipeline(pipe, failed)
                succeeded, failed = succeeded + more_ok, more_failed
        return dedupe(succeeded), dedupe(failed)

    def run_pipeline(self, pipe: list, worlds: list[World]) -> tuple[list[World], list[World]]:
        cmds = [u for u in pipe if isinstance(u, Cmd)]
        negate = cmds[0].tokens[0] == "!"
        if negate:
            stripped = strip_first(cmds)
            cmds = [u for u in stripped if isinstance(u, Cmd)]
        if not cmds:
            return worlds, []
        saved = self.upstream
        if len(cmds) == 1:
            succeeded, failed = self.run_command(cmds[0], worlds)
        else:
            current = worlds
            for n, cmd in enumerate(cmds):
                self.upstream = [t for c in cmds[:n] for t in c.tokens]
                outs = self.run_command(cmd, current)
                if self.powershell:  # one session: a `cd` in a pipeline element stays
                    current = dedupe(outs[0] + outs[1])
            self.upstream = saved
            # a shell runs each element in a subshell, so only PowerShell keeps what they did (`current` is `worlds` otherwise)
            result = dedupe(worlds + current)
            succeeded, failed = result, result
        self.upstream = saved
        return (failed, succeeded) if negate else (succeeded, failed)

    def run_command(self, cmd: Cmd, worlds: list[World]) -> tuple[list[World], list[World]]:
        succeeded: list[World] = []
        failed: list[World] = []
        for world in worlds:
            ok, bad = self.run_one(cmd, world)
            succeeded += ok
            failed += bad
        if not worlds and self.entry is not None:
            # no modelled state reaches this command (after `exit`, behind a `cd` that cannot fail); the model may be wrong,
            # so it is read once in a world of unknown directory and its effects dropped
            self.run_one(cmd, self.entry)
        return succeeded, failed

    def run_one(self, cmd: Cmd, world: World) -> tuple[list[World], list[World]]:
        upstream = self.upstream
        for sub in (
            cmd.subs
        ):  # a substitution or group runs in a subshell: what it does to the state is dropped
            self.run_units(sub, [world])
        self.upstream = upstream
        texts = [sole(sub) for sub in cmd.subs]
        w = world.copy()
        w.session.apply(cmd.tokens, texts)
        tokens = self.rewrite(number_subs(cmd.tokens), w, texts)
        self.check_call(tokens, w)
        handled, effect, others = self.scan(tokens, w, texts)
        head = head_command(tokens)
        name = basename(head[0]) if head else ""
        if others:  # another reading of a git argv (PowerShell 5.1's): each world goes on as its reading left it
            succeeded: list[World] = []
            failed: list[World] = []
            for world_after, made in [(w, effect)] + others:
                ok, bad = (
                    self.checkout_worlds(world_after, made)
                    if made is not None
                    else ([world_after], [world_after])
                )
                succeeded += ok
                failed += bad
            return dedupe(succeeded), dedupe(failed)
        if effect is not None:
            return self.checkout_worlds(w, effect)
        if name in POP_COMMANDS:
            w.cwd = None
            return [w], []
        if name in DIR_COMMANDS:
            w.cwd = next_dir(w.cwd, tokens)
            # `cd` to a directory that exists cannot fail; to one the guard cannot resolve it may, and then stays put
            return [w], [world] if w.cwd is None else []
        if (
            name == "exit" and not self.group_depth
        ):  # in a `{ }` group it may end only a pipeline element or a background job
            return [], []
        if name == "trap" and not self.powershell:
            action = trap_action(head[1:])
            if action:
                self.traps.append((action, w))
        return [w], [w]

    # words: variables, computed command names, Start-Process, functions

    def rewrite(self, tokens: list[str], w: World, texts: list) -> list[str]:
        if (
            self.powershell
            and tokens
            and basename(tokens[0]).lower() in ("start-process", "start", "saps")
        ):
            tokens = start_process(tokens)
        for e, tok in enumerate(
            tokens
        ):  # `env -S 'git push' origin master` runs `git push origin master`
            if ENV_COMMAND.fullmatch(basename(tok)):
                tokens = tokens[: e + 1] + env_joined(tokens[e + 1 :])
                break
        k = command_word_index(tokens)
        if k >= len(tokens):
            return tokens
        resolved = self.resolve_word(tokens[k], w.session, texts, tokens[k + 1 : k + 3])
        if resolved is not None:
            tokens = tokens[:k] + resolved + tokens[k + 1 :]
        for i, tok in enumerate(tokens):
            if is_gh(tok):
                return tokens[: i + 1] + self.expand_args(tokens[i + 1 :], w.session, texts)
        return tokens

    def resolve_word(
        self, word: str, session: Session, texts: list, following: list[str]
    ) -> list[str] | None:
        """The command a computed word names (`$G`, `$(command -v gh)`, `& (Get-Command gh)`), else None."""
        found = SUB_WORD.fullmatch(word)
        if found:
            body = texts[int(found.group(1))] if int(found.group(1)) < len(texts) else None
            for tok in body or []:
                if is_gh(tok) or is_git(tok):
                    return [tok]
        else:
            found = VAR_WORD.fullmatch(word)
            if (
                found and found.group(1) in session.vars and session.vars[found.group(1)] != VARIES
            ):  # a value the worlds disagree on is judged by what follows
                return session.vars[found.group(1)].split() or None
        if "$" in word:  # a computed word that still is one: judged by what follows
            if following[:2] == ["pr", "merge"]:
                return ["gh"]
            if following[:1] == ["push"]:
                return ["git"]
        return None

    def expand_args(self, args: list[str], session: Session, texts: list) -> list[str]:
        """gh's arguments with the variables, positionals, splats and `$(echo ...)` the session can read filled in."""
        out: list[str] = []
        for arg in args:
            found = SUB_WORD.fullmatch(arg)
            if found:
                body = texts[int(found.group(1))] if int(found.group(1)) < len(texts) else None
                if body and basename(body[0]) == "echo":
                    out += [t for t in body[1:] if not ECHO_OPTION.fullmatch(t)]
                else:
                    out.append(arg)
                continue
            found = VAR_WORD.fullmatch(arg)
            if found and found.group(1) in session.vars:
                out += session.vars[found.group(1)].split()
                continue
            if session.positionals is not None:
                if arg in ("$@", "$*"):
                    out += session.positionals
                    continue
                found = re.fullmatch(r"\$([1-9])", arg)
                if found:
                    out += session.positionals[int(found.group(1)) - 1 : int(found.group(1))]
                    continue
            found = PS_SPLAT.fullmatch(arg) if self.powershell else None
            if found and found.group(1) in session.vars:
                out += session.vars[found.group(1)].split(",")
                continue
            out.append(arg)
        return out

    def check_call(self, tokens: list[str], w: World) -> None:
        """A call of a function whose body merges, with --admin among its arguments."""
        k = command_word_index(tokens)
        defined = w.session.functions.get(tokens[k]) if k < len(tokens) else None
        if defined and defined["merge"] and any("--admin" in t for t in tokens[k + 1 :]):
            self.verdict.add(self.verdict.deny, ADMIN_DENY)

    def fed(self, tokens: list[str], i: int) -> bool:
        """Whether xargs / parallel hands tokens[i]'s command more arguments than the text shows."""
        return any(basename(t) in ("xargs", "parallel") for t in tokens[:i])

    def subcommand_missing(self, tokens: list[str], i: int) -> bool:
        """Whether the `gh` at tokens[i] names no subcommand, or only `pr`: the rest comes from stdin."""
        j = gh_first_word(tokens, i)
        if j >= len(tokens):
            return True
        return tokens[j] == "pr" and gh_first_word(tokens, j) >= len(tokens)

    # gh and git

    def scan(
        self, tokens: list[str], w: World, texts: list
    ) -> tuple[bool, tuple | None, list[tuple[World, tuple | None]]]:
        """Record the `gh pr merge` / `git push` that `tokens` runs in world `w`. Returns (handled, a checkout's effect,
        the (world, effect) of each other reading of the git argv: see scan_git_readings)."""
        for i, tok in enumerate(tokens):
            if is_gh(tok):
                if self.scan_gh_readings(tokens, i):
                    return True, None, []
                continue  # a `gh` or `git` later in the same command is still read
            if is_git(tok):
                handled, effect, others = self.scan_git_readings(tokens, i, w, texts)
                if handled:
                    return True, effect, others
        return False, None, []

    def scan_git_readings(
        self, tokens: list[str], i: int, w: World, texts: list
    ) -> tuple[bool, tuple | None, list[tuple[World, tuple | None]]]:
        """scan_git on every argv the `git` at tokens[i] may receive.

        Windows PowerShell 5.1 drops an empty argument before calling git, 7.3+ keeps it: `git push origin -o '' -o master`
        reaches 5.1's git as `-o -o master`, a push of master. In PowerShell the argv without its empty words is read
        too, in a world of its own: its push is judged there, and a checkout or config write it makes holds only there,
        so the stricter verdict stands. After `--%` each `%NAME%` is marked as an expansion, in every tool."""
        words = stop_parsing_vars(tokens, i)
        others: list[tuple[World, tuple | None]] = []
        if self.powershell and "" in words[i + 1 :]:
            other = w.copy()  # taken before the main reading writes to `w`
            done, effect = self.scan_git(
                words[: i + 1] + [t for t in words[i + 1 :] if t != ""], i, other, texts
            )
            if done:
                others.append((other, effect))
        handled, effect = self.scan_git(words, i, w, texts)
        return handled or bool(others), effect, others

    def scan_gh_readings(self, tokens: list[str], i: int) -> bool:
        """scan_gh on every argv the `gh` at tokens[i] may receive; True when one of them is a `gh pr merge`.

        Windows PowerShell 5.1 (and 7.0-7.2) drop an empty argument (`''`, `""`) before calling a native program,
        7.3+ keeps it, and which one runs the command is not known: so in PowerShell the words are read both ways,
        and the stricter verdict stands (`gh pr merge 5 -t '' -b --admin` reaches 5.1's gh as `-t -b --admin`). A POSIX shell keeps the empty word, so it is read once."""
        words = stop_parsing_vars(tokens, i)
        found = self.scan_gh(words, i)
        if self.powershell and "" in words[i + 1 :]:
            found = (
                self.scan_gh(words[: i + 1] + [t for t in words[i + 1 :] if t != ""], i) or found
            )
        return found

    def scan_gh(self, tokens: list[str], i: int) -> bool:
        """Record the `gh pr merge` that the `gh` at tokens[i] runs. Returns whether it is one."""
        parsed = gh_merge_args(
            tokens, i
        )  # `[]` (a bare `gh pr merge`) is a merge, so test for None, not falsiness
        if parsed is None:
            parsed = self.gh_alias(tokens, i)
        if (
            parsed is None
            and self.fed(tokens, i)
            and command_position(tokens, i)
            and self.subcommand_missing(tokens, i)
        ):
            parsed = []  # xargs / parallel supplies `pr merge ...` on stdin: read like a merge it cannot see
        if parsed is None and command_position(tokens, i) and not ASSIGNMENT.match(tokens[i]):
            j = gh_first_word(tokens, i)
            if tokens[j : j + 1] == ["pr"]:
                j = gh_first_word(tokens, j)
            if j < len(tokens) and unread_by_gh(
                tokens[j], self.powershell
            ):  # `gh pr $S 5`, `gh $G merge 5`: the subcommand is computed
                self.merge_commands += 1
                if parse_merge(tokens[j + 1 :], self.powershell).admin:
                    self.verdict.add(self.verdict.deny, ADMIN_DENY)
                else:
                    self.ask(
                        "the subcommand of this `gh` is an expansion the hook cannot read; it may be `pr merge --admin`, confirm"
                    )
                return False
        if parsed is None and command_position(tokens, i) and gh_approve(tokens, i):
            self.verdict.add(self.verdict.deny, APPROVE_DENY)
            return False
        if parsed is None and command_position(tokens, i) and gh_api_merge(tokens, i):
            self.merge_commands += 1
            self.verdict.add(self.verdict.deny, API_MERGE_DENY)
            return True
        if parsed is None:
            return False  # an earlier word that merely ends in /gh (`GH_CONFIG_DIR=~/.config/gh gh ...`)
        self.merge_commands += 1
        merge = parse_merge(parsed, self.powershell)
        if self.fed(tokens, i):
            merge.unknown = True
            merge.admin = merge.admin or any("--admin" in t for t in self.upstream)
        if STOP_PARSING in tokens[i + 1 :] and any(
            "$%" in t for t in tokens[tokens.index(STOP_PARSING, i + 1) + 1 :]
        ):
            # a `%VAR%` stop_parsing_vars marked may be --admin wherever parse_merge stopped reading (`--% -- 6 %X%`)
            merge.unknown = True
        if self.powershell and STOP_PARSING in tokens[i + 1 :]:
            # after `--%` PowerShell hands gh the rest of the line as it is: quotes and `;` reach gh as text, so
            # `--% -b 'x --admin y'` is `-b`, `'x`, `--admin`, `y'` there, which the hook's reading does not model
            self.ask(STOP_PARSING_ASK)
        if merge.admin:
            self.verdict.add(self.verdict.deny, ADMIN_DENY)
        elif not merge.disable_auto:
            self.merges.append(merge)
        return True

    def scan_git(
        self, tokens: list[str], i: int, w: World, texts: list
    ) -> tuple[bool, tuple | None]:
        opts, sub, rest = git_args(tokens, i)
        if sub is None and self.fed(tokens, i) and command_position(tokens, i):
            self.ask(
                "xargs / parallel hands this `git` its subcommand; cannot rule out a push to master/main, confirm"
            )
            return True, None
        opts = w.session.git_opts(tokens, i) + w.session.config_env_opts(tokens, i, opts)
        at = env_dir(tokens, i, w.cwd)
        sub, rest = self.git_alias(sub, opts, rest, at, w)
        if sub is not None and unread_by_gh(sub, self.powershell) and command_position(tokens, i):
            self.ask(
                "the subcommand of this `git` is an expansion the hook cannot read; cannot tell whether it pushes, confirm"
            )
            return False, None  # a `git push` later in the same command is still read
        if sub == "push":
            if self.fed(tokens, i):
                self.ask(
                    "xargs / parallel hands this `git push` arguments the hook cannot read; cannot rule out master/main, confirm"
                )
            if STOP_PARSING in tokens[i + 1 :]:
                if self.powershell:
                    # after `--%` quotes and `;` reach git as text (`--% origin 'x'` pushes the branch `'x'`), which the
                    # hook's reading does not model; a literal master/main in the tail still denies below, unless a
                    # `;` or `|` the tokenizer splits on stands before it (5.1 hands git both): then only this ask
                    self.ask(STOP_PARSING_PUSH_ASK)
                elif any("$%" in t for t in tokens[tokens.index(STOP_PARSING, i + 1) + 1 :]):
                    # read over the whole tail, not by push_segment, which a `-o` or `--` before the mark stops early
                    self.ask(PERCENT_PUSH_ASK)
            if self.powershell and any('"' in a for a in rest):
                # 5.1 hands git the quote, and git's own parsing strips it: `'"master"'` reaches git as master
                self.ask(
                    "a `git push` argument holds a double quote that Windows PowerShell 5.1 hands git as a quote; cannot rule out master/main, confirm"
                )
            found: list[Push] = []
            push_segment(
                self.verdict, found, opts, [idiom_head(a, texts) for a in rest], at, self.powershell
            )
            for push in found:
                push.checkouts = [(c, list(o), b) for c, o, b in w.checkouts]
                push.config_changed = w.config_changed or w.session.config_env(tokens, i)
                self.pushes.append(push)
            return True, None
        if sub == "config":
            w.config_changed = w.config_changed or writes_push_config(rest)
            words = [a for a in rest if not a.startswith("-")]
            if words[:1] == ["set"]:
                words = words[1:]
            if len(words) >= 2 and words[0].lower().startswith("alias."):
                w.session.git_aliases[words[0][len("alias.") :]] = words[1]
            return True, None
        if sub in ("checkout", "switch", "branch", "rebase", "symbolic-ref"):
            if sub == "branch" and any(a.startswith(BRANCH_UPSTREAM_OPTIONS) for a in rest):
                w.config_changed = (
                    True  # branch.<name>.merge / .remote decide where `git push` goes
                )
            moved = branch_after(sub, rest)
            if moved is None:
                return True, None
            if sub in ("checkout", "switch"):
                return True, (at, opts, moved, rest, sub)
            w.checkouts = with_checkout(w.checkouts, (at, tuple(opts), moved))
            return True, None
        return False, None

    def git_alias(
        self, sub: str | None, opts: list[str], rest: list[str], at: str | None, w: World
    ) -> tuple[str | None, list[str]]:
        """The subcommand and arguments a git alias stands for; a shell alias (`!...`) asks."""
        for _ in range(5):
            if not sub or sub in GIT_BUILTIN or "$" in sub or sub.startswith("-"):
                break
            value = self.alias_value(sub, opts, at, w)
            if value is None:
                break
            if value == VARIES_ALIAS:
                self.ask(
                    f"git alias `{sub}` is set differently on the branches of this command; cannot tell whether it pushes, confirm"
                )
                return None, rest
            if value.startswith("!"):
                self.ask(
                    f"git alias `{sub}` runs a shell command; cannot tell whether it pushes, confirm"
                )
                return None, rest
            try:
                words = shlex.split(value)
            except ValueError:
                words = value.split()
            if not words:
                break
            sub, rest = words[0], words[1:] + rest
        return sub, rest

    def alias_value(self, sub: str, opts: list[str], at: str | None, w: World) -> str | None:
        key = f"alias.{sub}".lower()
        for k in range(len(opts) - 1, 0, -1):  # `-c alias.x=...` wins over the config
            if opts[k - 1] == "-c" and opts[k].lower().startswith(key + "="):
                return opts[k].partition("=")[2]
        if sub in w.session.git_aliases:
            return w.session.git_aliases[sub]
        ok, where = git_cwd(at, opts, self.base_cwd)
        if not ok:
            return None
        try:
            return git_out(opts, ["config", "--get", f"alias.{sub}"], where)
        except LookupFailed:
            return None

    def gh_alias(self, tokens: list[str], i: int) -> list[str] | None:
        """gh_merge_args of the command a gh alias stands for; `gh alias set|import` and shell aliases ask."""
        if ASSIGNMENT.match(tokens[i]) or not command_position(tokens, i):
            return None  # `GH_CONFIG_DIR=~/.config/gh` ends in /gh but is an assignment
        j = gh_first_word(tokens, i)
        word = tokens[j] if j < len(tokens) else ""
        if not word or word.startswith("-") or "$" in word:
            return None
        if word == "alias":
            if tokens[j + 1 : j + 2] in (["set"], ["import"]):
                self.ask(
                    "gh alias set / import can turn a word into a merge the hook cannot see; confirm"
                )
            return None
        if word in GH_BUILTIN:
            return None
        if self.gh_aliases is None:
            try:
                self.gh_aliases = read_gh_aliases(self.env, self.base_cwd)
            except LookupFailed as exc:
                self.gh_aliases = {}
                self.ask(
                    f"cannot read the gh aliases ({exc}); `gh {word}` may be an alias for a merge"
                )
                return None
        value = self.gh_aliases.get(word)
        if value is None:
            return None
        if value.startswith("!"):
            self.ask(
                f"gh alias `{word}` runs a shell command; cannot tell whether it merges, confirm"
            )
            return None
        try:
            words = shlex.split(value)
        except ValueError:
            words = value.split()
        return gh_merge_args(tokens[:j] + words + tokens[j + 1 :], i)

    def checkout_worlds(self, w: World, effect: tuple) -> tuple[list[World], list[World]]:
        """A checkout / switch: the world where it worked, the world where it failed (a branch that does not exist)."""
        at, opts, moved, rest, sub = effect
        can_work, can_fail = (
            (True, False) if moved == UNKNOWN else self.checkout_outcome(rest, at, opts, moved)
        )
        succeeded: list[World] = []
        if moved in DEFAULT_BRANCHES:
            can_work = True  # an earlier `git fetch` / `git branch` in the command may create it; denying is the cheap error
        if can_work:
            done = w.copy()
            done.checkouts = with_checkout(w.checkouts, (at, tuple(opts), moved))
            succeeded = [done]
        if (
            sub == "checkout"
            and moved != UNKNOWN
            and not creation_kind(rest)
            and self.names_a_path(at, opts, moved)
        ):
            succeeded.append(w)  # `git checkout <file>` restores the file and stays on the branch
        return succeeded, [w] if can_fail else []

    def names_a_path(self, at: str | None, opts: list[str], name: str) -> bool:
        ok, where = git_cwd(at, opts, self.base_cwd)
        return not ok or (where is not None and os.path.lexists(os.path.join(where, name)))

    def checkout_outcome(
        self, rest: list[str], at: str | None, opts: list[str], name: str
    ) -> tuple[bool, bool]:
        """(it can succeed, it can fail) for a checkout of the branch `name`: one that creates it fails when it exists,
        one that does not fails when no local branch, commit or remote-tracking branch has the name. A dirty tree
        that blocks the switch is not modelled."""
        ok, where = git_cwd(at, opts, self.base_cwd)
        if not ok:
            return True, True
        kind = creation_kind(rest)
        if kind == "force":
            return True, False
        try:
            if kind == "new":
                try:
                    git_out(opts, ["rev-parse", "--verify", "-q", f"refs/heads/{name}"], where)
                    return False, True
                except LookupFailed as exc:
                    return (True, False) if exc.code == 1 else (True, True)
            try:
                git_out(opts, ["rev-parse", "--verify", "-q", f"{name}^{{commit}}"], where)
                return True, False
            except LookupFailed as exc:
                if exc.code != 1:
                    return True, True
            refs = git_out(
                opts, ["for-each-ref", "--format=%(refname)", "refs/remotes/"], where
            ).splitlines()
            if any(ref.split("/", 3)[3:] == [name] for ref in refs):
                return True, False  # `git checkout feature` makes the branch from origin/feature
            return False, True
        except LookupFailed:
            return True, True


def analyze_variant(
    command: str,
    base_cwd: str | None,
    env: dict,
    verdict: Verdict,
    windows_paths: bool,
    powershell: bool = False,
    loose_here: bool = True,
) -> None:
    runner = Runner(base_cwd, env, verdict, powershell)
    session = Session({k: env[k] for k in SESSION_VARS if env.get(k)})
    runner.entry = World(None, session.copy())
    final = runner.run_units(
        parse_units(split_command(command, windows_paths, powershell, False, loose_here)),
        [World(base_cwd, session)],
    )
    runner.run_traps(final, windows_paths)
    seen: set = set()
    for push in runner.pushes:
        key = (
            tuple(push.opts),
            push.cwd,
            push.mode,
            tuple(push.names),
            tuple((c, tuple(o), b) for c, o, b in push.checkouts),
            push.config_changed,
        )
        if key not in seen:
            seen.add(key)
            push_verdict(verdict, push, base_cwd)
    if verdict.deny:
        return
    if any(merge.unknown for merge in runner.merges):
        verdict.add(
            verdict.ask,
            "a `gh pr merge` argument is an expansion the hook cannot read (it may be --admin); confirm the merge",
        )


TERMINAL_TOOL = re.compile(r"mcp__.*__run_in_terminal")


def command_dir(data: dict) -> tuple[bool, str | None]:
    """(known, directory) the hook event's command starts in. `known` is False only when the directory
    cannot be told; a known directory may still be None when the session's own was removed.

    The session's `cwd`, except for the desktop app's Terminal-panel tool:
    a new tab starts its shell in `tool_input.cwd` (default the session's), and a reused tab
    (`tool_input.tab_id`) is a shell earlier commands may have moved anywhere, so its directory is
    unknown. A tab cwd that is no local directory (a path on an SSH host) is unknown too."""
    session = data.get("cwd")
    try:
        session = session if isinstance(session, str) and os.path.isdir(session) else os.getcwd()
    except OSError:  # the session's directory was removed
        session = None
    tool = data.get("tool_name")
    tool_input = data.get("tool_input")
    if not (isinstance(tool, str) and TERMINAL_TOOL.fullmatch(tool)) or not isinstance(
        tool_input, dict
    ):
        return True, session
    if tool_input.get("tab_id") not in (None, ""):
        return False, None
    start = tool_input.get("cwd")
    if start in (None, ""):
        return True, session
    if not isinstance(start, str):
        return False, None
    start = os.path.expanduser(start)
    if not os.path.isabs(start):
        if session is None:
            return False, None
        start = os.path.join(session, start)
    return (True, start) if os.path.isdir(start) else (False, None)


def main() -> int:
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        tool_input = data.get("tool_input") or {}
        if not isinstance(tool_input, dict):
            raise ValueError("tool_input is not an object")
    except (ValueError, AttributeError) as exc:
        print(
            f"{PREFIX}unreadable hook input ({exc}); cannot check the merge or push.",
            file=sys.stderr,
        )
        return 2
    _, base_cwd = command_dir(data)  # None: an implicit push target is asked about
    verdict = Verdict()
    tool = data.get("tool_name")
    try:
        command = tool_input.get("command")
        if isinstance(command, str):
            if tool == "PowerShell":
                analyze_shell(command, base_cwd, dict(os.environ), verdict, True)
            elif isinstance(tool, str) and TERMINAL_TOOL.fullmatch(tool):
                # The Terminal-panel tool: PowerShell on Windows, the host's sh over SSH (jarvis#2145).
                # Both readings run; a deny from either is a deny.
                analyze_shell(command, base_cwd, dict(os.environ), verdict, True)
                analyze_shell(command, base_cwd, dict(os.environ), verdict)
            else:
                analyze_shell(command, base_cwd, dict(os.environ), verdict)
    except (
        Exception
    ) as exc:  # an unhandled exit 1 lets the command through; a bug here must ask instead
        verdict.add(
            verdict.ask, f"unexpected error ({type(exc).__name__}: {exc}); confirm this command."
        )
    if verdict.deny:
        print(PREFIX + " | ".join(verdict.deny), file=sys.stderr)
        return 2
    if verdict.ask:
        reason = "merge-push-guard: " + "; ".join(verdict.ask)
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "ask",
                        "permissionDecisionReason": reason,
                    }
                }
            )
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
