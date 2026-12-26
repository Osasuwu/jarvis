#!/usr/bin/env python3
"""The newest decisions of a project, for a session that did not take them.

A session that is only pointed at the decision journals learns of a decision taken elsewhere when
the user repeats it. This module turns the journals into a few lines a session is shown unasked, and
into a command that says what was decided since.

Where the journals are:

- `memory/<owner>/<repo>/decisions.md` in the shared memory: the device's store
  (`~/.claude/memory-store`), else, in a cloud session, its checkout of the config repo (the one
  operator.json names, scripts/operator_conf.py), else there the copy the plugin ships, named as one.
- `docs/decisions/` in a repo that keeps its own journal (user-level CLAUDE.md § Memory): one file per
  decision (`<date>-<slug>.md`, its answer and `status` read, a superseded one left out, one the
  agent took itself (`accepted`) and one not yet settled labelled) or quarter shards
  (`<year>-Q<n>.md` with `## <date> — <title>`). Such a repo's own files are shown in place
  of its shared-memory journal, which it no longer writes.
- An entry in the config repo's journal with a `· scope: all` field binds every project (how the user
  works, what may be spent), so it is shown in every project until a later entry's
  `· revisits <date> "<first clause>": reversed` names it. With no config repo named there are none.
- What this checkout has queued in `memory/inbox/` counts too. What another cloud session has queued
  and CI has not folded into the default branch yet does not: it is on that session's branch.

Who calls `notice`: `memory-sync.py pull` on a device with the store, after the pull, so the lines
are fresh; and, where the plugin has them, `cloud-session.py` at a cloud session's start and
`repo-context.py` on the first touch of a repo the session did not start in. It is at most CAP
bytes, newest first, one cut line per decision, with the file to open for the rest. It reads what is
on disk: the store right after its pull, a repo's `docs/decisions/` as last fetched. /implement's
claim and outcome lines and /decision-retro's review lines are left out: they are evidence, not
decisions.

    python journal_news.py [--repo-dir DIR] [--seen FILE]
    python journal_news.py [--repo-dir DIR] --about "<topic>"

fetches first, then prints. Without FILE, or before FILE exists, the newest decisions; with it, only
those FILE does not hold. FILE is then rewritten, so the next call prints what came after this one.
Exit 0: printed. 1: the fetch failed, or the shared memory here is only the plugin's copy, which no
fetch renews, so what is printed may be old, and "nothing new" is not
claimed; FILE still takes what was printed. Also 1: a journal could not be read (`UNREAD`), and FILE
is left as it was. 3: no journal can be reached from this session.

`--about` answers "was this decided before?" ahead of a question to the user or a new decision
(CONDUCT.md § Decisions). It prints the NEAREST recorded decisions of every project's shared journal,
archives included, and of the `docs/decisions/` of DIR's repo and the clones beside it (or in DIR,
when DIR is a folder of repos), and names what it read, so a project out of reach shows by its
absence. Reversed and superseded ones are printed too, marked: what was tried and dropped is what a
new decision most needs. It matches words, not meaning, and the journals are in English and Russian:
ask in both, and in other words, before concluding that nothing was decided. The rule it carries
was lost twice while it was only prose. `near_notice` is the same
search on an entry being written, shown by `journal-entry-guard.py` and `memory_inbox.py append`.

Stdlib only.
"""

from __future__ import annotations

import argparse
import collections
import io
import math
import os
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))  # for memory_inbox, also under python -P
import memory_inbox  # noqa: E402

CAP = 2_000  # bytes of one notice
CUT = 220  # characters of one decision's line
SCOPE_ALL_SHARE = 1_000  # bytes of the notice the every-project decisions may take
SCOPE_ALL_CUTS = (CUT, 160, 120, 90, 60)  # they are cut shorter before one is left out
GIT_TIMEOUT_S = 3  # local calls: the hooks that call `notice` have 15 s for all of their work
FETCH_TIMEOUT_S = 30
NEAREST = 5  # decisions `--about` prints
NEAREST_AT_WRITE = 3  # and the ones shown beside an entry being written

