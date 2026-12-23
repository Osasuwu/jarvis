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
                                    a GitHub write to this repo, or to no named repo, by `gh` or an
                                    MCP tool, what it sends. A file it sends that cannot be read
                                    blocks the call. With no list on the device it lets the call
                                    through and says so: CI scans a PR's commits, title and body,
                                    and nothing scans an issue, a comment or a review later.

A scan prints the number of words and a short hash of them, so an outdated secret shows: `tree` on a
device with the current list prints the same pair when they agree.

Exit 0: clean. 1: findings, or a scan that could not run. 2: the hook blocks the call.
It finds words, not meaning: a private fact told without a listed word passes. The hook does not see
what a pipe feeds to `gh` on stdin. Stdlib only.
"""

import codecs
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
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
# The repo a `gh` call names: the value of `-R`, or the endpoint of `gh api`.
REPO = re.compile(r"(?:(?:https?://)?github\.com/)?([\w.-]+/[\w.-]+)")
ENDPOINT = re.compile(r"/?repos/([\w.-]+/[\w.-]+)")
# A heredoc without its body; what follows `<<EOF` on its line is still command.
HEREDOC = re.compile(
    r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?^[ \t]*\2[ \t\r]*$", re.DOTALL | re.MULTILINE
)
CAT = re.compile(r"\$\(\s*(?:cat\s|<)\s*([^\s()|;&<]+)\s*\)")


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
    if named and not Path(named).is_file():
        raise Unreadable(f"JARVIS_PRIVATE_WORDS names no file: {named}")
    paths = [Path(named)] if named else [checkout / LIST for checkout in checkouts]
    for path in paths:
        if path.is_file():
            return parse(path.read_text("utf-8"))
    return []


def checked(words):
    digest = hashlib.sha256("\n".join(word.pattern for _, word in words).encode()).hexdigest()
    return f"private words: checked {len(words)} words, list sha {digest[:8]}"


def git_bytes(*args):
    done = subprocess.run(["git", *args], capture_output=True)
    if done.returncode:
        raise Unreadable(f"git {args[0]} failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def git(*args):
    return git_bytes(*args).decode("utf-8", "replace")


def is_utf16(data):
    return data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))


def decode(data):
    return data.decode("utf-16" if is_utf16(data) else "utf-8", "replace")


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
            # --text: git prints no patch of a file it takes for binary, UTF-16 text included.
            show = ("show", "--format=", "-U0", "--text", "--no-ext-diff", "--no-color", sha)
            lines = added(git(*show, "--", f":(top,literal){path}"))
            if any("\0" in text for _, text in lines):
                blob = git_bytes("cat-file", "-p", f"{sha}:{path}")
                if is_utf16(blob):  # its patch is no text, so the whole file is read
                    lines = enumerate(decode(blob).splitlines(), 1)
            label = f"file {i} of the commit"
            found += [f"{short} {f}" for f in scan_file(words, path, label, lines)]
    return found


def scan_tree(words, path="."):
    found = []
    for i, name in enumerate(git("ls-files", "-z", "--", path).split("\0"), 1):
        if name and Path(name).is_file():
            text = decode(Path(name).read_bytes())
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


def steps(command, escape):
    """The words of each step of a shell command, quotes honoured and heredoc bodies left out."""
    text = HEREDOC.sub(r"<< \3", command.replace("\\\n", " ").replace("`\n", " "))
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";|&()<>\n")
    lexer.whitespace, lexer.commenters, lexer.whitespace_split = " \t\r", "", True
    lexer.escape = "\\" if escape else ""
    try:
        tokens = list(lexer)
    except ValueError:  # an unclosed quote: words split at spaces show more calls, not fewer
        tokens = [word.strip("'\"") for word in text.split()]
    out = [[]]
    for token in tokens:
        if token and set(token) <= set(";|&()\n"):
            out.append([])
        else:
            out[-1].append(token)
    return out


def option(words, *names):
    """Every value of an option, spelled `-X v`, `-X=v`, `-Xv`, `--name v` or `--name=v`."""
    values = []
    for i, word in enumerate(words):
        for name in names:
            if word == name:
                values += words[i + 1 : i + 2]
            elif word.startswith(f"{name}="):
                values.append(word[len(name) + 1 :])
            elif len(name) == 2 and word.startswith(name):
                values.append(word[2:])
    return values


def gh_write(step):
    """The arguments of the `gh` write in `step`, or None. `-R` may stand before the subcommand."""
    for i, word in enumerate(step):
        if re.split(r"[\\/]", word)[-1].lower().strip("`") in ("gh", "gh.exe"):
            words = step[i + 1 :]
            bare = re.sub(r"(?:^| )(?:-R ?|--repo[ =])\S+", " ", " ".join(words))
            if GH_WRITE.match(f"gh {bare}"):
                return words
    return None


def sent_here(words):
    """Whether a `gh` call writes to this repo, or names no repo. Its text may name any repo."""
    named = [m.group(1) for v in option(words, "-R", "--repo") if (m := REPO.match(v))]
    if words[0] == "api":
        named += [m.group(1) for word in words if (m := ENDPOINT.match(word))]
    return not named or THIS_REPO in map(str.lower, named)


def files_sent(words):
    """The files whose content a `gh` call sends."""
    names = option(words, "--body-file", "--notes-file", "--input")
    for value in option(words, "-F", "--field"):  # a file, `key=@file` or `key=text`
        names.append(value.partition("=@")[2] if "=" in value else value)
    names += [name.strip("'\"") for word in words for name in CAT.findall(word)]
    return [name for name in names if name not in ("", "-")]


def local(name):
    name = os.path.expandvars(name)
    if os.name == "nt":  # Git Bash spells the temp folder `/tmp` and a drive `/c`
        name = re.sub(r"^/tmp(?=/|$)", lambda _: tempfile.gettempdir(), name)
        name = re.sub(r"^/([A-Za-z])(?=/|$)", r"\1:", name)
    return Path(name).expanduser()


def scan_sent(words, all_steps):
    """Findings in the files the `gh` writes to this repo send."""
    found, folder, written = [], Path(), set()
    for step in all_steps:
        if len(step) == 2 and step[0] in ("cd", "Set-Location"):
            folder /= local(step[1])
        # What `echo` or a heredoc writes to a file is in the command, which is scanned whole.
        if "<<" in step or step[:1] in (["echo"], ["printf"]):
            written |= {
                folder / local(step[i + 1]) for i, w in enumerate(step[:-1]) if w[0:1] == ">"
            }
        call = gh_write(step)
        for name in files_sent(call) if call and sent_here(call) else []:
            file = folder / local(name)
            if file.is_file():
                found += find(words, decode(file.read_bytes()), lambda n, f=file.name: f"{f}:{n}")
            elif file not in written:
                raise Unreadable(
                    f"file {name} could not be read, so what it sends was not checked. "
                    "Write it in an earlier call and name it by its full path"
                )
    return found


def hook(call):
    """(findings, notice) for what a call is about to publish here."""
    tool, sent = str(call.get("tool_name") or ""), call.get("tool_input") or {}
    mcp = tool.startswith("mcp__github__")
    command = "" if mcp else str(sent.get("command") or "")
    all_steps = steps(command, escape=tool == "Bash")
    calls = [words for words in map(gh_write, all_steps) if words]
    # A `gh` write only inside quotes is one a wrapper runs, as `bash -c` does.
    writes = any(map(sent_here, calls)) if calls else bool(GH_WRITE.search(command))
    pushes = bool(PUSH.search(command))
    if mcp:
        writes = f"{sent.get('owner')}/{sent.get('repo')}".lower() == THIS_REPO
    if not writes and not pushes:
        return [], ""
    words = load()
    if not words:
        return [], "private words: no word list on this device, so this text was not checked."
    if mcp:
        return find(words, "\n".join(strings(sent)), lambda n: f"tool input line {n}"), ""
    found = scan_commits(words, *pushed(command), "--not", "--remotes") if pushes else []
    if writes:
        found += find(words, command, lambda n: f"command line {n}") + scan_sent(words, all_steps)
    return found, ""


def read_call():
    """The hook's input. Read as bytes: Claude Code sends UTF-8, whatever this device's locale."""
    try:
        call = json.loads(sys.stdin.buffer.read())
    except ValueError as error:
        raise Unreadable("the hook input is not JSON, so the call was not checked") from error
    if not isinstance(call, dict) or not isinstance(call.get("tool_input") or {}, dict):
        raise Unreadable("the hook input has no tool call, so nothing was checked")
    return call


def main(argv):
    mode = argv[0] if argv else ""
    try:
        if not mode:
            found, notice = hook(read_call())
            if notice:
                context = {"hookEventName": "PreToolUse", "additionalContext": notice}
                print(json.dumps({"hookSpecificOutput": context}))
        elif not (words := load()):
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
    except (Unreadable, OSError, ValueError) as error:
        print(f"private words: {error}", file=sys.stderr)
        return 1 if mode else 2
    if mode:
        print(checked(words))
    if found:
        print("Private words in what would be public:", file=sys.stderr)
        print("\n".join(dict.fromkeys(found)), file=sys.stderr)
        return 1 if mode else 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
