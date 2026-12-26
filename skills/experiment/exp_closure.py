"""Verdict closure: a run's timebox, its one extension, its timeout, and the overdue list.

A run past its timebox gets one of three closings (D1): a verdict from its own
data (`exp verdict`), one extension with a reason (`exp extend`), or a timeout (`exp timeout`). A timeout is a status, not a verdict: it is
kept apart from `verdict` on the record, and a later verdict supersedes it. The PR-close check
(`exp pr-check`) and the session-start list (`hooks/exp-closure.py`) are advisory and never block.

The record keys this module writes (none of them changes the schema version: a record without them
reads as before):

    start.timebox   {days, due}: written by `exp run`, due = start.at + days
    extension       absent | {at, reason, days, due}: due = max(current due, now) + days; once only
    timeout         absent | {at, reason, due}: only on an open run past its due date

A run's due date is `extension.due`, else `start.timebox.due`, else `start.at` plus the repo's
default (`[closure] timebox_days` in `experiments/exp.toml`, else DEFAULT_DAYS), so a record
written before the timebox existed still gets one. Its closure state is "verdict" when it has a
verdict (whatever else it holds), else "timeout" when it has a timeout, else "open".

`exp run` keeps the record in memory while the command runs; at the end it re-reads the record on
disk and carries over the keys written meanwhile (`carry_over`), so a long run can be extended and
a run whose wrapper died can be timed out and then judged. The re-read and the final save are not
one atomic step: a closing written in that window is lost, and the command that wrote it said so.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tomllib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import exp_check
import exp_record as rec

DEFAULT_DAYS = 14
REFUSED = 3  # as exp.py: a refused closing; usage and setup errors exit 2
SECTION = "closure"
CARRIED = ("extension", "timeout", "verdict")  # written by other commands while a run is in flight
LIST_CAP = 5  # runs named in the session-start list; the rest are counted


# --- settings, dates and state ---------------------------------------------------------------


def load(root: Path) -> int:
    """The repo's default timebox in days: `[closure] timebox_days`, else DEFAULT_DAYS."""
    path = root / rec.SETTINGS_FILE
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise rec.ExpError(f"{rec.SETTINGS_FILE}: {exc}") from exc
    table = data.get(SECTION, {})
    if not isinstance(table, dict):
        raise rec.ExpError(f"{rec.SETTINGS_FILE}: [{SECTION}] must be a table")
    rec.known_keys(table, ("timebox_days",), f"{rec.SETTINGS_FILE} [{SECTION}]")
    days = table.get("timebox_days", DEFAULT_DAYS)
    if not rec.is_count(days) or days == 0:
        raise rec.ExpError(
            f"{rec.SETTINGS_FILE}: [{SECTION}] timebox_days must be a whole number above 0, is {days!r}"
        )
    return days


def parse(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def timebox(days: int, start_at: str) -> dict:
    return {"days": days, "due": stamp(parse(start_at) + timedelta(days=days))}


def due(record: dict, default_days: int) -> datetime:
    extension = record.get("extension") or {}
    if extension.get("due"):
        return parse(extension["due"])
    start = record["start"]
    box = start.get("timebox") or {}
    if box.get("due"):
        return parse(box["due"])
    return parse(start["at"]) + timedelta(days=default_days)


def state(record: dict) -> str:
    if record.get("verdict"):
        return "verdict"
    if record.get("timeout"):
        return "timeout"
    return "open"


def carry_over(record: dict, settings: rec.Settings) -> None:
    """Before `exp run`'s final save: keep the closings another command wrote during the run."""
    try:
        on_disk = rec.load_run(settings, record["run_id"])
    except Exception:  # noqa: BLE001 - an unreadable record never fails the run; its own copy is saved
        return
    if not isinstance(on_disk, dict):
        return
    for key in CARRIED:
        if record.get(key) is None and on_disk.get(key) is not None:
            record[key] = on_disk[key]


@dataclass(frozen=True)
class Overdue:
    run_id: str
    key: str
    due: datetime
    in_flight: bool

    def __str__(self) -> str:
        return f"{self.run_id} {self.key} due {self.due:%Y-%m-%d}" + (
            " in-flight" if self.in_flight else ""
        )


def overdue(settings: rec.Settings, default_days: int, now: datetime) -> tuple[list[Overdue], int]:
    """(open runs whose due date is before `now`, oldest due first; number of unreadable records)."""
    found, unreadable = [], 0
    for run_id in exp_check.all_run_ids(settings):
        try:
            record = rec.load_run(settings, run_id)
            if state(record) != "open":
                continue
            when = due(record, default_days)
            item = Overdue(
                run_id, str(record.get("question_key")), when, record.get("status") == "in-flight"
            )
        except (rec.ExpError, OSError, ValueError, KeyError, TypeError, AttributeError):
            unreadable += 1
            continue
        if when < now:
            found.append(item)
    found.sort(key=lambda item: (item.due, item.run_id))
    return found, unreadable


# --- the commands ----------------------------------------------------------------------------


def positive_days(text: str) -> int:
    try:
        days = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a whole number of days: {text!r}") from None
    if days <= 0:
        raise argparse.ArgumentTypeError(f"must be above 0, is {days}")
    return days


def as_of(text: str) -> datetime:
    try:
        return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a date YYYY-MM-DD: {text!r}") from None


def add_run_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--timebox",
        type=positive_days,
        metavar="DAYS",
        help=f"days until the run needs a verdict (default: [{SECTION}] timebox_days, else {DEFAULT_DAYS})",
    )


