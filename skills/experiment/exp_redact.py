"""Redaction before a channel leaves this device.

Part of the shared experiment layer (D8). `exp run` calls `place_channels` here instead of
`exp_store.place_channels`; this module redacts what will leave the device, keeps local what it cannot scan, then hands the rest to `exp_store` for budget and
placement. So the hash `exp_store` records is over the stored, redacted bytes.

A channel leaves the device when its destination is a store, or the run folder while the repo
keeps its summary in git (`summary_in_git`, the default). Before that, it is scanned:

1. A channel that is not UTF-8 text (binary, images, another encoding) cannot be scanned. It stays
   local, in the run folder's git-ignored `unplaced/`, recorded with the reason (`exp_store.unplace`).
2. The rest are copied under neutral names (`c0000.txt`, ...) into a temp folder, and gitleaks
   scans that folder once (`gitleaks dir`). The neutral names keep a channel from switching rules
   off: gitleaks reads `.gitleaks.toml` and `.gitleaksignore` from the folder it scans and its
   default rules skip some file names. The copies also have each inline `gitleaks:allow` marker
   overwritten (same length, so lines and columns stay put): the allow-list below is the only way
   to keep a finding.
3. Each finding's secret is replaced in the channel by `[REDACTED:<rule id>]`, unless the channel's
   allow-list names its rule. The channels that changed are scanned again; one with a finding left
   stays local.
4. No scanner (`EXP_GITLEAKS`, the path of the gitleaks executable, else `gitleaks` on PATH), or a
   scanner that fails, cannot start, hangs past `SCAN_TIMEOUT` or hits a filesystem error: every
   channel that would leave the device stays local. A gitleaks older than 8.19.0 has no `dir`
   subcommand, so its scans fail; `exp run` warns at start when the one it finds is older, or
   prints a version it cannot read.
5. A channel file that appears or changes after the scan (a process that outlived the run) and
   would leave the device stays local too.
6. An empty-channel marker (`<name>.none`) holding anything but "0 events" is not scanned: it
   stays local like an unscannable channel.

A channel is a regular file at the top of the run folder's `channels/`. Every other file the run
folder holds once the channels are placed, except the record, the unchanged criterion copy and
the files the record names, was written by the harness and is not scanned: `keep_stray` moves it
to `unplaced/stray/<its path in the run folder>`, git-ignored, names it in the record's
`end.stray` and on stderr. That covers a file under `channels/<sub>/`, a file beside
`channels/`, a file the harness dropped into `unplaced/`, a link, a criterion copy the harness
changed, a channel file written after placement, and one whose placement failed outright. Links
are moved first and never followed; a link or file the harness put at `unplaced` is moved aside
before placement (`clear_unplaced`), and one at `unplaced/stray` makes the stray folder
`stray-1`…, so no move goes through a link out of the run folder. A file that cannot be moved is
deleted; only one that cannot be deleted either stays, named in the record and on stderr.
A process the harness left running is ended before the channels are placed (`exp_group.py`), so
it writes nothing after the walk. Not covered: on Linux, a process that started a session of its own
(`setsid`, a daemon); anywhere, work another service does for the harness (a container, a remote host), a process the wrapper may not
kill, and the rarer cases `exp_group.py` lists under *Not covered*.

A channel kept local is budgeted first, as `exp_store` budgets every channel (D18): over its
class's budget it is down-sampled or refused, and the record says so.

A stored channel that had a finding carries `redaction: {scanner, removed: [{rule, line}],
allowed: [{rule, line}]}` in the record: the log, which never holds a value. `line` is the line
in the channel as written, before redaction.

Agent prompts, tool output and listening history (the channels named in `PERSONAL`, plus the
repo's `personal` list) go only to the personal store: the `[redaction] personal_store`, scanned
like any other. With none set they stay local, except in a repo whose run folder is itself local.

The settings, in `experiments/exp.toml`:

    [redaction]
    personal_store = "archive"          # a store in [storage.stores]; default: none
    personal = ["chat_log"]             # more personal channel names, on top of PERSONAL
    [redaction.allow]
    events = ["generic-api-key"]        # channel name -> gitleaks rule ids it may keep
"""

from __future__ import annotations

import codecs
import dataclasses
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import exp_record as rec
import exp_store