ENTRY = re.compile(r"^- (\d{4}-\d{2}-\d{2})\s+[—–-]\s+(.*)$")
FIELD = re.compile(r"\s+·\s+")
SCOPE_ALL = re.compile(r"(?:^|\s)·\s+scope:\s*all(?=\s|$)")
DECISION_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})-(.+)\.md$")
SHARD = re.compile(r"^\d{4}-Q[1-4]\.md$")
SHARD_HEADING = re.compile(r"^## (\d{4}-\d{2}-\d{2})\s+[—–-]\s+(.*)$")
# Lines decision-overdue.py's NOT_A_SUBJECT does not name: retro reviews, and claims written with the
# skill's name in front.
EVIDENCE = re.compile(
    r"^(?:review of \d{4}-|/implement (?:\S*#\d+:? )?(?:claim(?:ed)?|outcome|end)(?:[:,]| \S*#\d)"
    r"|\S*#\d+:? claim(?:ed)?\b)"
)
STATUS = re.compile(r"^status:\s*[\"']?(\w+)", re.MULTILINE)
# The settled statuses. `accepted` is in force with no person's word on it.
TAGS = {"": "", "confirmed": "", "accepted": "[accepted by the agent] "}
UNREAD: list[
    str
] = []  # what this run could not read; the notice says it, or its silence reads as "none"
ANSWER = re.compile(r"^## (?:Ответ|Answer)\s*\n+([^\n#].*)$", re.MULTILINE)
WORD = re.compile(r"[\w#/-]{3,}")
CYRILLIC = re.compile(r"[а-яё]")


def git(root: Path, *args: str, timeout: float = GIT_TIMEOUT_S, stdin: str = "") -> str | None:
    """stdout, or None when git fails. Never a credential prompt."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        r = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            input=stdin,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


# ---- where ---------------------------------------------------------------------------------


def shared_memory() -> Path | None:
    """The `memory/` this session reads: the store, else a cloud session's checkout of the config
    repo, else (there too) the copy the plugin ships.
    A device without a store keeps reading nothing from a checkout, which may be months old there."""
    store = memory_inbox.store_memory()
    if store.is_dir():
        return store
    checkout = memory_inbox.find_checkout() if memory_inbox.remote() else None
    return checkout / "memory" if checkout else memory_inbox.bundled_memory()


def repo_folder(memory: Path, repo: str) -> Path | None:
    """`memory/<owner>/<repo>`, whatever the case GitHub or the folder writes it in."""
    want = repo.lower().split("/")
    here = memory
    for part in want:
        try:
            here = next(c for c in sorted(here.iterdir()) if c.is_dir() and c.name.lower() == part)
        except (OSError, StopIteration):
            return None
    return here


def default_ref(root: Path) -> str | None:
    for ref in ("origin/HEAD", "origin/main", "origin/master"):
        if git(root, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}"):
            return ref
    return None


# ---- what ----------------------------------------------------------------------------------

REVERSED = "reversed"
MAYBE = "maybe reversed: a later entry reverses one of this date"


def judged(text: str) -> list[tuple[str, str]]:
    """The journal's decision lines, oldest first, each with '' or how a later line reversed it. The
    legacy `revisits <date>: reversed` quotes no clause, so every entry of its date is a MAYBE."""
    overdue = memory_inbox._load(
        Path(__file__).resolve().parent / "decision-overdue.py", "decision_overdue"
    )
    found: list[tuple[str, str, str]] = []
    reversed_: list[tuple[str, str]] = []
    for line in text.splitlines():
        quoted = overdue.spans(line)
        for r in overdue.REVISITS.finditer(line):
            if not overdue._quoted(r.start(), quoted) and line[r.end() :].lstrip(": ").startswith(
                "reversed"
            ):
                reversed_.append((r.group(1), (r.group(2) or r.group(3) or "").strip(" …").lower()))
        m = ENTRY.match(line)
        if m and not overdue.NOT_A_SUBJECT.search(m.group(2)) and not EVIDENCE.match(m.group(2)):
            found.append((m.group(1), m.group(2).lower(), line.rstrip()))

    def mark(date: str, answer: str) -> str:
        clauses = [clause for d, clause in reversed_ if d == date]
        if any(clause and answer.startswith(clause) for clause in clauses):
            return REVERSED
        return MAYBE if any(not clause for clause in clauses) else ""

    return [(line, mark(date, answer)) for date, answer, line in found]


def decisions(text: str) -> list[str]:
    """The journal's decision lines, oldest first, without those a later line reversed."""
    return [line for line, gone in judged(text) if gone != REVERSED]


