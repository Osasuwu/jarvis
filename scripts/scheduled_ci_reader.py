"""Morning reader of scheduled CI runs (#2225).

A scheduled workflow run (a nightly, a weekly scan) sits on no pull request, so
a red one is seen by nobody. This reader is run once a morning by a desktop
scheduled task on the routine host. For every line of
``config/scheduled-ci.conf`` (example: ``config/scheduled-ci.conf.example``) it
reads the workflow's run history through ``gh`` and sends to Telegram, through
``scripts/notify_telegram.py``:

- a message on the first red run of a workflow, and again when a job fails
  that this red streak has not named yet (#2229) — a streak whose failing jobs
  were all named already stays silent, also when the set flips night to night;
- every Monday a summary, one line per watched workflow, also when everything
  is green. A missing Monday summary means the reader itself is down.

It sends messages only: it opens no PR and blocks nothing. In deferred mode
(``run(defer=True)``, used by ``scripts/scheduled_ci_fixer.py``, #2226) an alert
is not sent but queued in ``pending.json`` for the fixing step, which sends it
with what the agent did.

Split: the decision core (``parse_watch_conf``, ``decide``, ``alert_message``,
``weekly_summary``) is pure — no I/O, no clock. ``run`` is the I/O shell: ``gh``
reads, the state and send log on this machine (never in the repo), the sends.
A workflow's state is written only after its message went out, so a failed send
is retried the next morning. A failed send or a failed read prints a
``scheduled_ci_reader: FAILED — …`` line and makes the run exit non-zero.

Usage::

    python -X utf8 ~/.claude/plugins/marketplaces/jarvis/scripts/scheduled_ci_reader.py            # live, routine host only
    python -X utf8 ~/.claude/plugins/marketplaces/jarvis/scripts/scheduled_ci_reader.py --dry-run  # read, print, send nothing
    python -X utf8 ~/.claude/plugins/marketplaces/jarvis/scripts/scheduled_ci_reader.py --dry-run --since 2026-10-31

Reference: reference/scheduled-ci-reader.md.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

# Run by its path from any folder: the plugin root goes first on sys.path, so `scripts.*` is this
# repo's own package and not the `scripts/` of the folder the session is in.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.gather_common import RunGhFn, _default_run_gh, resolve_jarvis_home  # noqa: E402
from scripts.notify_telegram import NotifyError, PostFn, _urllib_post, repo_env_file, resolve_env  # noqa: E402
from scripts.notify_telegram import send as telegram_send  # noqa: E402
from scripts.weekly_release_engine import is_routine_host  # noqa: E402

NAME = "scheduled_ci_reader"
WATCH_CONF_RELPATH = "config/scheduled-ci.conf"
DEVICE_CONF_RELPATH = "config/device.json"  # in the jarvis checkout: per device, gitignored
CONF_ROOT = Path(__file__).resolve().parents[1]  # this repo: the watch list, when it has one
DEFAULT_STATE_DIR = Path.home() / ".jarvis" / "scheduled-ci"
PER_PAGE = 100
MAX_PAGES = 10  # GitHub lists no more than 1000 runs of a filtered query
TELEGRAM_LIMIT = 4096  # sendMessage refuses a longer text
NOTE_ROOM = 100  # kept free for the "N earlier alerts left out" line

# A run is red on these conclusions and green on `success`. Everything else
# (cancelled, skipped, neutral, ...) neither starts nor ends a red streak.
RED = frozenset({"failure", "timed_out", "startup_failure"})
GREEN = "success"


class ReadError(RuntimeError):
    """A ``gh`` read failed or returned something that is not the expected JSON."""


@dataclass(frozen=True)
class Watch:
    repo: str
    workflow: str
    event: str = "schedule"

    @property
    def label(self) -> str:
        return f"{self.repo} {self.workflow}"

    @property
    def key(self) -> str:
        return f"{self.repo} {self.workflow} {self.event}"


@dataclass(frozen=True)
class Alert:
    run: dict
    jobs: list[str]
    new: list[str] | None  # None: a new red streak; a list: the jobs not named in it before


@dataclass(frozen=True)
class Decision:
    alerts: list[Alert]
    state: dict


# -- Decision core (pure) -------------------------------------------------------


def parse_watch_conf(text: str) -> list[Watch]:
    """``owner/repo workflow-file [event=<name>]`` per line; blank and ``#`` lines skipped."""
    watches: list[Watch] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split()
        if len(fields) < 2 or "/" not in fields[0] or "=" in fields[1]:
            raise ValueError(
                f"line {number}: expected 'owner/repo workflow-file [event=<name>]', got {line!r}"
            )
        event = "schedule"
        for token in fields[2:]:
            key, _, value = token.partition("=")
            if key != "event" or not value:
                raise ValueError(f"line {number}: unknown token {token!r}")
            event = value
        watches.append(Watch(fields[0], fields[1], event))
    return watches


