"""`/implement`'s plan-gate trigger evaluation (#1688).

Ex-ante half of two-point plan-review classification (decision `d34dd65a`):
runs off whatever files-to-touch and estimated churn are known before any
code edit exists. It is best-effort, so it does not need to be exact; the
ex-post half is the `risk-tier` check on the real diff.

Reuses `agents.plan_classifier.classify_task_row` — the one named policy
entry point every consumer calls
per its own docstring — and `prod_areas_from_paths` for
deriving `prod_areas` from an estimated file list, with the areas the
config's `class_2.prod_areas` defines for the repo (#2200). No second
implementation of thresholds or classification logic here (AC1).
"""

from __future__ import annotations

from dataclasses import dataclass

from agents.plan_classifier import classify_task_row, prod_areas_from_paths
from agents.plan_review_config import PlanReviewConfig


@dataclass(frozen=True)
class TriggerResult:
    classification: int
    requires_plan: bool


def build_task_row(
    paths: tuple[str, ...],
    areas: dict[str, tuple[str, ...]],
    churn_lines: int = 0,
    mechanical_criteria: tuple[str, ...] = (),
) -> dict:
    """Build a task_queue-shaped row from an estimated file list — the
    input shape `classify_task_row` already expects (AC1). ``areas`` is one
    repo's ``class_2.prod_areas`` entry (#2200)."""
    return {
        "scope_files": tuple(paths),
        "churn_lines": churn_lines,
        "prod_areas": prod_areas_from_paths(tuple(paths), areas),
        "mechanical_criteria": tuple(mechanical_criteria),
    }


def evaluate_trigger(
    config: PlanReviewConfig,
    paths: tuple[str, ...],
    churn_lines: int = 0,
    mechanical_criteria: tuple[str, ...] = (),
    *,
    repo: str | None = None,
) -> TriggerResult:
    """Classify the estimated change and decide whether the plan stage runs.

    Every class-2 change requires a plan. No label waives it, so none is
    taken: labels come from the calling agent, not from GitHub, and a waiver
    keyed on them (the old `priority:critical` carve-out) let any agent skip
    the planner + critic panel (#2110).
    Ordinal 3 (true-HITL, #1707) never requires the class-2 plan gate
    either — it routes to a human, not the planner.

    Production areas are counted with ``repo``'s ``class_2.prod_areas``
    entry; ``repo`` defaults to ``class_2.shared_surface_repo``, the repo
    that carries this config and whose `guarded` bucket already feeds the
    shared-surface input (#2200).
    """
    areas = config.class_2.prod_areas[repo or config.class_2.shared_surface_repo]
    row = build_task_row(paths, areas, churn_lines, mechanical_criteria)
    classification = classify_task_row(config, row)
    return TriggerResult(classification=classification, requires_plan=classification == 2)
