"""The analysis behind a verdict, stored with its run and re-runnable from its channels.

Part of the shared experiment layer. After the run and before the
judgement, `exp analyze` runs one self-contained Python script over a copy of the run's stored
channels and keeps, under the run folder, a copy of the script and the files it wrote that the
command names: tables and text (`--output`) and figures (`--figure`). The record's `analysis` key
names them with their sha256 (its shape: `exp_record.py`).

The script is run as `sys.executable <copy> [ARG]...` in an empty temp folder (the copy in its own
`script/` subfolder there, so no script name meets the folder's other entries), with
`EXP_RUN_ID`, `EXP_CHANNELS_DIR` (copies of the channels, by their placed file names) and
`EXP_ANALYSIS_DIR` (an empty folder it writes its files into) set, stdout and stderr written to
files there, killed after `TIMEOUT` seconds. Nothing it does reaches the run folder: only the
named files are copied in, after the checks below. It counts in neither of `exp_limits`' budgets.

Where the files go:

- `analysis/` beside the record: the script copy, and each output and figure bound for git.
- `unplaced/analysis/`, git-ignored as `unplaced/` is: an output or figure that cannot be scanned
  (not UTF-8 text), and every output and figure of an analysis that read a host-local input (a
  channel kept in `unplaced/`, or a personal channel), so nothing derived from a channel kept out
  of git reaches git. These are recorded with `local: true`.

With `summary_in_git` (the default), what goes to `analysis/` passes the gitleaks scan channels
pass (`exp_redact.scan`). A finding, no scanner or a failed scan refuses the whole analysis, with
nothing stored: a redaction would change the bytes the re-run is compared with. An unscannable
script is refused too.

Which runs owe an analysis: those whose class at start is in `REQUIRED_CLASSES`, fixed by
`exp run` as `start.analysis_required`, so a run demoted with `exp exploratory` still owes it. A
record written before that key existed owes none. `exp verdict --no-analysis REASON`
records why a run that owes one has none.

`findings` is the checker's part (`exp_check.py`). Its cheap part, which the hook and a plain
`exp check` run, hashes the stored files and never executes the script: `analysis-missing`,
`analysis-changed`. Only `exp check RUN_ID... --reproduce` re-runs the stored script with the
recorded args on the stored channels: `analysis-not-reproducing` when an output's bytes differ (or
it was not written) or a figure was not re-made or is empty, `analysis-unrunnable` when the re-run
cannot happen or fails. A figure's bytes are not compared; an output's are, byte for byte.
"""

from __future__ import annotations

import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

import exp_limits
import exp_record as rec
import exp_redact
import exp_store

ANALYSIS_DIR = "analysis"
LOCAL_DIR = f"{exp_store.UNPLACED_DIR}/{ANALYSIS_DIR}"
REQUIRED_CLASSES = ("confirmatory",)
TIMEOUT = exp_limits.CHEAP_SECONDS  # seconds for one run of the analysis script
MISSING = "analysis-missing"
CHANGED = "analysis-changed"
NOT_REPRODUCING = "analysis-not-reproducing"
UNRUNNABLE = "analysis-unrunnable"
CASES = (MISSING, CHANGED, NOT_REPRODUCING, UNRUNNABLE)
KINDS = ("outputs", "figures")
TAIL = 5  # lines of the script's stderr shown when it fails


class AnalysisError(rec.ExpError):
    """The analysis cannot be stored or re-run; nothing was written."""


@dataclass(frozen=True)
class Input:
    path: Path  # where the stored channel is on this device
    name: str  # its placed file name
    sha256: str
    local: bool  # kept in the run folder's git-ignored unplaced/
    host: str | None  # for a local one, the host that kept it


def required(cls: str) -> bool:
    return cls in REQUIRED_CLASSES


def channel_path(entry: dict, run_dir: Path, settings: rec.Settings) -> Path:
    """The file of a channel entry that `exp_store.verify_channel` has passed."""
    if "store" in entry:
        root, _ = exp_store.verify_store(settings.storage.stores[entry["store"]])
        return root / entry["address"]
    return run_dir / entry["path"]


