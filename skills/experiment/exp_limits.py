"""Limits on agent-started runs: the wall-clock kill, the compute budgets, the owner's yes (D14).

An agent may start a cheap run alone (≤1 h compute, ≤$5 tokens, no robot, no action in external
accounts); the wrapper kills an agent-started run at the cheap limit, refuses one that would exceed
a cumulative budget per day or per question key read from the index, and refuses one marked as using
a paid external API or a shared compute host (`cluster`) without a recorded owner yes.
The owner is whoever pays for the runs.

**Agent-started** means `CLAUDECODE` is set in the wrapper's environment: Claude Code sets it in
every shell it runs, so an agent cannot start a run without it short of unsetting it on purpose.
A run started any other way (a person, a batch script, a CI job) is
human-started: no kill unless `--time-limit` asks for one, no budget, no approval, never refused
(D4: launch paths are not refused). Its limits are recorded all the same.

**Budgets** are compute seconds of agent-started runs, read from the index files: an ended run
counts `ended_at - started_at`, a run still in flight (or killed before it could finalise) counts
the time since its start, capped at its own limit. The daily budget is a rolling 24 h window; the
per-key budget counts every agent-started run of the key. A new run would exceed a budget when
the used seconds plus its own limit (the most it may take) are above it, so a run with a shorter
`--time-limit` can still fit. The token part of "cheap" ($5) is not measured: the wrapper sees no
token use.

**The owner's yes** is a file in the approvals folder, written by `exp approve`, which refuses to
run in an agent session. It names the question key, the uses it covers and when it expires.

**What this does not hold.** These are guardrails with an audit trail, not a sandbox. They
stop a careless run, not a determined one; who started a run and who wrote an approval stay on record
for a reader to check (`start.limits.started_by`, the approval file's commit author).
The budgets and approvals are read from this checkout's index and approvals folder only: runs in
a parallel worktree or on another device count once their index files are merged here. A wrapper
that is itself killed with SIGKILL (not the run) leaves a POSIX run in its own process group,
unkilled; its in-flight index entry counts at most its limit against the budgets. On Windows the
run dies with the wrapper. How a run is ended: `exp_group.py`.

Settings: the optional `[limits]` table of `experiments/exp.toml` (`DEFAULTS` below). The record's
`start.limits` is `{started_by, wall_clock_seconds, uses, approval}`, copied into the index file;
a run killed at its limit ends `aborted` with `end.killed = {reason, limit_seconds}`.
"""

from __future__ import annotations

import argparse
import os
import secrets
import shlex
import signal
import subprocess
import tomllib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import exp_record as rec
import exp_store

AGENT_VAR = "CLAUDECODE"
USES = ("paid-api", "cluster")
CHEAP_SECONDS = 3600  # D14: cheap = at most 1 h of compute
DEFAULTS = {
    "wall_clock_seconds": CHEAP_SECONDS,
    "daily_seconds": 4 * 3600,
    "per_key_seconds": 8 * 3600,
}
APPROVALS_DIR = "experiments/approvals"
APPROVAL_HOURS = 24
DAY = timedelta(hours=24)


@dataclass(frozen=True)
class Limits:
    wall_clock_seconds: int
    daily_seconds: int
    per_key_seconds: int
    approvals_dir: Path


def load(root: Path) -> Limits:
    """The `[limits]` table, each value checked so that a typo fails at load rather than unlimits."""
    path = root / rec.SETTINGS_FILE
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8")).get("limits", {})
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise rec.ExpError(f"{rec.SETTINGS_FILE}: {exc}") from exc
    rec.known_keys(data, (*DEFAULTS, "approvals_dir"), f"{rec.SETTINGS_FILE} [limits]")
    values = {}
    for name, default in DEFAULTS.items():
        value = data.get(name, default)
        if not rec.is_count(value) or value == 0:
            raise rec.ExpError(
                f"{rec.SETTINGS_FILE} [limits]: {name} = {value!r}: a number of seconds above 0"
            )
        values[name] = value
    if values["wall_clock_seconds"] > CHEAP_SECONDS:
        raise rec.ExpError(
            f"{rec.SETTINGS_FILE} [limits]: wall_clock_seconds = {values['wall_clock_seconds']} is above the "
            f"cheap limit of {hm(CHEAP_SECONDS)}"
        )
    approvals = data.get("approvals_dir", APPROVALS_DIR)
    if not isinstance(approvals, str) or not approvals:
        raise rec.ExpError(f"{rec.SETTINGS_FILE} [limits]: approvals_dir must be a path")
    return Limits(approvals_dir=root / approvals, **values)


def started_by(env) -> str:
    return "agent" if env.get(AGENT_VAR) else "human"


def hm(seconds: float) -> str:
    minutes = int(seconds // 60)
    return f"{minutes // 60}h{minutes % 60:02d}m"


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text)


