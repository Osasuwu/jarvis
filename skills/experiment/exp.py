"""`exp`: run an experiment through the shared layer, and check its records.

    python exp.py run --key KEY --class CLASS [--criterion FILE] [--input PATH]... [--config FILE]...
                      [--model NAME] [--material TEXT] [--time-limit SECONDS] [--uses {paid-api,cluster}]...
                      [--timebox DAYS] -- COMMAND [ARG]...
    python exp.py exploratory RUN_ID --reason TEXT
    python exp.py verdict RUN_ID {confirmed,rejected,inconclusive} [--no-analysis REASON]
    python exp.py analyze RUN_ID --script FILE [--output NAME]... [--figure NAME]... [-- ARG...]
    python exp.py check [RUN_ID]... [--reproduce]
    python exp.py lookup KEY
    python exp.py landed RUN_ID --commit SHA [--note TEXT]
    python exp.py approve --key KEY --uses {paid-api,cluster}... [--hours N] --note TEXT
    python exp.py extend RUN_ID --reason TEXT [--days N]
    python exp.py timeout RUN_ID --reason TEXT
    python exp.py overdue [--as-of YYYY-MM-DD]
    python exp.py pr-check [PR] [--repo OWNER/REPO]

Verdict closure (the timebox, its one extension, the timeout that is a status and not a verdict,
the overdue list, the advisory PR-close check): `exp_closure.py` (D1).

Limits on agent-started runs (the wall-clock kill, the daily and per-key budgets, the owner's yes
that `approve` records in `experiments/approvals/`): `exp_limits.py` (D14).

Run from anywhere inside a repo that has `experiments/exp.toml` (its settings and manifest). The
record schema and the files a run leaves: `exp_record.py`. A code such as D14, here and
in the other modules, names a design decision: `BASIS.md` § Design decisions.

`run` writes the record and the index file before the command starts (status `in-flight`), with
the criterion's hash and the class (D2) and the common context (D3), then runs the command with
`EXP_RUN_ID`, `EXP_RUN_DIR` and `EXP_CHANNELS_DIR` set, so the repo's harness writes its channels
into the run folder. The command's stdout and stderr are shown and also stored as the channels
`stdout` and `stderr`, flushed line by line; `PYTHONUNBUFFERED=1` keeps a Python harness from holding
its prints back, where a kill would lose them. When the command exits, the processes it left running are
ended (`exp_group.py`), both files are finalised, and the command's exit code is the wrapper's
(130 when an interrupted or killed command exits 0). A channel is a file at the top of `channels/`; any other file the
harness leaves in the run folder is moved out of git, unscanned, and named in `end.stray`.

A confirmatory run with no criterion is refused: the one blocking check of the layer (D17).

`analyze` stores the analysis behind the verdict with the run: a script run on the stored channels
and the files it writes. `exp_analysis.py` has where they go, which runs owe one (`exp run`
fixes it as `start.analysis_required`; `verdict` refuses such a run with none unless given
`--no-analysis REASON`) and what `check --reproduce`, which needs run ids, re-runs.

`lookup` is the one command for a question key's prior runs (D9): oldest first,
each with its class, status, verdict, timeout and record, read through the index reader the rerun
check of `exp_judge.py` shares (`exp_record.prior_runs`). Aborted runs (`exp_record.is_aborted`,
decided from each run's record, from its index entry only when the record cannot be read; a run
with a verdict is never one) are listed apart, after the others: lookup shows them as having no
complete result, while the rerun check still counts them. It re-verifies every stored channel: a channel whose
store is unreachable, whose file is gone, or whose bytes no longer match the recorded hash is
reported, and the command exits 1 (D6). Where channels go: `exp_store.py`.
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import exp_analysis  # noqa: E402
import exp_check  # noqa: E402
import exp_closure  # noqa: E402
import exp_group  # noqa: E402
import exp_limits  # noqa: E402
import exp_reach  # noqa: E402
import exp_record as rec  # noqa: E402
import exp_redact  # noqa: E402
import exp_store  # noqa: E402

REFUSED = 3  # exit code of the confirmatory refusal; usage and setup errors exit 2


class Tee(threading.Thread):
    """Copies a child's stream to the console and to its channel file, flushing every line."""

    def __init__(self, source, sink, echo) -> None:
        super().__init__(daemon=True)  # one blocked on a pipe must not keep the wrapper alive
        self.source, self.sink, self.echo = source, sink, echo
        self.lock = threading.Lock()

    def run(self) -> None:
        for line in iter(self.source.readline, b""):
            with self.lock:
                if self.sink.closed:
                    return
                self.sink.write(line)
                self.sink.flush()
            if self.echo is None:
                continue
            try:
                self.echo.write(line)
                self.echo.flush()
            except (OSError, ValueError):
                pass  # the console went away; the channel file still gets every line
        self.close()

    def close(self) -> None:
        """Write no more: from here on the channel file can be scanned and placed."""
        with self.lock:
            self.sink.close()