def find_watch_conf(home: Path) -> Path:
    """The list beside this code when there is one, else ``home``'s, as ``repos_conf.find_repos_conf``:
    an installed plugin's folder is replaced on every update, so its user keeps the list at home."""
    own = CONF_ROOT / WATCH_CONF_RELPATH
    return own if own.is_file() else home / WATCH_CONF_RELPATH


def read_watches(home: Path, conf_root: Path | None = None) -> list[Watch]:
    """The watch list; raises ``OSError`` or ``ValueError`` with the reason it cannot be read."""
    path = conf_root / WATCH_CONF_RELPATH if conf_root else find_watch_conf(home)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        example = CONF_ROOT / f"{WATCH_CONF_RELPATH}.example"
        raise FileNotFoundError(
            f"no such file; copy {example} to {path} and name your own workflows"
        ) from None
    return parse_watch_conf(text)


def _matching(watch: Watch, runs: list[dict]) -> list[dict]:
    """The watch's runs, oldest first."""
    own = [r for r in runs if r.get("event", watch.event) == watch.event]
    return sorted(own, key=lambda r: (r["created_at"], r["id"]))


def _after(cursor: dict, run: dict) -> bool:
    attempt = run.get("run_attempt") or 1
    return run["id"] > cursor["id"] or (run["id"] == cursor["id"] and attempt > cursor["attempt"])


def decide(
    watch: Watch,
    runs: list[dict],
    wstate: dict | None,
    failing_jobs_for: Callable[[dict], list[str]],
    since: str | None = None,
) -> Decision:
    """Walk the runs not handled yet, oldest first, and say what to report.

    ``wstate`` is ``{"cursor": {"id", "attempt"} | None, "red": {"jobs", "since",
    "named"} | None}`` or ``None`` on the first read of a workflow. In an open
    streak ``jobs`` is the failing set of its last red run and ``named`` every job
    reported since it began: a run alerts only when one of its failing jobs is not
    in ``named``, so a flaky job that leaves the set and comes back is not
    reported twice (#2229). A streak stored before #2229 has no ``named``; its
    ``jobs`` are taken as named. With no cursor only the newest
    completed run is handled, so a first run does not replay history. ``since``
    (a ``YYYY-MM-DD`` date) replaces the stored state: every run created on or
    after it is walked from a green start.
    """
    matching = _matching(watch, runs)
    cursor = (wstate or {}).get("cursor")
    red = (wstate or {}).get("red")
    if since is not None:
        cursor, red = None, None
        new = [r for r in matching if r["created_at"][:10] >= since]
    elif cursor is None:
        new = [r for r in matching if r.get("status") == "completed"][-1:]
    else:
        new = [r for r in matching if _after(cursor, r)]

    alerts: list[Alert] = []
    for run in new:
        if run.get("status") != "completed":
            break  # still running: this run and everything after it wait for a later morning
        cursor = {"id": run["id"], "attempt": run.get("run_attempt") or 1}
        conclusion = run.get("conclusion")
        if conclusion in RED:
            jobs = failing_jobs_for(run)
            if red is None:
                alerts.append(Alert(run, jobs, None))
                red = {"jobs": jobs, "since": run["created_at"][:10], "named": jobs}
            else:
                named = red.get("named", red["jobs"])
                new = [job for job in jobs if job not in named]
                if new:
                    alerts.append(Alert(run, jobs, new))
                red = {**red, "jobs": jobs, "named": sorted({*named, *jobs})}
        elif conclusion == GREEN:
            red = None
    return Decision(alerts, {"cursor": cursor, "red": red})