# --- the run's limits, decided before it starts ----------------------------------------------


def add_run_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--time-limit",
        type=int,
        metavar="SECONDS",
        help="kill the run after this many seconds (an agent-started run: at most the cheap limit, the default)",
    )
    parser.add_argument(
        "--uses",
        action="append",
        default=[],
        choices=USES,
        help="the run calls a paid external API or runs on a shared compute host (cluster); an agent-started run needs the owner's yes",
    )


class UnusableEntry(Exception):
    """An index entry the index reader keeps that the budget cannot read; the text says why."""


def parse_field(entry: dict, name: str) -> datetime:
    """An index entry's time field, with its time zone, or `UnusableEntry` naming the field."""
    try:
        at = parse_time(entry[name])
    except (TypeError, ValueError) as exc:
        raise UnusableEntry(f"{name} is not a time ({type(exc).__name__})") from None
    if at.tzinfo is None:
        raise UnusableEntry(f"{name} has no time zone")
    return at


def usage_seconds(entry: dict, now: datetime) -> tuple[datetime, datetime] | None:
    """The span an index entry's agent-started run occupies, or None when it does not count.
    Raises `UnusableEntry` naming the field when the entry has no span the budget can read."""
    limits = entry.get("limits")
    if limits is None:
        limits = {}
    if not isinstance(limits, dict):
        raise UnusableEntry(f"limits is not a JSON object ({type(limits).__name__})")
    if limits.get("started_by") != "agent":
        return None
    if "started_at" not in entry:
        raise UnusableEntry("no started_at")
    start = parse_field(entry, "started_at")
    end = parse_field(entry, "ended_at") if entry.get("ended_at") else None
    if end is None:  # in flight, or killed before it could finalise: at most its own limit
        cap = limits.get("wall_clock_seconds") or CHEAP_SECONDS
        if isinstance(cap, bool) or not isinstance(cap, (int, float)):
            raise UnusableEntry(f"wall_clock_seconds is not a number ({type(cap).__name__})")
        if cap < 0:
            raise UnusableEntry("wall_clock_seconds is below 0")
        try:
            end = min(now, start + timedelta(seconds=cap))
        except (OverflowError, ValueError):  # too large, or NaN
            raise UnusableEntry("wall_clock_seconds is out of range") from None
    return start, max(start, end)


def used(settings: rec.Settings, key: str, now: datetime) -> tuple[float, float]:
    """(seconds in the last 24 h, seconds on this key) of agent-started runs, from the index.

    The index is read through `exp_record.index_entries`, the one reader, so a file
    `exp lookup` skips is not counted here either, and its warning names why. An entry the reader
    keeps but whose span cannot be read is skipped too, with its own warning."""
    daily = per_key = 0.0
    window = now - DAY
    for entry in rec.index_entries(settings, warn="exp run"):
        try:
            span = usage_seconds(entry, now)
        except UnusableEntry as exc:
            rec.stderr_print(
                f"exp run: warning: index entry {entry['run_id']} not counted against the limits: {exc}"
            )
            continue
        if span is None:
            continue
        start, end = span
        if entry.get("question_key") == key:
            per_key += (end - start).total_seconds()
        overlap = (min(end, now) - max(start, window)).total_seconds()
        daily += max(0.0, overlap)
    return daily, per_key


