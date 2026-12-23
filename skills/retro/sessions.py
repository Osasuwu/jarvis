"""List the device's sessions not yet read, grouped by repo, with each repo's report path.

Every transcript counts: a session's own (`main`) and its subagents' (`subagent`), in a repo or
not. A session is listed when one of its records carries a timestamp inside the window. The
window ends with `--end` (default yesterday, UTC) and starts after the device's read-up-to cursor,
`<projects-dir>/../retro-cursor` (one ISO-8601 timestamp: the newest record a run has read). It
sits beside the transcripts, outside the synced memory store, so each device reads its own. No
cursor yet → the 7 days ending with `--end`. `--days N` asks for a fixed window and ignores the
cursor. An unreadable cursor stops the listing (exit 2) rather than skip the weeks behind it.

Listing writes nothing. After the run has read what was listed, `--advance <timestamp>` with the
`cursor` line's timestamp moves the cursor there (never back), so a run that fails before that
reads the same records next time.

A session's repo is the `origin` of the nearest existing directory above its first `cwd`, so a
deleted worktree still resolves to its main checkout. The report goes into that repo's memory
directory (user-level CLAUDE.md § Memory): the store's `memory/<owner>/<repo>/` when the store
holds the project, else the machine-local `<projects-dir>/<project>/memory/`.

    python sessions.py [--end YYYY-MM-DD] [--days N] [--projects-dir DIR] [--store DIR]
    python sessions.py --advance <timestamp> [--projects-dir DIR]

Output, tab-separated:
    window <start> <stop>               start exclusive when it is the cursor
    project <owner>/<repo> <report path> <n> sessions
    session <transcript path> <first timestamp> <last timestamp> <bytes> <main|subagent>
    no-repo <n> sessions                followed by the session lines outside any repo
    cursor <newest timestamp listed, or -> <cursor path>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def git(cwd: Path, *args: str) -> str:
    r = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return r.stdout.strip() if r.returncode == 0 else ""


def owner_repo(url: str) -> tuple[str, str] | None:
    m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", url.strip())
    return (m.group(1), m.group(2)) if m else None


def project_key(checkout: str) -> str:
    """The directory Claude Code keeps a project's default memory under (setup_memory_sync.py)."""
    return re.sub(r"[^A-Za-z0-9]", "-", checkout)


def window(end: date, days: int) -> tuple[datetime, datetime]:
    """[start, stop) in UTC covering `days` whole days ending with `end`."""
    stop = datetime(end.year, end.month, end.day, tzinfo=timezone.utc) + timedelta(days=1)
    return stop - timedelta(days=days), stop


# Matched on the raw line: a full JSON parse of every record of every transcript took minutes.
CWD = re.compile(r'"cwd"\s*:\s*("(?:[^"\\]|\\.)*")')
STAMP = re.compile(r'"timestamp"\s*:\s*"([^"]+)"')


def scan(path: Path) -> tuple[str | None, list[datetime]]:
    """The first `cwd` of a transcript and every record timestamp it carries."""
    cwd, stamps = None, []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if cwd is None and (m := CWD.search(line)):
                cwd = json.loads(m.group(1))
            if m := STAMP.search(line):
                try:
                    stamps.append(datetime.fromisoformat(m.group(1).replace("Z", "+00:00")))
                except ValueError:
                    pass
    return cwd, stamps


class Resolver:
    """Repo and memory directory of a cwd, cached by the directory git runs in."""

    def __init__(self, store: Path, projects_dir: Path):
        self.store, self.projects_dir = store, projects_dir
        self.cache: dict[Path, tuple[str, Path] | None] = {}

    def __call__(self, cwd: str) -> tuple[str, Path] | None:
        here = Path(cwd)
        while not here.is_dir() and here.parent != here:
            here = here.parent
        if here not in self.cache:
            self.cache[here] = self._resolve(here)
        return self.cache[here]

    def _resolve(self, here: Path) -> tuple[str, Path] | None:
        found = owner_repo(git(here, "remote", "get-url", "origin"))
        if not found:
            return None
        key = f"{found[0]}/{found[1]}".lower()
        memory = self.store / "memory"
        if memory.is_dir():
            for owner in memory.iterdir():
                for repo in owner.iterdir() if owner.is_dir() else ():
                    if repo.is_dir() and f"{owner.name}/{repo.name}".lower() == key:
                        return key, repo
        common = git(here, "rev-parse", "--path-format=absolute", "--git-common-dir")
        checkout = str(Path(common).parent) if common else str(here)
        return key, self.projects_dir / project_key(checkout) / "memory"


