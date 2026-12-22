"""Stop private words from reaching this public repo (#2337).

The words live outside this repo: one case-insensitive regular expression per line, `#` starts a
comment line. CI gets them from the `PRIVATE_WORDS` secret. A device reads them from the file
`$JARVIS_PRIVATE_WORDS` names, else from a checkout of the operator's private config repo.
A finding names the place and the line of the list, never the word: CI logs here are public. A path
that itself matches is named by its number.

  private_words.py scan BASE HEAD   the lines and commit messages the commits in BASE..HEAD add,
                                    plus `$PR_TITLE` and `$PR_BODY`. No words is an error.
  private_words.py tree [PATH]      every tracked file under PATH as it stands now.
  private_words.py                  a Claude Code PreToolUse hook: reads the call from stdin and,
                                    before a `git push`, scans the commits no remote has yet; before
                                    a GitHub write, by `gh` or an MCP tool, what it sends. With no list on
                                    the device it lets the call through: CI still scans the PR.

Exit 0: clean. 1: findings, or a scan that could not run. 2: the hook blocks the call.
It finds words, not meaning: a private fact told without a listed word passes. Stdlib only.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

THIS_REPO = "osasuwu/jarvis"
LIST = "config/public-words.txt"
CHECKOUTS = (
    "~/.claude/plugins/marketplaces/jarvis-private",
    "~/jarvis-private",
    "~/GitHub/jarvis-private",
)
PUSH = re.compile(r"\bgit\b[^|;&\n]*\spush\b")
# Each `gh` call that is not a known read: a new write verb is scanned, not missed.
GH_WRITE = re.compile(
    r"\bgh\s+(?:api|(?:issue|pr|release|label|repo|gist)\s+"
    r"(?!(?:view|list|status|diff|checks|checkout|clone|download)\b)[a-z-]+)\b"
)
OTHER_REPO = re.compile(r"(?:--repo[ =]|-R\s*|\brepos/)([\w.-]+/[\w.-]+)")
SENT_FILE = re.compile(r"(?:--body-file|--notes-file|--input|-F)[ =]+(?:\w+=@)?([^\s;|&]+)")


class Unreadable(Exception):
    pass


def parse(text):
    """[(line number, pattern)] of a word list. A line that is no regular expression is an error."""
    words = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if line and not line.startswith("#"):
            try:
                words.append((number, re.compile(line, re.IGNORECASE)))
            except re.error as error:
                raise Unreadable(f"line {number} of the word list is not a regex") from error
    return words


def load():
    """The words this run has, from the secret or from a file on the device; [] when neither."""
    if os.environ.get("PRIVATE_WORDS", "").strip():
        return parse(os.environ["PRIVATE_WORDS"])
    named = os.environ.get("JARVIS_PRIVATE_WORDS")
    checkouts = [Path(c).expanduser() for c in CHECKOUTS]
    if os.environ.get("CLAUDE_PROJECT_DIR"):
        checkouts.append(Path(os.environ["CLAUDE_PROJECT_DIR"]).parent / "jarvis-private")
    paths = [Path(named)] if named else [checkout / LIST for checkout in checkouts]
    for path in paths:
        if path.is_file():
            return parse(path.read_text("utf-8"))
    return []


def git(*args):
    done = subprocess.run(["git", *args], capture_output=True)
    if done.returncode:
        raise Unreadable(f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout.decode("utf-8", "replace")


def find(words, text, where):
    """Findings in `text`; `where` maps a line number to the place a reader looks at."""
    return [
        f"{where(n)}: matches line {number} of the word list"
        for n, line in enumerate(text.splitlines(), 1)
        for number, word in words
        if word.search(line)
    ]


def added(diff):
    """[(hunk line number, text)] for each line a `-U0` patch of one file adds."""
    out, number, in_hunk = [], 0, False
    for line in diff.split("\n"):
        if line.startswith("@@ "):
            in_hunk, number = True, int(re.search(r"\+(\d+)", line).group(1))
        elif in_hunk and line.startswith("+"):
            out.append((number, line[1:]))
            number += 1
    return out


def scan_file(words, path, label, lines):
    """Findings in a file's path and in `lines`, [(number, text)]. The path of a file that itself
    matches is not printed: `label` stands for it."""
    found = find(words, path, lambda _: label)
    place = label if found else path
    for number, text in lines:
        found += find(words, text, lambda _, n=number: f"{place}:{n}")
    return found


def scan_commits(words, *revisions):
    """Each commit on its own: a word one commit adds and the next removes is still published."""
    found = []
    for sha in git("rev-list", "--no-merges", *revisions).split():
        short = sha[:8]
        message = git("log", "-1", "--format=%B", sha)
        found += find(words, message, lambda n, s=short: f"{s} message line {n}")
        # Paths from the name list, not the patch: a binary, an empty or a renamed file has no
        # `+++` line there, and git quotes a non-ASCII path.
        names = git("show", "--format=", "--name-only", "-z", "--diff-filter=d", sha)
        for i, path in enumerate(filter(None, names.split("\0")), 1):
            show = ("show", "--format=", "-U0", "--no-ext-diff", "--no-color", sha)
            patch = git(*show, "--", f":(top,literal){path}")
            label = f"file {i} of the commit"
            found += [f"{short} {f}" for f in scan_file(words, path, label, added(patch))]
    return found


def scan_tree(words, path="."):
    found = []
    for i, name in enumerate(git("ls-files", "-z", "--", path).split("\0"), 1):
        if name and Path(name).is_file():
            text = Path(name).read_bytes().decode("utf-8", "replace")
            label = f"file {i} of `git ls-files`"
            found += scan_file(words, name, label, enumerate(text.splitlines(), 1))
    return found


def pushed(command):
    """The revisions a `git push` may publish: HEAD and each local branch the command names."""
    if re.search(r"\s--(?:all|branches|mirror)\b", command):
        return ["HEAD", "--branches"]
    branches = git("for-each-ref", "--format=%(refname)", "refs/heads").split()
    named = {ref: re.escape(ref.removeprefix("refs/heads/")) for ref in branches}
    return [
        "HEAD",
        *(r for r, n in named.items() if re.search(rf"(?<![\w./-]){n}(?![\w./-])", command)),
    ]


def strings(value):
    """Every string inside a tool's input, however deep."""
    if isinstance(value, str):
        return [value]
    inner = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return [text for item in inner for text in strings(item)]