def inputs(settings: rec.Settings, run_id: str, record: dict) -> tuple[dict[str, Input], list[str]]:
    """The run's stored channels as analysis inputs, by channel key, and the reasons any of them
    cannot be one. Each is resolved by the reader's own rule, `exp_store.verify_channel`: one it
    passes, or a present, hash-checked one kept in `unplaced/`, is an input; an empty or refused
    channel is skipped; every other is a reason."""
    run_dir = settings.run_dir(run_id)
    found: dict[str, Input] = {}
    reasons: list[str] = []
    channels = (record.get("end") or {}).get("channels") or {}
    for key, entry in sorted(channels.items()):
        if not isinstance(entry, dict):
            reasons.append(f"channel {key}: not a JSON object in the record")
            continue
        if "events" in entry or entry.get("refused"):
            continue
        try:
            problem = exp_store.verify_channel(entry, run_dir, settings)
        except (OSError, KeyError, TypeError) as exc:
            reasons.append(f"channel {key}: could not be verified ({type(exc).__name__}: {exc})")
            continue
        local = bool(entry.get("unplaced"))
        if problem is not None and not (problem[0] == "unplaced" and "error" not in entry):
            reasons.append(f"channel {key}: {problem[0]}: {problem[1]}")
            continue
        path = channel_path(entry, run_dir, settings)
        host = (entry.get("unplaced") or {}).get("host") if local else None
        found[key] = Input(path, path.name, entry["sha256"], local, host)
    return found, reasons


def kill_rest(child: subprocess.Popen) -> None:
    """Kill what the script left running in its process group, so nothing writes after the read."""
    if os.name != "nt":
        exp_limits.kill_tree(child)


def execute(
    script: Path, args: list[str], found: dict[str, Input], work: Path, run_id: str
) -> tuple[int, dict | None, Path]:
    """Run a copy of `script` on copies of the inputs in the empty folder `work`: (exit code, the
    kill entry or None, the folder it wrote its files into). Never writes inside the run folder."""
    channels, out = work / rec.CHANNELS_DIR, work / "out"
    channels.mkdir()
    out.mkdir()
    for key, item in found.items():
        copy = channels / item.name
        shutil.copyfile(item.path, copy)
        if rec.sha256_file(copy) != item.sha256:
            raise AnalysisError(
                f"channel {key}: its copy's hash differs from the recorded {item.sha256[:12]}"
            )
    # In its own folder: a script named `out`, `channels`, `stdout.txt` or `stderr.txt` meets nothing.
    (work / "script").mkdir()
    copy = work / "script" / script.name
    shutil.copyfile(script, copy)
    env = dict(
        os.environ, EXP_RUN_ID=run_id, EXP_CHANNELS_DIR=str(channels), EXP_ANALYSIS_DIR=str(out)
    )
    with (work / "stdout.txt").open("wb") as stdout, (work / "stderr.txt").open("wb") as stderr:
        try:
            child = subprocess.Popen(
                [sys.executable, str(copy), *args],
                cwd=work,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=stdout,
                stderr=stderr,
                **exp_limits.popen_kwargs(TIMEOUT),
            )
        except OSError as exc:
            raise AnalysisError(f"the script could not start: {exc}") from exc
        try:
            code, killed = exp_limits.wait(child, TIMEOUT)
        except KeyboardInterrupt:
            # Its own process group on POSIX: the terminal's Ctrl-C never reached it.
            exp_limits.kill_tree(child)
            child.wait()
            raise
        kill_rest(child)
    return code, killed, out