def failing_jobs(run: dict, jobs: list[dict]) -> list[str]:
    """Sorted names of the run's red jobs; a run with none is named by its conclusion."""
    names = sorted({j["name"] for j in jobs if j.get("conclusion") in RED})
    return names or [f"(no failed job: {run.get('conclusion')})"]


def _fit(head: str, url: str, limit: int) -> str:
    """``head`` and the run link in ``limit`` characters: the head is cut, never the link."""
    block = f"{head}\n{url}"
    if len(block) <= limit:
        return block
    return f"{head[: max(0, limit - len(url) - 2)]}…\n{url}"


def alert_message(watch: Watch, alerts: list[Alert], reserve: int = 0) -> tuple[str, str]:
    """One message for all of a workflow's alerts, never over Telegram's size.

    Telegram refuses a longer text, and an unsent alert is retried the next
    morning, so an oversized message would be rebuilt and refused for ever. The
    newest alerts are kept and the number left out is said. ``reserve`` characters
    are left free for text the caller appends (#2226: the fixer's outcome).
    """
    subject = f"Scheduled CI red: {watch.label}"
    # notify_telegram joins subject and body with "\n\n"
    limit = TELEGRAM_LIMIT - len(subject) - 2 - reserve
    parts = []
    for alert in alerts:
        what = "new red run" if alert.new is None else f"new failing jobs: {', '.join(alert.new)}"
        head = f"{alert.run['created_at'][:10]} — {what}\nFailing jobs: {', '.join(alert.jobs)}"
        parts.append((head, alert.run["html_url"]))
    body = "\n\n".join(_fit(head, url, limit) for head, url in parts)
    if len(body) <= limit:
        return subject, body

    room = limit - NOTE_ROOM
    kept: list[str] = []
    for head, url in reversed(parts):
        block = _fit(head, url, room)
        if kept and len("\n\n".join([block, *kept])) > room:
            break
        kept.insert(0, block)
    left_out = len(parts) - len(kept)
    note = f"({left_out} earlier alerts left out: the message would be too long for Telegram)"
    return subject, "\n\n".join([note, *kept])


def summary_monday(today: date) -> date:
    """The most recent Monday on or before ``today``."""
    return today - timedelta(days=today.weekday())


def summary_week(today: date, last_summary_date: str | None) -> tuple[str, str] | None:
    """[start, end) of the week the summary due today covers, or ``None`` when none is due."""
    monday = summary_monday(today)
    if last_summary_date is not None and last_summary_date >= monday.isoformat():
        return None
    return (monday - timedelta(days=7)).isoformat(), monday.isoformat()