def hook(words, call):
    """What a call is about to publish here."""
    sent = call.get("tool_input") or {}
    if str(call.get("tool_name") or "").startswith("mcp__github__"):
        if f"{sent.get('owner')}/{sent.get('repo')}".lower() != THIS_REPO:
            return []
        return find(words, "\n".join(strings(sent)), lambda n: f"tool input line {n}")
    command = str(sent.get("command") or "")
    found = []
    if PUSH.search(command):
        found += scan_commits(words, *pushed(command), "--not", "--remotes")
    targets = {repo.lower() for repo in OTHER_REPO.findall(command)}
    if GH_WRITE.search(command) and targets <= {THIS_REPO}:
        found += find(words, command, lambda n: f"command line {n}")
        for name in SENT_FILE.findall(command):
            file = Path(name.strip("'\"")).expanduser()
            if file.is_file():
                text = file.read_bytes().decode("utf-8", "replace")
                found += find(words, text, lambda n, f=file.name: f"{f}:{n}")
    return found


def main(argv):
    mode = argv[0] if argv else ""
    try:
        words = load()
        if not mode:
            found = hook(words, json.load(sys.stdin)) if words else []
        elif not words:
            raise Unreadable("no word list: set the PRIVATE_WORDS secret or JARVIS_PRIVATE_WORDS")
        elif mode == "scan" and len(argv) == 3:
            found = scan_commits(words, f"{argv[1]}..{argv[2]}")
            for name in ("PR_TITLE", "PR_BODY"):
                found += find(words, os.environ.get(name, ""), lambda n, v=name: f"{v} line {n}")
        elif mode == "tree" and len(argv) <= 2:
            found = scan_tree(words, *argv[1:])
        else:
            print(__doc__, file=sys.stderr)
            return 1
    except Unreadable as error:
        print(f"private words: {error}", file=sys.stderr)
        return 1 if mode else 2
    if found:
        print("Private words in what would be public:", file=sys.stderr)
        print("\n".join(dict.fromkeys(found)), file=sys.stderr)
        return 1 if mode else 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