def stderr_tail(work: Path) -> str:
    try:
        lines = (work / "stderr.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    return ("; its stderr ends: " + " | ".join(lines[-TAIL:])) if lines else ""


def ran_wrong(code: int, killed: dict | None, work: Path) -> str | None:
    if killed:
        return f"the script was killed at the {killed['limit_seconds']}s limit"
    if code != 0:
        return f"the script exited {code}{stderr_tail(work)}"
    return None


def plain_name(name: str) -> bool:
    return bool(name) and name not in (".", "..") and "/" not in name and "\\" not in name


def check_names(script: Path, named: list[tuple[str, str]]) -> None:
    seen = {script.name}
    for kind, name in named:
        if not plain_name(name):
            raise AnalysisError(f"--{kind[:-1]} {name!r}: give a plain file name, with no folder")
        if name in seen:
            clash = "the script's name" if name == script.name else "another --output or --figure"
            raise AnalysisError(f"--{kind[:-1]} {name!r}: the same name as {clash}")
        seen.add(name)


def written(out: Path, name: str) -> bool:
    path = out / name
    return path.is_file() and not path.is_symlink()


def unnamed(out: Path, names: set[str]) -> list[str]:
    """Files the script wrote that no flag names, as paths under its output folder."""
    paths = (p.relative_to(out).as_posix() for p in out.rglob("*") if not p.is_dir())
    return sorted(path for path in paths if path not in names)


def scan_for_git(settings: rec.Settings, files: dict[str, Path], work: Path) -> None:
    """Refuse when any of these files, bound for git, has a secret-scan finding or cannot be scanned."""
    scanner, why = exp_redact.find_scanner()
    if scanner is None:
        raise AnalysisError(f"no secret scanner ({why}): nothing stored")
    folder = work / "scan"
    folder.mkdir()
    paths = list(files.values())
    try:
        found = exp_redact.scan(scanner, paths, folder)
    except (exp_redact.ScanError, OSError) as exc:
        raise AnalysisError(f"the secret scan failed ({exc}): nothing stored") from exc
    for label, path in files.items():
        for finding in found.get(path, []):
            raise AnalysisError(
                f"secret-scan finding in {label} (rule {finding.get('RuleID', 'unknown')}, line "
                f"{finding.get('StartLine')}): nothing stored; remove it from what the script writes"
            )


def store(
    settings: rec.Settings,
    run_id: str,
    record: dict,
    script: Path,
    args: list[str],
    outputs: list[str],
    figures: list[str],
    before_place: Callable[[], None] | None = None,
    commit: Callable[[dict], None] | None = None,
) -> dict:
    """Run the script, check what it wrote and store it under the run folder; the record's
    `analysis` value. Refuses, storing nothing, on any problem. `before_place` is called once every
    check has passed and before anything in the run folder changes: the script may have run for
    up to `TIMEOUT`, so the caller re-reads the record there, and may refuse by raising. `commit`
    is called with the `analysis` value once the new files are in place and checked, to save the
    record: if it raises, the stored analysis is put back as it was (`place`)."""
    named = [("outputs", n) for n in outputs] + [("figures", n) for n in figures]
    if not named:
        raise AnalysisError("name at least one --output or --figure the script writes")
    if not script.is_file():
        raise AnalysisError(f"no such script: {script}")
    check_names(script, named)
    found, reasons = inputs(settings, run_id, record)
    if reasons:
        raise AnalysisError(
            "the analysis would not read the stored channels: " + "; ".join(reasons)
        )
    personal = exp_redact.load(settings).personal
    host_local = any(i.local or key.split(".", 1)[0] in personal for key, i in found.items())
    run_dir = settings.run_dir(run_id)
    with tempfile.TemporaryDirectory(prefix="exp-analysis-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        # A snapshot taken before the run: what is stored is the script that ran, whatever its
        # file holds by the time the run ends.
        stage = work / "stage"
        stage.mkdir()
        shutil.copyfile(script, stage / script.name)
        ran = rec.sha256_file(stage / script.name)
        (work / "run").mkdir()
        code, killed, out = execute(stage / script.name, args, found, work / "run", run_id)
        if why := ran_wrong(code, killed, work / "run"):
            raise AnalysisError(f"{why}: nothing stored")
        for _, name in named:
            if not written(out, name):
                raise AnalysisError(
                    f"the script did not write {name} into $EXP_ANALYSIS_DIR: nothing stored"
                )
        if extra := unnamed(out, {name for _, name in named}):
            rec.stderr_print(
                f"exp analyze: not stored, no --output or --figure names them: {', '.join(extra)}"
            )
        # A snapshot: what is checked and stored is these copies, whatever the folder holds later.
        for _, name in named:
            shutil.copyfile(out / name, stage / name)
        local: set[str] = set()
        if settings.storage.summary_in_git:
            if why := exp_redact.unscannable(stage / script.name):
                raise AnalysisError(
                    f"the script cannot be scanned for secrets ({why}): nothing stored"
                )
            for _, name in named:
                if host_local or exp_redact.unscannable(stage / name):
                    local.add(name)
            to_scan = {f"the script {script.name}": stage / script.name}
            to_scan |= {name: stage / name for _, name in named if name not in local}
            scan_for_git(settings, to_scan, work)
        elif host_local:
            local = {name for _, name in named}
        hashes = {
            name: rec.sha256_file(stage / name) for name in [script.name, *(n for _, n in named)]
        }
        if hashes[script.name] != ran:
            raise AnalysisError(
                f"the staged copy of {script.name} changed while the script ran: nothing stored"
            )
        if before_place is not None:
            before_place()
        analysis = {
            "at": rec.now(),
            "script": {"path": f"{ANALYSIS_DIR}/{script.name}", "sha256": hashes[script.name]},
            "args": list(args),
            **{kind: [] for kind in KINDS},
            "inputs": {key: {"sha256": i.sha256, "local": i.local} for key, i in found.items()},
            "environment": rec.environment(),
        }
        for kind, name in named:
            where = LOCAL_DIR if name in local else ANALYSIS_DIR
            analysis[kind].append(
                {
                    "name": name,
                    "path": f"{where}/{name}",
                    "bytes": (stage / name).stat().st_size,
                    "sha256": hashes[name],
                    "local": name in local,
                }
            )
        place(
            run_dir,
            stage,
            script.name,
            named,
            local,
            hashes,
            lambda: commit(analysis) if commit else None,
        )
    return analysis


def analysis_folder(folder: Path) -> bool | None:
    """True for a folder `place` may replace, None when nothing is there, False for anything else
    (a file or a link: never the analysis, and never removed)."""
    if folder.is_symlink():
        return False
    if not folder.exists():
        return None
    return folder.is_dir()


def place(
    run_dir: Path,
    stage: Path,
    script: str,
    named: list[tuple[str, str]],
    local: set[str],
    hashes: dict[str, str],
    commit: Callable[[], None],
) -> None:
    """Replace `analysis/` and `unplaced/analysis/` whole with the staged files, or change nothing.

    The new folders are written beside the old ones and hash-checked, then swapped in (the old
    ones set aside), checked again at their places, and `commit` saves the record. Any failure up
    to the end of `commit` puts the old folders back and removes the new ones; only then are the
    old ones removed. A file or link at either path is not an analysis: it is never removed (a
    binary channel named `analysis` is kept by `exp_store.unplace` as the file `unplaced/analysis`).
    """
    targets = {ANALYSIS_DIR: run_dir / ANALYSIS_DIR, LOCAL_DIR: run_dir / LOCAL_DIR}
    for where, folder in targets.items():
        if analysis_folder(folder) is False and (where == ANALYSIS_DIR or local):
            raise AnalysisError(
                f"{where} is not an analysis folder (a file or link is there; a channel named "
                f"{ANALYSIS_DIR!r} kept out of git is stored at {LOCAL_DIR}): nothing stored, nothing removed"
            )
    fresh: dict[str, Path] = {}  # new folders, not swapped in yet
    aside: list[tuple[Path, Path]] = []  # (place, where the old folder was set aside)
    swapped: list[Path] = []  # places that hold a new folder
    try:
        fresh[ANALYSIS_DIR] = Path(tempfile.mkdtemp(prefix=".analysis-new-", dir=run_dir))
        if local:
            unplaced = run_dir / exp_store.UNPLACED_DIR
            unplaced.mkdir(exist_ok=True)
            (unplaced / ".gitignore").write_text(
                "*\n", encoding="utf-8"
            )  # as exp_store.unplace writes it
            fresh[LOCAL_DIR] = Path(tempfile.mkdtemp(prefix=".analysis-new-", dir=unplaced))
        files = [(ANALYSIS_DIR, script)] + [
            (LOCAL_DIR if n in local else ANALYSIS_DIR, n) for _, n in named
        ]
        for where, name in files:
            shutil.copyfile(stage / name, fresh[where] / name)
            if rec.sha256_file(fresh[where] / name) != hashes[name]:
                raise AnalysisError(f"{where}/{name} changed while it was stored: nothing stored")
        for where, folder in targets.items():
            if analysis_folder(folder):
                old = folder.with_name(f".analysis-old-{os.urandom(6).hex()}")
                os.rename(folder, old)
                aside.append((folder, old))
            if where in fresh:
                os.rename(fresh[where], folder)
                swapped.append(folder)
                del fresh[where]
        for where, name in files:
            if rec.sha256_file(targets[where] / name) != hashes[name]:
                raise AnalysisError(f"{where}/{name} changed while it was stored: nothing stored")
        commit()
    except BaseException:
        for folder in swapped:
            shutil.rmtree(folder, ignore_errors=True)
        for folder, old in reversed(aside):
            os.rename(old, folder)
        for folder in fresh.values():
            shutil.rmtree(folder, ignore_errors=True)
        raise
    for _, old in aside:
        shutil.rmtree(old, ignore_errors=True)
        if old.exists():
            rec.stderr_print(
                f"exp analyze: the replaced analysis could not be removed: delete {old}"
            )


# --- the checker's part ---------------------------------------------------------------------------


def stored_path(value, prefixes: tuple[str, ...]) -> bool:
    """A recorded path that stays inside the run folder, under one of these folders."""
    if not isinstance(value, str) or "\\" in value:
        return False
    parts = PurePosixPath(value).parts
    return (
        not PurePosixPath(value).is_absolute()
        and ".." not in parts
        and any(
            value.startswith(p + "/") and len(parts) == len(PurePosixPath(p).parts) + 1
            for p in prefixes
        )
    )


def malformed(analysis) -> str | None:
    """Why a recorded `analysis` value is not the shape `store` writes, or None."""
    if not isinstance(analysis, dict):
        return f"not a JSON object ({type(analysis).__name__})"
    script = analysis.get("script")
    if (
        not isinstance(script, dict)
        or not stored_path(script.get("path"), (ANALYSIS_DIR,))
        or not isinstance(script.get("sha256"), str)
    ):
        return "script is not {path under analysis/, sha256}"
    if not isinstance(analysis.get("args"), list) or not all(
        isinstance(a, str) for a in analysis["args"]
    ):
        return "args is not a list of strings"
    for kind in KINDS:
        items = analysis.get(kind)
        if not isinstance(items, list):
            return f"{kind} is not a list"
        for item in items:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("name"), str)
                or not isinstance(item.get("sha256"), str)
                or not isinstance(item.get("local"), bool)
                or not stored_path(
                    item.get("path"), (LOCAL_DIR if item.get("local") else ANALYSIS_DIR,)
                )
                or PurePosixPath(item["path"]).name != item["name"]
            ):
                return f"an entry of {kind} is not {{name, path, bytes, sha256, local}}"
    found = analysis.get("inputs")
    if not isinstance(found, dict) or not all(
        isinstance(v, dict) and isinstance(v.get("sha256"), str) for v in found.values()
    ):
        return "inputs is not {channel key: {sha256, local}}"
    if not isinstance(analysis.get("environment"), dict):
        return "environment is not a JSON object"
    return None


