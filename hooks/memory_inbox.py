#!/usr/bin/env python3
"""Shared memory from cloud sessions: an inbox that CI folds into the default branch.

On a device, the append-only journals of the memory store (`decisions.md`, `gaps.md`, the hook
logs) are written in `~/.claude/memory-store` and pushed to the config repo's default branch by the
`memory-sync` Stop hook. The config repo is the one operator.json names (scripts/operator_conf.py);
with none named there is no cloud inbox. A cloud session has no store and may not push to a default
branch, so without this its lines never reach that source of truth.

The cloud path keeps one source of truth, the default branch's `memory/`, and never pushes to it
itself:

1. A cloud session with a checkout of the config repo (its own project, or the repo attached
   beside another) appends `<target> <entry>` lines to `memory/inbox/<session id>.md` in that
   checkout, through `append` below, and commits and pushes the file on its own branch.
2. The config repo's `memory-inbox` workflow (`.github/workflows/memory-inbox.yml`, that repo's own,
   not a part of this plugin) runs `fold` after every push that touches `memory/inbox/`, on any
   branch. `fold` appends each entry the default branch's `<target>` does not hold yet (nor its
   `-archive` half), and the workflow commits it there. A branch's inbox stays on the branch; when
   that branch merges, the next fold finds the entries already folded and deletes the file from the
   default branch. An entry is folded once, whenever its branch first pushed it. Without the
   workflow, `fold` is run by hand in the config repo once the branch has merged.

A target is a path under `memory/` that `.gitattributes` merges by union: those are the files
two devices append to at once, so a fold can never conflict with a device's sync, and its next
pull takes the folded lines. An entry is one line starting `- `. A `decisions*` entry passes
`journal-entry-guard`'s counter check, a `gaps.md` entry the gap ledger's `check_entry`; the
same checks run at `append` (so the session sees the refusal) and at `fold` (so a hand-written
inbox line cannot skip them).

    python memory_inbox.py where                 # where an append would go, and why
    python memory_inbox.py append <target>       # entries on stdin, one per line
    python memory_inbox.py fold [--root DIR] [--ref REF ...]   # in the config repo

`append` exit codes: 0 written, 2 refused (stderr says why), 3 nowhere to write: no store and no
checkout of the config repo. On a device with a store, `append` writes the store's file directly, so
the same command works everywhere; a device's own writers (heredocs, hooks) do not need it.

Stdlib only. `destination` and `append_line` are what the hooks import.
"""

from __future__ import annotations

import argparse
import fnmatch
import functools
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

