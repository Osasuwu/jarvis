"""The experiment record: schema v1, per-repo settings, context capture and file I/O.

Part of the shared experiment layer. Custom, not MLflow: a probe found MLflow
covers neither the context capture nor per-channel placement.

One run is a folder `<runs_dir>/<run id>/` holding `record.json`, the criterion's copy and
`channels/` (and, once `exp analyze` has run, `analysis/` and maybe `unplaced/analysis/`), plus
one index file `<index_dir>/<run id>.json`. Both are written when the run
starts (status `in-flight`) and finalised when it ends. Every path stored in either is relative
(to the repo root, or to the run folder) and uses `/`, so a record reads the same on every device.
A path outside the repo that the person gave (an input, config or criterion file, a runs folder) is
written with `..` segments, and absolute only on another Windows drive (`portable_path`).
What the wrapper itself says about a failure holds no path (`error_text`).

The record's keys:

    schema_version  int, SCHEMA_VERSION when written
    run_id, question_key
    status          in-flight | finished | failed | aborted
    class           smoke | exploratory | confirmatory (current; a switch only goes to exploratory)
    class_switch    null | {from, to, at, reason}
    start           {at, class, criterion: null | {path, sha256, copy}, command, limits}; never rewritten;
                    limits: {started_by, wall_clock_seconds, uses, approval} (`exp_limits.py`);
                    timebox: {days, due}, absent on older records (`exp_closure.py`);
                    analysis_required: bool, true when the start class needs a stored analysis,
                    absent on older records (`exp_analysis.py`)
    context         {code_version: {commit, dirty, dirty_paths}, config: {argv, argv_portable, cwd, files},
                     inputs: [{path, sha256, bytes}], environment: {...}, model, material,
                     commit_reach: {default_ref, on_default, branch} (`exp_reach.py`)};
                    argv is the command as typed, so a replay runs what ran; argv_portable
                    (`portable_argv`) is the form two clones' commands compare in: the program by
                    its name or tracked path, in-repo paths repo-relative, an outside file by its
                    sha256. argv_portable is absent on records written before it: an optional key,
                    no field's shape changed, so SCHEMA_VERSION stays 1. `setup(context)` is the
                    part two runs of one setup share wherever they ran: commit and dirty flag, cwd,
                    argv_portable (an older record: argv, its program cut to its name), each file
                    and input (path and sha256 inside the repo, sha256 and bytes outside), model,
                    material, Python major.minor. The rest is provenance: argv as typed,
                    dirty_paths, host, os, machine, implementation, the Python patch level
    end             null | {at, exit_code, channels: {name: <channel>}, killed?: {reason, limit_seconds},
                    left_running?: how many processes the harness left running, ended,
                    not_ended?: how many of the run's processes the kill did not end,
                    stray?: [{from, path, bytes, sha256, reason, host} | {from, path, symlink: true,
                    reason, host} | {from, removed: true, error, reason, host} | {from, error, reason,
                    host}]}; stray lists the run-folder files that are not channels, moved unscanned to
                    `unplaced/stray/<from>` (`stray-1`… when the harness took that name), or deleted
                    when the move failed (`exp_redact.py`)
    verdict         null | {value, at, no_analysis?}: no_analysis is the reason a run that owed a
                    stored analysis has none (`exp verdict --no-analysis`)
    analysis        absent | {at, script: {path, sha256}, args, outputs: [<file>], figures: [<file>],
                    inputs: {<channel key>: {sha256, local}}, environment: {...}}, written by
                    `exp analyze` (`exp_analysis.py`); a <file> is {name, path, bytes, sha256,
                    local}. The script and each file bound for git are in the run folder's
                    `analysis/`; a `local` one is in its git-ignored `unplaced/analysis/`
    landed          absent | {commit, default_ref, at, note}: a default-branch commit holding the
                    code of a squash-merged run, written by `exp landed` (`exp_reach.py`)
    extension       absent | {at, reason, days, due}: the run's one extension, `exp extend`
    timeout         absent | {at, reason, due}: a status, not a verdict, `exp timeout`; a later
                    verdict supersedes it and it stays as history (`exp_closure.py`)

A <channel> is one of (`exp_store.py` writes them):

    {path, events: 0}                              empty: the `<name>.none` marker
    {path, bytes, sha256}                          in the run folder (path relative to it)
    {store, address, bytes, sha256, backup}        in a store; address relative to the store's root
    {path, bytes, sha256, unplaced: {store, reason}}  meant for a store that failed its check at
                                                   write time, kept in the run folder's git-ignored
                                                   `unplaced/` instead
    {refused: true, budget}                        over its class's budget, not stored
    {path, error}                                  a filesystem error stopped its placement

Each is keyed by the channel name (the file name up to the first dot), or by the file name when
two files share a channel name. An entry made after a failed placement is the `unplaced` shape
with store "-" when the file could still be moved, else the `error` shape.

and any stored one carries `budget: {class, limit, action: "downsampled", method, every,
original_bytes, original_sha256}` when it was down-sampled to fit; a refused one carries the same
with `action: "refused"` and no method. bytes and sha256 are always of the bytes stored.
A stored channel that had a secret-scan finding carries `redaction` too; one kept off git and the
stores because it could not be scanned is the `unplaced` shape (`exp_redact.py`).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

SCHEMA_VERSION = 1
CLASSES = ("smoke", "exploratory", "confirmatory")
VERDICTS = ("confirmed", "rejected", "inconclusive")
SETTINGS_FILE = "experiments/exp.toml"
RECORD_FILE = "record.json"
CHANNELS_DIR = "channels"
# A channel with nothing in it is this file, never an empty one (D3).
EMPTY_SUFFIX = ".none"
EMPTY_MARKER = "0 events\n"


class ExpError(Exception):
    """A usage or setup error: the CLI prints it and exits non-zero."""


def supported_versions() -> set[int]:
    """The schema versions a checker accepts: N and N−1, for a vendored copy one behind."""
    return {v for v in (SCHEMA_VERSION, SCHEMA_VERSION - 1) if v >= 1}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{secrets.token_hex(3)}"


RUN_FOLDER = "run-folder"  # the placement "in the run folder", next to the record
DOWNSAMPLE_METHODS = ("lines",)
# The tables and keys of SETTINGS_FILE. [limits], [closure] and [redaction] are read, and their own
# keys checked, by exp_limits.py, exp_closure.py and exp_redact.py.
SETTINGS_KEYS = ("runs_dir", "index_dir", "manifest", "storage", "redaction", "limits", "closure")
STORAGE_KEYS = (
    "stores",
    "raw_store",
    "heavy_bytes",
    "route",
    "budget",
    "downsample",
    "summary_in_git",
)


@dataclass(frozen=True)
class Store:
    """A place outside the run folder that takes channels (D5), named in `[storage.stores.<name>]`.

    `root` may name environment variables as `${NAME}`, since the mount point differs per device;
    the folder it resolves to holds a marker file `.exp-store` whose text is `id` (D6)."""

    name: str
    root: str
    id: str
    backup: bool = True


@dataclass
class Storage:
    """The `[storage]` table: where each channel goes, and the size budget per class (D5, D18)."""

    stores: dict[str, Store] = field(default_factory=dict)
    raw_store: str | None = None  # where a channel over heavy_bytes goes
    heavy_bytes: int | None = None
    route: dict[str, str] = field(default_factory=dict)  # channel name -> RUN_FOLDER or a store
    budget: dict[str, int] = field(default_factory=dict)  # class -> bytes per channel
    downsample: dict[str, str] = field(default_factory=dict)  # channel name -> method
    summary_in_git: bool = True  # False: runs_dir and index_dir must be git-ignored

    def placement(self, channel: str, size: int) -> str:
        """RUN_FOLDER or the name of the store a channel of this size goes to."""
        if channel in self.route:
            return self.route[channel]
        if self.raw_store and self.heavy_bytes is not None and size > self.heavy_bytes:
            return self.raw_store
        return RUN_FOLDER

    def used_stores(self) -> list[str]:
        names = {self.raw_store, *self.route.values()} - {None, RUN_FOLDER}
        return sorted(names)


def known_keys(table: dict, known: tuple[str, ...], where: str) -> None:
    """Stop on a key no loader reads: a misspelt one would leave its default in force unsaid."""
    unknown = sorted(set(table) - set(known))
    if unknown:
        raise ExpError(f"{where}: unknown key {unknown[0]!r} (keys: {', '.join(known)})")


def is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def parse_storage(data: dict) -> Storage:
    """The `[storage]` table, checked so that a typo fails at load rather than misplacing data."""
    where = f"{SETTINGS_FILE} [storage]"
    known_keys(data, STORAGE_KEYS, where)
    stores = {}
    for name, spec in data.get("stores", {}).items():
        if name == RUN_FOLDER:
            raise ExpError(f"{where}: {RUN_FOLDER!r} is reserved and cannot name a store")
        known_keys(spec, ("root", "id", "backup"), f"{SETTINGS_FILE} [storage.stores.{name}]")
        root, store_id, backup = spec.get("root"), spec.get("id"), spec.get("backup", True)
        if not isinstance(root, str) or not root or not isinstance(store_id, str) or not store_id:
            raise ExpError(f"{where}: store {name!r} needs a root and an id")
        if not isinstance(backup, bool):
            raise ExpError(f"{where}: store {name!r}: backup must be true or false")
        stores[name] = Store(name, root, store_id, backup)
    raw_store, heavy = data.get("raw_store"), data.get("heavy_bytes")
    if raw_store is not None and raw_store not in stores:
        raise ExpError(f"{where}: raw_store {raw_store!r} is not a store")
    if raw_store is not None and not is_count(heavy):
        raise ExpError(f"{where}: raw_store needs heavy_bytes, a size in bytes")
    route = dict(data.get("route", {}))
    for channel, target in route.items():
        if target != RUN_FOLDER and target not in stores:
            raise ExpError(
                f"{where}: route {channel} = {target!r} is neither {RUN_FOLDER!r} nor a store"
            )
    budget = dict(data.get("budget", {}))
    for cls, limit in budget.items():
        if cls not in CLASSES or not is_count(limit) or limit == 0:
            raise ExpError(
                f"{where}: budget {cls} = {limit!r}: a class takes a size in bytes above 0"
            )
    downsample = dict(data.get("downsample", {}))
    for channel, method in downsample.items():
        if method not in DOWNSAMPLE_METHODS:
            raise ExpError(
                f"{where}: downsample {channel} = {method!r} (methods: {', '.join(DOWNSAMPLE_METHODS)})"
            )
    in_git = data.get("summary_in_git", True)
    if not isinstance(in_git, bool):
        raise ExpError(f"{where}: summary_in_git must be true or false")
    return Storage(stores, raw_store, heavy, route, budget, downsample, in_git)


@dataclass
class Settings:
    root: Path
    runs_dir: Path
    index_dir: Path
    context_fields: list[str] = field(default_factory=list)
    channels: dict[str, dict] = field(default_factory=dict)
    storage: Storage = field(default_factory=Storage)

    def run_dir(self, run_id: str) -> Path:
        return self.runs_dir / run_id

    def index_file(self, run_id: str) -> Path:
        return self.index_dir / f"{run_id}.json"


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8"
    )
    if done.returncode != 0:
        raise ExpError(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout


def repo_root(cwd: Path) -> Path:
    return Path(git(cwd, "rev-parse", "--show-toplevel").strip())


def load_settings(root: Path) -> Settings:
    path = root / SETTINGS_FILE
    if not path.is_file():
        raise ExpError(f"no {SETTINGS_FILE} in {root}: this repo is not set up for experiments")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ExpError(f"{SETTINGS_FILE}: {exc}") from exc
    known_keys(data, SETTINGS_KEYS, SETTINGS_FILE)
    manifest = data.get("manifest", {})
    known_keys(manifest, ("context", "channels"), f"{SETTINGS_FILE} [manifest]")
    return Settings(
        root=root,
        runs_dir=root / data.get("runs_dir", "experiments/runs"),
        index_dir=root / data.get("index_dir", "experiments/index"),
        context_fields=list(manifest.get("context", [])),
        channels=dict(manifest.get("channels", {})),
        storage=parse_storage(data.get("storage", {})),
    )


def rel(path: Path, base: Path) -> str:
    """`path` relative to `base`, with `/`; an absolute path when it lies outside."""
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def error_text(exc: BaseException) -> str:
    """What an exception says, for the record. An `OSError` names its file by the resolved path, which
    holds the user's home folder, and the record may be in git: only the system's message for its number
    is kept, since `strerror` is whatever the raiser wrote (`tempfile` lists folders
    there). `shutil`'s own errors have no number and name the files in their text, so only their type
    is kept. The whole text belongs on stderr."""
    if isinstance(exc, OSError) and exc.errno:
        return os.strerror(exc.errno)
    return type(exc).__name__ if type(exc).__module__ == shutil.__name__ else str(exc)


def portable_path(path: PurePath, root: PurePath) -> str:
    """`path` relative to `root` in POSIX form, with `..` segments when it lies outside `root`, so
    the same layout reads the same on a Windows clone, a Linux runner and any other host.
    Parts compare the way the path flavour does (case-insensitively for Windows paths). The
    absolute POSIX path only when no relative path exists: another Windows drive."""
    flavour = type(path)
    parts, base = path.parts, root.parts
    if not parts or not base or flavour(parts[0]) != flavour(base[0]):
        return path.as_posix()
    common = 0
    while common < min(len(parts), len(base)) and flavour(parts[common]) == flavour(base[common]):
        common += 1
    return "/".join([".."] * (len(base) - common) + list(parts[common:])) or "."


def hash_entry(path: Path, root: Path) -> dict:
    """{path, sha256, bytes} of a file, or of a directory as the hash over its files' paths and hashes.
    The path is `portable_path` of the resolved paths: repo-relative, `..` outside the repo."""
    try:
        where = portable_path(path.resolve(), root.resolve())
    except RuntimeError:  # a symlink loop on Python 3.11, 3.12
        raise ExpError(f"cannot resolve (symlink loop): {path}") from None
    if path.is_file():
        return {"path": where, "sha256": sha256_file(path), "bytes": path.stat().st_size}
    if path.is_dir():
        digest, total = hashlib.sha256(), 0
        for item in sorted(p for p in path.rglob("*") if p.is_file()):
            digest.update(f"{item.relative_to(path).as_posix()}\0{sha256_file(item)}\n".encode())
            total += item.stat().st_size
        return {"path": where, "sha256": digest.hexdigest(), "bytes": total}
    raise ExpError(f"no such file or directory: {path}")


def code_version(root: Path) -> dict:
    """The commit the run executes, and whether the tree differs from it (flagged, not refused: D3)."""
    commit = git(root, "rev-parse", "HEAD").strip()
    # -z: names unquoted, and a rename or copy as "XY new\0old\0" rather than "old -> new".
    entries = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all").split("\0")
    paths, i = set(), 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        paths.add(entry[3:])
        if entry[0] in "RC":
            paths.add(entries[i])
            i += 1
    dirty_paths = sorted(paths)
    return {"commit": commit, "dirty": bool(dirty_paths), "dirty_paths": dirty_paths}


def environment() -> dict:
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "os": platform.system(),
        "machine": platform.machine(),
        "host": platform.node(),
    }


def capture_context(
    root: Path,
    cwd: Path,
    command: list[str],
    inputs: list[str],
    configs: list[str],
    model: str | None,
    material: str | None,
) -> dict:
    """The common context (D3), captured in the environment that executes the run."""
    return {
        "code_version": code_version(root),
        "config": {
            "argv": list(command),
            "argv_portable": portable_argv(command, cwd, root),
            "cwd": rel(cwd, root),
            "files": [hash_entry(cwd / c, root) for c in configs],
        },
        "inputs": [hash_entry(cwd / i, root) for i in inputs],
        "environment": environment(),
        "model": model,
        "material": material,
    }


def portable_argv(command: list[str], cwd: Path, root: Path) -> list[str]:
    """The command as `config.argv_portable` writes it: the form two clones' commands compare in,
    written here, where the repo root is known. `config.argv` keeps it as typed.

    argv[0], the program, goes by `program_token`: its repo-relative POSIX path when git tracks
    that file, so `./bench/run.sh` and `./tools/run.sh` stay two programs; otherwise its name (no
    folder, no `.exe`), so one venv's python reads `python` on every device. Each token after it
    goes by `argv_token`."""
    if not command:
        return []
    return [
        program_token(command[0], cwd, root),
        *(argv_token(token, cwd, root) for token in command[1:]),
    ]


PYTHON_NAME = re.compile(r"python(3(\.\d+)?)?", re.IGNORECASE)


def program_name(token: str) -> str:
    """The program's name: no folder, no `.exe`. `python`, `python3` and `python3.N` are one
    program, `python`: `setup` compares the Python major.minor already, and one interpreter is
    `python` in a venv, `python3` on Linux's PATH and `python3.12.exe` beside a Windows install."""
    name = PureWindowsPath(token).name  # splits on both `\` and `/`
    name = name[:-4] if name.lower().endswith(".exe") else name
    return "python" if PYTHON_NAME.fullmatch(name) else name