def owes(record: dict) -> bool:
    """Whether the run owes an analysis it does not have."""
    start = record.get("start") or {}
    verdict = record.get("verdict") or {}
    if start.get("analysis_required") is not True or "analysis" in record:
        return False
    if record.get("status") not in ("finished", "failed") or verdict.get("no_analysis"):
        return False
    return not (record.get("timeout") and not record.get("verdict"))


def stored_files(analysis: dict) -> list[dict]:
    return [analysis["script"], *(item for kind in KINDS for item in analysis[kind])]


def changed(run_dir: Path, analysis: dict) -> list[str]:
    """Each stored analysis file that is gone or whose bytes differ from the record. A local one is
    checked only on the host that stored it."""
    here = (analysis.get("environment") or {}).get("host") == platform.node()
    out = []
    for item in stored_files(analysis):
        if item.get("local") and not here:
            continue
        path = run_dir / item["path"]
        if not path.is_file():
            out.append(f"{item['path']} is gone")
            continue
        found = rec.sha256_file(path)
        if found != item["sha256"]:
            out.append(f"{item['path']}: recorded {item['sha256'][:12]}, found {found[:12]}")
    return out


def moved_inputs(recorded: dict[str, str], stored: dict[str, str]) -> list[str]:
    """Each channel that differs between the inputs the analysis read and the stored channels."""
    out = []
    for key in sorted(recorded.keys() | stored.keys()):
        if key not in stored:
            out.append(f"channel {key}: read by the analysis, no longer stored")
        elif key not in recorded:
            out.append(f"channel {key}: stored, not read by the analysis")
        elif recorded[key] != stored[key]:
            out.append(
                f"channel {key}: read at {recorded[key][:12]}, stored now at {stored[key][:12]}"
            )
    return out


