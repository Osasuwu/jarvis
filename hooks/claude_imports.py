"""The @imports of a Claude Code memory file, read the way Claude Code reads them.

Shared by `instructions-load-check.py` (is each stub import there, did it load) and
`repo-context.py` (which files to hand a session), so the two agree with Claude Code and with
each other, and by `scripts/stale_fact_sweep.py` (class C). Rules, from
code.claude.com/docs/en/memory § Import additional files; how list
items, blockquotes and fences bound code follows CommonMark and was not checked against Claude
Code's own parser:

- An import is `@` at the start of a line or after whitespace, followed by a path token.
- The token runs to the first whitespace or backslash. `\\ ` is an escaped space and stays in the
  path; any other backslash ends it, so a Windows path written with backslashes (`@C:\\a\\b.md`)
  asks for `C:` and loads nothing.
- Everything from `#` is dropped (`@a.md#section` loads `a.md`).
- Only a token starting with `./`, `~/`, `/` or one of `A-Za-z0-9._-` is an import: a quoted path,
  `@~user/...` and `@(x)` are not. Trailing punctuation stays in the path (`@a.md,` asks for
  `a.md,`).
- `~/` is the home directory; any other relative path resolves against the importing file's
  directory. A bare Windows drive (`C:`, what `@C:\\a.md` leaves) stays as written, since joining it
  to the importing file's folder on the same drive would name that folder.
- Code is skipped: code spans (also across a paragraph's lines), fenced code blocks (closed only by
  a fence of the same character at least as long as the opener, or by the end of the list item or
  blockquote they opened in) and indented code blocks (four columns past the enclosing list item's
  content, not continuing a paragraph). Blockquotes and list items nest as CommonMark nests them.

Not covered: imports inside HTML blocks and comments, which Claude Code strips from context but
may or may not expand (unverified), and the rarer CommonMark corners: setext headings (an
underline is read as a lazy line, so a code span can run across it), a list item that starts with
a blank line (it is not closed by the next blank line), ordered lists that cannot interrupt a
paragraph, link reference definitions. Stdlib only.
"""

from __future__ import annotations

import re
from pathlib import Path, PurePath

IMPORT = re.compile(r"(?:^|(?<=\s))@((?:\\ |[^\s\\])+)")
STARTS = re.compile(r"^(?:\./|~/|/|[A-Za-z0-9._-])")
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`).*?(?<!`)\1(?!`)", re.DOTALL)  # equal runs; may cross lines
QUOTE = re.compile(r"^ {0,3}> ?")
FENCE = re.compile(r"^(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^#{1,6}(?:\s|$)")
BREAK = re.compile(r"^([-*_])(?:[ \t]*\1){2,}[ \t]*$")
ITEM = re.compile(r"^([-+*]|\d{1,9}[.)])( *)(.*)$")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _starts_block(rest: str) -> bool:
    """`rest` opens a block that ends a paragraph (so it is no lazy continuation line)."""
    ind = _indent(rest)
    if ind > 3:
        return False
    body = rest[ind:]
    m = ITEM.match(body)
    return bool(
        QUOTE.match(rest)
        or FENCE.match(body)
        or HEADING.match(body)
        or BREAK.match(body)
        or (m and m.group(2) and m.group(3))
    )


def prose_blocks(text: str):
    """Each block of `text` that Markdown reads as prose, code blocks left out: a paragraph as its
    lines joined by newlines, a heading as its line.

    A small CommonMark block parser: blockquotes and list items are containers on a stack, a line
    continues each one it still matches, and a fenced or indented code block ends with the
    container it opened in. Tabs count to stops of four columns."""
    containers: list[int | None] = []  # None for a blockquote, else a list item's content column
    leaf = None  # None | "para" | "code" | "fence"
    fence: tuple[str, int] = ("", 0)  # character and length of the open fence
    para: list[str] = []

    def flush():
        nonlocal para
        if para:
            yield "\n".join(para)
        para = []

    for raw in text.splitlines():
        rest = raw.expandtabs(4)
        matched = 0
        for col in containers:
            if col is None:
                m = QUOTE.match(rest)
                if not m:
                    break
                rest = rest[m.end() :]
            elif not rest.strip():
                rest = ""
            elif _indent(rest) >= col:
                rest = rest[col:]
            else:
                break
            matched += 1
        if matched < len(containers):
            if leaf == "para" and rest.strip() and not _starts_block(rest):
                para.append(rest)  # a lazy continuation line keeps every container open
                continue
            yield from flush()
            containers, leaf = containers[:matched], None
        elif leaf == "fence":
            ind = _indent(rest)
            m = FENCE.match(rest[ind:])
            if (
                ind <= 3
                and m
                and m.group(1)[0] == fence[0]
                and len(m.group(1)) >= fence[1]
                and not m.group(2).strip()
            ):
                leaf = None
            continue
        while True:  # new containers this line opens
            ind = _indent(rest)
            if ind > 3:
                break
            if QUOTE.match(rest):
                yield from flush()
                leaf = None
                rest = QUOTE.sub("", rest, count=1)
                containers.append(None)
                continue
            body = rest[ind:]
            m = ITEM.match(body)
            if (
                BREAK.match(body)
                or not m
                or not (m.group(2) or not m.group(3))
                or (leaf == "para" and not m.group(3))
            ):
                break
            yield from flush()
            leaf = None
            marker_end = ind + len(m.group(1))
            gap = len(m.group(2))
            col = marker_end + 1 if gap >= 5 or not m.group(3) else marker_end + gap
            containers.append(col)
            rest = rest[col:] if m.group(3) else ""
        if not rest.strip():
            yield from flush()
            leaf = None  # an indented code block resumes on its own after a blank line
            continue
        ind = _indent(rest)
        if ind >= 4 and leaf != "para":
            leaf = "code"
            continue
        body = rest[ind:]
        m = FENCE.match(body) if ind <= 3 else None  # indented further, it continues a paragraph
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            yield from flush()
            leaf, fence = "fence", (m.group(1)[0], len(m.group(1)))
            continue
        if ind <= 3 and (HEADING.match(body) or BREAK.match(body)):
            yield from flush()
            leaf = None
            yield body
            continue
        leaf = "para"
        para.append(rest)
    yield from flush()


def import_tokens(text: str) -> list[str]:
    """The import paths of `text` as written, anchor dropped, in file order."""
    tokens: list[str] = []
    for line in prose_blocks(text):
        for match in IMPORT.finditer(CODE_SPAN.sub(" ", line)):
            token = match.group(1).split("#", 1)[0]
            if token and STARTS.match(token):
                tokens.append(token.replace("\\ ", " "))
    return tokens


def resolve(token: str, base: PurePath, home: PurePath) -> PurePath:
    """Where import `token`, read from a file in folder `base`, points; `base`'s path class decides
    the platform."""
    target = home / token[2:] if token.startswith("~/") else type(base)(token)
    if target.is_absolute() or (target.drive and not target.root and not target.name):
        return target  # absolute, or a bare drive (`C:`), which joining would turn into `base`
    return base / target


def import_paths(path: Path, text: str) -> list[Path]:
    """The files `text`, read from `path`, imports: resolved, unique, in file order."""
    found: list[Path] = []
    for token in import_tokens(text):
        target = resolve(token, path.parent, Path.home())
        if target not in found:
            found.append(target)
    return found