def headline(line: str, cut: int = CUT) -> str:
    """`- <date> — <answer>`: the entry up to its first field, cut."""
    text = FIELD.split(line, maxsplit=1)[0]
    return text if len(text) <= cut else text[: cut - 1].rstrip() + "…"


def unread(what: str) -> None:
    if what not in UNREAD:
        UNREAD.append(what)


def _decision_files(root: Path) -> dict[str, str] | None:
    """name → text of the files in `docs/decisions/` on the default branch as last fetched (a work
    tree may be old), else in the work tree. None when there is no such directory. Raises when git
    does not run or does not answer in time."""
    ref = default_ref(root)
    if ref:
        # one call for every file
        r = subprocess.run(
            ["git", "-C", str(root), "archive", "--format=tar", ref, "docs/decisions"],
            capture_output=True,
            timeout=GIT_TIMEOUT_S,
        )
        if r.returncode == 0:
            with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
                return {
                    Path(m.name).name: tar.extractfile(m).read().decode("utf-8", "replace")
                    for m in tar.getmembers()
                    if m.isfile() and m.name.count("/") == 2
                }
    folder = root / "docs" / "decisions"
    if not folder.is_dir():
        return None
    return {
        p.name: p.read_text(encoding="utf-8", errors="replace")
        for p in folder.iterdir()
        if p.is_file()
    }


def in_repo(root: Path) -> list[str] | None:
    """The decisions a repo keeps in `docs/decisions/`, oldest first. None when it keeps none
    there: no such directory, or one with nothing in either form (an ADR folder, say). [] when it
    could not be read: None would show the shared journal the repo no longer writes."""
    try:
        files = _decision_files(root)
    except (OSError, subprocess.TimeoutExpired) as e:
        unread(f"docs/decisions of {root.as_posix()} (git archive: {type(e).__name__})")
        return []
    if files is None:
        return None
    found: list[tuple[str, str]] = []
    for name, text in sorted(files.items()):
        where = f"(`docs/decisions/{name}`)"
        if SHARD.match(name):
            found += [
                (m.group(1), f"- {m.group(1)} — {m.group(2)} {where}")
                for m in map(SHARD_HEADING.match, text.splitlines())
                if m
            ]
            continue
        m = DECISION_FILE.match(name)
        if not m:
            continue
        status = STATUS.search(text)
        label = status.group(1) if status else ""
        if label == "superseded":
            continue
        answer = ANSWER.search(text)
        said = answer.group(1).strip() if answer else m.group(2).replace("-", " ")
        tag = TAGS.get(label, f"[{label}, not settled] ")
        found.append((m.group(1), f"- {m.group(1)} — {tag}{said} {where}"))
    return [line for _, line in sorted(found, key=lambda f: f[0])] or None


def queued(memory: Path, target: str) -> list[str]:
    """The entries this checkout has queued for `target` and CI has not folded yet."""
    out: list[str] = []
    for path in sorted((memory / "inbox").glob("*.md")):
        for line in (
            path.read_text(encoding="utf-8", errors="replace").splitlines()
            if path.is_file()
            else ()
        ):
            to, _, entry = line.partition(" ")
            if to.lower() == target.lower():
                out.append(entry.rstrip())
    return out