PERSONAL = ("agent_prompts", "tool_output", "listening_history")
SCANNER_ENV = "EXP_GITLEAKS"
SCAN_TIMEOUT = 600  # seconds for one gitleaks pass
# The first gitleaks with the `dir` subcommand `scan` runs (gitleaks release v8.19.0, gitleaks#1504).
# An older one fails every scan, so every channel stays local; `preflight` warns at run start.
MIN_SCANNER = (8, 19, 0)
ALLOW_MARK, DEFUSED = (
    b"gitleaks:allow",
    b"gitleaks:xxxxx",
)  # same length: lines and columns stay put
WHERE = f"{rec.SETTINGS_FILE} [redaction]"
PERSONAL_REASON = (
    "not stored: agent prompts, tool output and listening history go only to the personal store, "
    f"and {WHERE} sets no personal_store"
)
LATE_REASON = "not stored: the channel was written after the secret scan"
MARKER_REASON = (
    f'not stored: an empty-channel marker holding more than "{rec.EMPTY_MARKER.strip()}"'
)
STRAY_DIR = "stray"  # under unplaced/
NOT_A_CHANNEL = "not a channel: only the files at the top of channels/ are scanned and placed"
CRITERION_CHANGED = "the criterion's copy changed during the run"
STRAY_SAYS = {NOT_A_CHANNEL: "is not a channel", CRITERION_CHANGED: "changed during the run"}


@dataclass
class Redaction:
    personal: set[str] = field(default_factory=lambda: set(PERSONAL))
    personal_store: str | None = None
    allow: dict[str, set[str]] = field(default_factory=dict)


def is_names(value) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


def load(settings: rec.Settings) -> Redaction:
    """The `[redaction]` table, checked so that a typo fails before the run, not after it."""
    data = tomllib.loads((settings.root / rec.SETTINGS_FILE).read_text(encoding="utf-8")).get(
        "redaction", {}
    )
    if not isinstance(data, dict):
        raise rec.ExpError(f"{WHERE}: redaction must be a table")
    rec.known_keys(data, ("personal_store", "personal", "allow"), WHERE)
    store = data.get("personal_store")
    if store is not None and store not in settings.storage.stores:
        raise rec.ExpError(f"{WHERE}: personal_store {store!r} is not a store in [storage.stores]")
    personal = data.get("personal", [])
    if not is_names(personal):
        raise rec.ExpError(f"{WHERE}: personal must be a list of channel names")
    allow = data.get("allow", {})
    if not isinstance(allow, dict) or not all(is_names(rules) for rules in allow.values()):
        raise rec.ExpError(f"{WHERE}: allow maps a channel name to a list of gitleaks rule ids")
    return Redaction(
        {*PERSONAL, *personal}, store, {name: set(rules) for name, rules in allow.items()}
    )


def find_scanner() -> tuple[str | None, str]:
    """The gitleaks executable, or None and why there is none: the why goes into the record, so it
    does not repeat the path the variable holds."""
    named = os.environ.get(SCANNER_ENV)
    if named:
        return (
            (named, "")
            if Path(named).is_file()
            else (None, f"{SCANNER_ENV} names no file on this device")
        )
    found = shutil.which("gitleaks")
    return (found, "") if found else (None, f"gitleaks is not on PATH and {SCANNER_ENV} is not set")


def destination(name: str, size: int, settings: rec.Settings, redaction: Redaction) -> str | None:
    """Where the channel is to go: rec.RUN_FOLDER or a store; None when it must stay local."""
    if name in redaction.personal:
        if redaction.personal_store:
            return redaction.personal_store
        return None if settings.storage.summary_in_git else rec.RUN_FOLDER
    return settings.storage.placement(name, size)


def leaves_device(target: str, settings: rec.Settings) -> bool:
    return target != rec.RUN_FOLDER or settings.storage.summary_in_git


def preflight(settings: rec.Settings) -> None:
    """At run start: fail on a bad `[redaction]` table; warn when channels would leave the device
    but there is no scanner to clear them, or one older than `MIN_SCANNER` or of unknown version,
    so they will be kept local."""
    redaction = load(settings)
    storage = settings.storage
    if not (storage.summary_in_git or storage.used_stores() or redaction.personal_store):
        return
    scanner, why = find_scanner()
    why = too_old(scanner_version(scanner)) if scanner else f"no secret scanner ({why})"
    if why:
        at = (
            f" ({SCANNER_ENV}={os.environ[SCANNER_ENV]})"
            if not scanner and os.environ.get(SCANNER_ENV)
            else ""
        )
        rec.stderr_print(
            f"exp run: warning: {why}{at}. Channels bound for git or a store will be "
            f"kept out of git in the run folder's {exp_store.UNPLACED_DIR}/"
        )


