"""Characterization of every path reader against the real config (#2067).

#2067 moves four readers of "which paths are dangerous" behind one module. This table pins
what each reader answers for every entry of today's jarvis `config/protected-paths.json` buckets,
`config/plan_review.yaml`'s shared-surface globs and `code_gate_verdict`'s gate-machinery set,
plus redrobot's guarded paths as negative controls (below),
so the move cannot change an answer silently: a row that differs is either a drift fix the
issue names or a regression. The values were recorded from the readers on main before the
move, not derived from the code under test.

Columns, per path:
  to_tickets  — `classify_static_paths` (cls, bucket), the /to-tickets Q1 answer for jarvis
  path_tier   — `risk_tier.path_tier` tier against this repo's own list
  classifier  — the plan classifier's ordinal, what `risk_tier.classifier_tier` computes for a
                one-path diff
  gate        — `code_gate_verdict.is_gate_machinery`

The redrobot columns left with the redrobot entry (#2308): redrobot keeps its own
`config/protected-paths.json`, and its own tests pin that list. The eight redrobot-path rows
are no longer entries of this file. They stay as jarvis negative controls, paths no jarvis
list holds, so a redrobot glob leaking into a jarvis bucket goes red; their redrobot answer
(to_tickets guarded, path_tier HIGH) left with the columns.

Case variants and backslash paths are left out here: on main `fnmatch.fnmatch` folded case on
Windows only, so their recorded answer depended on the OS. `agents/path_policy.py` now pins
both (case-insensitive, backslashes normalised); its own tests cover them.

Rows that changed with the move, each a drift fix #2067 names:
`config/repos.conf` to_tickets none -> guarded and path_tier LOW -> HIGH;
`agents/plan_lock.py` and `agents/path_policy.py` path_tier LOW -> HIGH; gate machinery for
`.github/actions` (bare), `agents/path_policy.py` and `config/protected-paths.json`
False -> True. Added since: `.github/scripts/github_client.py`, which the verdict job
executes, joined the gate bucket (#2068). Changed by #2200: only the `guarded` bucket floors
`path_tier`, so every jarvis `hitl`, `machinery` and `gate` row went HIGH -> LOW.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import to_tickets_afk_fit as afk_fit  # noqa: E402
from agents.plan_classifier import ChangeSet, classify, prod_areas_from_paths  # noqa: E402
from agents.plan_review_config import load_plan_review_config  # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / ".github" / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


risk_tier = _load("risk_tier")
gate = _load("code_gate_verdict")

JARVIS = "Osasuwu/jarvis"
NONE = (None, None)
HITL = (3, "hitl")
GUARDED = (2, "guarded")

# path: (to_tickets, path_tier, classifier ordinal, gate machinery), all for jarvis
EXPECTED = {
    # jarvis hitl
    "config/SOUL.md": (HITL, "LOW", 1, False),
    "AGENTS.md": (HITL, "LOW", 1, False),
    ".gitleaks.toml": (HITL, "LOW", 1, False),
    ".pre-commit-config.yaml": (HITL, "LOW", 1, False),
    ".claude/settings.json": (HITL, "LOW", 1, False),
    # jarvis guarded, which is also the plan classifier's shared-surface list
    "config/repos.conf": (GUARDED, "HIGH", 2, False),
    # jarvis machinery
    ".github/sub/f.py": (NONE, "LOW", 1, False),
    ".github": (NONE, "LOW", 1, False),
    ".claude/sub/f.py": (NONE, "LOW", 1, False),
    ".claude": (NONE, "LOW", 1, False),
    "agents/plan_classifier.py": (NONE, "LOW", 1, False),
    "agents/plan_review_config.py": (NONE, "LOW", 1, False),
    "config/plan_review.yaml": (NONE, "LOW", 1, False),
    "config/protected-paths.json": (NONE, "LOW", 1, True),
    "scripts/to_tickets_afk_fit.py": (NONE, "LOW", 1, False),
    "pyproject.toml": (NONE, "LOW", 1, False),
    "uv.lock": (NONE, "LOW", 1, False),
    "package.json": (NONE, "LOW", 1, False),
    "package-lock.json": (NONE, "LOW", 1, False),
    "docs/reference/github-repo-setup.md": (NONE, "LOW", 1, False),
    "docs/reference/test-quality.md": (NONE, "LOW", 1, False),
    "docs/security/sub/f.py": (NONE, "LOW", 1, False),
    "docs/security": (NONE, "LOW", 1, False),
    ".gitleaksignore": (NONE, "LOW", 1, False),
    "SECURITY.md": (NONE, "LOW", 1, False),
    # redrobot's guarded paths, which no jarvis list holds
    "redrobot/driver/sub/f.py": (NONE, "LOW", 1, False),
    "redrobot/driver": (NONE, "LOW", 1, False),
    "redrobot/planning/sub/f.py": (NONE, "LOW", 1, False),
    "redrobot/planning": (NONE, "LOW", 1, False),
    "redrobot/experiments.py": (NONE, "LOW", 1, False),
    "tests/safety/sub/f.py": (NONE, "LOW", 1, False),
    "tests/safety": (NONE, "LOW", 1, False),
    "tests/experiments/test_rehearsal_guard.py": (NONE, "LOW", 1, False),
    # code_gate_verdict's gate machinery
    ".github/workflows/code-review.yml": (NONE, "LOW", 1, True),
    ".github/workflows/code-gate-verdict.yml": (NONE, "LOW", 1, True),
    ".github/scripts/code_gate_verdict.py": (NONE, "LOW", 1, True),
    ".github/scripts/github_client.py": (NONE, "LOW", 1, True),
    ".github/actions/sub/f.py": (NONE, "LOW", 1, True),
    ".github/actions": (NONE, "LOW", 1, True),
    # outside every list today
    "agents/plan_lock.py": (NONE, "LOW", 1, False),
    "agents/path_policy.py": (NONE, "LOW", 1, True),
    "agents/__init__.py": (NONE, "LOW", 1, False),
    "README.md": (NONE, "LOW", 1, False),
    "docs/guide.md": (NONE, "LOW", 1, False),
    "src/app.py": (NONE, "LOW", 1, False),
    ".github/workflows/pytest.yml": (NONE, "LOW", 1, False),
    ".github/scripts/unblock_ready.py": (NONE, "LOW", 1, False),
}


def _row(path, protected, plan_config):
    jarvis = afk_fit.classify_static_paths([path], JARVIS, protected)
    return (
        (jarvis.cls, jarvis.bucket),
        risk_tier.path_tier([path], JARVIS, ROOT)[0],
        classify(
            plan_config,
            ChangeSet(
                (path,), 0, prod_areas_from_paths((path,), plan_config.class_2.prod_areas[JARVIS])
            ),
        ),
        gate.is_gate_machinery([path], JARVIS),
    )


def test_every_reader_answers_each_listed_path_as_recorded():
    protected = afk_fit.load_protected_paths(ROOT / "config" / "protected-paths.json")
    plan_config = load_plan_review_config(ROOT / "config" / "plan_review.yaml")
    got = {path: _row(path, protected, plan_config) for path in EXPECTED}
    mismatches = {path: got[path] for path in EXPECTED if got[path] != EXPECTED[path]}
    assert mismatches == {}