def reproduce_findings(
    settings: rec.Settings, run_id: str, run_dir: Path, record: dict, analysis: dict
) -> list[tuple[str, str]]:
    """Re-run the stored script on the stored channels and compare what it writes."""
    channels = (record.get("end") or {}).get("channels") or {}
    host = socket.gethostname()
    away = sorted(
        f"channel {key} is kept on {entry['unplaced'].get('host')}, not on {host}"
        for key, entry in channels.items()
        if key in analysis["inputs"]
        and isinstance(entry, dict)
        and isinstance(entry.get("unplaced"), dict)
        and entry["unplaced"].get("host") != host
    )
    if away:
        return [(UNRUNNABLE, "; ".join(away))]
    found, reasons = inputs(settings, run_id, record)
    if reasons:
        return [(UNRUNNABLE, "; ".join(reasons))]
    recorded = {key: value["sha256"] for key, value in analysis["inputs"].items()}
    if moved := moved_inputs(recorded, {key: i.sha256 for key, i in found.items()}):
        return [
            (
                UNRUNNABLE,
                "the stored channels are not the ones the analysis read: " + "; ".join(moved),
            )
        ]
    script = run_dir / analysis["script"]["path"]
    out_items = []
    with tempfile.TemporaryDirectory(prefix="exp-analysis-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        try:
            code, killed, out = execute(script, analysis["args"], found, work, run_id)
        except AnalysisError as exc:
            return [(UNRUNNABLE, str(exc))]
        if why := ran_wrong(code, killed, work):
            return [(UNRUNNABLE, why)]
        for item in analysis["outputs"]:
            name = item["name"]
            if not written(out, name):
                out_items.append(f"output {name} was not written")
                continue
            again = rec.sha256_file(out / name)
            if again != item["sha256"]:
                out_items.append(
                    f"output {name}: stored {item['sha256'][:12]}, re-made {again[:12]}"
                )
        for item in analysis["figures"]:
            name = item["name"]
            if not written(out, name):
                out_items.append(f"figure {name} was not re-made")
            elif (out / name).stat().st_size == 0:
                out_items.append(f"figure {name} was re-made empty")
    return [(NOT_REPRODUCING, detail) for detail in out_items]


def findings(
    settings: rec.Settings, run_id: str, run_dir: Path, record: dict, reproduce: bool
) -> list[tuple[str, str]]:
    """(case, detail) pairs for `exp check`; see the module docstring."""
    if owes(record):
        return [
            (
                MISSING,
                f"a run that started {record['start'].get('class')} owes a stored analysis: "
                "`exp analyze` it before the verdict, or `exp verdict --no-analysis REASON`",
            )
        ]
    if "analysis" not in record:
        return []
    analysis = record["analysis"]
    if why := malformed(analysis):
        return [("unreadable", f"record analysis: {why}")]
    if gone := changed(run_dir, analysis):
        return [(CHANGED, detail) for detail in gone]
    if not reproduce:
        return []
    return reproduce_findings(settings, run_id, run_dir, record, analysis)