def add_parsers(sub) -> None:
    extend = sub.add_parser("extend", help="extend a run's timebox once, with a reason")
    extend.add_argument("run_id")
    extend.add_argument("--reason", required=True, help="why the run needs more time")
    extend.add_argument("--days", type=positive_days, help=f"default: [{SECTION}] timebox_days")

    timeout = sub.add_parser(
        "timeout", help="record that a run past its due date ends without a verdict"
    )
    timeout.add_argument("run_id")
    timeout.add_argument("--reason", required=True)

    late = sub.add_parser(
        "overdue", help="list the runs past their timebox with no verdict and no timeout"
    )
    late.add_argument(
        "--as-of",
        type=as_of,
        metavar="YYYY-MM-DD",
        help="the moment to compare with (default: now)",
    )

    check = sub.add_parser(
        "pr-check",
        help="advisory: does a PR closing an experiment issue name a run with a verdict (exit 1 if not)",
    )
    check.add_argument("pr", nargs="?", help="PR number or URL (default: the current branch's PR)")
    check.add_argument("--repo", "-R", help="owner/repo, as gh takes it")


def refuse(cmd: str, why: str) -> int:
    rec.stderr_print(f"exp {cmd}: refused: {why}")
    return REFUSED


def reason_of(args: argparse.Namespace) -> str:
    reason = " ".join((args.reason or "").split())
    if not reason:
        raise rec.ExpError("--reason is empty: say why")
    return reason


def closed_refusal(record: dict) -> str | None:
    run_id = record["run_id"]
    if record.get("verdict"):
        return f'run {run_id} already has the verdict "{record["verdict"]["value"]}"'
    if record.get("timeout"):
        return f"run {run_id} already timed out on {record['timeout']['at'][:10]}"
    return None


def cmd_extend(args: argparse.Namespace) -> int:
    root = rec.repo_root(Path.cwd())
    settings = rec.load_settings(root)
    default = load(root)
    reason = reason_of(args)
    record = rec.load_run(settings, args.run_id)
    if record.get("extension"):
        return refuse(
            "extend",
            f"run {args.run_id} was already extended once, on {record['extension']['at'][:10]}",
        )
    if why := closed_refusal(record):
        return refuse("extend", why)
    days = args.days or default
    moment = utcnow()
    new_due = max(due(record, default), moment) + timedelta(days=days)
    record["extension"] = {
        "at": stamp(moment),
        "reason": reason,
        "days": days,
        "due": stamp(new_due),
    }
    rec.save(record, settings)
    print(f"exp extend: {args.run_id} due {new_due:%Y-%m-%d} (extended once; no further extension)")
    return 0


def cmd_timeout(args: argparse.Namespace) -> int:
    root = rec.repo_root(Path.cwd())
    settings = rec.load_settings(root)
    default = load(root)
    reason = reason_of(args)
    record = rec.load_run(settings, args.run_id)
    if why := closed_refusal(record):
        return refuse("timeout", why)
    when, moment = due(record, default), utcnow()
    if not when < moment:
        return refuse(
            "timeout",
            f"run {args.run_id} is not past its due date {when:%Y-%m-%d}: write a verdict, or extend it once",
        )
    record["timeout"] = {"at": stamp(moment), "reason": reason, "due": stamp(when)}
    rec.save(record, settings)
    print(
        f"exp timeout: {args.run_id} timed out (a status, not a verdict; a later verdict supersedes it)"
    )
    return 0