def weekly_summary(
    watches: list[Watch],
    runs_by_watch: Mapping[str, list[dict] | None],
    today: date,
    last_summary_date: str | None,
    cut: frozenset[str] | set[str] = frozenset(),
) -> tuple[str, str] | None:
    """The Monday summary, or ``None`` when this week's has already gone out.

    Due when the most recent Monday is later than ``last_summary_date``, so a
    host that was off on Monday sends it the next morning. Counts the completed
    runs created in the 7 days before that Monday; ``None`` runs mean the read
    failed, and a watch in ``cut`` has older runs that were not read, so its counts
    are a floor. Returned also when every run is green: that is the point of it.
    """
    week_of = summary_week(today, last_summary_date)
    if week_of is None:
        return None
    start, end = week_of
    lines = []
    for watch in watches:
        runs = runs_by_watch.get(watch.key)
        if runs is None:
            lines.append(f"{watch.label}: read failed")
            continue
        week = [
            r
            for r in _matching(watch, runs)
            if r.get("status") == "completed" and start <= r["created_at"][:10] < end
        ]
        red = sum(1 for r in week if r.get("conclusion") in RED)
        if watch.key in cut and min(r["created_at"][:10] for r in runs) >= start:
            lines.append(
                f"{watch.label}: at least {len(week)} runs, {red} red "
                f"(only the newest {len(runs)} were read)"
            )
            continue
        lines.append(f"{watch.label}: {len(week)} runs, {red} red")
    last_day = (date.fromisoformat(end) - timedelta(days=1)).isoformat()
    return f"Scheduled CI weekly summary: {start}..{last_day}", "\n".join(lines)


# -- I/O shell -------------------------------------------------------------------


def _gh_json(run_gh: RunGhFn, watch: Watch, path: str) -> dict:
    reply = run_gh(watch.repo, ["api", path])
    if reply.get("returncode") != 0:
        raise ReadError(reply.get("stderr") or f"gh exited {reply.get('returncode')}")
    try:
        data = json.loads(reply.get("stdout") or "")
    except json.JSONDecodeError as exc:
        raise ReadError(f"unparsable gh reply: {exc}") from None
    if not isinstance(data, dict):
        raise ReadError("unparsable gh reply: not an object")
    return data


def fetch_runs(
    run_gh: RunGhFn, watch: Watch, back_to: str | None = None, cursor_id: int | None = None
) -> tuple[list[dict], bool]:
    """The newest runs, page by page until one is older than ``back_to`` (``YYYY-MM-DD``) and one is
    not newer than run ``cursor_id``, and whether the pages got that far."""
    runs: dict[int, dict] = {}  # by id: a run that starts between two pages repeats a row
    for page in range(1, MAX_PAGES + 1):
        path = (
            f"repos/{watch.repo}/actions/workflows/{watch.workflow}/runs"
            f"?event={watch.event}&per_page={PER_PAGE}&page={page}"
        )
        got = _gh_json(run_gh, watch, path).get("workflow_runs")
        if not isinstance(got, list):
            raise ReadError("unparsable gh reply: no workflow_runs")
        runs.update((r["id"], r) for r in got)
        if len(got) < PER_PAGE or (
            (back_to is None or min(r["created_at"][:10] for r in got) < back_to)
            and (cursor_id is None or min(r["id"] for r in got) <= cursor_id)
        ):
            return list(runs.values()), True
    return list(runs.values()), False


def fetch_failing_jobs(run_gh: RunGhFn, watch: Watch, run: dict) -> list[str]:
    path = f"repos/{watch.repo}/actions/runs/{run['id']}/jobs?filter=latest&per_page=100"
    return failing_jobs(run, _gh_json(run_gh, watch, path).get("jobs") or [])


def _load_state(state_dir: Path) -> dict:
    path = state_dir / "state.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    state.setdefault("last_summary", None)
    state.setdefault("workflows", {})
    return state


def _save_state(state_dir: Path, state: dict) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    tmp = state_dir / "state.json.tmp"
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(state_dir / "state.json")


def load_pending(state_dir: Path) -> list[dict]:
    """The alerts queued for the fixing step (#2226), oldest first."""
    path = state_dir / "pending.json"
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["items"]