INBOX = "memory/inbox"
WORKFLOW = ".github/workflows/memory-inbox.yml"
MAX_ENTRY = 2_000
ROOT = Path(__file__).resolve().parent.parent
NAME = re.compile(r"[A-Za-z0-9._-]{1,120}")
ORIGIN = re.compile(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/*$")


class Refused(Exception):
    pass


# ---- where ---------------------------------------------------------------------------------


def remote() -> bool:
    return os.environ.get("CLAUDE_CODE_REMOTE") == "true"


def store_memory() -> Path:
    env = os.environ.get("JARVIS_MEMORY_STORE")
    store = Path(env).expanduser() if env else Path.home() / ".claude" / "memory-store"
    return store / "memory"


def origin_repo(path: Path) -> str | None:
    """`owner/repo` of a git work tree's origin, lowercase; None when it is not one."""
    try:
        url = subprocess.run(
            ["git", "-C", str(path), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = ORIGIN.search(url)
    return match.group(1).lower() if match else None


def _config_repo() -> str | None:
    return _load(ROOT / "scripts" / "operator_conf.py", "operator_conf").config_repo()


def config_repo() -> str | None:
    """`owner/repo` of the config repo, lowercase; None when operator.json names none or cannot be
    read (`config_error` says which)."""
    try:
        return (_config_repo() or "").lower() or None
    except Exception:  # a hook that asks must not die of a broken config
        return None


def config_error() -> str | None:
    """Why operator.json cannot be read; None when it can, or when there is none."""
    try:
        _config_repo()
    except Exception as e:
        return str(e)
    return None


def nowhere() -> str:
    """Why this session has nowhere to write."""
    try:
        repo = _config_repo()
    except Exception as e:
        return f"no memory store, and the config repo cannot be read: {e}"
    if repo is None:
        return "no memory store, and ~/.claude/operator.json names no config repo"
    return f"no memory store and no checkout of {repo} in this session"


@functools.lru_cache(maxsize=None)
def default_branch(clone: Path) -> str:
    """The default branch of a clone's origin, read from the clone alone: origin/HEAD, else (a cloud
    session's clone may lack it) `master` or `main`, whichever it has, else the branch a device's
    store is on."""

    def out(*args: str) -> str:
        try:
            r = subprocess.run(
                ["git", "-C", str(clone), *args], capture_output=True, text=True, timeout=5
            )
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return r.stdout.strip() if r.returncode == 0 else ""

    head = out("symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    if head.startswith("origin/"):
        return head.removeprefix("origin/")
    for where in ("refs/remotes/origin", "refs/heads"):
        for name in ("master", "main"):
            if out("rev-parse", "-q", "--verify", f"{where}/{name}"):
                return name
    return (not remote() and out("symbolic-ref", "-q", "--short", "HEAD")) or "master"


def is_checkout(path: Path, repo: str) -> bool:
    return (
        (path / "memory").is_dir()
        and (path / ".gitattributes").is_file()
        and origin_repo(path) == repo
    )


def find_checkout() -> Path | None:
    """A work tree of the config repo in this session: $<NAME>_CHECKOUT (NAME is the repo's name in
    capitals, `_` for every other character: MY_CONFIG_CHECKOUT for octo-org/my-config), the project,
    the working directory, a repo inside either (a session may start in the folder that holds the
    clones) or beside it (a cloud session clones each attached repo beside the others), or a folder
    in $HOME. None too when no config repo is named."""
    repo = config_repo()
    if repo is None:
        return None
    seen: list[Path] = []
    env = os.environ.get(re.sub(r"[^A-Z0-9]", "_", repo.split("/")[1].upper()) + "_CHECKOUT")
    first = [Path(env).expanduser()] if env else []
    project = os.environ.get("CLAUDE_PROJECT_DIR")
    near = [Path(p) for p in (project, os.getcwd()) if p]
    for path in first + near:
        if path not in seen:
            seen.append(path)
    for base in near + [p.parent for p in near] + [Path.home()]:
        try:
            children = sorted(c for c in base.iterdir() if c.is_dir())
        except OSError:
            continue
        seen += [c for c in children if c not in seen]
    for path in seen:
        if is_checkout(path, repo):
            return path.resolve()
    return None


def bundled_memory() -> Path | None:
    """The `memory/` this plugin ships, for a cloud session with neither the store nor a checkout:
    read only, and as old as the plugin's release. None on a device, and in a plugin without one."""
    if not remote() or store_memory().is_dir() or find_checkout() is not None:
        return None
    memory = ROOT / "memory"
    return memory if any(memory.glob("*/*/MEMORY.md")) else None


def bundled_note() -> str:
    """What to call that copy, so nobody takes it for the live one."""
    try:
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        version = f"plugin version {manifest['version']}"
    except (OSError, ValueError, KeyError, TypeError):
        version = "the plugin, version unread"
    return f"a read-only copy shipped with {version}; newer notes may exist"


def destination(session: str) -> tuple[str, Path] | None:
    """("store", <store>/memory) on a device with the memory store; ("inbox", <inbox file>) in a
    cloud session with a checkout of the config repo; None otherwise (a device without the store
    writes nothing)."""
    memory = store_memory()
    if memory.is_dir():
        return "store", memory
    if not remote():
        return None
    checkout = find_checkout()
    if checkout is None:
        return None
    return "inbox", checkout / INBOX / f"{safe_name(session)}.md"


def safe_name(session: str) -> str:
    session = session or os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    name = re.sub(r"[^A-Za-z0-9._-]", "-", session)[:120].strip(".-")
    return name or "session"


# ---- what --------------------------------------------------------------------------------


def union_patterns(root: Path) -> list[str]:
    """The `memory/` paths `.gitattributes` merges by union: the append-only journals."""
    try:
        text = (root / ".gitattributes").read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("memory/") and "merge=union" in parts[1:]:
            out.append(parts[0])
    return out


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check(target: str, entry: str, root: Path = ROOT) -> str | None:
    """Why `entry` may not go to `target`, or None. `root` holds the `.gitattributes` that names
    the journals (the store, the checkout, or the clone `fold` runs in); the checks' code is this plugin's."""
    if (
        target.startswith("/")
        or "\\" in target
        or ".." in target.split("/")
        or target.startswith("inbox/")
    ):
        return f"target `{target}`: not a plain path under memory/"
    if Path(target).stem.endswith("-archive"):
        return f"target `{target}`: write the live journal, not its archive"
    if not any(fnmatch.fnmatchcase(f"memory/{target}", p) for p in union_patterns(root)):
        return (
            f"target `{target}`: not an append-only journal (a `merge=union` path in "
            ".gitattributes); topic files and MEMORY.md are not written from the cloud"
        )
    if "\n" in entry or "\r" in entry or not entry.startswith("- "):
        return "entry: one line starting `- `"
    if len(entry.encode("utf-8")) > MAX_ENTRY:
        return f"entry: over {MAX_ENTRY} bytes"
    name = Path(target).name
    if name.startswith("decisions"):
        guard = _load(ROOT / "hooks" / "journal-entry-guard.py", "journal_entry_guard")
        if guard._bad([entry]):
            return "entry: its `counter:` lacks the source and timing (journal-entry-guard)"
    if name == "gaps.md" and Path(target).parent == Path("."):
        gaps = _load(ROOT / "skills" / "retro" / "gaps.py", "gap_ledger")
        reason = gaps.check_entry(entry)
        if reason:
            return f"entry: {reason} (gap ledger format)"
    return None


# ---- append ------------------------------------------------------------------------------


def _write(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.writelines(line + "\n" for line in lines)


def append(target: str, entries: list[str], session: str) -> tuple[str, Path]:
    """Write `entries` for `target`; (kind, path written). Refused for a bad entry, before any
    write; LookupError when there is nowhere to write."""
    entries = [e.rstrip() for e in entries if e.strip()]
    if not entries:
        raise Refused("no entries on stdin")
    where = destination(session)
    if where is None:
        raise LookupError(nowhere())
    kind, path = where
    attrs = path.parent if kind == "store" else path.parents[2]
    for entry in entries:
        reason = check(target, entry, attrs if (attrs / ".gitattributes").is_file() else ROOT)
        if reason:
            raise Refused(f"{reason}: {entry[:120]}")
    if kind == "store":
        path = path / target
        _write(path, entries)
    else:
        _write(path, [f"{target} {e}" for e in entries])
    return kind, path


def append_line(target: str, entry: str, session: str) -> None:
    """A hook's append: the store, else the cloud inbox, else nothing. Never raises."""
    try:
        append(target, [entry], session)
    except Exception:
        pass


# ---- fold --------------------------------------------------------------------------------


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def ref_inbox(root: Path, ref: str) -> dict[str, str]:
    names = git(root, "ls-tree", "--name-only", f"{ref}:{INBOX}") if _has(root, ref) else ""
    return {n: git(root, "show", f"{ref}:{INBOX}/{n}") for n in names.split() if n.endswith(".md")}


def _has(root: Path, ref: str) -> bool:
    return (
        subprocess.run(
            ["git", "-C", str(root), "cat-file", "-e", f"{ref}:{INBOX}"], capture_output=True
        ).returncode
        == 0
    )


def held(path: Path) -> set[str]:
    """Lines already in `path` or its `-archive` half."""
    lines: set[str] = set()
    for p in (path, path.with_name(f"{path.stem}-archive{path.suffix}")):
        try:
            lines |= {line.rstrip() for line in p.read_text(encoding="utf-8").splitlines()}
        except (OSError, UnicodeDecodeError):
            pass
    return lines


def fold(root: Path, refs: list[str]) -> tuple[int, list[str]]:
    """Fold the inbox under `root` (then delete it) and each ref's inbox into the targets under
    `root/memory`. (entries appended, refusals). A file holding a refused line keeps that line
    alone, so the next run shows it again."""
    sources: list[tuple[str, str, Path | None]] = []
    inbox = root / INBOX
    if inbox.is_dir():
        for p in sorted(inbox.glob("*.md")):
            sources.append((p.name, p.read_text(encoding="utf-8"), p))
    for ref in refs:
        sources += [(n, t, None) for n, t in sorted(ref_inbox(root, ref).items())]
    added, refused = 0, []
    for name, text, local in sources:
        kept = []
        if not NAME.fullmatch(name):
            refused.append(f"{name}: not a plain file name")
            continue
        for raw in text.splitlines():
            line = raw.rstrip()
            if not line.strip() or line.startswith("#"):
                continue
            target, _, entry = line.partition(" ")
            reason = check(target, entry, root)
            if reason:
                refused.append(f"{name}: {reason}: {entry[:120]}")
                kept.append(line)
                continue
            path = root / "memory" / target
            if entry in held(path):
                continue
            _write(path, [entry])
            added += 1
        if local is not None:
            if kept:
                local.write_text("".join(k + "\n" for k in kept), encoding="utf-8", newline="\n")
            else:
                local.unlink()
    return added, refused


# ---- cli ---------------------------------------------------------------------------------


def nearest_decisions(entries: list[str]) -> str:
    """The recorded decisions nearest to the first entry, as journal-entry-guard shows them on a
    device: its Bash check does not see an entry that reaches this script on stdin."""
    guard = _load(ROOT / "hooks" / "journal-entry-guard.py", "journal_entry_guard")
    return guard.nearest_decisions(entries)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="memory_inbox.py")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("where")
    a = sub.add_parser("append")
    a.add_argument("target")
    f = sub.add_parser("fold")
    f.add_argument("--root", default=".")
    f.add_argument("--ref", action="append", default=[])
    args = parser.parse_args(argv)
    session = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if args.cmd == "where":
        where = destination(session)
        if where is None:
            print(
                f"nowhere: {nowhere()}"
                + ("" if remote() else " (outside a cloud session the inbox is not used)")
            )
            if bundled := bundled_memory():
                print(f"to read only: {bundled.as_posix()} ({bundled_note()})")
            return 3
        print(f"{where[0]}\t{where[1]}")
        return 0
    if args.cmd == "append":
        entries = sys.stdin.read().splitlines()
        near = nearest_decisions(entries) if Path(args.target).name == "decisions.md" else ""
        try:
            kind, path = append(args.target, entries, session)
        except Refused as e:
            print(f"refused: {e}", file=sys.stderr)
            return 2
        except LookupError as e:
            print(f"nowhere: {e}. Put the lines in the PR or issue body.", file=sys.stderr)
            return 3
        if kind == "store":
            print(f"appended to {path}; memory-sync pushes it at Stop")
        else:
            checkout = path.parents[2]
            into = f"folds it into {default_branch(checkout)}'s memory/{args.target}"
            how = (
                f"the memory-inbox workflow {into}"
                if (checkout / WORKFLOW).is_file()
                else f"that repo has no memory-inbox workflow, so once the branch has merged `memory_inbox.py fold` {into}"
            )
            print(
                f"queued in {path}; commit `{path.relative_to(checkout).as_posix()}` in that checkout and "
                f"push its branch: {how}"
            )
        if near:
            print(near)
        return 0
    added, refused = fold(Path(args.root).resolve(), args.ref)
    print(f"folded {added} entr{'y' if added == 1 else 'ies'}")
    for r in refused:
        print(f"refused: {r}", file=sys.stderr)
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
