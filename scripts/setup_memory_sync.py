"""Point a project's Claude Code memory at the synced store.

Run once per device for each project whose memory should follow you across devices. Safe to
re-run: every step checks the current state first. `hooks/memory-sync.py` (SessionStart, Stop)
does the syncing; this script only sets the device up.

0. Every checkout's `.claude/settings.local.json` checked before anything is written: a tracked
   one (writing it would commit this device's path into the project) or one that is not valid
   JSON is refused. A UTF-8 BOM is accepted.
1. The store, `$JARVIS_MEMORY_STORE` when set, else `~/.claude/memory-store` (where the hook looks
   for it): a clone of the config repo, the one operator.json names (scripts/operator_conf.py),
   sparse to `memory/`, on its default branch. Cloned when absent, which needs one to be named; a
   public one is refused, since every Stop pushes your memory to it.
   The append-only journals need `merge=union` lines in its `.gitattributes`; the lines it lacks
   are printed, not written.
2. The project's key, `<owner>/<repo>` from its `origin` URL. A repo without `origin` is refused:
   the key must be the same on every device. GitHub names are case-insensitive, so the key is
   lowercase, unless the store already spells it another way, which is then kept (#70). A store
   holding two spellings of the key is refused.
3. `autoMemoryDirectory = <store>/memory/<owner>/<repo>` merged into `.claude/settings.local.json`
   of the main checkout and of every existing worktree (backed up first). A worktree reads its own
   copy, not the main checkout's.
4. `.claude/settings.local.json` kept untracked (`.git/info/exclude` unless already ignored).
5. `.worktreeinclude` lists `.claude/settings.local.json`, so a new worktree gets the copy. An
   untracked file is created or extended and excluded; a tracked one is left alone and the line
   to add is printed.
6. `--migrate`: the files of the old memory directory, `~/.claude/projects/<key>/memory/`, copied
   into the store directory. A file the store lacks is copied; an identical one is skipped; a
   different one is written beside it as `<name>.<host>.md` (`<name>.<host>-2.md`, … when that
   is taken by another differing copy) for a hand-merge. The old directory is never changed.
   `--from <dir>` migrates another old directory the same way: the memory a former checkout of
   the repo, at another path, left under its own key.

Usage: python setup_memory_sync.py [--repo <path>] [--migrate] [--from <dir>]... [--dry-run]
"""

from __future__ import annotations

import argparse
import filecmp
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # operator_conf, also under python -P
import operator_conf  # noqa: E402

# The journals two devices append to at once: a pattern for the store's .gitattributes, a path it covers.
UNION = (
    ("memory/**/decisions.md", "memory/owner/repo/decisions.md"),
    ("memory/**/decisions-archive.md", "memory/owner/repo/decisions-archive.md"),
    ("memory/gaps.md", "memory/gaps.md"),
    ("memory/exp-check/log.md", "memory/exp-check/log.md"),
)
LOCAL = ".claude/settings.local.json"
KEY = "autoMemoryDirectory"


class SetupError(Exception):
    pass


def git(cwd: Path, *args: str, check: bool = True) -> str:
    # errors="replace": a localized git writes its messages in the console codepage (cp1251, for
    # one); strict decoding killed the reader thread and left stderr None.
    r = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if check and r.returncode != 0:
        raise SetupError(f"git {' '.join(args)} failed in {cwd}: {r.stderr.strip()}")
    return r.stdout.strip() if r.returncode == 0 else ""


def owner_repo(url: str) -> tuple[str, str]:
    """`<owner>/<repo>` of an https, ssh:// or scp-form git URL."""
    m = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", url.strip())
    if not m:
        raise SetupError(f"cannot read <owner>/<repo> from origin URL {url!r}")
    return m.group(1), m.group(2)


def memory_key(store: Path, owner: str, name: str) -> tuple[str, str]:
    """The store's spelling of `<owner>/<repo>`: GitHub names are case-insensitive (#70), so a
    spelling already in the store, on disk or in its index, is reused; else the lowercase one.
    Two spellings is a split that already happened, and is refused."""
    want = (owner.lower(), name.lower())
    found: set[tuple[str, str]] = set()
    memory = store / "memory"
    if memory.is_dir():
        found |= {
            (o.name, r.name)
            for o in memory.iterdir()
            if o.is_dir()
            for r in o.iterdir()
            if r.is_dir() and (o.name.lower(), r.name.lower()) == want
        }
    if (store / ".git").is_dir():  # Windows shows one directory where the index holds two
        for path in git(store, "ls-files", "--", "memory").splitlines():
            parts = path.split("/")
            if len(parts) > 3 and (parts[1].lower(), parts[2].lower()) == want:
                found.add((parts[1], parts[2]))
    if len(found) > 1:
        spelled = ", ".join(f"memory/{o}/{r}" for o, r in sorted(found))
        raise SetupError(
            f"{store} holds one project under {len(found)} spellings ({spelled}): "
            "merge them into one, commit, push, and re-run"
        )
    return found.pop() if found else want