def find_approval(limits: Limits, key: str, uses: list[str], now: datetime) -> dict | None:
    """An unexpired owner yes for this key covering every use, or None."""
    if not limits.approvals_dir.is_dir():
        return None
    for path in sorted(limits.approvals_dir.glob("*.json")):
        try:
            approval = rec.read_json(path)
            covered = approval["question_key"] == key and set(uses) <= set(approval["uses"])
            current = parse_time(approval["at"]) <= now < parse_time(approval["expires"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
        if covered and current:
            return approval
    return None


def gate(args: argparse.Namespace, settings: rec.Settings, script: str, env=os.environ, now=None):
    """(this run's `start.limits`, None), or (it, the refusal text) when the run must not start.

    `script` is how the refusal names `exp.py` in the approve command it prints."""
    now = now or datetime.now(timezone.utc)
    limits = load(settings.root)
    who = started_by(env)
    uses = sorted(set(args.uses))
    entry = {
        "started_by": who,
        "wall_clock_seconds": args.time_limit,
        "uses": uses,
        "approval": None,
    }
    if args.time_limit is not None and args.time_limit <= 0:
        raise rec.ExpError(f"--time-limit {args.time_limit}: a number of seconds above 0")
    if who != "agent":
        return entry, None

    if args.time_limit is not None and args.time_limit > limits.wall_clock_seconds:
        return entry, (
            f"exp run: refused: --time-limit {args.time_limit}s is above the cheap limit of "
            f"{hm(limits.wall_clock_seconds)} for an agent-started run; a longer run is the owner's to start"
        )
    reserve = args.time_limit or limits.wall_clock_seconds
    entry["wall_clock_seconds"] = reserve

    daily, per_key = used(settings, args.key, now)
    if daily + reserve > limits.daily_seconds:
        return entry, (
            f"exp run: refused: the daily budget would be exceeded: agent-started runs used {hm(daily)} of "
            f"{hm(limits.daily_seconds)} in the last 24 h, and this run may take up to {hm(reserve)} "
            f"(its wall-clock limit). [limits] daily_seconds in {rec.SETTINGS_FILE} sets the budget."
        )
    if per_key + reserve > limits.per_key_seconds:
        return entry, (
            f"exp run: refused: the per-key budget of {args.key} would be exceeded: agent-started runs of this "
            f"key used {hm(per_key)} of {hm(limits.per_key_seconds)}, and this run may take up to {hm(reserve)} "
            f"(its wall-clock limit). [limits] per_key_seconds in {rec.SETTINGS_FILE} sets the budget."
        )

    if uses:
        approval = find_approval(limits, args.key, uses, now)
        if approval is None:
            flags = [part for use in uses for part in ("--uses", use)]
            command = shlex.join(
                [
                    "python",
                    script,
                    "approve",
                    "--key",
                    args.key,
                    *flags,
                    "--note",
                    "<what is approved>",
                ]
            )
            return entry, (
                f"exp run: refused: a run using {', '.join(uses)} needs the owner's yes, and none is recorded for "
                f"{args.key}. The owner records it, outside an agent session, with:\n  {command}"
            )
        entry["approval"] = approval["id"]
    return entry, None


# --- the kill --------------------------------------------------------------------------------
#
# `exp run` ends its harness through `exp_group.py`. The three functions that take a child are kept
# for the analysis script `exp analyze` runs in a folder of its own (`exp_analysis.py`).


def killed_at(seconds: int) -> dict:
    """The `end.killed` entry of a run that hit its wall-clock limit."""
    return {"reason": "wall-clock limit", "limit_seconds": seconds}


def popen_kwargs(seconds: int | None) -> dict:
    """On POSIX a limited run gets its own process group, so the kill reaches its children too."""
    return {"start_new_session": True} if seconds and os.name != "nt" else {}


def kill_tree(child: subprocess.Popen) -> None:
    """Kill the run and every process it started: a grandchild left alive keeps its pipes open."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True)
    else:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    if child.poll() is None:
        child.kill()


def wait(child: subprocess.Popen, seconds: int | None) -> tuple[int, dict | None]:
    """(exit code, None), or (exit code, the `end.killed` entry) when the run hit its limit."""
    if seconds is None:
        return child.wait(), None
    try:
        return child.wait(timeout=seconds), None
    except subprocess.TimeoutExpired:
        kill_tree(child)
        return child.wait(), killed_at(seconds)


# --- the owner's yes -------------------------------------------------------------------------


def add_approve_parser(sub) -> None:
    approve = sub.add_parser(
        "approve",
        help="record the owner's yes for agent-started runs using a paid API or a shared compute host",
    )
    approve.add_argument("--key", required=True, help="the question key it covers")
    approve.add_argument("--uses", action="append", required=True, choices=USES)
    approve.add_argument(
        "--hours", type=int, default=APPROVAL_HOURS, help="how long it holds (default 24)"
    )
    approve.add_argument("--note", required=True, help="what is approved, in the owner's words")


def cmd_approve(args: argparse.Namespace, env=os.environ, now=None) -> int:
    if started_by(env) == "agent":
        rec.stderr_print(
            "exp approve: refused: the owner's yes is recorded by the owner, outside an agent session "
            f"({AGENT_VAR} is set here)"
        )
        return 3
    if args.hours <= 0:
        raise rec.ExpError(f"--hours {args.hours}: a number of hours above 0")
    root = rec.repo_root(Path.cwd())
    limits = load(root)
    now = now or datetime.now(timezone.utc)
    approval_id = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(3)}"
    approval = {
        "id": approval_id,
        "question_key": args.key,
        "uses": sorted(set(args.uses)),
        "at": now.isoformat(timespec="seconds"),
        "expires": (now + timedelta(hours=args.hours)).isoformat(timespec="seconds"),
        "note": args.note,
    }
    path = limits.approvals_dir / f"{approval_id}.json"
    exp_store.require_ignored(rec.load_settings(root), path)
    rec.write_json(path, approval)
    print(
        f"exp approve: {approval_id}: {', '.join(approval['uses'])} for {args.key} until {approval['expires']} "
        f"({rec.rel(path, root)})"
    )
    return 0


def describe_kill(killed: dict) -> str:
    return f"killed at the wall-clock limit ({killed['limit_seconds']}s)"