def unscannable(path: Path) -> str:
    """Why gitleaks cannot read this file as text, or "" when it can."""
    decoder = codecs.getincrementaldecoder("utf-8")()
    try:
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                if b"\0" in block:
                    return "not UTF-8 text"
                decoder.decode(block)
        decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return "not UTF-8 text"
    except OSError as exc:
        return f"unreadable ({type(exc).__name__})"
    return ""


class ScanError(Exception):
    pass


def scan(scanner: str, files: list[Path], work: Path) -> dict[Path, list[dict]]:
    """gitleaks' findings per file, from one directory scan over neutral-named copies."""
    folder = work / f"scan-{len(list(work.iterdir()))}"
    folder.mkdir()
    names = {}
    for i, path in enumerate(files):
        copy = folder / f"c{i:04d}.txt"
        with path.open("rb") as source, copy.open("wb") as sink:
            for line in source:
                sink.write(line.replace(ALLOW_MARK, DEFUSED))
        names[copy.name] = path
    report = work / f"{folder.name}.json"
    try:
        done = subprocess.run(
            [
                scanner,
                "dir",
                str(folder),
                "--report-format",
                "json",
                "--report-path",
                str(report),
                "--exit-code",
                "0",
                "--no-banner",
                "--log-level",
                "error",
            ],
            cwd=work,
            capture_output=True,
            timeout=SCAN_TIMEOUT,
        )
    except subprocess.TimeoutExpired as exc:
        raise ScanError(f"gitleaks did not finish in {SCAN_TIMEOUT}s") from exc
    except OSError as exc:
        raise ScanError(f"gitleaks could not start ({type(exc).__name__})") from exc
    if done.returncode != 0:
        raise ScanError(f"gitleaks failed (exit {done.returncode})")
    try:
        findings = json.loads(report.read_text(encoding="utf-8"))
        out: dict[Path, list[dict]] = {path: [] for path in files}
        for finding in findings or []:
            out[names[Path(finding["File"]).name]].append(finding)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ScanError(f"gitleaks report unreadable ({type(exc).__name__})") from exc
    return out


def redact(path: Path, findings: list[dict], allowed_rules: set[str]) -> dict:
    """Replace each finding's secret not allowed for this channel; the log of what was done."""
    removed, allowed = [], []
    text = path.read_bytes().decode(
        "utf-8"
    )  # line endings kept as-is; read_text(newline=) is 3.13+
    for finding in sorted(findings, key=lambda f: (f.get("StartLine", 0), f.get("RuleID", ""))):
        rule = str(finding.get("RuleID", "unknown"))
        entry = {"rule": rule, "line": finding.get("StartLine")}
        if rule in allowed_rules:
            allowed.append(entry)
            continue
        removed.append(entry)
        secret = finding.get("Secret") or finding.get("Match")
        if secret:
            text = text.replace(secret, f"[REDACTED:{rule}]")
    if removed:
        tmp = path.with_name(path.name + ".part")
        tmp.write_text(text, encoding="utf-8", newline="")
        os.replace(tmp, path)
    return {"removed": removed, "allowed": allowed}


