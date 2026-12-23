"""Loader for the plan-review classification config (issue #1685, v2 vocabulary
per #1707).

Single classification artifact: class-2 trigger thresholds, the exempt
(mechanical, no-human-review) criteria list, and the class-3 (true-HITL)
criteria list live in one YAML file (``config/plan_review.yaml``), loaded by
:func:`load_plan_review_config`. No threshold, glob, or criterion is
hardcoded on any code path that consumes this config — every value comes
from the file on disk.

Schema v2 (#1707) split what v1 called ``class_3`` into two distinct keys:
``exempt`` (the old class_3 — mechanical criteria needing no human review)
and a new ``class_3`` (true HITL: the change cannot close without a human).
A v1 document is rejected with a rename-explaining error rather than
silently misread.

The shared-surface globs are not in the YAML (#2067): ``class_2.shared_surface_repo``
names a repo entry in the sibling ``protected-paths.json``, and that entry's
``guarded`` bucket, read through :mod:`agents.path_policy`, fills
``Class2Thresholds.shared_surface_globs``. A YAML still carrying
``shared_surface_globs`` is rejected rather than silently ignored.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from agents import path_policy

_SCHEMA_VERSION = "v2"


@dataclass(frozen=True)
class Class2Thresholds:
    shared_surface_globs: tuple[str, ...]
    churn_threshold: int
    min_prod_areas: int
    # The repo whose `guarded` bucket gave `shared_surface_globs`; also the repo
    # `evaluate_trigger` counts areas for by default (#2200).
    shared_surface_repo: str
    # owner/repo -> {area name -> globs}, in config order (#2200).
    prod_areas: dict[str, dict[str, tuple[str, ...]]]


@dataclass(frozen=True)
class ExemptCriteria:
    """Mechanical criteria exempt from human review (the old ``class_3``)."""

    mechanical_criteria: tuple[str, ...]


@dataclass(frozen=True)
class Class3Criteria:
    """True-HITL criteria (#1573 AC2) — the change cannot close without a
    human: admin rights, credential provisioning, live third-party state
    verification, physical-device binding, or a whitelist-barred shared-
    surface DDL."""

    mechanical_criteria: tuple[str, ...]


@dataclass(frozen=True)
class ModelFloors:
    """Model floors for the plan-review stage (issue #1686 AC9): read from
    operator config, never hardcoded on a call path."""

    planner: str
    critic: str


@dataclass(frozen=True)
class PlanReviewConfig:
    class_2: Class2Thresholds
    exempt: ExemptCriteria
    class_3: Class3Criteria
    models: ModelFloors


_REQUIRED_CLASS_2_KEYS = ("shared_surface_repo", "churn_threshold", "min_prod_areas", "prod_areas")
_REQUIRED_EXEMPT_KEYS = ("mechanical_criteria",)
_REQUIRED_CLASS_3_KEYS = ("mechanical_criteria",)
_REQUIRED_MODELS_KEYS = ("planner", "critic")


def _prod_areas(
    raw: object, path: Path, surface_repo: str
) -> dict[str, dict[str, tuple[str, ...]]]:
    """`class_2.prod_areas` checked and frozen into tuples (#2200): repo -> a non-empty
    mapping of area -> a non-empty list of non-empty glob strings, with an entry for
    `surface_repo`."""

    def bad(why: str) -> ValueError:
        return ValueError(f"plan-review config {path}: class_2.prod_areas {why} (#2200)")

    if not isinstance(raw, dict) or not raw:
        raise bad("must be a non-empty mapping of owner/repo -> {area: [globs]}")
    areas: dict[str, dict[str, tuple[str, ...]]] = {}
    for repo, entry in raw.items():
        if not isinstance(entry, dict) or not entry:
            raise bad(f"entry {repo!r} must be a non-empty mapping of area -> [globs]")
        areas[str(repo)] = {}
        for name, globs in entry.items():
            if (
                not isinstance(globs, list)
                or not globs
                or not all(isinstance(g, str) and g for g in globs)
            ):
                raise bad(f"area {repo!r}/{name!r} must be a non-empty list of non-empty globs")
            areas[str(repo)][str(name)] = tuple(globs)
    if surface_repo not in areas:
        raise bad(f"has no entry for the shared_surface_repo {surface_repo!r}")
    return areas


def load_plan_review_config(path: str | Path) -> PlanReviewConfig:
    """Load and validate the plan-review classification config.

    ``path`` may be a ``str`` or a ``Path`` (#1983: the /implement plan step
    passes a plain string).

    Raises ``FileNotFoundError`` if ``path`` or its sibling
    ``protected-paths.json`` does not exist, ``ValueError`` if the file is
    missing a required key, is on a stale schema version, still lists
    ``shared_surface_globs``, or names a repo with no ``guarded`` bucket.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"plan-review config not found: {path}")

    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}

    schema_version = raw.get("schema_version")
    if schema_version != _SCHEMA_VERSION:
        raise ValueError(
            f"plan-review config {path}: schema_version {schema_version!r} is stale "
            f"(expected {_SCHEMA_VERSION!r}) — #1707 renamed the old class_3: "
            "(mechanical, no-human-review) key to exempt:, and freed class_3: for "
            "the true-HITL criteria; rename class_3: to exempt:, add a new class_3: "
            'section, and set schema_version: "v2"'
        )

    class_2_raw = raw.get("class_2") or {}
    if "shared_surface_globs" in class_2_raw:
        raise ValueError(
            f"plan-review config {path}: class_2.shared_surface_globs moved in #2067 to the "
            "`guarded` bucket of the sibling protected-paths.json — replace it with "
            "class_2.shared_surface_repo naming that repo entry"
        )
    missing_2 = [k for k in _REQUIRED_CLASS_2_KEYS if k not in class_2_raw]
    if missing_2:
        raise ValueError(f"plan-review config {path}: class_2 missing keys {missing_2}")

    exempt_raw = raw.get("exempt") or {}
    missing_exempt = [k for k in _REQUIRED_EXEMPT_KEYS if k not in exempt_raw]
    if missing_exempt:
        raise ValueError(f"plan-review config {path}: exempt missing keys {missing_exempt}")

    class_3_raw = raw.get("class_3") or {}
    missing_3 = [k for k in _REQUIRED_CLASS_3_KEYS if k not in class_3_raw]
    if missing_3:
        raise ValueError(f"plan-review config {path}: class_3 missing keys {missing_3}")

    models_raw = raw.get("models") or {}
    missing_models = [k for k in _REQUIRED_MODELS_KEYS if k not in models_raw]
    if missing_models:
        raise ValueError(f"plan-review config {path}: models missing keys {missing_models}")

    surface_repo = str(class_2_raw["shared_surface_repo"])
    prod_areas = _prod_areas(class_2_raw["prod_areas"], path, surface_repo)
    buckets = path_policy.load_policy(path.parent / "protected-paths.json").buckets(surface_repo)
    if "guarded" not in buckets:
        raise ValueError(
            f"plan-review config {path}: protected-paths.json entry {surface_repo!r} "
            "has no `guarded` bucket to read the shared-surface globs from"
        )

    return PlanReviewConfig(
        class_2=Class2Thresholds(
            shared_surface_globs=buckets["guarded"],
            churn_threshold=int(class_2_raw["churn_threshold"]),
            min_prod_areas=int(class_2_raw["min_prod_areas"]),
            shared_surface_repo=surface_repo,
            prod_areas=prod_areas,
        ),
        exempt=ExemptCriteria(
            mechanical_criteria=tuple(exempt_raw["mechanical_criteria"]),
        ),
        class_3=Class3Criteria(
            mechanical_criteria=tuple(class_3_raw["mechanical_criteria"]),
        ),
        models=ModelFloors(
            planner=str(models_raw["planner"]),
            critic=str(models_raw["critic"]),
        ),
    )
