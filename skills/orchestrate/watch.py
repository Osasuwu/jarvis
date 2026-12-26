"""The /orchestrate run's waker: exits, printing one line, on the first change the PM must act on.

/orchestrate copies this file into the run dir at kickoff and starts it as a background Bash command
(`run_in_background: true`); the app re-invokes the PM session when the command exits, with no time
limit on it in the desktop app (code.claude.com/docs/en/tools-reference.md, "Time limit for background
commands"). It covers what the app does not wake the PM for:

- a worker's report: the file count in `<run-dir>/reports` exceeds the count at arming (a worker stuck
  at a permission prompt never ends its turn, so no side-sessions event comes);
- a watched PR leaving OPEN, merged or closed by a person: Auto-fix wakes a session on CI failures,
  conflicts and review comments, never on a merge or close (`mcp__ccd_pr__set_monitor`);
- the cap, a heartbeat, so a run with nothing changing still re-reads its state.

    python -X utf8 "$RUN/watch.py" --reports <count at arming> --cap <seconds> [--pr owner/repo#N ...]

PR states are read with `gh pr view` every `--gh-every` seconds (default 600, and once at start, so a
merge made before arming is seen at once). It reads the merge state only, never CI. A failed `gh`
call is skipped: one network error must not end the watch, but a PR whose call failed three checks
running (expired auth, a wrong number) ends it, since the PM would otherwise rely on a dead watch; so
does a gh that is not on PATH, at once.
Exit 0 always, with one of: `report: <n> reports (armed at <m>)`, `pr: <owner/repo#N> <STATE>[, ...]`,
`gh: failing for <k> checks running: <owner/repo#N>[, ...]`, `gh: not found on PATH, PR watch is off`,
`heartbeat: <cap>s`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

FAILING_CHECKS = 3  # failed checks of one PR in a row: nobody watches it, say so


def report_count(run: Path) -> int:
    reports = run / "reports"
    return sum(1 for p in reports.iterdir() if p.is_file()) if reports.is_dir() else 0


def pr_state(gh: str, ref: str) -> str | None:
    repo, _, number = ref.rpartition("#")
    try:
        r = subprocess.run(
            [gh, "pr", "view", number, "--repo", repo, "--json", "state"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        return json.loads(r.stdout)["state"] if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--reports", type=int, required=True, help="report count when the watch was armed"
    )
    ap.add_argument("--cap", type=float, required=True, help="seconds until the heartbeat exit")
    ap.add_argument(
        "--pr", action="append", default=[], help="owner/repo#N whose merge or close ends the watch"
    )
    ap.add_argument("--tick", type=float, default=60, help="seconds between report checks")
    ap.add_argument("--gh-every", type=float, default=600, help="seconds between PR state checks")
    a = ap.parse_args(argv)

    run = Path(__file__).resolve().parent
    gh = shutil.which("gh") if a.pr else None
    if a.pr and gh is None:
        print("gh: not found on PATH, PR watch is off")
        return 0
    start = time.monotonic()
    last_gh = None
    failing = dict.fromkeys(a.pr, 0)
    while True:
        n = report_count(run)
        if n > a.reports:
            print(f"report: {n} reports (armed at {a.reports})")
            return 0
        now = time.monotonic()
        if gh and (last_gh is None or now - last_gh >= a.gh_every):
            last_gh = now
            states = {ref: pr_state(gh, ref) for ref in a.pr}
            changed = [f"{ref} {s}" for ref, s in states.items() if s not in (None, "OPEN")]
            if changed:
                print("pr: " + ", ".join(changed))
                return 0
            failing = {ref: failing[ref] + 1 if s is None else 0 for ref, s in states.items()}
            dead = [ref for ref, k in failing.items() if k >= FAILING_CHECKS]
            if dead:
                print(f"gh: failing for {FAILING_CHECKS} checks running: {', '.join(dead)}")
                return 0
        if now - start >= a.cap:
            print(f"heartbeat: {a.cap:g}s")
            return 0
        time.sleep(a.tick)


if __name__ == "__main__":
    sys.exit(main())