def switch_hint(argv: list[str]) -> str:
    """The same `exp run` command line, switched to exploratory."""
    out, skip = [], False
    for i, arg in enumerate(argv):
        if skip:
            skip = False
            continue
        if arg == "--":
            out.extend(argv[i:])
            break
        if arg == "--class":
            skip = True
            continue
        if arg.startswith("--class="):
            continue
        out.append(arg)
    run_at = out.index("run") + 1 if "run" in out else 0
    out[run_at:run_at] = ["--class", "exploratory"]
    script = rec.rel(Path(__file__), Path.cwd())
    return shlex.join(["python", script, *out])


def cmd_run(args: argparse.Namespace, argv: list[str]) -> int:
    if not args.command:
        raise rec.ExpError("no command to run: give it after `--`")
    if args.cls == "confirmatory" and not args.criterion:
        rec.stderr_print(
            "exp run: refused: a confirmatory run needs its criterion written before it starts "
            "(--criterion FILE).\n"
            'To run it without one, switch it to exploratory; "confirmed" is then unavailable '
            "for this run:\n"
            f"  {switch_hint(argv)}"
        )
        return REFUSED

    cwd = Path.cwd()
    root = rec.repo_root(cwd)
    settings = rec.load_settings(root)
    timebox_days = args.timebox or exp_closure.load(root)
    exp_store.check_summary_placement(settings)
    exp_store.warn_unavailable_stores(settings)
    exp_redact.preflight(settings)
    # Limits on agent-started runs (D14): refused before anything is written.
    limits, refusal = exp_limits.gate(args, settings, rec.rel(Path(__file__), cwd))
    if refusal:
        rec.stderr_print(refusal)
        return REFUSED
    command = list(args.command)
    # Context before the run folder exists, so the folder itself does not mark the tree dirty.
    context = rec.capture_context(
        root, cwd, command, args.input, args.config, args.model, args.material
    )
    context["commit_reach"] = exp_reach.commit_reach(root, context["code_version"]["commit"])  #
    for name in settings.context_fields:
        if exp_check.is_empty(context.get(name)):
            rec.stderr_print(
                f"exp run: warning: {name} is empty but {rec.SETTINGS_FILE} requires it, "
                "so `exp check` will reject this run (missing-context-field)"
            )
    run_id = rec.new_run_id()
    run_dir = settings.run_dir(run_id)
    channels = run_dir / rec.CHANNELS_DIR
    # The criterion is checked and copied first: a missing file leaves no run folder behind.
    criterion = rec.copy_criterion(cwd / args.criterion, run_dir, root) if args.criterion else None
    channels.mkdir(parents=True)
    started_at = rec.now()
    record = {
        "schema_version": rec.SCHEMA_VERSION,
        "run_id": run_id,
        "question_key": args.key,
        "status": "in-flight",
        "class": args.cls,
        "class_switch": None,
        "start": {
            "at": started_at,
            "class": args.cls,
            "criterion": criterion,
            "command": command,
            "limits": limits,
            "timebox": exp_closure.timebox(timebox_days, started_at),
            "analysis_required": exp_analysis.required(
                args.cls
            ),  # fixed at start: a demotion keeps it
        },
        "context": context,
        "end": None,
        "verdict": None,
    }
    env = dict(
        os.environ, EXP_RUN_ID=run_id, EXP_RUN_DIR=str(run_dir), EXP_CHANNELS_DIR=str(channels)
    )
    # Python holds what it prints to a pipe back in blocks, which a kill loses.
    env.setdefault("PYTHONUNBUFFERED", "1")
    if outer := exp_group.outer_run():
        rec.stderr_print(
            f"exp run: warning: this run is inside the harness of {outer}: when that run is ended first, "
            "this one's record stays in-flight and its files unscanned"
        )
    rec.stderr_print(f"exp run: {run_id} in-flight ({rec.rel(run_dir, root)})")
    # An interrupt ends the harness, never the record of the run; the notices follow the record.
    with rec.held_notices(), exp_group.Interrupts() as interrupts:
        rec.save(record, settings)
        outcome = run_harness(command, cwd, env, channels, limits["wall_clock_seconds"], interrupts)
        finish(record, settings, outcome)
    if outcome.status == "aborted" and not outcome.exit_code:
        return 130  # a harness that stops cleanly when asked must not read as a finished run
    return outcome.exit_code