def inside_repo(path: Path, root: Path) -> str | None:
    """`path`, resolved already, relative to the repo root in POSIX form; None outside it."""
    try:
        return path.relative_to(root.resolve()).as_posix()
    except ValueError:
        return None


def program_token(token: str, cwd: Path, root: Path) -> str:
    """argv[0] as `portable_argv` writes it: its repo-relative POSIX path when git tracks that file,
    as git lists it, else the program's name (`program_name`). The folders are resolved, so a
    symlinked folder above the repo (`/home -> /real`) still finds a tracked script, but the last
    part is kept as typed and never followed: `.venv/bin/python` links out of the repo on Linux,
    while Windows has a real `.venv\\Scripts\\python.exe`, an absolute path names it a third way,
    and all three must read `python`. Never hashed: an untracked program is told apart by its name
    only."""
    if not token or PureWindowsPath(token).name == token:
        return program_name(token)  # a bare name, found on PATH
    try:
        foreign = PureWindowsPath(token).is_absolute() or PurePosixPath(token).is_absolute()
        if foreign and not Path(token).is_absolute():
            return program_name(token)  # another OS's absolute path: it cannot lie in this repo
        typed = cwd / token
        where = (typed.parent.resolve() / typed.name).relative_to(root.resolve()).as_posix()
    except (OSError, ValueError, RuntimeError):  # ValueError: outside the repo
        return program_name(token)
    return tracked_as(root, where) or program_name(token)