def project_key(checkout: Path) -> str:
    """The directory Claude Code keeps a project's default memory under, in ~/.claude/projects."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(checkout))


def backup(path: Path) -> None:
    if not path.exists():
        return
    stem = f"{path.name}.bak-{time.strftime('%Y%m%d-%H%M%S')}"
    target, n = path.with_name(stem), 0
    while target.exists():  # never overwrite an earlier backup from the same second
        n += 1
        target = path.with_name(f"{stem}-{n}")
    shutil.copy2(path, target)


def visibility(repo: str) -> str:
    """`private`, `internal` or `public` as GitHub says; empty when gh cannot tell."""
    try:
        r = subprocess.run(
            ["gh", "api", f"repos/{repo}", "--jq", ".visibility"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def store_url() -> str:
    """The config repo's clone URL."""
    try:
        repo = operator_conf.config_repo()
    except operator_conf.ConfError as e:
        raise SetupError(f"cannot read which repo holds the memory: {e}") from e
    if repo is None:
        raise SetupError(
            "no config repo is named, so there is nothing to clone the store from: copy the "
            "plugin's config/operator.example.json to ~/.claude/operator.json and name yours"
        )
    seen = visibility(repo)
    if seen == "public":
        raise SetupError(
            f"{repo} is public, and the store pushes your memory to it: name a private repo"
        )
    if not seen:
        print(
            f"  could not check that {repo} is private (gh api failed): the store pushes your memory to it"
        )
    return f"https://github.com/{repo}.git"


def remote_branch(cwd: Path, url: str) -> str:
    """The default branch of the repo at `url`."""
    m = re.search(
        r"^ref: refs/heads/(\S+)\s+HEAD$",
        git(cwd, "ls-remote", "--symref", url, "HEAD"),
        re.MULTILINE,
    )
    if not m:
        raise SetupError(f"{url} has no default branch yet: push a first commit to it, then re-run")
    return m.group(1)


def missing_unions(store: Path) -> list[str]:
    """The `.gitattributes` lines the store lacks for a safe concurrent append to the journals."""
    out = git(store, "check-attr", "merge", "--", *(path for _, path in UNION))
    have = {
        line.split(": merge: ")[0] for line in out.splitlines() if line.endswith(": merge: union")
    }
    return [f"{pattern} merge=union" for pattern, path in UNION if path not in have]


def ensure_store(store: Path, url: str | None, dry: bool) -> None:
    if (store / ".git").is_dir():
        print(f"  present, origin {git(store, 'remote', 'get-url', 'origin', check=False)}")
        return
    if store.exists() and any(store.iterdir()):
        raise SetupError(f"{store} exists and is not a git clone; move it away first")
    url = url or store_url()
    print(f"  cloning {url} (sparse: memory/)")
    if dry:
        return
    store.parent.mkdir(parents=True, exist_ok=True)
    branch = remote_branch(store.parent, url)
    git(store.parent, "clone", "-q", "--no-checkout", "--branch", branch, url, str(store))
    git(store, "sparse-checkout", "set", "memory")
    git(store, "checkout", "-q", branch)


def worktrees(main: Path) -> list[Path]:
    out = git(main, "worktree", "list", "--porcelain")
    paths = [
        Path(line[len("worktree ") :]) for line in out.splitlines() if line.startswith("worktree ")
    ]
    return [
        p for p in paths if p.is_dir()
    ]  # a pruned worktree is still listed until `git worktree prune`


def store_dir() -> Path:
    """The store the hook syncs (hooks/memory-sync.py `store_dir`)."""
    env = os.environ.get("JARVIS_MEMORY_STORE")
    return (Path(env).expanduser() if env else Path.home() / ".claude" / "memory-store").resolve()


def read_settings(checkout: Path) -> dict:
    """A checkout's local settings, refused when tracked or not valid JSON."""
    path = checkout / LOCAL
    if git(checkout, "ls-files", "--", LOCAL):
        raise SetupError(
            f"{path} is tracked: untrack it (git rm --cached) before pointing it at the store"
        )
    if not path.is_file():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise SetupError(f"{path} is not valid JSON: {e}") from e