@dataclass
class Outcome:
    status: str
    exit_code: int | None
    killed: dict | None = None  # the `end.killed` entry
    left_running: int = 0
    not_ended: int = 0


def run_harness(
    command: list[str],
    cwd: Path,
    env: dict,
    channels: Path,
    limit: int | None,
    interrupts: exp_group.Interrupts,
) -> Outcome:
    """Run the command to its end, however it ends. When this returns, nothing the harness left running
    can write into the run folder."""
    began = time.monotonic()
    sinks = []
    try:
        for name in ("stdout", "stderr"):
            sinks.append((channels / f"{name}.txt").open("wb"))
        group = exp_group.Group(
            command, interrupts, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
    except OSError as exc:
        for sink in sinks:
            sink.close()
        rec.stderr_print(f"exp run: could not start {command[0]}: {exc}")
        return Outcome("failed", 127)
    killed, tees = None, []
    try:
        for source, sink, console in zip(
            (group.stdout, group.stderr), sinks, (sys.stdout, sys.stderr), strict=True
        ):
            tees.append(
                Tee(source, sink, getattr(console, "buffer", None))
            )  # None: started with it closed
        for tee in tees:
            tee.start()
        exited = group.wait(limit)
        if exited:
            group.settle()
        elif interrupts.first is not None:
            group.interrupt()
        else:
            killed = exp_limits.killed_at(limit)
    finally:
        exit_code, left, not_ended = group.end()
    if not_ended:
        rec.stderr_print(
            f"exp run: warning: {not_ended} of the harness's processes did not end when killed; "
            "what they still write to the run folder is not scanned"
        )
    if exited and left:
        rec.stderr_print(
            f"exp run: ended {left} process(es) the harness left running; a harness must wait for what it starts"
        )
    # One the kill did not end may hold the output for as long as it lives.
    spare = (
        0
        if not exited or not_ended
        else None
        if limit is None
        else max(0, limit - (time.monotonic() - began))
    )
    if not exp_group.drain(tees, spare, interrupts):
        rec.stderr_print(
            "exp run: warning: the harness's output was not kept to its end: a process that left the run "
            "or did not end still holds it, or nothing reads this command's own output"
        )
    status = "aborted" if not exited else "finished" if exit_code == 0 else "failed"
    return Outcome(status, exit_code, killed, left if exited else 0, not_ended)


def finish(record: dict, settings: rec.Settings, outcome: Outcome) -> None:
    """Place the run folder's files, write the end of the record, then say how the run ended."""
    run_id = record["run_id"]
    run_dir = settings.run_dir(run_id)
    channels = run_dir / rec.CHANNELS_DIR
    for name in ("stdout", "stderr"):
        path = channels / f"{name}.txt"
        # Empty, or never created because the command did not start: either way "0 events".
        if not path.is_file() or path.stat().st_size == 0:
            path.unlink(missing_ok=True)
            (channels / f"{name}{rec.EMPTY_SUFFIX}").write_bytes(rec.EMPTY_MARKER.encode("utf-8"))
    record["status"] = outcome.status
    aside = exp_redact.clear_unplaced(
        run_dir
    )  # a harness-made link at unplaced/ would carry channels out
    channels_out = exp_redact.place_channels(
        run_dir, run_id, record["class"], settings
    )  # redaction first
    record["end"] = {"at": rec.now(), "exit_code": outcome.exit_code, "channels": channels_out}
    # Then every other file the harness left in the run folder goes out of git, by name.
    if stray := exp_redact.keep_stray(run_dir, record, aside):
        record["end"]["stray"] = stray
    if outcome.killed:
        record["end"]["killed"] = outcome.killed
        rec.stderr_print(f"exp run: {run_id} {exp_limits.describe_kill(outcome.killed)}")
    if outcome.left_running:
        record["end"]["left_running"] = outcome.left_running
    if outcome.not_ended:
        record["end"]["not_ended"] = outcome.not_ended
    exp_closure.carry_over(record, settings)  # an extension, timeout or verdict written meanwhile
    rec.save(record, settings)
    rec.stderr_print(f"exp run: {run_id} {outcome.status} (exit {outcome.exit_code})")


def cmd_exploratory(args: argparse.Namespace) -> int:
    """Switch a run to exploratory, for good: "confirmed" is unavailable from then on (D2)."""
    settings = rec.load_settings(rec.repo_root(Path.cwd()))
    record = rec.load_run(settings, args.run_id)
    if record["status"] == "in-flight":
        # The wrapper saves its own copy of the record when the run ends, which would erase a switch.
        raise rec.ExpError(f"run {args.run_id} is still in flight: switch it once it has ended")
    if record["class"] != "confirmatory":
        raise rec.ExpError(
            f"run {args.run_id} is {record['class']}, not confirmatory: nothing to switch"
        )
    if record["verdict"] and record["verdict"]["value"] == "confirmed":
        raise rec.ExpError(
            f'run {args.run_id} already has the verdict "confirmed"; switching would contradict it'
        )
    record["class_switch"] = {
        "from": record["class"],
        "to": "exploratory",
        "at": rec.now(),
        "reason": args.reason,
    }
    record["class"] = "exploratory"
    rec.save(record, settings)
    print(f'exp exploratory: {args.run_id} is exploratory; "confirmed" is unavailable for it')
    return 0


def confirmed_refusal(record: dict) -> str | None:
    """Why "confirmed" cannot be this run's verdict, or None when it can."""
    if record["class"] != "confirmatory":
        switch = record.get("class_switch")
        why = (
            f"switched to exploratory at {switch['at']}"
            if switch
            else f"started as {record['start']['class']}"
        )
        return f"run {record['run_id']} is {record['class']} ({why})"
    if not (record["start"].get("criterion") or {}).get("sha256"):
        return f"run {record['run_id']} has no criterion hash written at run start"
    return None


def cmd_verdict(args: argparse.Namespace) -> int:
    settings = rec.load_settings(rec.repo_root(Path.cwd()))
    record = rec.load_run(settings, args.run_id)
    # A timed-out run may be in flight for good (its wrapper died); its verdict is still allowed.
    if record["status"] == "in-flight" and not record.get("timeout"):
        raise rec.ExpError(f"run {args.run_id} is still in flight")
    if args.value == "confirmed":
        why = confirmed_refusal(record)
        if why:
            rec.stderr_print(f'exp verdict: refused: "confirmed" is unavailable: {why}')
            return REFUSED
    if (
        record["start"].get("analysis_required")
        and "analysis" not in record
        and not args.no_analysis
    ):
        owed = f"exp verdict: refused: run {args.run_id} owes a stored analysis (it started {record['start']['class']})"
        # The states `exp analyze` refuses (cmd_analyze): for them --no-analysis is the only way.
        stuck = analyze_refusal(record)
        if stuck:
            rec.stderr_print(
                f"{owed}, and it {stuck}, so it cannot be analyzed: give --no-analysis REASON"
            )
        else:
            rec.stderr_print(f"{owed}: `exp analyze` it first, or give --no-analysis REASON")
        return REFUSED
    record["verdict"] = {"value": args.value, "at": rec.now()}
    if args.no_analysis:
        record["verdict"]["no_analysis"] = args.no_analysis
    rec.save(record, settings)
    timeout = record.get("timeout")
    note = f" (supersedes the timeout of {timeout['at'][:10]}, kept as history)" if timeout else ""
    print(f"exp verdict: {args.run_id} {args.value}{note}")
    return 0


def analyze_refusal(record: dict) -> str | None:
    """Why `exp analyze` cannot take this run, whatever is done to it short of letting a live run end,
    or None. Every run `exp_record.is_aborted` names is among them: an analysis is what a verdict
    rests on, and an aborted run has no complete result to rest one on."""
    if record["status"] == "in-flight":
        # The wrapper saves its own copy of the record when the run ends, which would erase the analysis.
        return "is still in flight"
    if record["status"] == "aborted":
        return "was aborted: its channels are no complete result"
    if not record.get("end"):
        return "has no end: its channels were never placed"
    return None


def analyzable(settings: rec.Settings, run_id: str) -> dict:
    """The run's record as it is now, when `exp analyze` may store an analysis on it."""
    record = rec.load_run(settings, run_id)
    why = analyze_refusal(record)
    if why:
        hint = ""
        if record["status"] == "in-flight":
            # Past its wall-clock limit the wrapper died: the run will not end, so waiting is no way out.
            dead = rec.is_aborted(rec.run_state(record))
            hint = (
                ": it is past its wall-clock limit and will not end"
                if dead
                else ": analyze it once it has ended"
            )
        raise rec.ExpError(f"run {run_id} {why}{hint}")
    if record.get("verdict"):
        raise rec.ExpError(
            f'run {run_id} already has the verdict "{record["verdict"]["value"]}": the stored '
            "analysis is the one the verdict was drawn from"
        )
    return record


def cmd_analyze(args: argparse.Namespace) -> int:
    """Run the analysis script on the stored channels and store it with its outputs."""
    settings = rec.load_settings(rec.repo_root(Path.cwd()))
    record = analyzable(settings, args.run_id)
    latest: dict[str, dict] = {}

    def reread() -> None:
        # The script may have run for an hour: what `exp verdict`, `exp_judge judge` or `exp extend`
        # wrote meanwhile is kept, and a verdict given meanwhile refuses the analysis.
        latest["record"] = analyzable(settings, args.run_id)

    def commit(analysis: dict) -> None:
        # The record names the new files only once they are in place; a failure here puts the
        # stored analysis back (`exp_analysis.place`). The index file follows, as `rec.save` writes it.
        latest["record"]["analysis"] = analysis
        rec.write_json(settings.run_dir(args.run_id) / rec.RECORD_FILE, latest["record"])

    analysis = exp_analysis.store(
        settings,
        args.run_id,
        record,
        Path.cwd() / args.script,
        args.script_args,
        args.output,
        args.figure,
        before_place=reread,
        commit=commit,
    )
    record = latest["record"]
    rec.write_json(settings.index_file(args.run_id), rec.index_entry(record, settings))
    print(f"exp analyze: {args.run_id}: stored {analysis['script']['path']}")
    for item in (*analysis["outputs"], *analysis["figures"]):
        print(f"  {item['path']}{' (kept out of git, on this device)' if item['local'] else ''}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    if args.reproduce and not args.run_ids:
        raise rec.ExpError(
            "--reproduce runs stored analysis scripts: name the runs to re-run (RUN_ID...)"
        )
    settings = rec.load_settings(rec.repo_root(Path.cwd()))
    found, checked = exp_check.check(settings, args.run_ids, reproduce=args.reproduce)
    if note := exp_reach.skip_note(settings.root):
        rec.stderr_print(f"exp check: {note}")
    for finding in found:
        print(finding)
    noun = "run" if checked == 1 else "runs"
    print(f"exp check: {checked} {noun} checked, {len(found)} findings")
    return 1 if found else 0


def cmd_lookup(args: argparse.Namespace) -> int:
    """Prior runs of a question key, each stored channel re-verified (D6): reachable, hash unchanged."""
    settings = rec.load_settings(rec.repo_root(Path.cwd()))
    entries = rec.prior_runs(settings, args.key, warn="exp lookup")
    # Aborted runs have no complete result: listed apart, after the others. Each is decided
    # from its record, which `show_run` prints anyway; from its index entry only when the record
    # cannot be read, since a crash between the two saves leaves the index file stale.
    complete, aborted = [], []
    for entry in entries:
        record = load_record(settings, entry["run_id"])
        state = rec.run_state(record) if isinstance(record, dict) else entry
        (aborted if rec.is_aborted(state) else complete).append((entry, record))
    problems = sum(show_run(settings, entry, record) for entry, record in complete)
    if aborted:
        print("aborted (no complete result):")
        problems += sum(show_run(settings, entry, record) for entry, record in aborted)
    runs = "run" if len(complete) == 1 else "runs"
    noun = "problem" if problems == 1 else "problems"
    tail = f", {len(aborted)} aborted" if aborted else ""
    print(f"exp lookup: {args.key}: {len(complete)} {runs}, {problems} {noun}{tail}")
    return 1 if problems else 0


def load_record(settings: rec.Settings, run_id: str) -> dict | Exception:
    """A run's record for `lookup`, or the error that kept it from being read."""
    try:
        record = rec.load_run(settings, run_id)
    except (rec.ExpError, OSError, ValueError) as exc:
        return exc
    return (
        record
        if isinstance(record, dict)
        else rec.ExpError(f"record of {run_id} is not a JSON object")
    )


def show_run(settings: rec.Settings, entry: dict, record: dict | Exception) -> int:
    """Print one run of `lookup` and its stored channels' problems; returns how many it printed."""
    run_id = entry["run_id"]
    if not isinstance(record, dict):
        print(f"{run_id} {entry.get('class')} {entry.get('status')}")
        print(f"  record: unreachable: {record}")
        return 1
    verdict = record["verdict"]["value"] if record["verdict"] else "none"
    # A timeout is a status kept apart from the verdict; after a verdict it stays as history.
    timeout = f" timeout={record['timeout']['at'][:10]}" if record.get("timeout") else ""
    path = rec.rel(settings.run_dir(run_id) / rec.RECORD_FILE, settings.root)
    print(
        f"{run_id} {record['class']} {record['status']} verdict={verdict}{timeout} "
        f"started={record['start']['at']} record={path}"
    )
    problems = 0
    channels = (record.get("end") or {}).get("channels") or {}
    for name, channel in channels.items():
        found = exp_store.verify_channel(channel, settings.run_dir(run_id), settings)
        if found:
            kind, detail = found
            print(f"  {name}: {kind}: {detail}")
            problems += 1
    return problems


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="exp", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    # No abbreviations: `--clas` must not pass for `--class`, which the switch hint rewrites.
    run = sub.add_parser("run", help="run a command as an experiment", allow_abbrev=False)
    run.add_argument("--key", required=True, help="the question key")
    run.add_argument("--class", dest="cls", required=True, choices=rec.CLASSES)
    run.add_argument("--criterion", help="the file holding the criterion, written before the run")
    run.add_argument(
        "--input", action="append", default=[], help="an input file or folder (repeatable)"
    )
    run.add_argument("--config", action="append", default=[], help="a config file (repeatable)")
    run.add_argument("--model", help='the model the run uses, or "none"')
    run.add_argument(
        "--material",
        help="material: what the run is made on, e.g. a data set or a test bench (free text)",
    )
    exp_limits.add_run_arguments(run)
    exp_closure.add_run_arguments(run)
    run.add_argument("command", nargs=argparse.REMAINDER, help="-- COMMAND [ARG]...")

    switch = sub.add_parser(
        "exploratory", help='switch a run to exploratory; "confirmed" is then unavailable'
    )
    switch.add_argument("run_id")
    switch.add_argument("--reason", required=True)

    verdict = sub.add_parser("verdict", help="set a finished run's verdict")
    verdict.add_argument("run_id")
    verdict.add_argument("value", choices=rec.VERDICTS)
    verdict.add_argument(
        "--no-analysis",
        metavar="REASON",
        help="why a run that owes a stored analysis has none; kept in the verdict",
    )

    analyze = sub.add_parser(
        "analyze", help="run an analysis script on a run's stored channels and store it"
    )
    analyze.add_argument("run_id")
    analyze.add_argument("--script", required=True, help="one self-contained Python file")
    analyze.add_argument(
        "--output",
        action="append",
        default=[],
        metavar="NAME",
        help="a file the script writes into $EXP_ANALYSIS_DIR, compared byte for byte (repeatable)",
    )
    analyze.add_argument(
        "--figure",
        action="append",
        default=[],
        metavar="NAME",
        help="a figure the script writes there, re-made but not compared (repeatable)",
    )
    # The script's arguments follow `--`; `main` splits them off, since a REMAINDER after the
    # run id would swallow the options too.
    analyze.set_defaults(script_args=[])

    check = sub.add_parser("check", help="check runs against the schema and this repo's manifest")
    check.add_argument(
        "run_ids", nargs="*", metavar="RUN_ID", help="default: every run and index file"
    )
    check.add_argument(
        "--reproduce",
        action="store_true",
        help="re-run each named run's stored analysis script and compare its outputs",
    )

    lookup = sub.add_parser(
        "lookup", help="list a question key's prior runs, re-verifying their stored channels"
    )
    lookup.add_argument("key", help="the question key")

    landed = sub.add_parser(
        "landed", help="name the default-branch commit a squash-merged run landed in"
    )
    landed.add_argument("run_id")
    landed.add_argument(
        "--commit", required=True, help="a commit on the default branch holding the run's code"
    )
    landed.add_argument("--note", help="how it landed, e.g. the PR")
    exp_limits.add_approve_parser(sub)
    exp_closure.add_parsers(sub)
    return parser


def main(argv: list[str]) -> int:
    parser = build_parser()
    script_args = None
    if argv[:1] == ["analyze"] and "--" in argv:
        cut = argv.index("--")
        argv, script_args = argv[:cut], argv[cut + 1 :]
    args = parser.parse_args(argv)
    if script_args is not None:
        args.script_args = script_args
    if args.cmd == "run" and args.command[:1] == ["--"]:
        args.command = args.command[1:]
    try:
        if args.cmd == "run":
            return cmd_run(args, argv)
        if args.cmd == "exploratory":
            return cmd_exploratory(args)
        if args.cmd == "verdict":
            return cmd_verdict(args)
        if args.cmd == "analyze":
            return cmd_analyze(args)
        if args.cmd == "check":
            return cmd_check(args)
        if args.cmd == "lookup":
            return cmd_lookup(args)
        if args.cmd == "landed":
            return exp_reach.cmd_landed(args)
        if args.cmd == "approve":
            return exp_limits.cmd_approve(args)
        if args.cmd in exp_closure.COMMANDS:
            return exp_closure.COMMANDS[args.cmd](args)
    except rec.ExpError as exc:
        rec.stderr_print(f"exp {args.cmd}: {exc}")
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