def tracked_as(root: Path, where: str) -> str | None:
    """The path git lists for the tracked file at repo-relative `where`, or None when git tracks
    no such file. It is that file itself, as a literal path, not a folder that holds tracked files
    (a pathspec `bench` or `.` would match those). On a case-insensitive filesystem `Bench/RUN.sh`
    names a tracked `bench/run.sh`: a listing that differs only in case counts when it is the same
    file on disk, and the path comes back as git lists it."""
    top = root.resolve()
    try:
        listed = git(top, "ls-files", "-z", "--", f":(literal){where}").split("\0")
        if where in listed:
            return where
        folded = git(top, "ls-files", "-z", "--", f":(literal,icase){where}").split("\0")
    except ExpError:
        return None
    for path in folded:
        try:
            if path and path.lower() == where.lower() and os.path.samefile(top / path, top / where):
                return path
        except OSError:  # `where` is not on disk: a case-sensitive filesystem
            continue
    return None


def names_path(token: str) -> bool:
    """Whether a token clearly names a path: it holds a path separator or has a file extension.
    A plain word (`test`, `--n`) is not one, even when a folder of that name exists."""
    separators = {"/", os.sep, os.altsep} - {None}
    return any(sep in token for sep in separators) or bool(PurePath(token).suffix)


def argv_token(token: str, cwd: Path, root: Path) -> str:
    """A token after argv[0] as `portable_argv` writes it. One that `names_path` and that resolves
    to an existing path inside the repo becomes its repo-relative POSIX form; one that resolves to
    an existing file outside the repo becomes `<file sha256:<first 12 hex>>`, so the same bytes at
    different roots compare equal. Every other token is kept as typed, and so is one that cannot be
    resolved or read."""
    if not token or not names_path(token):
        return token
    try:
        path = (cwd / token).resolve()
        if not path.exists():
            return token
        where = inside_repo(path, root)
        if where is not None:
            return where
        if path.is_file():
            return f"<file sha256:{sha256_file(path)[:12]}>"
    except (OSError, ValueError, RuntimeError):  # RuntimeError: a symlink loop on Python 3.11, 3.12
        return token
    return token