def scanner_version(scanner: str) -> str:
    """`gitleaks <version>` as `gitleaks version` prints it, a leading `v` dropped; `gitleaks ?`
    when it prints nothing or fails."""
    try:
        done = subprocess.run(
            [scanner, "version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "gitleaks ?"
    version = (
        done.stdout.strip().splitlines()[0] if done.returncode == 0 and done.stdout.strip() else "?"
    )
    if re.match(r"v\d", version):
        version = version[1:]
    return f"gitleaks {version}"


def too_old(label: str) -> str:
    """Why the gitleaks `scanner_version` labels cannot run `scan`, or "" when it can: older than
    `MIN_SCANNER`, or a version that cannot be read, so it cannot be told."""
    found = re.match(r"gitleaks (\d+)\.(\d+)\.(\d+)", label)
    if not found:
        return f"could not read the gitleaks version ({label.removeprefix('gitleaks ')})"
    if tuple(int(part) for part in found.groups()) < MIN_SCANNER:
        minimum = ".".join(map(str, MIN_SCANNER))
        return f"{label} is older than {minimum}, the first with the `dir` subcommand the secret scan runs"
    return ""


def channel_files(run_dir: Path) -> list[Path]:
    base = run_dir / rec.CHANNELS_DIR
    return sorted(p for p in base.iterdir() if p.is_file()) if base.is_dir() else []


def is_empty_marker(path: Path) -> bool:
    """Whether a `<name>.none` file holds the empty marker (or nothing), so no secret can be in it."""
    limit = len(rec.EMPTY_MARKER) + 8  # room for a CRLF or stray spaces around the marker
    try:
        with path.open("rb") as handle:
            data = handle.read(limit + 1)
    except OSError:
        return False
    return len(data) <= limit and data.strip() in (b"", rec.EMPTY_MARKER.strip().encode("utf-8"))


def is_link(path: Path) -> bool:
    return path.is_symlink() or is_junction(path)


def is_junction(path: Path) -> bool:
    """A Windows directory junction: `os.path.isjunction`, which Python 3.11 does not have."""
    if hasattr(os.path, "isjunction"):
        return os.path.isjunction(path)
    try:
        return (
            getattr(os.lstat(path), "st_reparse_tag", 0) == 0xA0000003
        )  # IO_REPARSE_TAG_MOUNT_POINT
    except (OSError, ValueError):
        return False


def wrapper_files(run_dir: Path, record: dict) -> tuple[set[str], str | None]:
    """The run-folder paths the wrapper wrote or the record names, and the criterion copy's path
    when the harness changed it."""
    keep = {rec.RECORD_FILE}
    for entry in ((record.get("end") or {}).get("channels") or {}).values():
        # An entry whose placement failed outright names a file that was never scanned.
        if isinstance(entry, dict) and entry.get("path") and "error" not in entry:
            keep.add(entry["path"])
    ignore = run_dir / exp_store.UNPLACED_DIR / ".gitignore"
    try:
        if not is_link(ignore) and ignore.read_bytes().strip() == b"*":  # "*\r\n" on Windows
            keep.add(f"{exp_store.UNPLACED_DIR}/.gitignore")
    except OSError:
        pass
    changed = None
    criterion = record["start"].get("criterion")
    if criterion:
        copy = run_dir / criterion["copy"]
        try:
            if not is_link(copy) and rec.sha256_file(copy) == criterion["sha256"]:
                keep.add(criterion["copy"])
            else:
                changed = criterion["copy"]
        except OSError:
            changed = criterion["copy"]
    return keep, changed


def clear_unplaced(run_dir: Path) -> dict[str, str]:
    """Move a harness-made `unplaced` that is a link or a file aside, so that nothing the wrapper
    keeps out of git goes through it into a tracked folder. Called before placement and
    again by `keep_stray`; returns {its name in the run folder now: "unplaced"}."""
    folder = run_dir / exp_store.UNPLACED_DIR
    if not is_link(folder) and (folder.is_dir() or not os.path.lexists(folder)):
        return {}
    aside = run_dir / f"{exp_store.UNPLACED_DIR}.{os.urandom(4).hex()}"
    try:
        os.replace(folder, aside)
    except OSError as exc:
        rec.stderr_print(
            f"exp run: warning: {exp_store.UNPLACED_DIR} is not a folder and could not be moved: {exc}"
        )
        try:
            remove_file(folder)
        except OSError:
            pass
        return {}
    return {aside.name: exp_store.UNPLACED_DIR}


def stray_root(run_dir: Path) -> str:
    """The folder under `unplaced/` stray files go to: `stray`, or `stray-1`… when the harness put a
    file or a link at that name."""
    base, n = run_dir / exp_store.UNPLACED_DIR, 0
    while True:
        name = STRAY_DIR if n == 0 else f"{STRAY_DIR}-{n}"
        path = base / name
        if not os.path.lexists(path) or (path.is_dir() and not is_link(path)):
            return name
        n += 1


def remove_file(path: Path) -> None:
    """Delete a file or a link; never a real folder."""
    try:
        os.unlink(path)
    except OSError:
        if not is_link(path):
            raise
        os.rmdir(path)  # a directory link or junction on Windows


def keep_stray(run_dir: Path, record: dict, aside: dict[str, str] | None = None) -> list[dict]:
    """Move every run-folder file the harness wrote that is not a placed channel into
    `unplaced/stray/`, git-ignored, unscanned. Called once the channels are placed, with
    the record whose `end.channels` names them and what `clear_unplaced` moved aside before
    placement; returns the record's `end.stray`, by path. A file that cannot be moved is deleted;
    one that cannot be deleted either stays, named in the record and on stderr."""
    keep, changed = wrapper_files(run_dir, record)
    aside = {**(aside or {}), **clear_unplaced(run_dir)}
    root = stray_root(run_dir)
    home = (
        run_dir.resolve() / exp_store.UNPLACED_DIR / root
    )  # spelled out: resolving it would follow a link
    found: list[tuple[str, str, bool]] = []
    for top, dirs, files in os.walk(run_dir):
        top_dir = Path(top)
        links = [d for d in dirs if is_link(top_dir / d)]
        dirs[:] = [d for d in dirs if d not in links]  # a link is moved, never followed
        for name in [*files, *links]:
            path = (top_dir / name).relative_to(run_dir).as_posix()
            if path not in keep:
                reason = CRITERION_CHANGED if path == changed else NOT_A_CHANNEL
                found.append((path, reason, is_link(top_dir / name)))
    host = socket.gethostname()
    out = []
    # Links first, so no move goes through one; then longest path first, since a stray file's new
    # home may be another stray file's old one.
    for path, reason, _ in sorted(found, key=lambda f: (not f[2], -len(f[0]))):
        source, origin = run_dir / path, aside.get(path, path)
        stored = f"{exp_store.UNPLACED_DIR}/{root}/{origin}"
        target = run_dir / stored
        try:
            for step in ("mkdir", "replace"):  # checked before either: a link may have appeared
                if not target.parent.resolve().is_relative_to(home):
                    raise OSError(f"{stored} leads out of {exp_store.UNPLACED_DIR}/{root}")
                if step == "mkdir":
                    target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
        except OSError as exc:
            out.append(drop(source, origin, reason, host, exc))
            continue
        entry = {"from": origin, "path": stored}
        try:
            if is_link(target):
                entry["symlink"] = True
            else:
                entry.update(bytes=target.stat().st_size, sha256=rec.sha256_file(target))
        except OSError:
            pass  # moved; what it holds is past reading
        rec.stderr_print(
            f"exp run: {origin} {STRAY_SAYS[reason]}; kept out of git in {stored} on {host}"
        )
        out.append({**entry, "reason": reason, "host": host})
    unplaced = run_dir / exp_store.UNPLACED_DIR
    if unplaced.is_dir() and not is_link(unplaced):
        (unplaced / ".gitignore").write_text(
            "*\n", encoding="utf-8"
        )  # as exp_store.unplace writes it
    if found:
        remove_empty(run_dir, {run_dir, run_dir / rec.CHANNELS_DIR})
    return sorted(out, key=lambda e: e["from"])


def drop(source: Path, origin: str, reason: str, host: str, exc: OSError) -> dict:
    """A stray file that could not be moved: deleted, so its bytes do not stay in a tracked path."""
    try:
        remove_file(source)
    except OSError as again:
        rec.stderr_print(
            f"exp run: warning: {origin} {STRAY_SAYS[reason]} and could not be kept out of git: "
            f"{exc}; deleting it failed too: {again}"
        )
        return {
            "from": origin,
            "error": f"{rec.error_text(exc)}; delete: {rec.error_text(again)}",
            "reason": reason,
            "host": host,
        }
    rec.stderr_print(
        f"exp run: warning: {origin} {STRAY_SAYS[reason]} and could not be moved ({exc}); deleted it"
    )
    return {
        "from": origin,
        "removed": True,
        "error": rec.error_text(exc),
        "reason": reason,
        "host": host,
    }


def remove_empty(folder: Path, protected: set[Path]) -> None:
    """Remove the folders below `folder` that the stray moves left empty; links are not entered."""
    try:
        children = list(folder.iterdir())
    except OSError:
        return
    for child in children:
        if child.is_dir() and not is_link(child):
            remove_empty(child, protected)
    if folder not in protected:
        try:
            folder.rmdir()  # fails, and is meant to, while anything is left in it
        except OSError:
            pass


def keep_local(
    item: Path, run_dir: Path, cls: str, settings: rec.Settings, target: str, reason: str
) -> dict:
    """Keep a channel out of git and the stores, in `unplaced/`, after the class budget every
    channel gets (D18): over it, the channel is down-sampled or refused as `exp_store` would."""
    name = item.name.split(".", 1)[0]
    budget = exp_store.apply_budget(item, name, cls, settings.storage)
    if budget and budget["action"] == "refused":
        rec.stderr_print(
            f"exp run: channel {item.name} refused: {budget['original_bytes']} bytes, over the "
            f"{cls} budget of {budget['limit']}; its size and hash are kept in the record"
        )
        return {"refused": True, "budget": budget}
    entry = exp_store.unplace(item, run_dir, target, reason)
    if budget:
        entry["budget"] = budget
    return entry


def redact_channels(
    run_dir: Path, settings: rec.Settings, redaction: Redaction
) -> tuple[dict, dict, dict, dict]:
    """Redact in place every channel bound to leave the device. Returns, by file name, the
    channels to keep local (target, reason), the redaction logs and the sha256 of each channel
    cleared to leave; and the routes that send the personal channels to the personal store."""
    keep: dict[str, tuple[str, str]] = {}
    route: dict[str, str] = {}
    outgoing: list[tuple[Path, str, str]] = []
    for item in channel_files(run_dir):
        if item.name.endswith(rec.EMPTY_SUFFIX):
            continue
        name = item.name.split(".", 1)[0]
        target = destination(name, item.stat().st_size, settings, redaction)
        if target is None:
            keep[item.name] = (redaction.personal_store or rec.RUN_FOLDER, PERSONAL_REASON)
            continue
        if name in redaction.personal:
            route[name] = target
        if not leaves_device(target, settings):
            continue
        why = unscannable(item)
        if why:
            keep[item.name] = (target, f"not scannable: {why}")
            continue
        outgoing.append((item, name, target))

    logs: dict[str, dict] = {}
    cleared: dict[str, str] = {}
    if not outgoing:
        return keep, logs, cleared, route
    scanner, why = find_scanner()
    try:
        with tempfile.TemporaryDirectory(prefix="exp-redact-", ignore_cleanup_errors=True) as work:
            if scanner is None:
                raise ScanError(f"no secret scanner ({why})")
            found = scan(scanner, [item for item, _, _ in outgoing], Path(work))
            changed = []
            for item, name, _ in outgoing:
                if found[item]:
                    log = redact(item, found[item], redaction.allow.get(name, set()))
                    logs[item.name] = log
                    if log["removed"]:
                        changed.append(item)
            left = scan(scanner, changed, Path(work)) if changed else {}
            for item, name, target in outgoing:
                allowed_rules = redaction.allow.get(name, set())
                if any(f.get("RuleID") not in allowed_rules for f in left.get(item, [])):
                    keep[item.name] = (
                        target,
                        "not stored: a finding was still there after redaction",
                    )
                    logs.pop(item.name, None)
                else:
                    cleared[item.name] = rec.sha256_file(item)
    except (ScanError, OSError) as exc:
        rec.stderr_print(f"exp run: the secret scan did not run: {exc}")
        for item, _, target in outgoing:
            keep[item.name] = (target, f"not scanned: {rec.error_text(exc)}")
        return keep, {}, {}, route
    if logs:
        version = scanner_version(scanner)
        logs = {name: {"scanner": version, **log} for name, log in logs.items()}
    return keep, logs, cleared, route


def place_channels(run_dir: Path, run_id: str, cls: str, settings: rec.Settings) -> dict:
    """`exp_store.place_channels`, after redaction: the record's `end.channels`. Each channel is
    kept local, or placed only when its bytes are still the ones the scan cleared."""
    redaction = load(settings)
    keep, logs, cleared, route = redact_channels(run_dir, settings, redaction)
    if route:
        storage = dataclasses.replace(settings.storage, route={**settings.storage.route, **route})
        settings = dataclasses.replace(settings, storage=storage)

    def before(item: Path, name: str) -> dict:
        if item.name in keep:
            return keep_local(item, run_dir, cls, settings, *keep[item.name])
        if item.name.endswith(rec.EMPTY_SUFFIX):
            if not is_empty_marker(item):
                return keep_local(item, run_dir, cls, settings, rec.RUN_FOLDER, MARKER_REASON)
        else:
            target = destination(name, item.stat().st_size, settings, redaction)
            if target is None:
                return keep_local(
                    item,
                    run_dir,
                    cls,
                    settings,
                    redaction.personal_store or rec.RUN_FOLDER,
                    PERSONAL_REASON,
                )
            if leaves_device(target, settings) and cleared.get(item.name) != rec.sha256_file(item):
                return keep_local(item, run_dir, cls, settings, target, LATE_REASON)
        entry = exp_store.place_one(item, name, run_id, cls, settings, run_dir)
        if item.name in logs:
            entry["redaction"] = logs[item.name]
        return entry

    return exp_store.place_channels(run_dir, run_id, cls, settings, before)
