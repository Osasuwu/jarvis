"""hooks/claude_imports.py read directly, for cases the hooks' own tests cannot reach on Linux CI.

A Windows path written with backslashes is the issue's own repro, and only a Windows path class
shows what it resolves to, so `resolve` is checked here with PureWindowsPath on any OS.
"""

import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hooks"))

import claude_imports


def test_a_drive_left_by_a_backslash_is_reported_as_written():
    # `@C:\Users\x\a.md` asks for `C:`. Joined to the stub's folder on the same drive it would
    # name that folder, a directory that exists, and the note would point at the wrong thing.
    base = PureWindowsPath("C:/Users/x/.claude")
    token = claude_imports.import_tokens("@C:\\Users\\x\\a.md\n")
    assert token == ["C:"]
    assert claude_imports.resolve(token[0], base, PureWindowsPath("C:/Users/x")) == PureWindowsPath(
        "C:"
    )


def test_resolve_joins_relative_and_expands_home():
    base, home = PurePosixPath("/h/.claude"), PurePosixPath("/h")
    assert claude_imports.resolve("a/b.md", base, home) == PurePosixPath("/h/.claude/a/b.md")
    assert claude_imports.resolve("~/x.md", base, home) == PurePosixPath("/h/x.md")
    assert claude_imports.resolve("/abs.md", base, home) == PurePosixPath("/abs.md")


def test_a_tab_after_a_list_marker_keeps_the_item_open():
    # `-\tfoo` puts the item's content at column 4, so a line indented 4 after a blank line is a
    # paragraph of the item, not indented code, and its import loads.
    assert claude_imports.import_tokens("-\tfoo\n\n    @x.md\n") == ["x.md"]
    # The tab runs to column 4, not one column past the marker: six spaces are still the item's text.
    assert claude_imports.import_tokens("-\tfoo\n\n      @y.md\n") == ["y.md"]
    # Four columns past the item's content (column 8) is code.
    assert claude_imports.import_tokens("-\tfoo\n\n        @code.md\n") == []


# Each case: the text, the imports CommonMark leaves outside code (review round 1 on PR #460).
BLOCK_CASES = {
    # Leaving a nested item returns to the outer one, whose paragraph the indented line is.
    "outer item after a sub-list": ("- a\n  - b\n\n  para of a\n\n    @x.md\n", ["x.md"]),
    # A quoted fence line inside a top-level fence is code, not the fence's end.
    "quoted line inside a fence": ("```\n> ```\n@in-fence.md\n```\n", []),
    # A fence opened in an item or a quote ends with it.
    "fence ends with its list item": ("- a\n  ```\n  code\n\nAfter list @after.md\n", ["after.md"]),
    "fence ends with its quote": ("> ```\n> code\n\n@after.md\n", ["after.md"]),
    # A column-0 fence after an item's fence opens a new one outside the item.
    "fence outside the item": ("- a\n\n  ```\n  @in.md\n```\n@out.md\n", []),
    # A heading ends the list, and a quote starts fresh: the indented line after either is code.
    "heading ends the list": ("- a\n# H\n    @code.md\n", []),
    "quote starts a new block": ("Para\n>     @code.md\n", []),
    "heading ends a paragraph": ("Para\n# H\n    @code.md\n", []),
    # A lazy line continues the item's paragraph, so the item is still open after the blank line.
    "lazy line keeps the item": ("- a\nb\n\n    @x.md\n", ["x.md"]),
    # Up to four spaces after a marker are the gap, not indentation of the item's text.
    "four-space gap": ("-    @x.md\n", ["x.md"]),
    # Inside a continued quote, an indented line continues the quoted paragraph.
    "quoted paragraph continues": ("> a\n>     @x.md\n", ["x.md"]),
    # Indented four columns inside a paragraph, a fence or heading line is paragraph text.
    "indented fence line continues": ("Para\n    ```\n@x.md\n", ["x.md"]),
    "indented heading line continues": ("a `\n    # b @x.md`\n", []),
    # A code span closes only on a run of backticks as long as its opener.
    "backtick runs of different lengths": ("a ` b\n@x.md ```\n", ["x.md"]),
    # A code span may run across the lines of a paragraph.
    "code span over two lines": ("`foo\n@x.md`\n", []),
}


@pytest.mark.parametrize("text,tokens", BLOCK_CASES.values(), ids=BLOCK_CASES.keys())
def test_code_is_bounded_by_its_container(text, tokens):
    assert claude_imports.import_tokens(text) == tokens