def origin_ref(memory: Path) -> str:
    """The default branch of the repo that holds `memory`, as last fetched."""
    return f"origin/{memory_inbox.default_branch(memory.parent)}"


def journal_text(memory: Path, repo: str, name: str, fetched: bool) -> str:
    """The journal as this session holds it, with what it has queued, plus, after a fetch, what the
    default branch has. A line moved to the archive there is not one this session has yet to push."""
    folder = repo_folder(memory, repo)
    rel = folder.relative_to(memory).as_posix() if folder else repo.lower()

    def on_disk(file: str) -> list[str]:
        path = memory / rel / file
        return (
            path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
            if path.is_file()
            else []
        )

    def on_origin(file: str) -> list[str]:
        text = (
            git(memory.parent, "show", f"{origin_ref(memory)}:memory/{rel}/{file}")
            if fetched
            else None
        )
        return (text or "").splitlines()

    lines = list(dict.fromkeys(on_origin(name)))
    have = set(lines)
    if name == "decisions.md":
        have |= set(on_origin("decisions-archive.md")) | set(on_disk("decisions-archive.md"))
        mine = on_disk(name) + queued(memory, f"{rel}/{name}")
    else:
        mine = on_disk(name)
    for line in mine:
        if line not in have:
            have.add(line)
            lines.append(line)
    return "\n".join(lines)


def whole(memory: Path, repo: str, name: str, fetched: bool) -> str:
    """Where the whole entries are: after a fetch, the default branch, since the files on disk may lack them."""
    folder = repo_folder(memory, repo)
    rel = folder.relative_to(memory).as_posix() if folder else repo.lower()
    if fetched:
        place = f"`git -C {memory.parent.as_posix()} show {origin_ref(memory)}:memory/{rel}/{name}`"
    else:
        place = f"`{(memory / rel / name).as_posix()}`"
    if memory == memory_inbox.bundled_memory():
        return f"{place} ({memory_inbox.bundled_note()})"
    return place + (
        f" (queued ones: `{(memory / 'inbox').as_posix()}`)"
        if queued(memory, f"{rel}/{name}")
        else ""
    )


def collect(
    root: Path | None, memory: Path | None, fetched: bool = False
) -> tuple[list[str], list[str], str]:
    """(the project's decisions, the every-project ones, where the project's are), oldest first."""
    repo = memory_inbox.origin_repo(root) if root else None
    everywhere: list[str] = []
    config = memory_inbox.config_repo() if memory else None
    if error := memory_inbox.config_error():
        unread(f"the decisions that bind every project ({error})")
    if config:
        home = "\n".join(
            journal_text(memory, config, name, fetched)
            for name in ("decisions-archive.md", "decisions.md")
        )
        everywhere = [ln for ln in dict.fromkeys(decisions(home)) if SCOPE_ALL.search(ln)]
    own = in_repo(root) if root else None
    if own is not None:
        ref = default_ref(root)
        if ref and git(root, "cat-file", "-e", f"{ref}:docs/decisions") is not None:
            return own, everywhere, f"`git -C {root.as_posix()} show {ref}:docs/decisions/<file>`"
        return own, everywhere, f"`{(root / 'docs' / 'decisions').as_posix()}`"
    if not (memory and repo):
        return [], everywhere, ""
    own = [
        ln
        for ln in decisions(journal_text(memory, repo, "decisions.md", fetched))
        if ln not in everywhere
    ]
    return own, everywhere, whole(memory, repo, "decisions.md", fetched)


def size(lines: list[str]) -> int:
    return len("\n".join(lines).encode("utf-8")) + 1


def fit(lines: list[str], room: int, cut: int = CUT) -> list[str]:
    """The newest of `lines` (given oldest first) as headlines, newest first, within `room` bytes."""
    out: list[str] = []
    for line in reversed(lines):
        if size([*out, headline(line, cut)]) > room:
            break
        out.append(headline(line, cut))
    return out