def cmd_overdue(args: argparse.Namespace) -> int:
    root = rec.repo_root(Path.cwd())
    settings = rec.load_settings(root)
    found, unreadable = overdue(settings, load(root), args.as_of or utcnow())
    for item in found:
        print(item)
    if unreadable:
        rec.stderr_print(
            f"exp overdue: warning: {unreadable} unreadable record(s) skipped; `exp check` names them"
        )
    noun = "run" if len(found) == 1 else "runs"
    print(f"exp overdue: {len(found)} {noun} past their timebox")
    return 0


# --- the session-start list (hooks/exp-closure.py) -------------------------------------------


def one_line(text: object) -> str:
    return " ".join(str(text).split())


def session_text(root: Path, exp_cmd: str, now: datetime | None = None) -> str | None:
    """What a session starting in `root` is told: the overdue runs and their three closings.

    None when there is nothing to say; a "could not run" line when the list cannot be made. Never
    raises. `exp_cmd` is how a session runs `exp.py` (`python "<path>/exp.py"`)."""
    try:
        settings = rec.load_settings(root)
        found, unreadable = overdue(settings, load(root), now or utcnow())
    except Exception as exc:  # noqa: BLE001 - a broken list is said, never skipped silently
        return (
            f"exp-closure could not run: {one_line(exc)}; the overdue experiments were not listed."
        )
    if not found:
        return None
    count = len(found)
    noun = "run" if count == 1 else "runs"
    skipped = (
        f"; {unreadable} unreadable record(s) skipped, `exp check` names them" if unreadable else ""
    )
    lines = [
        f"exp-closure: {count} experiment {noun} past the timebox with no verdict and no timeout{skipped}:"
    ]
    lines += [f"  {item}" for item in found[:LIST_CAP]]
    if count > LIST_CAP:
        lines.append(f"  and {count - LIST_CAP} more: {exp_cmd} overdue")
    lines += [
        "Each one gets one of three closings:",
        f"  {exp_cmd} verdict RUN_ID {{{','.join(rec.VERDICTS)}}}   (a verdict from the run's data)",
        f"  {exp_cmd} extend RUN_ID --reason TEXT   (once per run)",
        f"  {exp_cmd} timeout RUN_ID --reason TEXT   (a status, not a verdict: the PR-close check"
        " still wants a verdict, and a later verdict supersedes it)",
        "A session whose task is not this experiment may leave the list alone.",
    ]
    return "\n".join(lines)


# --- the PR-close check (`exp pr-check`, hooks/exp-closure.py) -------------------------------

EXPERIMENT_LABEL = "experiment"
GH_TIMEOUT = 20
# GitHub's closing keywords: `Closes #7`, `fixes: o/r#7`, `Resolved owner/repo#7`.
CLOSING = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+([\w.-]+/[\w.-]+)?#(\d+)\b", re.IGNORECASE
)
RUN_ID = re.compile(r"\b\d{8}T\d{6}Z-[0-9a-f]{6}\b")  # rec.new_run_id
PR_URL = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/\d+")


class GhError(rec.ExpError):
    """gh failed, or printed something that is not the JSON object asked for."""


@dataclass(frozen=True)
class PrFinding:
    issue: str  # owner/repo#N
    detail: str

    def __str__(self) -> str:
        return f"{self.issue}: no-verdict-record: {self.detail}"


