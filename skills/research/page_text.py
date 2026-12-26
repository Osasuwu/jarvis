"""A page's own text: a web page, a PDF, a Word file or a GitHub file, not a model's summary of it.

    python page_text.py <url | file> [--find TEXT]... [--context N] [--out FILE]

`WebFetch` answers through a model and cannot read a PDF. Sessions made up for that by hand, with curl,
sed and throwaway scripts, session after session. This reads the source
the way `check_artifact.py --quotes` does, whose functions it calls, so a quote found here is found by
the audit too.

No option: the text on stdout. `--out FILE` writes it to a file and prints its size, for a long one.
`--find TEXT` (repeat it for more) looks for each text, letting case, spacing, quote marks and dashes
differ, and prints one line for each:

    found      <TEXT>
               …<the text around it>…
    NOT FOUND  <TEXT>

Exit 0: read, and every `--find` found. 1: a `--find` is not there. 2: a wrong call. 3: the source
could not be read; the reason is on stderr and says what to try instead.

Known limits: a page built by scripts in the browser and a page behind a login have no text here, and a
site may refuse a program. Of a page built by scripts, the JSON it carries is searched: a text found there
is on the page, one not found there is `unread`, exit 3. `NOT FOUND` in a page that was read says only that this wording is not in it.

Stdlib only; a PDF needs `pdftotext` (Git for Windows ships it).
"""

from __future__ import annotations

import argparse
import mimetypes
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_artifact as checker  # noqa: E402

BROWSER = "open it in the browser pane, or look for the same document at another address"


def fetch_page(url: str) -> str:
    return checker.fetch_url(url, shell=True)


def read(source: str, fetch=fetch_page) -> str:
    """The text of `source`. Raises ValueError, with the reason, when it has none to give."""
    web = source.lower().startswith(("http://", "https://"))
    try:
        if web:
            text = fetch(source)
        else:
            path = Path(source).expanduser()
            kind = mimetypes.guess_type(path.name)[0] or ""
            # A file with no known type is source code or notes: text, unless its bytes say otherwise.
            text = checker.page_text(
                path.read_bytes(), kind if "html" in kind or "json" in kind else "text/plain"
            )
            if "\0" in text[:4000]:
                raise ValueError("not a text file")
    except checker.FETCH_ERRORS as error:
        why = checker._why_unread(error)
        hint = (
            f"; {BROWSER}"
            if why in ("HTTP 401", "HTTP 403", "HTTP 429")
            else f"; {BROWSER}"
            if "built by scripts" in why
            else "; this session's network refuses the host, WebFetch may still reach it"
            if "Tunnel" in why
            else ""
        )
        raise ValueError(why + hint) from error
    if not text.strip():
        raise ValueError("no text in it")
    if text.count("\ufffd") * 50 > len(text):
        raise ValueError("its encoding is not UTF-8")
    return text


def tidy(text: str) -> str:
    """`text` with the runs of blanks and empty lines that markup leaves behind cut."""
    out: list[str] = []
    for line in text.splitlines():
        line = re.sub(r"(?<=\S)[ \t]{2,}", " ", line).rstrip()
        if line or (out and out[-1]):
            out.append(line)
    return "\n".join(out).strip() + "\n"


def around(text: str, wanted: str, context: int) -> str:
    """The normalized text on both sides of `wanted`; "" when only a looser match found it."""
    page, piece = checker.normalize(text), checker.normalize(wanted)
    at = page.find(piece)
    if at < 0:
        return ""
    start, end = max(0, at - context), at + len(piece) + context
    return ("…" if start else "") + page[start:end] + ("…" if end < len(page) else "")


def main(argv: list[str] | None = None, fetch=fetch_page) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("source")
    p.add_argument("--find", action="append", default=[], metavar="TEXT")
    p.add_argument(
        "--context", type=int, default=200, help="characters shown on each side of a find"
    )
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    if any(not checker.normalize(wanted) for wanted in a.find):
        p.error("--find needs some text")
    try:
        text = read(a.source, fetch)
    except ValueError as error:
        sys.stderr.write(f"unread: {a.source}: {error}\n")
        return 3
    if a.out:
        a.out.write_text(tidy(text), encoding="utf-8", newline="\n")
        print(f"{a.out}: {len(tidy(text))} characters")
    elif not a.find:
        sys.stdout.write(tidy(text))
    missing = 0
    if isinstance(text, checker.ShellText):
        sys.stderr.write(
            f"partly read: {a.source} is built by scripts, this is only the data it carries\n"
        )
    for wanted in a.find:
        if checker.quote_in_source(wanted, text):
            print(f"found      {wanted}")
            if shown := around(text, wanted, max(a.context, 0)):
                print(f"           {shown}")
        else:
            missing += 1
            print(
                f"{'unread   ' if isinstance(text, checker.ShellText) else 'NOT FOUND'}  {wanted}"
            )
    if missing and isinstance(text, checker.ShellText):
        return 3
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