def render(
    own: list[str],
    everywhere: list[str],
    where: str,
    title: str,
    memory: Path | None,
    fetched: bool = False,
) -> str:
    """The notice: at most CAP bytes, '' when there is nothing to show."""
    blocks = (
        [f"Decisions could not be read, so some may be missing here: {'; '.join(UNREAD)}."]
        if UNREAD
        else []
    )
    config = memory_inbox.config_repo() if everywhere and memory else None
    if config:
        files = whole(memory, config, "decisions.md", fetched)
        head = (
            "Decisions that bind every project, newest first "
            f"(whole: grep `scope: all` in {files} and its -archive):"
        )
        room = SCOPE_ALL_SHARE - size([head]) - 40  # 40: the line that counts the rest
        for cut in SCOPE_ALL_CUTS:
            shown = fit(everywhere, room, cut)
            if len(shown) == len(everywhere):
                break
        left = len(everywhere) - len(shown)
        blocks += [head, *shown, *([f"… and {left} older, not shown: grep them"] if left else [])]
    if own:
        head = f"{title}, newest first, cut; the whole entries are in {where}:"
        blocks += [head, *fit(own, CAP - size([*blocks, head]))]
    return "\n".join(blocks)


def work_tree(path: Path) -> Path | None:
    top = git(path, "rev-parse", "--show-toplevel")
    return Path(top.strip()) if top and top.strip() else None


def notice(path: Path | None) -> str:
    """The newest decisions for a session working in `path`, from what is on disk. '' when none."""
    root = work_tree(path) if path else None
    memory = shared_memory()
    own, everywhere, where = collect(root, memory)
    name = memory_inbox.origin_repo(root) if root else None
    return render(own, everywhere, where, f"Newest decisions for {name or 'this repo'}", memory)


# ---- nearest to a topic --------------------------------------------------------------------


class Record(NamedTuple):
    text: str  # what is searched
    shown: str  # the headline
    place: str  # the file it is in
    gone: str  # '', or how it was reversed or superseded


def repo_records(root: Path) -> list[Record]:
    """The decisions in a repo's `docs/decisions/`: one per file, one per dated section of a shard."""
    try:
        files = _decision_files(root) or {}
    except (OSError, subprocess.TimeoutExpired) as e:
        unread(f"docs/decisions of {root.as_posix()} (git archive: {type(e).__name__})")
        return []
    out = []
    for name, text in sorted(files.items()):
        place = f"{root.as_posix()}/docs/decisions/{name}"
        if SHARD.match(name):
            for section in re.split(r"^(?=## \d{4}-)", text, flags=re.MULTILINE):
                head = SHARD_HEADING.match(section.split("\n", 1)[0])
                if head:
                    out.append(
                        Record(section, headline(f"- {head.group(1)} — {head.group(2)}"), place, "")
                    )
        elif m := DECISION_FILE.match(name):
            status, answer = STATUS.search(text), ANSWER.search(text)
            said = answer.group(1).strip() if answer else m.group(2).replace("-", " ")
            out.append(
                Record(
                    text,
                    headline(f"- {m.group(1)} — {said}"),
                    place,
                    "superseded" if status and status.group(1) == "superseded" else "",
                )
            )
    return out


def records(roots: list[Path], memory: Path | None, fetched: bool = False) -> list[Record]:
    """Every recorded decision in reach: each project's shared journal and archive, each root's own."""
    out = []
    for folder in sorted({p.parent for p in memory.glob("*/*/decisions*.md")}) if memory else ():
        repo = folder.relative_to(memory).as_posix()
        names = ("decisions-archive.md", "decisions.md")
        texts = {name: journal_text(memory, repo, name, fetched) for name in names}
        # Judged together: the line that reverses an archived entry is usually in the live file.
        gone = dict(judged("\n".join(texts.values())))
        for name in names:
            out += [
                Record(line, headline(line), f"{folder.as_posix()}/{name}", gone.get(line, ""))
                for line, _ in judged(texts[name])
            ]
    for root in roots:
        out += repo_records(root)
    return out