def transcripts(projects_dir: Path) -> list[tuple[Path, str]]:
    """Every transcript of the device, marked `main` or `subagent`.

    A session's transcript is `<project>/<session>.jsonl`; its subagents' are
    `<project>/<session>/subagents/[workflows/<id>/]agent-*.jsonl`. A workflow's `journal.jsonl`
    is not a transcript.
    """
    found = [(p, "main") for p in projects_dir.glob("*/*.jsonl")]
    found += [(p, "subagent") for p in projects_dir.glob("*/*/subagents/**/agent-*.jsonl")]
    return sorted(found)


def collect(projects_dir: Path, start: datetime, stop: datetime, resolve) -> tuple[dict, list]:
    """{repo: (memory dir, [session])} for the window, and the sessions outside any repo.

    A session is (path, first, last, bytes, kind), its timestamps the ones inside the window.
    """
    groups: dict[str, tuple[Path, list]] = {}
    no_repo: list = []
    for path, kind in transcripts(projects_dir):
        # Records are appended, so a file last written before the window holds none inside it.
        if datetime.fromtimestamp(path.stat().st_mtime, timezone.utc) < start:
            continue
        cwd, stamps = scan(path)
        inside = [t for t in stamps if start <= t < stop]
        if not inside:
            continue
        session = (path, min(inside), max(inside), path.stat().st_size, kind)
        where = resolve(cwd) if cwd else None
        if where is None:
            no_repo.append(session)
            continue
        key, memory_dir = where
        groups.setdefault(key, (memory_dir, []))[1].append(session)
    return groups, no_repo


CURSOR_NAME = "retro-cursor"


def default_store() -> Path:
    env = os.environ.get("JARVIS_MEMORY_STORE")
    return Path(env).expanduser() if env else Path.home() / ".claude" / "memory-store"


def instant(text: str) -> datetime:
    """An ISO-8601 timestamp with a timezone; a naive one cannot be compared with the record stamps."""
    stamp = datetime.fromisoformat(text)
    if stamp.tzinfo is None:
        raise ValueError(f"{text!r} has no timezone")
    return stamp


def instant_arg(text: str) -> datetime:
    try:
        return instant(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from e


def read_cursor(path: Path) -> datetime | None:
    """The newest record timestamp an earlier run read, or None when there is no cursor yet."""
    if not path.is_file():
        return None
    return instant(path.read_text(encoding="utf-8").strip())


def advance(path: Path, stamp: datetime) -> None:
    """Move the cursor to `stamp`, never back: a re-run of an older listing must not re-open read weeks."""
    current = read_cursor(path)
    if current is None or stamp > current:
        path.write_text(stamp.isoformat() + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
    parser.add_argument("--end", type=date.fromisoformat, default=yesterday)
    parser.add_argument("--days", type=int, default=None)
    parser.add_argument("--projects-dir", type=Path, default=Path.home() / ".claude" / "projects")
    parser.add_argument("--store", type=Path, default=None)
    parser.add_argument(
        "--advance",
        type=instant_arg,
        default=None,
        help="ISO-8601 timestamp with a timezone, from the `cursor` line",
    )
    args = parser.parse_args(argv)
    # Beside the transcripts it indexes, outside the synced store: one cursor per device.
    cursor_path = args.projects_dir.parent / CURSOR_NAME
    if args.advance is not None:
        advance(cursor_path, args.advance)
        return 0
    try:
        cursor = None if args.days is not None else read_cursor(cursor_path)
    except ValueError as e:
        sys.stderr.write(f"unreadable cursor {cursor_path}: {e}\n")
        return 2
    start, stop = window(args.end, 7 if args.days is None else args.days)
    if cursor is not None:
        # Exclusive: a record at the cursor itself was read by the run that set it.
        start = cursor + timedelta(microseconds=1)
    resolve = Resolver(args.store or default_store(), args.projects_dir)
    groups, no_repo = collect(args.projects_dir, start, stop, resolve)
    out = sys.stdout
    out.write(f"window\t{(cursor or start).isoformat()}\t{stop.isoformat()}\n")

    def write_sessions(sessions: list) -> None:
        for path, first, last, size, kind in sorted(sessions, key=lambda s: s[1]):
            out.write(f"session\t{path}\t{first.isoformat()}\t{last.isoformat()}\t{size}\t{kind}\n")

    for key in sorted(groups):
        memory_dir, sessions = groups[key]
        report = memory_dir / "retro" / f"{args.end.isoformat()}.md"
        out.write(f"project\t{key}\t{report}\t{len(sessions)} sessions\n")
        write_sessions(sessions)
    out.write(f"no-repo\t{len(no_repo)} sessions\n")
    write_sessions(no_repo)
    listed = [s for _, sessions in groups.values() for s in sessions] + no_repo
    # A fixed window offers no cursor: advancing to its newest would skip the weeks before it.
    newest = None if args.days is not None else max((s[2] for s in listed), default=None)
    out.write(f"cursor\t{newest.isoformat() if newest else '-'}\t{cursor_path}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
