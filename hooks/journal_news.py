#!/usr/bin/env python3
"""The newest decisions of a project, for a session that did not take them.

A session that is only pointed at the decision journals learns of a decision taken elsewhere when
the user repeats it. This module turns the journals into a few lines a session is shown unasked, and
into a command that says what was decided since.

Where the journals are:

- `memory/<owner>/<repo>/decisions.md` in the shared memory: the device's store
  (`~/.claude/memory-store`), else, in a cloud session, its checkout of the config repo (the one
  operator.json names, scripts/operator_conf.py).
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

fetches first, then prints. Without FILE, or before FILE exists, the newest decisions; with it, only
those FILE does not hold. FILE is then rewritten, so the next call prints what came after this one.
Exit 0: printed. 1: the fetch failed, so what is printed may be old, and "nothing new" is not
claimed; FILE still takes what was printed. 3: no journal can be reached from this session.

Stdlib only.
"""

from __future__ import annotations

import argparse
import io
import os
import re
import subprocess
import sys
import tarfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # for memory_inbox, also under python -P
import memory_inbox  # noqa: E402

CAP = 2_000  # bytes of one notice
CUT = 220  # characters of one decision's line
SCOPE_ALL_SHARE = 1_000  # bytes of the notice the every-project decisions may take
SCOPE_ALL_CUTS = (CUT, 160, 120, 90, 60)  # they are cut shorter before one is left out
GIT_TIMEOUT_S = 3  # local calls: the hooks that call `notice` have 15 s for all of their work
FETCH_TIMEOUT_S = 30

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
ANSWER = re.compile(r"^## (?:Ответ|Answer)\s*\n+([^\n#].*)$", re.MULTILINE)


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
    """The `memory/` this session reads: the store, else a cloud session's checkout of the config repo.
    A device without a store keeps reading nothing from a checkout, which may be months old there."""
    store = memory_inbox.store_memory()
    if store.is_dir():
        return store
    checkout = memory_inbox.find_checkout() if memory_inbox.remote() else None
    return checkout / "memory" if checkout else None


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


def decisions(text: str) -> list[str]:
    """The journal's decision lines, oldest first, without those a later line reversed."""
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
    return [
        line
        for date, answer, line in found
        if not any(d == date and clause and answer.startswith(clause) for d, clause in reversed_)
    ]


def headline(line: str, cut: int = CUT) -> str:
    """`- <date> — <answer>`: the entry up to its first field, cut."""
    text = FIELD.split(line, maxsplit=1)[0]
    return text if len(text) <= cut else text[: cut - 1].rstrip() + "…"


def _decision_files(root: Path) -> dict[str, str] | None:
    """name → text of the files in `docs/decisions/` on the default branch as last fetched (a work
    tree may be old), else in the work tree. None when there is no such directory."""
    ref = default_ref(root)
    if ref:
        try:  # one call for every file
            r = subprocess.run(
                ["git", "-C", str(root), "archive", "--format=tar", ref, "docs/decisions"],
                capture_output=True,
                timeout=GIT_TIMEOUT_S,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None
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
    there: no such directory, or one with nothing in either form (an ADR folder, say)."""
    files = _decision_files(root)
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
    blocks: list[str] = []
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
    branch = memory_inbox.default_branch(memory.parent) if memory else ""
    if memory and not fetch(memory.parent, f"+refs/heads/{branch}:refs/remotes/origin/{branch}"):
        failed.append(f"shared memory in {memory.parent}")
    if root and in_repo(root) is not None and not fetch(root):
        failed.append(f"docs/decisions of {root}")
    return failed


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="journal_news.py")
    parser.add_argument("--repo-dir", type=Path, default=Path("."))
    parser.add_argument("--seen", type=Path)
    args = parser.parse_args(argv)
    root = work_tree(args.repo_dir)
    memory = shared_memory()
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
        elif not failed:
            print("no decisions recorded since the last look")
    if args.seen:
        args.seen.parent.mkdir(parents=True, exist_ok=True)
        args.seen.write_text("\n".join([*everywhere, *own]) + "\n", encoding="utf-8")
    if memory and memory_inbox.config_repo() is None:
        print(
            "no config repo is named in ~/.claude/operator.json, so decisions that bind every project are "
            "not shown",
            file=sys.stderr,
        )
    if failed:
        print(
            f"could not fetch: {'; '.join(failed)}. Later decisions may be missing.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