def words(text: str) -> list[str]:
    """Lower-case words, a Russian one cut to its first five letters: its ending changes with its case."""
    return [w[:5] if CYRILLIC.match(w) else w for w in WORD.findall(text.lower())]


def nearest(topic: str, found: list[Record], count: int) -> list[Record]:
    """The `count` records that share the topic's rarest words most (BM25), best first."""
    bags = [collections.Counter(words(r.text)) for r in found]
    in_records = collections.Counter(w for bag in bags for w in bag)
    mean = sum(map(len, bags)) / len(bags) if bags else 1
    asked = set(words(topic)) & set(in_records)

    def score(bag: collections.Counter) -> float:
        return sum(
            math.log(1 + len(bags) / in_records[w])
            * bag[w]
            / (bag[w] + 0.3 + 0.9 * len(bag) / mean)
            for w in asked
            if w in bag
        )

    scored = sorted(((score(bag), i) for i, bag in enumerate(bags)), key=lambda s: (-s[0], -s[1]))
    return [found[i] for value, i in scored[:count] if value > 0]


def listed(near: list[Record]) -> list[str]:
    return [f"{r.shown}{f' [{r.gone}]' if r.gone else ''} (`{r.place}`)" for r in near]


def own_roots(path: Path) -> list[Path]:
    """The repos in reach that keep their decisions in `docs/decisions/`: the one `path` is in and the
    clones beside it, or the clones in `path` (a Duet thread starts in the folder that holds them).
    A repo once, though several work trees of it may lie there."""
    root = work_tree(path)
    folder = path.resolve()
    if root:
        common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
        folder = (
            Path(common.strip()).parent if common else root
        ).parent  # a worktree's main checkout
    try:
        beside = sorted(p for p in folder.iterdir() if (p / ".git").exists())
    except OSError:
        beside = []
    out: dict[str, Path] = {}
    for clone in [*([root] if root else []), *beside]:
        if (clone / "docs" / "decisions").is_dir():
            out.setdefault((memory_inbox.origin_repo(clone) or clone.as_posix()).lower(), clone)
    return list(out.values())


def near_notice(entry: str, path: Path = Path(".")) -> str:
    """The recorded decisions nearest to a journal entry being written by a session in `path`; ''
    when it is no decision or none is near. Reads what is on disk, so it fits in a hook."""
    if not decisions(entry):
        return ""
    # Without its date, which every other entry of the day shares.
    answer = FIELD.split(ENTRY.match(entry).group(2), maxsplit=1)[0]
    others = [r for r in records(own_roots(path), shared_memory()) if r.text != entry.rstrip()]
    near = nearest(answer, others, NEAREST_AT_WRITE)
    missed = (
        [
            f"Not searched for decisions near this one, since they could not be read: {'; '.join(UNREAD)}."
        ]
        if UNREAD
        else []
    )
    if not near:
        return "\n".join(missed)
    return "\n".join(
        [
            *missed,
            "Recorded decisions nearest to the one just written (by words, so some may be unrelated):",
            *listed(near),
            "If it repeats or overturns one of them, tell the user and name that one in "
            "a `revisits` field.",
        ]
    )


# ---- cli -----------------------------------------------------------------------------------


def fetch(root: Path, *refspec: str) -> bool:
    """Fetch, once more on a failure: another session's fetch of the same clone at the same moment
    takes the ref's lock, and one retry after it has what this one wanted."""
    for wait in (1, 0):
        if git(root, "fetch", "-q", "origin", *refspec, timeout=FETCH_TIMEOUT_S) is not None:
            return True
        time.sleep(wait)
    return False