def is_outside(written: str) -> bool:
    """Whether a context path, as written, lies outside the repo: a leading `..`, or absolute."""
    absolute = PurePosixPath(written).is_absolute() or PureWindowsPath(written).is_absolute()
    return written.split("/")[0] == ".." or absolute


def setup(context: dict) -> dict:
    """The part of a record's context that two runs of the same setup share wherever they ran:
    compare it to tell whether two runs had the same setup.

    Compared: `code_version` commit and dirty flag; `config.cwd`; `config.argv_portable`
    (`portable_argv`), or on a record written before it `config.argv` with its first token cut to
    the program's name (no folder, no `.exe`); each `config.files` and `inputs` entry
    by its path and sha256 when it is inside the repo, by sha256 and bytes alone when it is
    outside (where it sat differs per device; its written path stays as provenance); `model`;
    `material`; and `environment.python` cut to major.minor. Provenance only, not compared:
    `config.argv` as typed (when `argv_portable` is there), `dirty_paths`, `environment` host, os,
    machine, implementation and the Python patch level."""

    def entry(item: dict) -> dict:
        if is_outside(str(item.get("path"))):
            return {"sha256": item.get("sha256"), "bytes": item.get("bytes")}
        return {"path": item.get("path"), "sha256": item.get("sha256")}

    config = context.get("config") or {}
    if "argv_portable" in config:
        argv = list(config.get("argv_portable") or [])
    else:  # a record written before argv_portable: its argv as typed, the program cut to its name
        argv = list(config.get("argv") or [])
        if argv:
            argv[0] = program_name(str(argv[0]))
    code = context.get("code_version") or {}
    python = str((context.get("environment") or {}).get("python"))
    return {
        "code_version": {"commit": code.get("commit"), "dirty": code.get("dirty")},
        "config": {
            "argv": argv,
            "cwd": config.get("cwd"),
            "files": [entry(f) for f in config.get("files") or []],
        },
        "inputs": [entry(i) for i in context.get("inputs") or []],
        "environment": {"python": ".".join(python.split(".")[:2])},
        "model": context.get("model"),
        "material": context.get("material"),
    }


