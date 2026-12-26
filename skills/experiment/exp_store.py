"""Where a run's channels are stored, and the size budget they are held to.

Part of the shared experiment layer. The settings are the `[storage]` table of
the repo's `experiments/exp.toml` (`exp_record.Storage`; an example with one store:
`placement/parser-bench.toml.example`); the record shapes this module writes are listed in
`exp_record.py`.

The harness writes its channels into the run folder while the run goes. When the run ends,
`place_channels` takes each one in turn:

1. Budget (D18): a channel larger than its class's budget is down-sampled when the repo names a
   method for it, else refused: deleted, with its size and hash kept in the record.
2. Placement (D5): the channel stays in the run folder, or moves to a store, by its name
   (`route`) or its size (`heavy_bytes` → `raw_store`). A store's folder is written once per run,
   under the run id: `<store root>/<run id>/channels/<file>`, never overwritten.
3. Verification (D6): before moving, the store must be the intended one: its root resolves, exists,
   and holds the marker `.exp-store` naming the store's id. A mount point left empty by an
   unmounted share, or a folder a sync client has not filled yet, has no marker. A store that fails is
   not written to; the channel goes to the run folder's `unplaced/`, which ignores itself in git,
   and the wrapper says so (D4: a launch path is never blocked).

`verify_channel` re-checks a stored channel's reachability and hash when a prior run is looked up
(`exp lookup`), not on a schedule (D6).
"""

from __future__ import annotations

import math
import os
import re
import shutil
import socket
import subprocess
from pathlib import Path

import exp_record as rec

MARKER = ".exp-store"
UNPLACED_DIR = "unplaced"
VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def resolve_root(store: rec.Store) -> tuple[Path | None, str]:
    """The store's root on this device, or None and why not."""
    unset = [name for name in VARIABLE.findall(store.root) if not os.environ.get(name)]
    if unset:
        return None, f"{', '.join('${' + n + '}' for n in unset)} is not set on this device"
    return Path(VARIABLE.sub(lambda m: os.environ[m.group(1)], store.root)).expanduser(), ""


def verify_store(store: rec.Store) -> tuple[Path | None, str]:
    """The store's root when it is the intended store, mounted and synced; else None and why (D6).

    The reason goes into the record (`unplaced.reason`), which is in git where the repo keeps its
    summaries there, so it names the root as the settings write it (`${OneDrive}/...`): resolved, it
    holds the user's home folder."""
    root, why = resolve_root(store)
    if root is None:
        return None, why
    if not root.is_dir():
        return None, f"{store.root} does not exist (not mounted?)"
    marker = root / MARKER
    try:
        found = marker.read_text(encoding="utf-8").strip()
    except OSError:
        return (
            None,
            f"{store.root} has no {MARKER} marker (not mounted, not synced, or not this store)",
        )
    if found != store.id:
        return None, f"{store.root}/{MARKER} names store {found!r}, not {store.id!r}"
    return root, ""


def check_summary_placement(settings: rec.Settings) -> None:
    """With summary_in_git off, the run and index folders must be git-ignored: refuse before any write."""
    for folder in (settings.runs_dir, settings.index_dir):
        require_ignored(settings, folder / "probe", folder)


def require_ignored(settings: rec.Settings, path: Path, named: Path | None = None) -> None:
    """With summary_in_git off, refuse to write `path` unless git ignores it. Every command that writes
    a file of its own into the checkout asks this first: the run, the key registry, an approval."""
    if settings.storage.summary_in_git:
        return
    try:
        path.resolve().relative_to(settings.root.resolve())
    except ValueError:
        return  # outside the checkout: git cannot track it
    probe = rec.rel(path, settings.root)
    done = subprocess.run(
        ["git", "check-ignore", "-q", probe], cwd=settings.root, capture_output=True
    )
    if done.returncode != 0:
        raise rec.ExpError(
            f"{rec.SETTINGS_FILE} keeps experiments out of git (summary_in_git = false), but "
            f"{rec.rel(named or path, settings.root)} is not git-ignored: nothing written"
        )