def refresh(root: Path | None, memory: Path | None) -> list[str]:
    """Fetch what `collect` reads; what could not be fetched."""
    failed = []
    if memory and memory == memory_inbox.bundled_memory():  # no clone, so nothing to fetch it with
        failed.append(f"shared memory (here it is {memory_inbox.bundled_note()})")
        memory = None
    branch = memory_inbox.default_branch(memory.parent) if memory else ""
    if memory and not fetch(memory.parent, f"+refs/heads/{branch}:refs/remotes/origin/{branch}"):
        failed.append(f"shared memory in {memory.parent}")
    if root and in_repo(root) is not None and not fetch(root):
        failed.append(f"docs/decisions of {root}")
    return failed


def about(topic: str, roots: list[Path], memory: Path | None) -> int:
    if memory is None and not roots:
        print(
            "no journal: no memory store, no checkout of the config repo, no docs/decisions here",
            file=sys.stderr,
        )
        return 3
    failed = refresh(None, memory) + [f"docs/decisions of {r}" for r in roots if not fetch(r)]
    found = records(roots, memory, fetched=not any(f.startswith("shared memory") for f in failed))
    near = nearest(topic, found, NEAREST)
    if near:
        print(f'Recorded decisions nearest to "{topic}", by words, best first:')
        print("\n".join(listed(near)))
        print("Open the ones that bear on it, and look for a later one that changes it.")
    else:
        print(f'no recorded decision shares a word with "{topic}"')
    read = collections.Counter(re.sub(r"/(?:docs/decisions/)?[^/]*$", "", r.place) for r in found)
    print(
        f"Read {len(found)} decisions: {', '.join(f'{place} ({n})' for place, n in sorted(read.items()))}. "
        "Nothing that bears on it: ask again in other words, in English and in Russian, before treating it as new."
    )
    return complain(failed)


def complain(failed: list[str]) -> int:
    """Say what could not be fetched or read; the exit code that goes with it."""
    if failed:
        print(
            f"could not fetch: {'; '.join(failed)}. Later decisions may be missing.",
            file=sys.stderr,
        )
    if UNREAD:
        print(f"could not read: {'; '.join(UNREAD)}. Decisions may be missing.", file=sys.stderr)
    return 1 if failed or UNREAD else 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="journal_news.py")
    parser.add_argument("--repo-dir", type=Path, default=Path("."))
    parser.add_argument("--seen", type=Path)
    parser.add_argument("--about", metavar="TOPIC")
    args = parser.parse_args(argv)
    root = work_tree(args.repo_dir)
    memory = shared_memory()
    if args.about is not None:
        return about(args.about, own_roots(args.repo_dir), memory)
    if memory is None and (root is None or in_repo(root) is None):
        print(
            "no journal: no memory store, no checkout of the config repo, no docs/decisions here",
            file=sys.stderr,
        )
        return 3
    failed = refresh(root, memory)
    fetched = not any(
        f.startswith("shared memory") for f in failed
    )  # else origin's copy is old or absent
    own, everywhere, where = collect(root, memory, fetched)
    old: set[str] | None = None
    if args.seen and args.seen.is_file():
        old = set(args.seen.read_text(encoding="utf-8").splitlines())
    if old is None:
        print(
            render(own, everywhere, where, "Newest decisions", memory, fetched)
            or "no decisions recorded yet"
        )
    else:
        new = [ln for ln in [*everywhere, *own] if ln not in old]
        if new:
            print(f"{len(new)} decision(s) recorded since the last look, oldest first:")
            print("\n".join(new))
        elif not failed and not UNREAD:
            print("no decisions recorded since the last look")
    if args.seen and not UNREAD:
        args.seen.parent.mkdir(parents=True, exist_ok=True)
        args.seen.write_text("\n".join([*everywhere, *own]) + "\n", encoding="utf-8")
    if memory and not UNREAD and memory_inbox.config_repo() is None:
        print(
            "no config repo is named in ~/.claude/operator.json, so decisions that bind every project are "
            "not shown",
            file=sys.stderr,
        )
    return complain(failed)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