def point_settings(checkout: Path, data: dict, value: str, dry: bool) -> None:
    path = checkout / LOCAL
    if data.get(KEY) == value:
        print(f"  {path}: already set")
        return
    print(f"  {path}: {KEY} = {value}")
    if dry:
        return
    backup(path)
    data[KEY] = value
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def exclude(main: Path, common: Path, pattern: str, dry: bool) -> None:
    if subprocess.run(["git", "check-ignore", "-q", pattern], cwd=main).returncode == 0:
        print(f"  {pattern}: already ignored")
        return
    path = common / "info" / "exclude"
    print(f"  {pattern}: added to {path}")
    if dry:
        return
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        text + ("" if text.endswith("\n") or not text else "\n") + pattern + "\n", encoding="utf-8"
    )


def ensure_worktreeinclude(main: Path, common: Path, dry: bool) -> None:
    path = main / ".worktreeinclude"
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    if LOCAL in lines:
        print(f"  {path}: already lists {LOCAL}")
        return
    if git(main, "ls-files", "--", ".worktreeinclude"):
        print(f"  {path} is tracked, so it is left alone: add the line {LOCAL} to it in the repo")
        return
    print(f"  {path}: lists {LOCAL}")
    if not dry:
        path.write_text("".join(f"{line}\n" for line in [*lines, LOCAL]), encoding="utf-8")
    exclude(main, common, ".worktreeinclude", dry)


def side_copy(dst: Path, src: Path, host: str) -> Path | None:
    """Where a differing `src` goes beside `dst`: `<stem>.<host>[-n]<suffix>`, never over another
    differing copy; None when one of them already holds `src`."""
    n = 1
    while True:
        side = dst.with_name(f"{dst.stem}.{host}{'' if n == 1 else f'-{n}'}{dst.suffix}")
        if not side.exists():
            return side
        if filecmp.cmp(src, side, shallow=False):
            return None
        n += 1


def migrate(old: Path, new: Path, dry: bool) -> None:
    if not old.is_dir():
        print(f"  no old memory at {old}")
        return
    host = socket.gethostname()
    for src in sorted(p for p in old.rglob("*") if p.is_file()):
        dst = new / src.relative_to(old)
        if not dst.exists():
            print(f"  copied {dst.name}")
        elif filecmp.cmp(src, dst, shallow=False):
            print(f"  {dst.name}: identical, skipped")
            continue
        else:
            side = side_copy(dst, src, host)
            if side is None:
                print(f"  {src.name}: already beside the store's, skipped")
                continue
            dst = side
            print(f"  {src.name} differs from the store's: written as {dst.name}, merge it by hand")
        if not dry:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=".", help="the project checkout (default: current dir)")
    parser.add_argument("--store-url", help=argparse.SUPPRESS)
    parser.add_argument("--migrate", action="store_true", help="copy the old memory into the store")
    parser.add_argument(
        "--from",
        dest="sources",
        action="append",
        type=Path,
        default=[],
        metavar="DIR",
        help="also migrate DIR, a memory directory a former "
        "checkout of this repo left under ~/.claude/projects (repeatable)",
    )
    parser.add_argument("--dry-run", action="store_true", help="print the changes, write nothing")
    args = parser.parse_args(argv)
    dry = args.dry_run
    store = store_dir()
    try:
        repo = Path(args.repo).resolve()
        common = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        main_checkout = common.parent
        url = git(repo, "remote", "get-url", "origin", check=False)
        if not url:
            raise SetupError(
                f"{repo} has no origin remote: the memory key is <owner>/<repo> of origin"
            )
        owner, name = owner_repo(url)
        checkouts = {checkout: read_settings(checkout) for checkout in worktrees(main_checkout)}

        print(f"1. store {store}")
        ensure_store(store, args.store_url, dry)
        lacking = missing_unions(store) if (store / ".git").is_dir() else []
        if lacking:
            print(
                "  .gitattributes: two devices' appends to the journals would conflict; add to it in the "
                f"config repo: {', '.join(lacking)}"
            )
        owner, name = memory_key(store, owner, name)
        memdir = store / "memory" / owner / name
        print(f"2. key {owner}/{name}")
        print(f"3. {KEY} -> {memdir.as_posix()}")
        if not dry:
            memdir.mkdir(parents=True, exist_ok=True)
        for checkout, data in checkouts.items():
            point_settings(checkout, data, memdir.as_posix(), dry)
        print(f"4. {LOCAL} untracked")
        exclude(main_checkout, common, LOCAL, dry)
        print("5. .worktreeinclude")
        ensure_worktreeinclude(main_checkout, common, dry)
        olds = (
            [Path.home() / ".claude" / "projects" / project_key(main_checkout) / "memory"]
            if args.migrate
            else []
        ) + args.sources
        for old in olds:
            print(f"6. migrate {old}")
            migrate(old, memdir, dry)
    except SetupError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(
        "Done. Start a new Claude Code session in the project: memory now syncs at start and stop."
        if not dry
        else "Dry run: nothing written."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