def gh_json(gh: str, root: Path, args: list[str]) -> dict:
    what = "gh " + " ".join(args[:3])
    try:
        done = subprocess.run(
            [gh, *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=GH_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GhError(f"{what} failed: {one_line(exc)}") from exc
    if done.returncode != 0:
        raise GhError(f"{what} exited {done.returncode}: {one_line(done.stderr)[:200]}")
    try:
        data = json.loads(done.stdout)
    except ValueError:
        raise GhError(f"{what} printed no JSON: {one_line(done.stdout)[:80]}") from None
    if not isinstance(data, dict):
        raise GhError(f"{what} printed a JSON {type(data).__name__}, not an object")
    return data


def closing_issues(pr: dict, default_repo: str) -> list[tuple[str, int]]:
    """The issues the PR closes: GitHub's closing references, then the closing keywords in its body."""
    found: list[tuple[str, int]] = []
    for ref in pr.get("closingIssuesReferences") or []:
        try:
            repository = ref.get("repository") or {}
            owner, name = (repository.get("owner") or {}).get("login"), repository.get("name")
            found.append(
                (f"{owner}/{name}" if owner and name else default_repo, int(ref["number"]))
            )
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    for match in CLOSING.finditer(str(pr.get("body") or "")):
        found.append((match.group(1) or default_repo, int(match.group(2))))
    return list(dict.fromkeys(found))


def verdict_gap(settings: rec.Settings, run_ids: list[str]) -> str | None:
    """None when a run the PR names has a verdict; else why the PR closes without one."""
    if not run_ids:
        return "no run id in the PR body; name the run whose verdict closes the experiment"
    gaps = []
    for run_id in run_ids:
        try:
            record = rec.load_run(settings, run_id)
        except rec.ExpError:
            gaps.append(f"run {run_id} is not found in this checkout")
            continue
        except Exception as exc:  # noqa: BLE001 - an unreadable record is a gap, said as such
            gaps.append(f"run {run_id} is unreadable ({type(exc).__name__})")
            continue
        closure = state(record) if isinstance(record, dict) else "unreadable"
        if closure == "verdict":
            return None
        if closure == "timeout":
            gaps.append(f"run {run_id} has a timeout only (a status, not a verdict)")
        else:
            gaps.append(f"run {run_id} has no verdict")
    return "; ".join(gaps)


def pr_findings(
    root: Path, settings: rec.Settings, selector: str, repo: str, gh: str
) -> tuple[str, list[PrFinding]]:
    """(the PR's URL, one finding per closed experiment issue the PR names no judged run for).

    An issue counts as an experiment when it carries the label `experiment`. The PR passes when its
    body names at least one run id whose record here has a verdict; a timeout does not count (D1).
    Raises GhError when gh cannot answer."""
    repo_args = ["--repo", repo] if repo else []
    pr = gh_json(
        gh,
        root,
        [
            "pr",
            "view",
            *([selector] if selector else []),
            *repo_args,
            "--json",
            "number,url,body,closingIssuesReferences",
        ],
    )
    url = str(pr.get("url") or selector or "the current branch's PR")
    match = PR_URL.search(url)
    default_repo = match.group(1) if match else repo
    run_ids = list(dict.fromkeys(RUN_ID.findall(str(pr.get("body") or ""))))
    findings = []
    for issue_repo, number in closing_issues(pr, default_repo):
        issue = gh_json(
            gh,
            root,
            [
                "issue",
                "view",
                str(number),
                *(["--repo", issue_repo] if issue_repo else []),
                "--json",
                "labels",
            ],
        )
        labels = {
            label.get("name") for label in issue.get("labels") or [] if isinstance(label, dict)
        }
        if EXPERIMENT_LABEL not in labels:
            continue
        gap = verdict_gap(settings, run_ids)
        if gap:
            findings.append(
                PrFinding(f"{issue_repo}#{number}" if issue_repo else f"#{number}", gap)
            )
    return url, findings


def pr_text(url: str, findings: list[PrFinding], exp_cmd: str) -> str:
    count = len(findings)
    noun = "finding" if count == 1 else "findings"
    lines = [f"exp-closure: {count} advisory {noun} for {url}; nothing was blocked:"]
    lines += [f"  [advisory] {finding}" for finding in findings]
    lines.append(
        f"A PR that closes an experiment issue names the run whose verdict closes it ({exp_cmd} verdict RUN_ID ...);"
        " a timeout does not count."
    )
    return "\n".join(lines)


def cmd_pr_check(args: argparse.Namespace) -> int:
    root = rec.repo_root(Path.cwd())
    settings = rec.load_settings(root)
    gh = shutil.which("gh")
    if gh is None:
        raise GhError("gh is not on PATH")
    url, findings = pr_findings(root, settings, args.pr or "", args.repo or "", gh)
    if findings:
        print(pr_text(url, findings, "exp"))
        return 1
    print(f"exp pr-check: {url}: no finding")
    return 0


COMMANDS = {
    "extend": cmd_extend,
    "timeout": cmd_timeout,
    "overdue": cmd_overdue,
    "pr-check": cmd_pr_check,
}
