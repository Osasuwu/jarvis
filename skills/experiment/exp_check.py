"""The record checker: what is checkable on a run's files, checked as code.

A finding names its case, one of CASES. Every finding fails `exp check` (exit 1);
the advisory hook that also runs this check, and each case's enforcement level, are `exp_advisory.py`.

An in-flight run (the wrapper still running, or killed before it could finalise) is valid (D15):
its channels are written at the end, so only they go unchecked; what `exp run` writes at start
(schema version, index file, context, criterion) is checked as for any run.

The stored analysis (`exp_analysis.py`): the hook and a plain `exp check` only hash its
files and never execute the stored script; only `exp check RUN_ID... --reproduce` re-runs it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import exp_analysis
import exp_judge
import exp_limits
import exp_reach
import exp_record as rec

# The judgement's cases (class floor, re-run reason, press) are exp_judge.CASES.
CASES = (
    "unreadable",
    "unknown-schema-version",
    "no-index-file",
    "skipped-index-entry",
    "budget-unusable-entry",
    "no-record",
    "confirmed-without-criterion",
    "missing-context-field",
    "missing-channel",
    "empty-channel",
    exp_reach.CASE,
    *exp_analysis.CASES,
)
# Statuses whose channels are final, so the manifest's channels must all be there.
FINAL = ("finished", "failed")


@dataclass(frozen=True)
class Finding:
    run_id: str
    case: str
    detail: str

    def __str__(self) -> str:
        return f"{self.run_id}: {self.case}: {self.detail}"


def versions_text() -> str:
    return ", ".join(str(v) for v in sorted(rec.supported_versions()))


def parse(path: Path, run_id: str, what: str, out: list[Finding]) -> tuple[bool, object]:
    """(parsed, the JSON value); a file that does not parse is an `unreadable` finding."""
    try:
        return True, rec.read_json(path)
    except (OSError, ValueError) as exc:  # ValueError: bad JSON, or bytes that are not UTF-8
        out.append(Finding(run_id, "unreadable", f"{what} {path.name}: {exc}"))
        return False, None


def versioned(data: dict, run_id: str, what: str, out: list[Finding]) -> bool:
    if data.get("schema_version") in rec.supported_versions():
        return True
    out.append(
        Finding(
            run_id,
            "unknown-schema-version",
            f"{what} schema_version {data.get('schema_version')} (supported: {versions_text()})",
        )
    )
    return False


def read_record(path: Path, run_id: str, out: list[Finding]) -> dict | None:
    parsed, data = parse(path, run_id, "record", out)
    if not parsed:
        return None
    if not isinstance(data, dict):
        out.append(
            Finding(
                run_id,
                "unreadable",
                f"record {path.name}: not a JSON object ({type(data).__name__})",
            )
        )
        return None
    return data if versioned(data, run_id, "record", out) else None


def check_index(path: Path, run_id: str, out: list[Finding]) -> None:
    """The index file by the index reader's own rule: a file it skips is a finding, since the
    run is then missing from its key's earlier runs, and from the budget's count. A file it keeps is
    then read by the budget's own rule, `exp_limits.usage_seconds`: an agent-started entry it
    cannot read is a finding, since `exp run` starts past it without counting it (fail-open on
    purpose), so both name the same entries for the same reason. Its schema version is
    checked apart."""
    parsed, data = parse(path, run_id, "index", out)
    if not parsed:
        return
    if skipped := rec.index_skip_reason(data):
        detail = (
            f"index {path.name}: {skipped}; `exp lookup`, the rerun check and the budget skip it"
        )
        out.append(Finding(run_id, "skipped-index-entry", detail))
    elif isinstance(data, dict):
        try:
            exp_limits.usage_seconds(data, datetime.now(timezone.utc))
        except exp_limits.UnusableEntry as exc:
            detail = f"index {path.name}: {exc}; `exp run` does not count it against the limits"
            out.append(Finding(run_id, "budget-unusable-entry", detail))
    if isinstance(data, dict):
        versioned(data, run_id, "index", out)


def is_empty(value) -> bool:
    return value is None or value == "" or value == [] or value == {}


def kept_elsewhere(record: dict) -> set[str]:
    """Channels the record places outside `channels/`: in a store, unplaced, or refused."""
    recorded = (record.get("end") or {}).get("channels") or {}
    return {
        name.split(".", 1)[0]  # a key is the channel name, or its file name when two files share it
        for name, entry in recorded.items()
        if isinstance(entry, dict)
        and ("store" in entry or "unplaced" in entry or entry.get("refused"))
    }


def check_channels(
    settings: rec.Settings, run_id: str, run_dir: Path, record: dict
) -> list[Finding]:
    out = []
    base = run_dir / rec.CHANNELS_DIR
    files = sorted(p for p in base.iterdir() if p.is_file()) if base.is_dir() else []
    elsewhere = kept_elsewhere(record)
    for name in settings.channels:
        mine = [p for p in files if p.name.split(".", 1)[0] == name]
        if not mine and name in elsewhere:
            continue
        if not mine:
            out.append(Finding(run_id, "missing-channel", name))
            continue
        for path in mine:
            if not path.name.endswith(rec.EMPTY_SUFFIX) and path.stat().st_size == 0:
                where = f"{rec.CHANNELS_DIR}/{path.name}"
                marker = f"{rec.CHANNELS_DIR}/{name}{rec.EMPTY_SUFFIX}"
                out.append(
                    Finding(
                        run_id,
                        "empty-channel",
                        f'{name} ({where} is 0 bytes; write {marker} with "0 events")',
                    )
                )
    return out


def check_run(settings: rec.Settings, run_id: str, reproduce: bool = False) -> list[Finding]:
    out: list[Finding] = []
    run_dir = settings.run_dir(run_id)
    record_path = run_dir / rec.RECORD_FILE
    index_path = settings.index_file(run_id)
    if not record_path.is_file():
        # The index file of a run with no folder is still read by `exp run`'s budget, so
        # it is checked as any other.
        out.append(Finding(run_id, "no-record", rec.rel(record_path, settings.root)))
        if index_path.is_file():
            check_index(index_path, run_id, out)
        return out
    record = read_record(record_path, run_id, out)
    if not index_path.is_file():
        out.append(Finding(run_id, "no-index-file", rec.rel(index_path, settings.root)))
    else:
        check_index(index_path, run_id, out)
    if record is None:
        return out

    verdict = record.get("verdict") or {}
    if verdict.get("value") == "confirmed":
        start = record.get("start") or {}
        has_hash = bool((start.get("criterion") or {}).get("sha256"))
        if not has_hash or record.get("class") != "confirmatory":
            out.append(
                Finding(
                    run_id,
                    "confirmed-without-criterion",
                    'verdict "confirmed" without a criterion hash written at run start'
                    if not has_hash
                    else f'verdict "confirmed" on a run that is {record.get("class")}',
                )
            )

    context = record.get("context") or {}
    for name in settings.context_fields:
        if name not in context:
            out.append(Finding(run_id, "missing-context-field", f"{name} is missing"))
        elif is_empty(context[name]):
            out.append(Finding(run_id, "missing-context-field", f"{name} is empty"))

    if record.get("status") in FINAL:
        out.extend(check_channels(settings, run_id, run_dir, record))
    if unreachable := exp_reach.finding(settings.root, record):
        out.append(Finding(run_id, exp_reach.CASE, unreachable))
    out.extend(
        Finding(run_id, case, detail)
        for case, detail in exp_judge.findings(record, settings, run_id)
    )
    analysis = exp_analysis.findings(settings, run_id, run_dir, record, reproduce)
    out.extend(Finding(run_id, case, detail) for case, detail in analysis)
    return out


def all_run_ids(settings: rec.Settings) -> list[str]:
    """Every run with a folder, and every index file, so a lone side of either is seen."""
    ids = set()
    if settings.runs_dir.is_dir():
        ids |= {p.name for p in settings.runs_dir.iterdir() if p.is_dir()}
    if settings.index_dir.is_dir():
        ids |= {p.stem for p in settings.index_dir.glob("*.json")}
    return sorted(ids)


def check(
    settings: rec.Settings, run_ids: list[str] | None = None, *, reproduce: bool = False
) -> tuple[list[Finding], int]:
    """(findings, number of runs checked). `reproduce` re-runs each stored analysis script;
    off, as the hook and a plain `exp check` call it, nothing stored is executed."""
    ids = run_ids or all_run_ids(settings)
    out: list[Finding] = []
    for run_id in ids:
        out.extend(check_run(settings, run_id, reproduce))
    return out, len(ids)