def write_json(path: Path, data: dict) -> None:
    """Write whole or not at all: a run killed mid-write never leaves half a record."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    os.replace(tmp, path)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def index_entry(record: dict, settings: Settings) -> dict:
    criterion = record["start"]["criterion"]
    end = record["end"]
    return {
        "schema_version": record["schema_version"],
        "run_id": record["run_id"],
        "question_key": record["question_key"],
        "class": record["class"],
        "status": record["status"],
        "started_at": record["start"]["at"],
        "ended_at": end["at"] if end else None,
        "record": portable_path(
            (settings.run_dir(record["run_id"]) / RECORD_FILE).resolve(), settings.root.resolve()
        ),
        "criterion_sha256": criterion["sha256"] if criterion else None,
        "verdict": record["verdict"]["value"] if record["verdict"] else None,
        "limits": record["start"].get("limits"),  # the budgets read it here (exp_limits.py)
    }


def save(record: dict, settings: Settings) -> None:
    """Record first, then its index file: a crash between the two shows as a run with no index file."""
    write_json(settings.run_dir(record["run_id"]) / RECORD_FILE, record)
    write_json(settings.index_file(record["run_id"]), index_entry(record, settings))


def load_run(settings: Settings, run_id: str) -> dict:
    path = settings.run_dir(run_id) / RECORD_FILE
    if not path.is_file():
        raise ExpError(f"no run {run_id} (looked for {rel(path, settings.root)})")
    return read_json(path)


def index_skip_reason(entry) -> str | None:
    """Why the index reader skips a parsed index file, or None when it keeps it. The one rule:
    `index_entries` applies it and `exp check` reports each file it skips."""
    if not isinstance(entry, dict):
        return f"not a JSON object ({type(entry).__name__})"
    if "run_id" not in entry:
        return "no run_id"
    return None


def index_entries(settings: Settings, warn: str | None = None) -> list[dict]:
    """Every readable index file, its run id as text. The one reader of the index for a key's runs
    (`exp lookup`, the rerun check of `exp_judge`). Aborted runs (`is_aborted`) are kept:
    `exp lookup` lists them apart, while the rerun check and the budget count them. It
    skips a file that does not parse, or one `index_skip_reason` names; `warn` names the command
    whose stderr then says so and why (`unreadable`, or the skip reason), and with no `warn`
    nothing does. `exp_limits.used` counts the budget through it too. A full `exp check` reports
    each such file as a finding: `unreadable` for one that does not parse,
    `skipped-index-entry` for one `index_skip_reason` names, and `budget-unusable-entry` for a
    kept entry the budget cannot read; an index file whose run has no record.json is
    `no-record`, and still checked."""
    out = []
    if settings.index_dir.is_dir():
        for path in sorted(settings.index_dir.glob("*.json")):
            try:
                entry = read_json(path)
                why = index_skip_reason(entry)
            except (OSError, ValueError) as exc:
                why = f"unreadable ({type(exc).__name__})"
            if why is None:
                out.append({**entry, "run_id": str(entry["run_id"])})
            elif warn:
                stderr_print(
                    f"{warn}: warning: skipped index file {rel(path, settings.root)}: {why}"
                )
    return out


# How long past its wall-clock limit an `in-flight` run may still be finalising.
ABORT_GRACE_SECONDS = 60


def run_state(record: dict) -> dict:
    """The fields `is_aborted` reads, taken from a record in the index entry's shape, so `exp lookup`
    decides from the record it loads and not from an index file that may be stale.
    Never raises, whatever the record holds."""
    start = record.get("start") if isinstance(record.get("start"), dict) else {}
    verdict = record.get("verdict")
    return {
        "status": record.get("status"),
        "started_at": start.get("at"),
        "limits": start.get("limits"),
        "verdict": verdict.get("value") if isinstance(verdict, dict) else verdict,
    }


def is_aborted(entry: dict, now: datetime | None = None) -> bool:
    """Whether a run ended with no complete result: the one rule `exp lookup` lists such runs apart
    by. `entry` is an index entry, or `run_state` of a record. A run with a
    non-null verdict is complete and never aborted, whatever its status (a timed-out run judged
    later stays `in-flight`). Otherwise True when its status is `aborted` (the wall-clock kill, a
    Ctrl-C), or when it is `in-flight` with a wall-clock limit whose end, plus
    ABORT_GRACE_SECONDS, is past: the wrapper died before its final save, so the run cannot still
    be going. An `in-flight` run with no limit cannot be told apart from one still going: False.
    Never raises, whatever the entry holds."""
    if entry.get("verdict") is not None:
        return False
    status = entry.get("status")
    if status == "aborted":
        return True
    if status != "in-flight":
        return False
    limits = entry.get("limits")
    limit = limits.get("wall_clock_seconds") if isinstance(limits, dict) else None
    if isinstance(limit, bool) or not isinstance(limit, (int, float)):
        return False
    try:
        start = datetime.fromisoformat(str(entry.get("started_at")))
        if start.tzinfo is None:
            return False
        return start + timedelta(seconds=limit + ABORT_GRACE_SECONDS) < (
            now or datetime.now(timezone.utc)
        )
    except (TypeError, ValueError, OverflowError):
        return False


def prior_runs(
    settings: Settings,
    key: str,
    before: str | None = None,
    exclude: str | None = None,
    warn: str | None = None,
) -> list[dict]:
    """The index entries of `key`, oldest first; `before` keeps those started no later than it.

    Start times have whole seconds and run ids a random suffix, so two runs started in the same
    second have no known order: each counts as the other's prior run.
    """

    def started(entry: dict) -> str:
        return str(entry.get("started_at") or "")

    runs = [
        e
        for e in index_entries(settings, warn)
        if e.get("question_key") == key
        and e["run_id"] != exclude
        and (before is None or started(e) <= before)
    ]
    return sorted(runs, key=lambda e: (started(e), e["run_id"]))


def copy_criterion(criterion: Path, run_dir: Path, root: Path) -> dict:
    if not criterion.is_file():
        raise ExpError(f"criterion file not found: {criterion}")
    copy = "criterion" + criterion.suffix
    run_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(criterion, run_dir / copy)
    return {
        "path": portable_path(criterion.resolve(), root.resolve()),
        "sha256": sha256_file(criterion),
        "copy": copy,
    }


_held: list[tuple[str, ...]] | None = None


@contextlib.contextmanager
def held_notices():
    """Keep what `stderr_print` is given until this ends: a console nobody reads blocks the write, and
    must hold up neither the end of a run nor its record."""
    global _held
    _held = []
    try:
        yield
    finally:
        notices, _held = _held, None
        for parts in notices:
            stderr_print(*parts)


def stderr_print(*parts: str) -> None:
    if _held is not None:
        _held.append(parts)
        return
    try:
        print(*parts, file=sys.stderr)
    except (OSError, ValueError):
        pass  # the terminal went away: a notice nobody sees must not stop a record being written
