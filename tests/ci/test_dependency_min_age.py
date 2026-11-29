"""The minimum release age of the versions jarvis installs (#2143, row 19 of
`docs/reference/failure-class-coverage.md`).

#2215 set it to 7 days in both places that pick versions: Dependabot (`cooldown.default-days`)
and uv (`[tool.uv] exclude-newer`, which uv records in `uv.lock` as `exclude-newer-span`). uv
enforces it only while it resolves: a `uv.lock` edited by hand to carry a younger file passes
`uv lock --check` and `uv sync --locked` (#2219, experiment E2c). The second test closes that
route by reading the age of every locked file from the lock itself. uv treats such a lock as
current, so the `pytest` job's `uv sync` (no `--locked`) leaves it as it is for this test to read.

The second test reads the clock, against test-quality.md's *Hermetic* rule, because "younger than
7 days" is a statement about now. It cannot flip a green `main` red: a file's age only grows, so a
lock that passes today passes on every later day. It is red only while the lock holds a file
uploaded less than 7 days before the run, which is the case it exists for.
"""

from __future__ import annotations

import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPENDABOT = REPO_ROOT / ".github" / "dependabot.yml"
PYPROJECT = REPO_ROOT / "pyproject.toml"
UV_LOCK = REPO_ROOT / "uv.lock"

# The value #2215 chose (#2143 AC2): the repo updates monthly, so a week costs one cycle at most.
MIN_AGE = timedelta(days=7)


def test_minimum_release_age_is_seven_days_for_dependabot_and_uv():
    updates = yaml.safe_load(DEPENDABOT.read_text(encoding="utf-8"))["updates"]
    assert updates, "dependabot.yml has no update entries"
    # Per entry, not per ecosystem: two entries of one ecosystem (another directory) must both
    # carry the cooldown.
    wrong = [
        (u["package-ecosystem"], u.get("directory"), u.get("cooldown", {}).get("default-days"))
        for u in updates
        if u.get("cooldown", {}).get("default-days") != 7
    ]
    assert wrong == [], wrong

    # Only pyproject.toml is pinned here. The lock's `exclude-newer-span` cannot be: the `pytest`
    # job runs `uv sync` without `--locked`, which re-locks a lock out of step with
    # pyproject.toml before this test reads it. Such a lock fails `uv sync --locked` in the
    # required `ruff` check instead.
    uv = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["tool"]["uv"]
    assert uv.get("exclude-newer") == "7 days"


def _locked_files(lock):
    """(package, version, url, upload-time or None) for every sdist and wheel in the lock."""
    for pkg in lock.get("package", []):
        entries = [pkg["sdist"]] if "sdist" in pkg else []
        entries += pkg.get("wheels", [])
        for entry in entries:
            yield pkg["name"], pkg["version"], entry["url"], entry.get("upload-time")


def _is_the_project(pkg):
    return pkg.get("source") in ({"editable": "."}, {"virtual": "."})


def test_every_locked_file_is_older_than_the_minimum_age():
    lock = tomllib.loads(UV_LOCK.read_text(encoding="utf-8"))
    cutoff = datetime.now(timezone.utc) - MIN_AGE

    # A package from anywhere but the index has no upload time, so its age cannot be read:
    # a git or URL source would carry a version past the minimum age unseen.
    off_index = [
        p["name"]
        for p in lock.get("package", [])
        if "registry" not in p.get("source", {}) and not _is_the_project(p)
    ]
    assert off_index == [], f"locked packages with no index source: {off_index}"

    files = list(_locked_files(lock))
    assert files, "uv.lock lists no sdists or wheels"
    too_young = [
        (name, version, url, uploaded)
        for name, version, url, uploaded in files
        if uploaded is None or datetime.fromisoformat(uploaded) > cutoff
    ]
    assert too_young == [], (
        f"files uploaded after {cutoff:%Y-%m-%dT%H:%MZ} (minimum age {MIN_AGE.days} days), "
        f"or with no upload-time: {too_young}"
    )