def warn_unavailable_stores(settings: rec.Settings) -> None:
    """At run start: name each store that would not take a channel now. The run goes ahead (D4)."""
    for name in settings.storage.used_stores():
        store = settings.storage.stores[name]
        root, why = verify_store(store)
        if root is None:
            here = resolve_root(store)[0]
            at = (
                f" (here: {here})" if here else ""
            )  # for the person at this device, never for the record
            rec.stderr_print(
                f"exp run: warning: store {name} is unavailable: {why}{at}. Channels routed to it will "
                f"be kept out of git in the run folder's {UNPLACED_DIR}/ unless it is back when the run ends"
            )


def sampled_lines(path: Path, every: int):
    """The first line (the header), then rows 0, k, 2k, ... of the rest."""
    with path.open("rb") as source:
        yield source.readline()
        for i, line in enumerate(source):
            if i % every == 0:
                yield line


def downsample_lines(path: Path, limit: int) -> int | None:
    """Keep the first line and every k-th line after it, for the smallest k from size/limit up that
    fits; None when not even the first line and one row fit. Sizes are counted before one write."""
    with path.open("rb") as handle:
        least = len(handle.readline()) + len(handle.readline())
        rows = 1 + sum(1 for _ in handle)
    if least > limit:
        return None  # also covers a file of one row or none: it is `least` bytes, over the limit
    size = path.stat().st_size
    # rows >= 2 here, and k = rows keeps only the header and row 0, which fit: the loop always returns.
    for every in range(min(max(2, math.ceil(size / limit)), rows), rows + 1):
        if sum(len(line) for line in sampled_lines(path, every)) <= limit:
            tmp = path.with_name(path.name + ".part")
            with tmp.open("wb") as sink:
                sink.writelines(sampled_lines(path, every))
            os.replace(tmp, path)
            return every
    return None


def apply_budget(item: Path, channel: str, cls: str, storage: rec.Storage) -> dict | None:
    """The budget note when the channel is over its class's budget (the file is then down-sampled
    in place, or deleted when refused); None when it is within it."""
    limit = storage.budget.get(cls)
    size = item.stat().st_size
    if limit is None or size <= limit:
        return None
    note = {
        "class": cls,
        "limit": limit,
        "original_bytes": size,
        "original_sha256": rec.sha256_file(item),
    }
    method = storage.downsample.get(channel)
    every = downsample_lines(item, limit) if method == "lines" else None
    if every is None:
        item.unlink()
        return {**note, "action": "refused"}
    return {**note, "action": "downsampled", "method": method, "every": every}


