"""Recall the journal's lessons about the files a change is about to touch.

`/implement` step 2 runs it before the plan and the first edit. A lesson is written into the
decision journal at the end of a run (an `outcome` line, or a decision line), keyed by issue and
PR number, never by file. So the join goes through git: the files to touch -> the commits that
touched them -> the `#N` refs in those commits' subjects -> the journal entries that name those
refs. The journal's archive half is read too when it sits next to `decisions.md`: a reader of a
split journal reads both halves.

A `docs/decisions` directory holds one file per decision (`<date>-<slug>.md`) or quarter shards
(`<year>-Q<n>.md`), hand-written files of `## <date> — <title>` sections with `### <title>` entries
in them. A shard is split at those headings, one entry each, printed with its `<shard>:<line>`: a
shard taken whole names every ref there is, and its excerpt shows none of the entries that do. A
file in neither format, or a shard with no such heading, is read whole and named on stderr.

    python -X utf8 lessons.py recall --repo OWNER/REPO --journal <decisions.md | docs/decisions> <file>...

Exit 0 with the entries (none found is a result), exit 2 when the recall cannot be trusted: not
a git work tree, a shallow clone (its history would hide most commits, and an empty recall would
read as "no lessons"), or a journal path that does not exist.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ARCHIVE = "decisions-archive.md"
DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")
SERVICE_FILES = {"readme.md", "index.md"}  # about the entries, not entries
SHARD_NAME = re.compile(r"\d{4}-Q[1-4]\.md")
REF = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)?[\w.-]+)?#(\d+)\b")
EXCERPT = 600
HEAD = 200


class RecallError(Exception):
    """The recall cannot be trusted; the message says why."""


@dataclass
class Entry:
    source: str
    text: str
    date: str = ""
    refs: set[int] = field(default_factory=set)
    line: int = 0  # the entry's heading in a quarter shard; 0 elsewhere

    @property
    def kind(self) -> str:
        return "outcome" if " — outcome " in self.text else "decision"


def git(args: list[str], cwd: Path) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RecallError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def check_history(cwd: Path) -> None:
    if git(["rev-parse", "--is-inside-work-tree"], cwd).strip() != "true":
        raise RecallError("not inside a git work tree")
    if git(["rev-parse", "--is-shallow-repository"], cwd).strip() == "true":
        raise RecallError(
            "shallow clone: its history hides most commits; run `git fetch --unshallow origin` and re-run"
        )


def own_refs(text: str, repo: str) -> set[int]:
    """The numbers `text` names in this repo: bare `#N`, `owner/repo#N`, or the short `repo#N`.

    Any other prefix (`Other/repo#N`, or another repo's short name) is another repo's number.
    """
    name = repo.split("/")[-1].lower()
    out = set()
    for slug, num in REF.findall(text):
        s = slug.lower()
        if not s or s == repo.lower() or s == name:
            out.add(int(num))
    return out


def subject_refs(subject: str, repo: str) -> set[int]:
    """The issue/PR numbers a commit subject names in this repo."""
    return own_refs(subject, repo)


def history_refs(files: list[str], repo: str, cwd: Path) -> tuple[set[int], int]:
    """Refs from the subjects of every commit that touched one of the files, renames followed.

    Paths are read from `cwd`, as a shell user types them, and run from the work tree's top.
    A path git knows no commit for and the tree does not hold is named on stderr: a new file
    has no history, but so has a typo, and either would otherwise read as "no lessons".
    """
    top = Path(git(["rev-parse", "--show-toplevel"], cwd).strip())
    refs: set[int] = set()
    commits: set[str] = set()
    for f in files:
        path = (cwd / f).resolve()
        try:
            rel = path.relative_to(top.resolve()).as_posix()
        except ValueError:
            raise RecallError(f"{f}: outside the work tree {top}") from None
        args = ["log", "--format=%H%x00%s"]
        if path.is_file():
            args.append("--follow")  # --follow takes one file, and only a file
        lines = git([*args, "--", rel], top).splitlines()
        if not lines and not path.exists():
            print(
                f"lessons: {f}: no commit and not in the tree (a new file, or a typo?)",
                file=sys.stderr,
            )
        for line in lines:
            sha, _, subject = line.partition("\x00")
            commits.add(sha)
            refs |= subject_refs(subject, repo)
    return refs, len(commits)


def shard_entries(source: str, text: str) -> list[Entry]:
    """One entry per `##` or `###` heading of a quarter shard, and one for the text above the first.

    An entry under a `## <date> — …` section takes the section's date.
    """
    starts = [(1, "")]
    lines = text.splitlines()
    starts += [(n, line) for n, line in enumerate(lines, start=1) if re.match(r"###? ", line)]
    entries, section = [], ""
    for i, (n, heading) in enumerate(starts):
        end = starts[i + 1][0] - 1 if i + 1 < len(starts) else len(lines)
        block = "\n".join(lines[n - 1 : end]).strip()
        if heading.startswith("## "):
            m = DATE.match(heading, 3)
            section = m.group(1) if m else ""
        m = DATE.search(block)
        if block:
            entries.append(Entry(source, block, section or (m.group(1) if m else ""), line=n))
    return entries


def directory_entries(f: Path) -> tuple[list[Entry], bool]:
    """(entries of one file of a decisions directory, whether its format is a known one)."""
    text = f.read_text(encoding="utf-8")
    if SHARD_NAME.fullmatch(f.name) and re.search(r"(?m)^###? ", text):
        return shard_entries(str(f), text), True
    m = DATE.search(f.name) or DATE.search(text)
    return [Entry(str(f), text.strip(), m.group(1) if m else "")], bool(DATE.match(f.name))


def journal_entries(paths: list[Path]) -> list[Entry]:
    """Entries from the journal: one `- ` line per entry in a file, `directory_entries` in a directory.

    A `decisions.md` brings its `decisions-archive.md` along when one sits next to it.
    """
    paths = [p.resolve() for p in paths]
    files: list[Path] = []
    for p in paths:
        if not p.exists():
            raise RecallError(f"journal not found: {p}")
        if p.is_dir():
            files.extend(sorted(x for x in p.rglob("*.md") if x.name.lower() not in SERVICE_FILES))
            continue
        files.append(p)
        archive = p.with_name(ARCHIVE)
        if p.name == "decisions.md" and archive.is_file():
            files.append(archive)
    files = list(dict.fromkeys(files))  # an archive also named on the command line is read once
    entries: list[Entry] = []
    unknown: list[str] = []
    for f in files:
        home = next((p for p in paths if p.is_dir() and f.is_relative_to(p)), None)
        if home:
            found, known = directory_entries(f)
            entries += found
            if not known:
                unknown.append(f.relative_to(home).as_posix())
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.startswith("- "):
                m = DATE.match(line, 2)
                entries.append(Entry(str(f), line[2:].strip(), m.group(1) if m else ""))
    if unknown:
        print(
            "lessons: in no known format, read whole as one entry each: " + ", ".join(unknown),
            file=sys.stderr,
        )
    return entries


def entry_refs(text: str, repo: str) -> set[int]:
    """The numbers an entry names in this repo: `repo#N`, its pull/issues URL, or a bare `#N`."""
    r = re.escape(repo)
    found = {int(n) for n in re.findall(rf"(?i)github\.com/{r}/(?:pull|issues)/(\d+)\b", text)}
    return found | own_refs(text, repo)


def recall(
    files: list[str], repo: str, journals: list[Path], cwd: Path
) -> tuple[list[Entry], set[int], int]:
    check_history(cwd)
    refs, commits = history_refs(files, repo, cwd)
    hits = []
    for e in journal_entries(journals):
        e.refs = entry_refs(e.text, repo) & refs
        if e.refs:
            hits.append(e)
    # Lessons live on outcome lines, so they come first; newest first within each kind.
    hits.sort(key=lambda e: e.date, reverse=True)
    hits.sort(key=lambda e: e.kind != "outcome")
    return hits, refs, commits


def render(hits: list[Entry], refs: set[int], commits: int, files: list[str], limit: int) -> str:
    lines = [
        f"recalled: {len(hits)} entries naming {len(refs)} refs from {commits} commits over {len(files)} files"
    ]
    if refs:
        lines.append("refs: " + " ".join(f"#{n}" for n in sorted(refs, reverse=True)))
    for e in hits[:limit]:
        flat = " ".join(e.text.split())  # a decision file is several lines; print it as one
        # An outcome line ends on its lesson, so a long entry keeps its head and its tail.
        text = flat if len(flat) <= EXCERPT else f"{flat[:HEAD]} … {flat[HEAD - EXCERPT :]}"
        named = " ".join(f"#{n}" for n in sorted(e.refs))
        place = f" {Path(e.source).name}:{e.line}" if e.line else ""
        lines.append(f"- [{e.date or 'undated'} {e.kind} {named}{place}] {text}")
    if len(hits) > limit:
        lines.append(f"… {len(hits) - limit} older entries not shown (raise --limit to see them)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="lessons.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rc = sub.add_parser("recall", help="journal entries about the commits that touched these files")
    rc.add_argument("--repo", required=True, help="owner/repo, as `gh repo view` names it")
    rc.add_argument(
        "--journal",
        required=True,
        action="append",
        type=Path,
        help="decisions.md (its archive comes along) or a docs/decisions directory; repeatable",
    )
    rc.add_argument("--limit", type=int, default=12)
    rc.add_argument("files", nargs="+")
    a = ap.parse_args(argv)
    try:
        hits, refs, commits = recall(a.files, a.repo, a.journal, Path.cwd())
    except RecallError as exc:
        print(f"lessons: {exc}", file=sys.stderr)
        return 2
    print(render(hits, refs, commits, a.files, a.limit))
    return 0


if __name__ == "__main__":
    sys.exit(main())
