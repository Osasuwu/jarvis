"""agents/path_policy.py: the one glob dialect and bucket verdict behind every path reader (#2067)."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from agents import path_policy

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "agents" / "path_policy.py"
REPO = "Osasuwu/jarvis"


# -- dialect ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "glob"),
    [
        ("supabase", "supabase/**"),
        ("supabase/migrations/001.sql", "supabase/**"),
        ("docs/a/b/c/guide.md", "docs/**/guide.md"),
        ("docs/guide.md", "docs/**/guide.md"),
        ("docs/a/b/x.md", "docs/**/*.md"),
        ("agents/sub/x.py", "agents/*.py"),
        ("AGENTS.md", "AGENTS.md"),
    ],
)
def test_a_glob_matches_what_the_dialect_says(path, glob):
    assert path_policy.matched_paths([path], [glob]) == (path,)


@pytest.mark.parametrize(
    ("path", "glob"),
    [
        ("supabase2/x.sql", "supabase/**"),
        ("other/supabase/x.sql", "supabase/**"),
        ("docs/guide.txt", "docs/**/guide.md"),
        ("src/docs/a/guide.md", "docs/**/guide.md"),
        ("README.md", "AGENTS.md"),
    ],
)
def test_a_glob_does_not_match_outside_what_the_dialect_says(path, glob):
    assert path_policy.matched_paths([path], [glob]) == ()


@pytest.mark.parametrize(
    "path", ["agents.md", "Supabase/x.sql", "SUPABASE", ".\\AGENTS.md", "./supabase/x.sql"]
)
def test_case_backslashes_and_a_leading_dot_slash_do_not_dodge_a_glob(path):
    assert path_policy.matched_paths([path], ["AGENTS.md", "supabase/**"]) == (path,)


@pytest.mark.parametrize(
    "path",
    [
        "docs/../AGENTS.md",
        "x/y/../../AGENTS.md",
        ".//AGENTS.md",
        "docs//../AGENTS.md",
        "docs\\..\\supabase\\x.sql",
        "./docs/./../Supabase/x.sql",
    ],
)
def test_dot_segments_and_doubled_slashes_do_not_dodge_a_glob(path):
    # #2145 row 38: the path is resolved before it is compared.
    assert path_policy.matched_paths([path], ["AGENTS.md", "supabase/**"]) == (path,)


@pytest.mark.parametrize(
    "path",
    ["../AGENTS.md", "docs/../../AGENTS.md", "../../AGENTS.md", "../supabase/x.sql", "/AGENTS.md"],
)
def test_a_path_outside_the_repo_matches_no_repo_glob(path):
    assert path_policy.matched_paths([path], ["AGENTS.md", "supabase/**"]) == ()


@pytest.mark.parametrize(
    ("path", "glob"),
    [
        # On Linux `\` is a filename character: this file sits under supabase/migrations/.
        ("supabase/migrations/20261130000000_a\\..\\..\\..\\b.sql", "supabase/**"),
        (".github/actions/x\\..\\..\\..\\action.yml", ".github/actions/**"),
        ("agents/../x.py", "agents/*.py"),
    ],
)
def test_resolving_dot_dot_never_drops_a_match_the_unresolved_path_had(path, glob):
    # #2145 review of #2261: the resolved form is matched in addition to the folded one,
    # never instead of it, so no path matches fewer globs than before resolving.
    assert path_policy.matched_paths([path], [glob]) == (path,)


def test_a_backslash_dot_dot_spelling_keeps_the_gate_and_guarded_verdicts():
    policy = path_policy.load_policy(ROOT / "config" / "protected-paths.json")
    gate = policy.classify(REPO, [".github/actions/x\\..\\..\\..\\action.yml"])
    # jarvis's real `guarded` bucket holds only exact files, so the glob case uses BUCKETS.
    path = "supabase/migrations/20261130000000_a\\..\\..\\..\\b.sql"
    guarded = path_policy.classify_buckets([path], BUCKETS)
    assert (gate.gate, gate.machinery, guarded.afk_bucket, guarded.risk_floor) == (
        True,
        True,
        "guarded",
        "HIGH",
    )


def test_matches_come_back_as_the_callers_strings_in_input_order():
    paths = ["z/b.py", ".\\Z\\a.py", "y.py", "z/c.py"]
    assert path_policy.matched_paths(paths, ["z/**"]) == ("z/b.py", ".\\Z\\a.py", "z/c.py")


def test_no_globs_match_nothing():
    assert path_policy.matched_paths(["a.py"], []) == ()


# -- bucket verdict -----------------------------------------------------------------------------

BUCKETS = {
    "hitl": ["AGENTS.md"],
    "guarded": ["supabase/**", "AGENTS.md"],
    "machinery": [".github/**"],
    "gate": [".github/scripts/code_gate_verdict.py"],
    "_comment": ["src/**"],
}


def test_hitl_wins_over_guarded_and_names_its_matches():
    verdict = path_policy.classify_buckets(["supabase/x.sql", "AGENTS.md"], BUCKETS)
    assert (verdict.afk_class, verdict.afk_bucket, verdict.afk_matched) == (
        3,
        "hitl",
        ("AGENTS.md",),
    )


def test_a_guarded_match_is_class_2_and_floors_risk_naming_only_guarded_paths():
    verdict = path_policy.classify_buckets(
        ["src/a.py", ".github/workflows/x.yml", "supabase/x.sql"], BUCKETS
    )
    assert (
        verdict.afk_class,
        verdict.afk_bucket,
        verdict.afk_matched,
        verdict.risk_floor,
        verdict.risk_matched,
    ) == (2, "guarded", ("supabase/x.sql",), "HIGH", ("supabase/x.sql",))


def test_no_bucket_match_is_low_with_no_class():
    verdict = path_policy.classify_buckets(["src/a.py"], BUCKETS)
    assert verdict == path_policy.PathVerdict(
        afk_class=None,
        afk_bucket=None,
        afk_matched=(),
        risk_floor="LOW",
        risk_matched=(),
        machinery=False,
        hitl=False,
        gate=False,
    )


# #2200: only `guarded` floors the risk tier; `machinery`, `gate`, `hitl` and unknown buckets
# set their flags (or AFK class) and no floor.
@pytest.mark.parametrize(
    ("paths", "flag"),
    [
        ([".github/workflows/x.yml", "src/a.py"], "machinery"),
        ([".github/scripts/code_gate_verdict.py"], "gate"),
        (["AGENTS.md"], "hitl"),
    ],
    ids=["machinery", "gate", "hitl"],
)
def test_a_match_outside_guarded_sets_its_flag_and_no_risk_floor(paths, flag):
    buckets = {**BUCKETS, "guarded": ["supabase/**"]}
    verdict = path_policy.classify_buckets(paths, buckets)
    assert (getattr(verdict, flag), verdict.risk_floor, verdict.risk_matched) == (True, "LOW", ())


def test_a_bucket_name_the_policy_does_not_know_sets_no_risk_floor():
    verdict = path_policy.classify_buckets(["infra/x.tf"], {"future": ["infra/**"]})
    assert (verdict.risk_floor, verdict.risk_matched) == ("LOW", ())


def test_the_gate_flag_is_set_only_by_the_gate_bucket():
    gate = path_policy.classify_buckets([".github/scripts/code_gate_verdict.py"], BUCKETS)
    other = path_policy.classify_buckets([".github/scripts/other.py"], BUCKETS)
    assert (gate.gate, other.gate) == (True, False)


def test_the_hitl_flag_is_set_by_a_hitl_match():
    assert path_policy.classify_buckets(["AGENTS.md"], BUCKETS).hitl is True


def test_an_underscore_key_is_never_a_bucket():
    assert path_policy.classify_buckets(["src/a.py"], BUCKETS).risk_floor == "LOW"


# -- policy file --------------------------------------------------------------------------------


def _policy(tmp_path, data):
    target = tmp_path / "protected-paths.json"
    target.write_text(json.dumps(data) if not isinstance(data, str) else data, "utf-8")
    return path_policy.load_policy(target)


def test_a_repos_buckets_are_read_without_underscore_keys(tmp_path):
    policy = _policy(tmp_path, {"_comment": "x", REPO: {"_c": "y", "hitl": ["a"], "gate": []}})
    assert policy.buckets(REPO) == {"hitl": ("a",), "gate": ()}


def test_classify_reads_the_repos_own_entry(tmp_path):
    policy = _policy(tmp_path, {REPO: {"guarded": ["x/**"]}, "other/repo": {"hitl": ["y"]}})
    verdict = policy.classify(REPO, ["x/a.py", "y"])
    assert (verdict.afk_class, verdict.afk_matched) == (2, ("x/a.py",))


def test_review_md_is_guarded_with_a_high_floor_and_not_gate_machinery():
    """The review rules (#2204): an edit is held at HIGH but reviewed like any file. As gate
    machinery every rules edit would need an admin-merge (rejected in docs/decisions/2026-Q4.md,
    "Local pass before ready, ..."). `guarded`, since #2200 left the floor to that bucket alone."""
    verdict = path_policy.load_policy(ROOT / "config" / "protected-paths.json").classify(
        REPO, ["REVIEW.md"]
    )
    assert (verdict.afk_bucket, verdict.machinery, verdict.gate, verdict.risk_floor) == (
        "guarded",
        False,
        False,
        "HIGH",
    )


def test_an_unknown_repo_raises_naming_it(tmp_path):
    policy = _policy(tmp_path, {REPO: {"hitl": []}})
    with pytest.raises(path_policy.UnknownRepoError, match="other/repo"):
        policy.buckets("other/repo")


def test_a_flat_list_entry_raises_the_legacy_schema_error(tmp_path):
    policy = _policy(tmp_path, {REPO: ["AGENTS.md"]})
    with pytest.raises(path_policy.LegacySchemaError) as info:
        policy.buckets(REPO)
    assert str(info.value) == (
        "config/protected-paths.json: 'Osasuwu/jarvis' uses the legacy flat-list schema "
        "(pre-#1708) — expected a {'hitl': [...], 'guarded': [...]} object"
    )


@pytest.mark.parametrize("bucket", [".github/**", [[".github/**"]], [1], None])
def test_a_bucket_that_is_not_a_list_of_globs_raises(tmp_path, bucket):
    policy = _policy(tmp_path, {REPO: {"machinery": bucket}})
    with pytest.raises(path_policy.MalformedBucketError, match="machinery"):
        policy.buckets(REPO)


def test_a_malformed_foreign_entry_does_not_change_another_repos_answer(tmp_path):
    policy = _policy(tmp_path, {REPO: {"hitl": ["a"]}, "other/repo": ["legacy"]})
    assert policy.buckets(REPO) == {"hitl": ("a",)}


def test_a_corrupt_file_raises_the_json_error_unchanged(tmp_path):
    with pytest.raises(json.JSONDecodeError):
        _policy(tmp_path, "{")


def test_a_file_that_is_not_an_object_raises_type_error(tmp_path):
    with pytest.raises(TypeError, match="JSON object"):
        _policy(tmp_path, ["a"])


def test_a_missing_file_raises_file_not_found(tmp_path):
    with pytest.raises(FileNotFoundError):
        path_policy.load_policy(tmp_path / "absent.json")


# -- loadability --------------------------------------------------------------------------------

STDLIB_ALLOWED = {"__future__", "collections.abc", "dataclasses", "fnmatch", "json", "pathlib"}


def test_the_module_imports_only_the_stdlib_allow_list():
    """It must load by file path under `python -I` (code_gate_verdict): no agents, no PyYAML."""
    tree = ast.parse(MODULE.read_text("utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add("." * node.level + (node.module or ""))
    assert imported - STDLIB_ALLOWED == set()