def save_pending(state_dir: Path, items: list[dict]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    tmp = state_dir / "pending.json.tmp"
    tmp.write_text(json.dumps({"items": items}, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(state_dir / "pending.json")


def _queue(state_dir: Path, watch: Watch, decision: Decision, message: tuple[str, str]) -> None:
    """Store the workflow's alert as its one pending item.

    The run to handle is the newest alerting one. ``state`` is committed only
    when the item's message is sent, so an item replaced by a later read loses
    nothing: that read walked from the same cursor and its alert covers it.
    """
    alert = decision.alerts[-1]
    item = {
        "watch_key": watch.key,
        "repo": watch.repo,
        "workflow": watch.workflow,
        "run_id": alert.run["id"],
        "html_url": alert.run["html_url"],
        "head_sha": alert.run.get("head_sha"),
        "failing_jobs": alert.jobs,
        "subject": message[0],
        "body": message[1],
        "state": decision.state,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    items = load_pending(state_dir)
    keys = [i["watch_key"] for i in items]
    if watch.key in keys:
        items[keys.index(watch.key)] = item
    else:
        items.append(item)
    save_pending(state_dir, items)


def _log(state_dir: Path, kind: str, workflow: str, result: str, **extra: object) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": datetime.now(UTC).isoformat(timespec="seconds"),
        "kind": kind,
        "workflow": workflow,
        "result": result,
        **extra,
    }
    with (state_dir / "log.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _failed(text: str) -> None:
    print(f"{NAME}: FAILED — {text}", file=sys.stderr)


def run(
    watches: list[Watch],
    *,
    state_dir: Path,
    today: date,
    run_gh: RunGhFn = _default_run_gh,
    post: PostFn = _urllib_post,
    env: Mapping[str, str],
    dry_run: bool = False,
    since: str | None = None,
    defer: bool = False,
    outcome_room: int = 0,
) -> int:
    """Read every watched workflow, send what is due, remember what was sent.

    With ``defer`` a workflow's alert is not sent: it is queued in
    ``pending.json`` (also in a dry run, which is how the fixer's dry run gets
    its items) with ``outcome_room`` characters left free in it, and the
    workflow's state stays uncommitted until the fixer sends the item.

    Returns the exit code: 0, or 1 when any read or any send failed.
    """
    try:
        state = _load_state(state_dir)
    except (OSError, ValueError) as exc:
        _failed(f"state file unreadable: {exc}")
        return 1
    saved = copy.deepcopy(state)
    code = 0

    def deliver(kind: str, workflow: str, message: tuple[str, str]) -> bool:
        subject, body = message
        if dry_run:
            print(f"--- would send ({kind}) ---\n{subject}\n\n{body}\n")
            return True
        try:
            telegram_send(subject, body, env, post)
        except NotifyError as exc:
            _failed(str(exc))
            _log(state_dir, kind, workflow, "failed")
            return False
        _log(state_dir, kind, workflow, "ok")
        return True

    def commit() -> None:
        nonlocal saved
        if not dry_run and state != saved:
            _save_state(state_dir, state)
            saved = copy.deepcopy(state)

    runs_by_watch: dict[str, list[dict] | None] = {}
    cut: set[str] = set()
    week = summary_week(today, state["last_summary"])
    back_to = min(filter(None, (since, week and week[0])), default=None)
    for watch in watches:
        wstate = state["workflows"].get(watch.key)
        cursor = (wstate or {}).get("cursor") if since is None else None
        try:
            runs, whole = fetch_runs(run_gh, watch, back_to, cursor and cursor["id"])
            decision = decide(
                watch, runs, wstate, lambda r, w=watch: fetch_failing_jobs(run_gh, w, r), since
            )
        except ReadError as exc:
            _failed(f"{watch.label}: {exc}")
            runs_by_watch.setdefault(watch.key, None)
            code = 1
            continue
        runs_by_watch[watch.key] = runs
        if not whole:
            cut.add(watch.key)
        gap = ""
        if not whole and cursor and cursor["id"] < min(r["id"] for r in runs):
            gap = (
                f"the last handled run is older than the {len(runs)} runs read; "
                "runs in between were not read"
            )
            print(f"{NAME}: GAP — {watch.label}: {gap}")
        message = None
        if decision.alerts:
            room = (outcome_room if defer else 0) + (len(gap) + 4 if gap else 0)
            subject, body = alert_message(watch, decision.alerts, room)
            message = subject, f"{body}\n\n({gap})" if gap else body
        elif gap:
            message = f"Scheduled CI not read whole: {watch.label}", gap
        if decision.alerts and defer:
            _queue(state_dir, watch, decision, message)
            continue  # state not committed: the fixer commits it with the item's message
        if message and not deliver("alert", watch.key, message):
            code = 1
            continue  # state not committed: the message is retried on the next run
        state["workflows"][watch.key] = decision.state
        commit()

    summary = weekly_summary(watches, runs_by_watch, today, state["last_summary"], cut)
    if summary is not None:
        if deliver("summary", "all", summary):
            state["last_summary"] = summary_monday(today).isoformat()
            commit()
        else:
            code = 1

    if dry_run:
        print("--- state a live run would write ---")
        print(json.dumps(state, indent=2, ensure_ascii=False))
    return code


HOST_REFUSAL = (
    f"refused: routines are host-only ({DEVICE_CONF_RELPATH} routine_host != true); "
    "use --dry-run to read without sending."
)


def since_problem(since: str | None, dry_run: bool) -> str | None:
    """Why ``--since`` cannot be taken, or ``None``."""
    if since is None:
        return None
    if not dry_run:
        return "--since needs --dry-run"
    try:
        # Runs are compared with it as text, so only the exact form is taken:
        # "20261031" is a date to fromisoformat and matches no run.
        if date.fromisoformat(since).isoformat() != since:
            raise ValueError(since)
    except ValueError:
        return "--since is not a YYYY-MM-DD date"
    return None


def host_refusal(root: Path) -> str | None:
    """Why a live run is refused here, or ``None`` on the routine host. Same gate as /weekly-release
    Step 0: one device is the host, every other one refuses, so two devices never report the same
    run. A config that cannot be read is said as such: on the host it stops the morning read, and
    "routines are host-only" would send its owner looking in the wrong place."""
    try:
        device = json.loads((root / DEVICE_CONF_RELPATH).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return (
            f"refused: cannot tell whether this device is the routine host: {DEVICE_CONF_RELPATH}: "
            f"{exc}; use --dry-run to read without sending."
        )
    return None if isinstance(device, dict) and is_routine_host(device) else HOST_REFUSAL


def main(
    argv: list[str],
    *,
    root: Path | None = None,
    conf_root: Path | None = None,
    run_gh: RunGhFn = _default_run_gh,
    post: PostFn = _urllib_post,
    today: date | None = None,
    environ: Mapping[str, str] = os.environ,
    env_file: Path | None | str = "repo",
) -> int:
    parser = argparse.ArgumentParser(prog=f"{NAME}.py", description=__doc__)
    parser.add_argument(
        "--dry-run", action="store_true", help="read and print; send and write nothing"
    )
    parser.add_argument(
        "--since", metavar="YYYY-MM-DD", help="dry run only: replay runs from this date"
    )
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR)
    args = parser.parse_args(argv)
    root = root or Path(resolve_jarvis_home())  # this device's jarvis checkout

    problem = since_problem(args.since, args.dry_run)
    if problem:
        print(f"{NAME}: {problem}", file=sys.stderr)
        return 2
    refusal = None if args.dry_run else host_refusal(root)
    if refusal:
        print(refusal, file=sys.stderr)
        return 1

    try:
        watches = read_watches(root, conf_root)
    except (OSError, ValueError) as exc:
        _failed(f"{WATCH_CONF_RELPATH}: {exc}")
        return 1

    # A scheduled session has no environment prepared: notify_telegram's loader
    # fills the Telegram keys from the jarvis checkout's .env, the process environment wins.
    env = resolve_env(environ, repo_env_file() if env_file == "repo" else env_file)
    return run(
        watches,
        state_dir=args.state_dir,
        today=today or date.today(),
        run_gh=run_gh,
        post=post,
        env=env,
        dry_run=args.dry_run,
        since=args.since,
    )


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    raise SystemExit(main(sys.argv[1:]))
