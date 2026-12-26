"""watch.py wakes the /orchestrate PM on a merge or close it was not told about, a new report, or its cap.

Each test runs the real script from a copy in a temp run dir, as the skill does (it reads `reports/`
beside itself), with `tests/fake_gh.py` first on PATH answering `gh pr view`. The merge exit is the
one the app gives no event for (DISPATCH.md § 6. Wakes).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills" / "orchestrate"
FAKE_GH = Path(__file__).resolve().parent / "fake_gh.py"


def run_watch(
    tmp: Path, prs: dict, *args: str, reports: int = 0, mode: str = "ok", gh: bool = True
) -> subprocess.CompletedProcess:
    run = tmp / "run"
    (run / "reports").mkdir(parents=True)
    for i in range(reports):
        (run / "reports" / f"w{i}.md").write_text("STATE: merged\n", encoding="utf-8")
    shutil.copy(SKILL / "watch.py", run / "watch.py")
    bin_ = tmp / "bin"
    bin_.mkdir()
    if os.name == "nt":
        (bin_ / "gh.cmd").write_text(f'@"{sys.executable}" "{FAKE_GH}" %*\r\n', encoding="utf-8")
    else:
        sh = bin_ / "gh"
        sh.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_GH}" "$@"\n', encoding="utf-8")
        sh.chmod(0o755)
    state = tmp / "gh-state.json"
    state.write_text(
        json.dumps({"prs": prs, "mode": mode, "log": str(tmp / "gh.jsonl")}), encoding="utf-8"
    )
    path = str(bin_) + os.pathsep + os.environ.get("PATH", "") if gh else str(tmp / "empty")
    env = {**os.environ, "PATH": path, "FAKE_GH_STATE": str(state)}
    return subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(run / "watch.py"),
            "--tick",
            "0.05",
            "--gh-every",
            "0",
            *args,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        timeout=60,
    )


def test_a_merged_pr_ends_the_watch_naming_it(tmp_path: Path) -> None:
    r = run_watch(
        tmp_path,
        {"5": {"state": "MERGED"}, "6": {"state": "OPEN"}},
        "--reports",
        "0",
        "--cap",
        "5",
        "--pr",
        "o/r#6",
        "--pr",
        "o/r#5",
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "pr: o/r#5 MERGED"


def test_a_closed_pr_ends_the_watch_too(tmp_path: Path) -> None:
    r = run_watch(
        tmp_path, {"7": {"state": "CLOSED"}}, "--reports", "0", "--cap", "5", "--pr", "o/r#7"
    )
    assert r.stdout.strip() == "pr: o/r#7 CLOSED"


def test_open_prs_and_no_new_report_end_only_at_the_cap(tmp_path: Path) -> None:
    r = run_watch(
        tmp_path,
        {"5": {"state": "OPEN"}},
        "--reports",
        "1",
        "--cap",
        "0.5",
        "--pr",
        "o/r#5",
        reports=1,
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "heartbeat: 0.5s"


def test_a_report_past_the_armed_count_ends_the_watch(tmp_path: Path) -> None:
    r = run_watch(
        tmp_path,
        {"5": {"state": "OPEN"}},
        "--reports",
        "1",
        "--cap",
        "5",
        "--pr",
        "o/r#5",
        reports=2,
    )
    assert r.stdout.strip() == "report: 2 reports (armed at 1)"


def test_two_failing_gh_checks_do_not_end_the_watch_early(tmp_path: Path) -> None:
    # gh runs at 0 s and 0.6 s, both fail; the cap at 1 s comes before a third check.
    r = run_watch(
        tmp_path,
        {},
        "--reports",
        "0",
        "--cap",
        "1",
        "--gh-every",
        "0.6",
        "--pr",
        "o/r#5",
        mode="fail",
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "heartbeat: 1s"


def test_gh_failing_three_checks_running_ends_the_watch_saying_so(tmp_path: Path) -> None:
    r = run_watch(tmp_path, {}, "--reports", "0", "--cap", "5", "--pr", "o/r#5", mode="fail")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "gh: failing for 3 checks running: o/r#5"


def test_one_pr_that_cannot_be_read_ends_the_watch_though_the_others_answer(tmp_path: Path) -> None:
    r = run_watch(
        tmp_path,
        {"5": {"state": "OPEN"}},
        "--reports",
        "0",
        "--cap",
        "5",
        "--pr",
        "o/r#5",
        "--pr",
        "o/r#404",
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "gh: failing for 3 checks running: o/r#404"


def test_a_missing_gh_ends_a_pr_watch_at_once(tmp_path: Path) -> None:
    r = run_watch(tmp_path, {}, "--reports", "0", "--cap", "5", "--pr", "o/r#5", gh=False)
    assert (r.returncode, r.stdout.strip()) == (0, "gh: not found on PATH, PR watch is off")