def unplace(item: Path, run_dir: Path, store: str, reason: str) -> dict:
    """Keep a channel its store would not take in `unplaced/`, which git ignores (D6, D4)."""
    folder = run_dir / UNPLACED_DIR
    folder.mkdir(exist_ok=True)
    (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    target = folder / item.name
    os.replace(item, target)
    rec.stderr_print(
        f"exp run: channel {item.name} was not written to store {store}: {reason}. "
        f"Kept out of git in {UNPLACED_DIR}/{item.name} on {socket.gethostname()}"
    )
    return {
        "path": f"{UNPLACED_DIR}/{item.name}",
        "bytes": target.stat().st_size,
        "sha256": rec.sha256_file(target),
        "unplaced": {"store": store, "reason": reason, "host": socket.gethostname()},
    }


def to_store(item: Path, run_id: str, store: rec.Store, run_dir: Path) -> dict:
    """Move a channel into the store under the run id, written once and hash-checked after the copy."""
    root, why = verify_store(store)
    if root is None:
        return unplace(item, run_dir, store.name, why)
    address = f"{run_id}/{rec.CHANNELS_DIR}/{item.name}"
    target = root / address
    if target.exists():
        return unplace(
            item,
            run_dir,
            store.name,
            f"{address} already exists in the store; runs are written once",
        )
    digest = rec.sha256_file(item)
    tmp = target.with_name(target.name + ".part")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(item, tmp)
        if rec.sha256_file(tmp) != digest:
            raise OSError("the copy's hash differs from the channel's")
        os.replace(tmp, target)
    except OSError as exc:
        rec.stderr_print(
            f"exp run: store {store.name}: {exc}"
        )  # the paths, for the person at this device
        try:
            tmp.unlink(missing_ok=True)
        except OSError as left:
            rec.stderr_print(
                f"exp run: warning: a partial copy may be left in store {store.name}: {left}"
            )
        return unplace(item, run_dir, store.name, f"write failed: {rec.error_text(exc)}")
    size = item.stat().st_size
    item.unlink()
    return {
        "store": store.name,
        "address": address,
        "bytes": size,
        "sha256": digest,
        "backup": store.backup,
    }


def place_one(
    item: Path, name: str, run_id: str, cls: str, settings: rec.Settings, run_dir: Path
) -> dict:
    """Budget, route and record one channel file."""
    storage = settings.storage
    if item.name.endswith(rec.EMPTY_SUFFIX):
        return {"path": f"{rec.CHANNELS_DIR}/{item.name}", "events": 0}
    budget = apply_budget(item, name, cls, storage)
    if budget and budget["action"] == "refused":
        rec.stderr_print(
            f"exp run: channel {item.name} refused: {budget['original_bytes']} bytes, over the "
            f"{cls} budget of {budget['limit']}; its size and hash are kept in the record"
        )
        return {"refused": True, "budget": budget}
    target = storage.placement(name, item.stat().st_size)
    if target == rec.RUN_FOLDER:
        entry = {
            "path": f"{rec.CHANNELS_DIR}/{item.name}",
            "bytes": item.stat().st_size,
            "sha256": rec.sha256_file(item),
        }
    else:
        entry = to_store(item, run_id, storage.stores[target], run_dir)
    if budget:
        entry["budget"] = budget
    return entry


def place_channels(
    run_dir: Path, run_id: str, cls: str, settings: rec.Settings, before=None
) -> dict:
    """Budget, route and record every channel file in the run folder's `channels/`. A channel is
    keyed by its name (the file name up to the first dot), or by its file name when two files share
    that name. A filesystem error on one channel keeps it out of git and is recorded, so the run
    still ends with a finalised record (D4). `before(item, name)`, when given, may return the
    channel's entry instead of placing it (`exp_redact.py`)."""
    out: dict[str, dict] = {}
    base = run_dir / rec.CHANNELS_DIR
    if not base.is_dir():
        return out
    files = sorted(p for p in base.iterdir() if p.is_file())
    names = [p.name.split(".", 1)[0] for p in files]
    for item, name in zip(files, names, strict=True):
        key = name if names.count(name) == 1 else item.name
        try:
            entry = before(item, name) if before else None
            out[key] = (
                entry
                if entry is not None
                else place_one(item, name, run_id, cls, settings, run_dir)
            )
        except OSError as exc:
            rec.stderr_print(f"exp run: channel {item.name}: {exc}")
            reason = f"placement failed: {rec.error_text(exc)}"
            try:
                out[key] = unplace(item, run_dir, "-", reason)
            except OSError:
                rec.stderr_print(f"exp run: channel {item.name} could not be placed: {reason}")
                out[key] = {"path": f"{rec.CHANNELS_DIR}/{item.name}", "error": reason}
    return out


def verify_channel(entry: dict, run_dir: Path, settings: rec.Settings) -> tuple[str, str] | None:
    """(problem, detail) for a recorded channel that is unreachable or whose bytes changed; else None."""
    if "events" in entry or entry.get("refused"):
        return None
    if "error" in entry:
        return "unplaced", f"{entry['path']}: {entry['error']}"
    if "store" in entry:
        store = settings.storage.stores.get(entry["store"])
        if store is None:
            return "unreachable", f"store {entry['store']} is not in {rec.SETTINGS_FILE}"
        root, why = verify_store(store)
        if root is None:
            return "unreachable", f"store {store.name}: {why}"
        path, where = root / entry["address"], f"{store.name}:{entry['address']}"
    else:
        path, where = run_dir / entry["path"], entry["path"]
    if not path.is_file():
        unplaced = entry.get("unplaced")
        extra = f" (kept unplaced on {unplaced.get('host')})" if unplaced else ""
        return "unreachable", f"{where} is missing{extra}"
    found = rec.sha256_file(path)
    if found != entry["sha256"]:
        return "hash-mismatch", f"{where}: recorded {entry['sha256'][:12]}, found {found[:12]}"
    if entry.get("unplaced"):
        return "unplaced", f"{where}: never reached store {entry['unplaced']['store']}"
    return None
