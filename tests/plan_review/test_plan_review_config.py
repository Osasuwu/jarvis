"""Tests for agents.plan_review_config — the single classification artifact
loader for issue #1685 (class-2 thresholds + class-3 criteria, one config).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from agents import path_policy
from agents.plan_review_config import load_plan_review_config

_REPO_CONFIG = Path(__file__).resolve().parents[2] / "config" / "plan_review.yaml"
_SURFACE_REPO = "owner/repo"


def _sibling_policy(tmp_path: Path, policy: object | None = None) -> None:
    """The protected-paths.json beside a tmp plan_review.yaml, read for its guarded bucket."""
    if policy is None:
        policy = {_SURFACE_REPO: {"guarded": ["only/this/**"]}}
    (tmp_path / "protected-paths.json").write_text(json.dumps(policy), encoding="utf-8")


def _v2(**class_2: object) -> dict:
    return {
        "schema_version": "v2",
        "class_2": {
            "shared_surface_repo": _SURFACE_REPO,
            "churn_threshold": 1,
            "min_prod_areas": 1,
            "prod_areas": {_SURFACE_REPO: {"app": ["app/**"]}},
            **class_2,
        },
        "exempt": {"mechanical_criteria": ["x"]},
        "class_3": {"mechanical_criteria": ["y"]},
        "models": {"planner": "p", "critic": "c"},
    }


def test_loads_repo_config() -> None:
    """The committed config/plan_review.yaml loads without error."""
    cfg = load_plan_review_config(_REPO_CONFIG)
    assert cfg.class_2.churn_threshold > 0
    assert cfg.class_2.min_prod_areas > 0
    assert cfg.class_2.shared_surface_globs
    assert cfg.exempt.mechanical_criteria
    assert cfg.class_3.mechanical_criteria
    assert cfg.models.planner
    assert cfg.models.critic


def test_repo_config_exempts_docs_only_and_nothing_else() -> None:
    """#2200: the exempt list keeps only the criterion that has a producer
    (`derive_mechanical_criteria`); typo-fix, lint-fix and dependency-bump
    had none and are gone."""
    cfg = load_plan_review_config(_REPO_CONFIG)
    assert cfg.exempt.mechanical_criteria == ("docs-only",)


def test_repo_config_schema_v2_class_3_is_real_hitl_criteria() -> None:
    """#1707 AC / #1573 AC2: the freed class_3: key now carries the five
    true-HITL criteria, not the old mechanical exemption list."""
    cfg = load_plan_review_config(_REPO_CONFIG)
    assert set(cfg.class_3.mechanical_criteria) == {
        "admin-rights-required",
        "secret-or-credential-provisioning",
        "live-third-party-state-verification",
        "physical-device-bound",
        "whitelist-barred-shared-surface-ddl",
    }


def test_repo_config_covers_supabase_as_a_shared_surface() -> None:
    """docs/reference/mcp-and-environment.md: 'mcp-memory/server.py, .mcp.json,
    and the Supabase schema are shared surfaces — consumers sit outside this
    repo ... breakage is invisible from inside it.' (moved here from
    docs/context/invariants.md by #1791's AGENTS.md rebuild — the invariant
    itself didn't survive the cut to exactly two invariants, but the fact it
    documents still governs this test's assertion.) A Supabase migration path
    must trip a shared_surface_globs match,
    same as mcp-memory/** (#1685 review finding: the glob list omitted
    supabase/** entirely, so a real supabase/migrations/*.sql change fell
    through class-2 classification unnoticed)."""
    cfg = load_plan_review_config(_REPO_CONFIG)
    sample_path = "supabase/migrations/20260415082814_create_credential_registry.sql"
    assert path_policy.matched_paths([sample_path], cfg.class_2.shared_surface_globs) == (
        sample_path,
    )


def test_repo_config_reads_its_shared_surface_from_the_guarded_bucket() -> None:
    """#2067: the shared-surface globs are jarvis's `guarded` bucket in
    config/protected-paths.json, not a second list kept in sync by hand.
    REVIEW.md joined the bucket in #2211 (#2204)."""
    cfg = load_plan_review_config(_REPO_CONFIG)
    assert cfg.class_2.shared_surface_globs == (
        "supabase/**",
        "config/repos.conf",
        "REVIEW.md",
    )


def test_repo_config_names_jarvis_production_areas_in_config_order() -> None:
    """#2200: production areas are defined per repo in config, not by a top-level-directory
    heuristic; the jarvis entry is the list the plan locked, in its order."""
    cfg = load_plan_review_config(_REPO_CONFIG)
    assert cfg.class_2.shared_surface_repo == "Osasuwu/jarvis"
    assert list(cfg.class_2.prod_areas) == ["Osasuwu/jarvis"]
    assert list(cfg.class_2.prod_areas["Osasuwu/jarvis"]) == [
        "agents",
        "scripts",
        "ci",
        "claude",
        "config",
        "supabase",
        "rules",
        "tooling",
    ]


@pytest.mark.parametrize(
    "prod_areas,needle",
    [
        (None, "prod_areas"),
        ({_SURFACE_REPO: {"app": []}}, "#2200"),
        ({_SURFACE_REPO: {"app": [""]}}, "#2200"),
        ({_SURFACE_REPO: {}}, "#2200"),
        ({_SURFACE_REPO: ["app/**"]}, "#2200"),
        (["app/**"], "#2200"),
        ({"other/repo": {"app": ["app/**"]}}, _SURFACE_REPO),
    ],
    ids=[
        "missing",
        "empty-glob-list",
        "empty-glob",
        "repo-without-areas",
        "repo-maps-to-a-list",
        "not-a-mapping",
        "no-entry-for-the-shared-surface-repo",
    ],
)
def test_a_malformed_prod_areas_raises(tmp_path: Path, prod_areas, needle) -> None:
    _sibling_policy(tmp_path)
    doc = _v2()
    if prod_areas is None:
        del doc["class_2"]["prod_areas"]
    else:
        doc["class_2"]["prod_areas"] = prod_areas
    bad = tmp_path / "plan_review.yaml"
    bad.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match=needle):
        load_plan_review_config(bad)


def test_a_config_still_listing_shared_surface_globs_is_rejected(tmp_path: Path) -> None:
    _sibling_policy(tmp_path)
    doc = _v2(shared_surface_globs=["x/**"])
    del doc["class_2"]["shared_surface_repo"]
    stale = tmp_path / "plan_review.yaml"
    stale.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="#2067"):
        load_plan_review_config(stale)


def test_a_config_without_a_shared_surface_repo_raises(tmp_path: Path) -> None:
    _sibling_policy(tmp_path)
    doc = _v2()
    del doc["class_2"]["shared_surface_repo"]
    bad = tmp_path / "plan_review.yaml"
    bad.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="shared_surface_repo"):
        load_plan_review_config(bad)


def test_a_config_without_a_sibling_protected_paths_file_raises(tmp_path: Path) -> None:
    cfg = tmp_path / "plan_review.yaml"
    cfg.write_text(yaml.safe_dump(_v2()), encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        load_plan_review_config(cfg)


@pytest.mark.parametrize(
    "policy",
    [{"other/repo": {"guarded": ["x/**"]}}, {_SURFACE_REPO: {"hitl": ["x"]}}],
    ids=["unknown-repo", "no-guarded-bucket"],
)
def test_a_shared_surface_repo_without_a_guarded_bucket_raises(tmp_path: Path, policy) -> None:
    _sibling_policy(tmp_path, policy)
    cfg = tmp_path / "plan_review.yaml"
    cfg.write_text(yaml.safe_dump(_v2()), encoding="utf-8")
    with pytest.raises(ValueError, match=_SURFACE_REPO):
        load_plan_review_config(cfg)


def test_thresholds_are_read_from_config_not_hardcoded(tmp_path: Path) -> None:
    """Changing a threshold in config changes the loaded verdict — no code edit.

    This is AC2's assertion: the loader must reflect whatever value is on
    disk, proving thresholds are not hardcoded on the loading path.
    """
    _sibling_policy(tmp_path)
    custom = tmp_path / "plan_review.yaml"
    custom.write_text(
        yaml.safe_dump(
            {
                "schema_version": "v2",
                "class_2": {
                    "shared_surface_repo": _SURFACE_REPO,
                    "churn_threshold": 12345,
                    "min_prod_areas": 7,
                    "prod_areas": {_SURFACE_REPO: {"app": ["app/**"]}},
                },
                "exempt": {"mechanical_criteria": ["only-exempt-criterion"]},
                "class_3": {"mechanical_criteria": ["only-hitl-criterion"]},
                "models": {"planner": "custom-planner-model", "critic": "custom-critic-model"},
            }
        ),
        encoding="utf-8",
    )

    cfg = load_plan_review_config(custom)

    assert cfg.class_2.churn_threshold == 12345
    assert cfg.class_2.min_prod_areas == 7
    assert cfg.class_2.shared_surface_globs == ("only/this/**",)
    assert cfg.class_2.prod_areas == {_SURFACE_REPO: {"app": ("app/**",)}}
    assert cfg.exempt.mechanical_criteria == ("only-exempt-criterion",)
    assert cfg.class_3.mechanical_criteria == ("only-hitl-criterion",)
    assert cfg.models.planner == "custom-planner-model"
    assert cfg.models.critic == "custom-critic-model"


def test_str_path_loads_same_config_as_path(tmp_path: Path) -> None:
    """Issue #1983: the /implement plan step passes the config path as a plain
    string; the loader must accept it and return what the Path form returns."""
    _sibling_policy(tmp_path)
    custom = tmp_path / "plan_review.yaml"
    custom.write_text(
        yaml.safe_dump(
            {
                "schema_version": "v2",
                "class_2": {
                    "shared_surface_repo": _SURFACE_REPO,
                    "churn_threshold": 12345,
                    "min_prod_areas": 7,
                    "prod_areas": {_SURFACE_REPO: {"app": ["app/**"]}},
                },
                "exempt": {"mechanical_criteria": ["only-exempt-criterion"]},
                "class_3": {"mechanical_criteria": ["only-hitl-criterion"]},
                "models": {"planner": "custom-planner-model", "critic": "custom-critic-model"},
            }
        ),
        encoding="utf-8",
    )

    from_str = load_plan_review_config(str(custom))

    assert from_str == load_plan_review_config(custom)
    assert from_str.class_2.churn_threshold == 12345
    assert from_str.models.critic == "custom-critic-model"


def test_missing_models_key_raises(tmp_path: Path) -> None:
    """Issue #1686 AC9: planner/critic model floors must come from config —
    a config file without them is invalid, not silently defaulted."""
    _sibling_policy(tmp_path)
    doc = _v2()
    del doc["models"]
    bad = tmp_path / "plan_review.yaml"
    bad.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="models"):
        load_plan_review_config(bad)


def test_missing_file_raises() -> None:
    with pytest.raises(FileNotFoundError):
        load_plan_review_config(Path("does/not/exist.yaml"))


def test_missing_required_key_raises(tmp_path: Path) -> None:
    bad = tmp_path / "plan_review.yaml"
    bad.write_text(yaml.safe_dump({"schema_version": "v2", "class_2": {}}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_plan_review_config(bad)


def test_stale_v1_schema_version_raises_with_rename_guidance(tmp_path: Path) -> None:
    """#1707 AC5: a v1 document (pre-rename class_3 = the exemption list)
    must be rejected with an error that names the class_3-to-exempt rename,
    not silently misread as the new schema."""
    stale = tmp_path / "plan_review.yaml"
    stale.write_text(
        yaml.safe_dump(
            {
                "schema_version": "v1",
                "class_2": {
                    "shared_surface_globs": ["x/**"],
                    "churn_threshold": 1,
                    "min_prod_areas": 1,
                },
                "class_3": {"mechanical_criteria": ["docs-only"]},
                "models": {"planner": "p", "critic": "c"},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="exempt"):
        load_plan_review_config(stale)


def test_missing_schema_version_raises_with_rename_guidance(tmp_path: Path) -> None:
    """No schema_version at all is treated the same as stale v1 — the
    pre-#1685 shape never carried the key, so absence must not silently
    parse as v2."""
    bad = tmp_path / "plan_review.yaml"
    bad.write_text(
        yaml.safe_dump(
            {
                "class_2": {
                    "shared_surface_globs": ["x/**"],
                    "churn_threshold": 1,
                    "min_prod_areas": 1,
                },
                "class_3": {"mechanical_criteria": ["docs-only"]},
                "models": {"planner": "p", "critic": "c"},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="exempt"):
        load_plan_review_config(bad)


def test_missing_exempt_key_raises(tmp_path: Path) -> None:
    """v2 requires the renamed exempt: section explicitly — a v2-labelled
    doc missing it is still invalid, not defaulted to empty."""
    _sibling_policy(tmp_path)
    doc = _v2()
    del doc["exempt"]
    bad = tmp_path / "plan_review.yaml"
    bad.write_text(yaml.safe_dump(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="exempt"):
        load_plan_review_config(bad)
