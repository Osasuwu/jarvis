"""A throwaway git repo set up for the experiment layer, and a runner for the real CLI.

Shared by the `exp` tests. Every test drives
`skills/experiment/exp.py` as a subprocess, the way a repo's launch path calls it, in a repo
built under `tmp_path`, so nothing depends on this checkout's state or the developer's setup.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXP_DIR = REPO_ROOT / "skills" / "experiment"
EXP = EXP_DIR / "exp.py"

SETTINGS = """runs_dir = "experiments/runs"
index_dir = "experiments/index"

[manifest]
context = ["code_version", "config", "inputs", "environment", "model", "material"]

[manifest.channels.stdout]
unit = "text lines"
time_base = "none"

[manifest.channels.stderr]
unit = "text lines"
time_base = "none"
"""

# The repo's harness: writes one domain channel into the run folder the wrapper hands it, prints a
# line, and in "wait" mode holds until a sentinel file appears (so a test can kill the wrapper
# while the run is in flight).
HARNESS = """import os, pathlib, sys, time

mode = sys.argv[1] if len(sys.argv) > 1 else "ok"
channels = pathlib.Path(os.environ["EXP_CHANNELS_DIR"])
(channels / "events.csv").write_text("t,value\\n0,1\\n", encoding="utf-8")
print("harness ran", flush=True)
if mode == "wait":
    sentinel = pathlib.Path(sys.argv[2])
    for _ in range(600):
        if sentinel.exists():
            break
        time.sleep(0.05)
if mode == "big":
    rows = int(sys.argv[2])
    with (channels / "events.csv").open("w", encoding="utf-8", newline="\\n") as out:
        out.write("t,value\\n")
        for i in range(rows):
            out.write(f"{i},{i % 7}\\n")
if mode == "fail":
    sys.exit(3)
if mode == "crlf":
    sys.stdout.buffer.write(b"crlf line\\r\\n")
    sys.stdout.flush()
"""

INPUT = b"unit\tstate\nR01.1\topen\n"
CRITERION = b"# Criterion\n\nP1: at most 50% open.\n"


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def make_repo(
    tmp_path: Path, settings: str = SETTINGS, files: dict[str, str] | None = None
) -> Path:
    repo = tmp_path / "repo"
    (repo / "experiments").mkdir(parents=True)
    (repo / "experiments" / "exp.toml").write_text(settings, encoding="utf-8")
    for name, text in (files or {}).items():
        (repo / name).write_text(text, encoding="utf-8")
    (repo / "harness.py").write_text(HARNESS, encoding="utf-8")
    (repo / "input.tsv").write_bytes(INPUT)
    (repo / "criterion.md").write_bytes(CRITERION)
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")
    return repo


# Set by OneDrive on Windows, and a store root may name it: stripped, so no test can reach a real store.
STORE_VARS = ("OneDrive", "ONEDRIVE")


# Set by Claude Code in its shells; the wrapper reads it as "agent-started".
AGENT_VAR = "CLAUDECODE"


def clean_env() -> dict[str, str]:
    """The test process's environment without anything that would steer git, the wrapper or a store,
    or do the wrapper's work for it: a cloud session sets PYTHONUNBUFFERED itself."""
    return {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("EXP_", "GIT_", "GITLEAKS", *STORE_VARS))
        and k not in (AGENT_VAR, "PYTHONUNBUFFERED")
    }


_LAUNCHER: list[Path] = []


def fake_gitleaks() -> Path:
    """An executable that runs `fake_gitleaks.py`: the scanner every `exp` call gets unless a test
    names another in EXP_GITLEAKS. Made once per test process."""
    if not _LAUNCHER:
        folder = Path(tempfile.mkdtemp(prefix="exp-fake-gitleaks-"))
        script = Path(__file__).resolve().parent / "fake_gitleaks.py"
        if os.name == "nt":
            launcher = folder / "gitleaks.cmd"
            launcher.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
        else:
            launcher = folder / "gitleaks"
            launcher.write_text(
                f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8"
            )
            launcher.chmod(0o755)
        _LAUNCHER.append(launcher)
    return _LAUNCHER[0]


def exp(
    repo: Path,
    *args: str,
    timeout: float = 60,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(EXP), *args],
        cwd=cwd or repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=timeout,
        env={**clean_env(), "EXP_GITLEAKS": str(fake_gitleaks()), **(env or {})},
    )


def run_args(*extra: str, cls: str = "exploratory", harness: tuple[str, ...] = ()) -> list[str]:
    """A complete `exp run` command line over the harness, every common context field given."""
    return [
        "run",
        "--key",
        "q-key",
        "--class",
        cls,
        "--input",
        "input.tsv",
        "--model",
        "none",
        "--material",
        "bench",
        *extra,
        "--",
        sys.executable,
        "harness.py",
        *harness,
    ]


def index_files(repo: Path) -> list[Path]:
    index = repo / "experiments" / "index"
    return sorted(index.glob("*.json")) if index.is_dir() else []


def run_dirs(repo: Path) -> list[Path]:
    runs = repo / "experiments" / "runs"
    return sorted(p for p in runs.iterdir() if p.is_dir()) if runs.is_dir() else []


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def save(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def only_run(repo: Path) -> tuple[Path, dict, Path, dict]:
    """The one run in the repo: its folder, record, index file and index entry."""
    dirs, files = run_dirs(repo), index_files(repo)
    assert len(dirs) == 1 and len(files) == 1, (dirs, files)
    record_path = dirs[0] / "record.json"
    return dirs[0], load(record_path), files[0], load(files[0])


# Index entries the index reader keeps (each has a run_id) that the budget cannot read: (end_ago of
# the run, the fields set on it, the reason `exp run` names). `ended_at` is dropped when end_ago is
# None, so the wall-clock cap decides the span. One table for `exp run` and `exp check`.
UNUSABLE = [
    (0.25, {"started_at": "yesterday"}, "started_at is not a time (ValueError)"),
    (0.25, {"ended_at": 5}, "ended_at is not a time (TypeError)"),
    (0.25, {"started_at": None}, "no started_at"),
    (0.25, {"started_at": "2026-01-01T00:00:00"}, "started_at has no time zone"),
    (0.25, {"ended_at": "2026-01-01T00:00:00"}, "ended_at has no time zone"),
    (0.25, {"limits": "agent"}, "limits is not a JSON object (str)"),
    (0.25, {"limits": []}, "limits is not a JSON object (list)"),
    (
        None,
        {"limits": {"started_by": "agent", "wall_clock_seconds": "1h"}},
        "wall_clock_seconds is not a number (str)",
    ),
    (
        None,
        {"limits": {"started_by": "agent", "wall_clock_seconds": -60}},
        "wall_clock_seconds is below 0",
    ),
    (
        None,
        {"limits": {"started_by": "agent", "wall_clock_seconds": 1e300}},
        "wall_clock_seconds is out of range",
    ),
    (
        None,
        {"limits": {"started_by": "agent", "wall_clock_seconds": float("nan")}},
        "wall_clock_seconds is out of range",
    ),
]


def set_fields(entry: dict, fields: dict) -> None:
    """Set each field on an index entry; a None value deletes it."""
    for name, value in fields.items():
        if value is None:
            del entry[name]
        else:
            entry[name] = value
