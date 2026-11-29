"""Drift probe between live branch protection and the binding documented in
docs/reference/github-repo-setup.md (#1998).

#1982 documented that `code-gate` is bound to the `osasuwu-ci` App and `gitleaks` to
github-actions, while the live protection kept `app_id: null` for both. Nothing noticed.
.github/scripts/branch_protection_drift.py compares the two on a schedule; these tests pin
what it calls drift, against the real documented block and the real workflow.
"""

import importlib.util
from pathlib import Path

import pytest
import yaml

from ._github_fake import FakeApi, http_error

_root = next(p for p in Path(__file__).resolve().parents if (p / ".github" / "scripts").is_dir())
_spec = importlib.util.spec_from_file_location(
    "branch_protection_drift", _root / ".github" / "scripts" / "branch_protection_drift.py"
)
drift = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(drift)

DOC = (_root / "docs" / "reference" / "github-repo-setup.md").read_text(encoding="utf-8")
WORKFLOW = yaml.safe_load(
    (_root / ".github" / "workflows" / "branch-protection-drift.yml").read_text(encoding="utf-8")
)

DOCUMENTED = {"code-gate": 3969106, "gitleaks": 15368, "pytest": 15368}


def _branch(checks, enabled=True):
    """The `protection` object of `GET /repos/{o}/{r}/branches/{b}`."""
    if not enabled:
        return {"protected": False, "protection": {"enabled": False}}
    return {
        "protected": True,
        "protection": {
            "enabled": True,
            "required_status_checks": {
                "contexts": [c["context"] for c in checks],
                "checks": checks,
            },
        },
    }


def _live(**ids):
    return _branch([{"context": name, "app_id": app} for name, app in ids.items()])


def _protection(force_pushes=False, deletions=False):
    """The relevant part of `GET /repos/{o}/{r}/branches/{b}/protection`."""
    return {
        "allow_force_pushes": {"enabled": force_pushes},
        "allow_deletions": {"enabled": deletions},
    }


def _rules(*types):
    """`GET /repos/{o}/{r}/rules/branches/{b}`: one active rule per type."""
    return [{"type": t, "ruleset_source_type": "Repository", "ruleset_id": 1} for t in types]


def _routes(branch, protection=None, rules=()):
    """FakeApi routes for main: protection None stands for the job token's 403 on it."""
    return {
        "repos/owner/repo/branches/main": branch,
        "repos/owner/repo/branches/main/protection": (
            http_error(403, "Resource not accessible by integration")
            if protection is None
            else protection
        ),
        "repos/owner/repo/rules/branches/main": _rules(*rules),
    }


MAIN_CALLS = [
    ("GET", "repos/owner/repo/branches/main", None),
    ("GET", "repos/owner/repo/rules/branches/main?per_page=100&page=1", None),
    ("GET", "repos/owner/repo/branches/main/protection", None),
]


def test_matching_protection_has_no_drift():
    assert (
        drift.find_drift(
            DOCUMENTED, _live(**{"code-gate": 3969106, "gitleaks": 15368, "pytest": 15368})
        )
        == []
    )


def test_unbound_check_is_drift():
    # The #1998 state: app_id null accepts a same-named status from any source.
    live = _live(**{"code-gate": None, "gitleaks": 15368, "pytest": 15368})
    assert drift.find_drift(DOCUMENTED, live) == ["code-gate: documented app_id 3969106, live None"]


def test_check_bound_to_another_app_is_drift():
    live = _live(**{"code-gate": 3969106, "gitleaks": 99, "pytest": 15368})
    assert drift.find_drift(DOCUMENTED, live) == ["gitleaks: documented app_id 15368, live 99"]


def test_missing_and_undocumented_checks_are_both_drift():
    live = _live(**{"code-gate": 3969106, "gitleaks": 15368, "extra": 15368})
    assert drift.find_drift(DOCUMENTED, live) == [
        "pytest: documented app_id 15368, not required live",
        "extra: required live (app_id 15368), not documented",
    ]


def test_context_listed_without_a_check_entry_counts_as_unbound():
    # Legacy `contexts` with no `checks` entry is how an unbound requirement reads.
    live = _branch(
        [{"context": "code-gate", "app_id": 3969106}, {"context": "gitleaks", "app_id": 15368}]
    )
    live["protection"]["required_status_checks"]["contexts"].append("pytest")
    assert drift.find_drift(DOCUMENTED, live) == ["pytest: documented app_id 15368, live None"]


@pytest.mark.parametrize(
    "branch",
    [
        _branch([], enabled=False),
        {"protected": False},
        {"protected": True, "protection": {"enabled": True}},
    ],
)
def test_no_protection_or_no_required_checks_is_drift_on_every_documented_check(branch):
    assert drift.find_drift(DOCUMENTED, branch) == [
        "code-gate: documented app_id 3969106, not required live",
        "gitleaks: documented app_id 15368, not required live",
        "pytest: documented app_id 15368, not required live",
    ]


def test_documented_binding_is_read_from_the_marked_json_block():
    doc = (
        'prose { "x": 1 }\n\n'
        "<!-- required-checks-binding -->\n"
        "```json\n"
        '{"code-gate": 3969106, "gitleaks": 15368}\n'
        "```\n"
    )
    assert drift.parse_documented_binding(doc) == {"code-gate": 3969106, "gitleaks": 15368}


@pytest.mark.parametrize(
    "doc",
    [
        'no marker here\n```json\n{"a": 1}\n```\n',
        "<!-- required-checks-binding -->\nno fence follows\n",
        '<!-- required-checks-binding -->\n```json\n{"a": "1"}\n```\n',
        "<!-- required-checks-binding -->\n```json\n{}\n```\n",
    ],
)
def test_unreadable_documented_binding_is_an_error_not_an_empty_pass(doc):
    with pytest.raises(drift.BindingError):
        drift.parse_documented_binding(doc)


def test_the_real_doc_binds_code_gate_to_the_ci_app_and_gitleaks_to_github_actions():
    binding = drift.parse_documented_binding(DOC)
    assert binding["code-gate"] == 3969106
    assert binding["gitleaks"] == 15368


def test_run_reports_drift_with_a_nonzero_exit(capsys):
    live = _live(**{"code-gate": None, "gitleaks": 15368})
    doc = '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106, "gitleaks": 15368}\n```\n'
    assert drift.run(doc, lambda: live) == 1
    assert "code-gate: documented app_id 3969106, live None" in capsys.readouterr().out


def test_run_exits_zero_when_in_step(capsys):
    live = _live(**{"code-gate": 3969106})
    doc = '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106}\n```\n'
    assert drift.run(doc, lambda: live) == 0
    assert capsys.readouterr().out == "No drift: 1 required checks match the documented binding.\n"


def test_main_reads_the_default_branch_with_the_job_token_and_exits_on_drift(
    monkeypatch, tmp_path, capsys
):
    doc = tmp_path / "binding.md"
    doc.write_text(
        '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106}\n```\n',
        encoding="utf-8",
    )
    api = FakeApi(_routes(_live(**{"code-gate": None}), _protection()))
    tokens = []
    for key, value in {
        "GITHUB_REPOSITORY": "owner/repo",
        "DEFAULT_BRANCH": "main",
        "GH_TOKEN": "t0ken",
        "BINDING_DOC": str(doc),
        "DOC_ROOT": str(tmp_path / "no-docs"),
    }.items():
        monkeypatch.setenv(key, value)
    assert drift.main(make_client=lambda token: tokens.append(token) or api) == 1
    assert tokens == ["t0ken"]
    assert api.calls == MAIN_CALLS
    assert "code-gate: documented app_id 3969106, live None" in capsys.readouterr().out


def test_the_probe_runs_unattended_on_a_schedule_and_on_demand():
    on = WORKFLOW[True]  # PyYAML parses the bare key `on` as True
    (entry,) = on["schedule"]
    assert entry["cron"] == "23 5 * * *"
    assert "workflow_dispatch" in on
    # It judges the default branch's doc, so a PR run would compare against stale state.
    assert "pull_request" not in on
    assert "pull_request_target" not in on


def test_the_probe_job_runs_the_script_with_a_read_only_token():
    job = WORKFLOW["jobs"]["drift"]
    assert WORKFLOW["permissions"] == {"contents": "read"}
    (step,) = [s for s in job["steps"] if "run" in s]
    assert step["run"] == "python3 .github/scripts/branch_protection_drift.py"
    assert step["env"]["GH_TOKEN"] == "${{ secrets.GITHUB_TOKEN }}"


# --- History guards: force pushes and deletion of the default branch (#2146) -----------------
# Classic protection blocked both on main, but the probe read only the required checks, so
# turning either back on went unreported. Either a ruleset rule or the classic flag counts.


@pytest.mark.parametrize(
    ("protection", "rules"),
    [
        (_protection(), ()),  # classic protection blocks both
        (None, ("non_fast_forward", "deletion")),  # classic unreadable, a ruleset blocks both
        (_protection(True, True), ("non_fast_forward", "deletion")),  # the ruleset wins
    ],
)
def test_history_guards_blocked_by_either_source_are_no_drift(protection, rules):
    unreadable = "HTTP 403" if protection is None else None
    assert drift.find_history_drift(protection, unreadable, _rules(*rules)) == []


def test_force_pushes_allowed_by_classic_protection_is_drift():
    assert drift.find_history_drift(_protection(force_pushes=True), None, _rules("deletion")) == [
        "force pushes: branch protection allow_force_pushes.enabled is true,"
        " no active ruleset `non_fast_forward` rule"
    ]


def test_deletion_allowed_by_classic_protection_is_drift():
    assert drift.find_history_drift(_protection(deletions=True), None, []) == [
        "deletion: branch protection allow_deletions.enabled is true,"
        " no active ruleset `deletion` rule"
    ]


def test_a_flag_missing_from_classic_protection_is_drift_not_a_block():
    # Read as "not allowed" it would pass a protection object that never said so.
    assert drift.find_history_drift({"allow_deletions": {"enabled": False}}, None, []) == [
        "force pushes: branch protection allow_force_pushes.enabled is null,"
        " no active ruleset `non_fast_forward` rule"
    ]


def test_a_classic_protection_answer_with_neither_flag_is_drift_on_both():
    # Folded from #2214: a readable answer that names no flag confirms nothing.
    assert drift.find_history_drift({}, None, []) == [
        "force pushes: branch protection allow_force_pushes.enabled is null,"
        " no active ruleset `non_fast_forward` rule",
        "deletion: branch protection allow_deletions.enabled is null,"
        " no active ruleset `deletion` rule",
    ]


@pytest.mark.parametrize("entry", [False, "false", {"enabled": "false"}])
def test_a_flag_not_shaped_enabled_false_is_drift_not_a_crash(entry):
    # Folded from #2214: only {"enabled": false} is a block; any other shape is unconfirmed.
    protection = {"allow_force_pushes": entry, "allow_deletions": {"enabled": False}}
    (problem,) = drift.find_history_drift(protection, None, [])
    assert problem.startswith("force pushes: branch protection allow_force_pushes.enabled is ")


def test_unreadable_classic_protection_with_no_ruleset_rule_is_drift_not_a_pass():
    assert drift.find_history_drift(None, "HTTP 403", _rules("non_fast_forward")) == [
        "deletion: no active ruleset `deletion` rule, and branch protection was not read (HTTP 403)"
    ]


@pytest.mark.parametrize("code", [403, 404])
def test_read_history_guards_reports_a_403_or_404_on_classic_protection_as_unread(code):
    api = FakeApi(_routes(_live(), None, ("deletion",)))
    api.responses["repos/owner/repo/branches/main/protection"] = http_error(code)
    protection, unreadable, rules = drift.read_history_guards(api, "owner/repo", "main")
    assert (protection, unreadable) == (None, f"HTTP {code}")
    assert [r["type"] for r in rules] == ["deletion"]


def test_read_history_guards_raises_any_other_error_on_classic_protection():
    api = FakeApi(_routes(_live(), None))
    api.responses["repos/owner/repo/branches/main/protection"] = http_error(500)
    with pytest.raises(drift.urllib.error.HTTPError):
        drift.read_history_guards(api, "owner/repo", "main")


def _run_main(monkeypatch, tmp_path, api):
    doc = tmp_path / "binding.md"
    doc.write_text(
        '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106}\n```\n',
        encoding="utf-8",
    )
    for key, value in {
        "GITHUB_REPOSITORY": "owner/repo",
        "DEFAULT_BRANCH": "main",
        "GH_TOKEN": "t0ken",
        "BINDING_DOC": str(doc),
        "DOC_ROOT": str(_doc_root(tmp_path / "root")),
    }.items():
        monkeypatch.setenv(key, value)
    return drift.main(make_client=lambda token: api)


@pytest.mark.parametrize(
    ("allowed", "line"),
    [
        (
            {"force_pushes": True},
            "  - force pushes: branch protection allow_force_pushes.enabled is true,"
            " no active ruleset `non_fast_forward` rule\n",
        ),
        (  # folded from #2214: deletion alone turns the run red too
            {"deletions": True},
            "  - deletion: branch protection allow_deletions.enabled is true,"
            " no active ruleset `deletion` rule\n",
        ),
    ],
)
def test_main_fails_when_one_history_guard_is_allowed_with_the_binding_in_step(
    allowed, line, monkeypatch, tmp_path, capsys
):
    api = FakeApi(_routes(_live(**{"code-gate": 3969106}), _protection(**allowed)))
    assert _run_main(monkeypatch, tmp_path, api) == 1
    out = capsys.readouterr().out
    assert line in out
    assert "No drift" not in out


def test_main_fails_under_the_job_token_when_no_ruleset_blocks_and_protection_is_unread(
    monkeypatch, tmp_path, capsys
):
    # The job token gets a 403 on classic protection: with no ruleset, nothing is confirmed.
    api = FakeApi(_routes(_live(**{"code-gate": 3969106})))
    assert _run_main(monkeypatch, tmp_path, api) == 1
    out = capsys.readouterr().out
    assert (
        "  - deletion: no active ruleset `deletion` rule,"
        " and branch protection was not read (HTTP 403)\n"
    ) in out
    assert "No drift" not in out


def test_main_passes_under_the_job_token_when_a_ruleset_blocks_both(monkeypatch, tmp_path, capsys):
    api = FakeApi(_routes(_live(**{"code-gate": 3969106}), None, ("non_fast_forward", "deletion")))
    assert _run_main(monkeypatch, tmp_path, api) == 0
    assert capsys.readouterr().out == (
        "No drift: 1 required checks match the documented binding;"
        " force pushes and deletion of the default branch are blocked.\n"
    )


# --- Doc claims: prose that names a required check (#1894) -----------------------------------
# A doc that calls `X` a required check is a claim about live protection. When `X` is not
# required live, a reader trusts a gate that is not there; the probe reports it.


def _names(text, path="doc.md"):
    return [name for _, _, name in drift.claimed_required_checks(path, text)]


@pytest.mark.parametrize(
    "text",
    [
        "Here `alpha` is a required check.",
        "Here `alpha` is a **required** check.",
        "It gates the `alpha` required check.",
        "The required check `alpha` turns red.",
        "The host must make `alpha` a required check first.",
        "Add `alpha` to the required status checks of the default branch.",
        "Then the required `alpha` check greens.",  # #2123: was outside the grammar
        "Both required `alpha` checks ran.",
    ],
)
def test_each_sentence_form_extracts_the_claimed_name(text):
    assert _names(text) == ["alpha"]


def test_a_sentence_wrapped_across_lines_extracts_on_the_line_of_the_name():
    text = "intro line\nbecause\n`alpha` is a **required**\ncheck, and more.\n"
    assert drift.claimed_required_checks("d.md", text) == [("d.md", 3, "alpha")]


def test_an_enumeration_after_required_checks_extracts_each_listed_name():
    text = "Gated by three required checks: `alpha`, `beta`, and `gamma`.\n"
    assert _names(text) == ["alpha", "beta", "gamma"]


@pytest.mark.parametrize(
    "text",
    [
        "Required checks: `alpha`, `beta`.",
        "The six required checks are `alpha`, `beta`.",
        "REQUIRED CHECKS: `alpha` and `beta`.",
    ],
)
def test_an_enumeration_opened_by_are_or_in_any_case_extracts_each_listed_name(text):
    assert _names(text) == ["alpha", "beta"]


def test_a_sentence_form_matches_in_any_case_and_keeps_the_name_as_written():
    assert _names("The Required Check `Alpha` turns red.") == ["Alpha"]


@pytest.mark.parametrize(
    "text",
    [
        "The `alpha` run is not a required check and never fails.",
        "These are not required checks: `alpha`, `beta`.",
        "The required check `alpha` is no longer required.",
        "It runs as the `alpha/beta.yml` required check.",
        "It runs as the `alpha.yml` required check.",
        "These required checks on `main` are listed below.",
        "Here `alpha` is a check that is required somewhere.",
    ],
)
def test_negated_path_branch_and_loose_sentences_extract_nothing(text):
    assert _names(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "`a` is a required check, but `b` is not required",  # #2123, verbatim
        "`a` is a required check, but the required check `b` is no longer required.",
        "`a` is a required check while the required check `b` is no longer required.",
        "`a` is a required check, whereas the required check `b` is no longer required.",
        "`a` is a required check, though the required check `b` is no longer required.",
        "`a` is a required check, although the required check `b` is no longer required.",
        "`a` is a required check, yet the required check `b` is no longer required.",
        "`a` is a required check — the required check `b` is no longer required.",
        "`a` is a required check – the required check `b` is no longer required.",
    ],
)
def test_a_negation_in_a_contrasting_clause_does_not_drop_the_claim_before_it(text):
    assert _names(text) == ["a"]


@pytest.mark.parametrize(
    "text",
    [
        "The required check `b` is no longer required, but `a` is a required check.",
        "The required check `b` is no longer required while `a` is a required check.",
        "The required check `b` is no longer required — `a` is a required check.",
    ],
)
def test_a_negation_in_a_contrasting_clause_does_not_drop_the_claim_after_it(text):
    # The clause of `a` starts at the joiner, so the negation of `b` before it stays out.
    assert _names(text) == ["a"]


@pytest.mark.parametrize("name", ["code-review/verdict", "ci / pytest", "pytest-3.12"])
def test_a_check_name_with_a_slash_or_a_dot_is_still_a_claim(name):
    # #2123: a status context or matrix job name is no file path.
    assert _names(f"Here `{name}` is a required check.") == [name]


@pytest.mark.parametrize(
    "name",
    ["alpha.yml", "alpha/beta.yml", ".github/actions/risk-tier/", ".github/actions/risk-tier"],
)
def test_a_file_or_directory_path_is_not_a_claim(name):
    assert _names(f"Here `{name}` is a required check.") == []


def test_the_agents_md_merge_rule_sentence_extracts_exactly_the_seven_checks():
    # Verbatim from AGENTS.md "Merge rules" (the glosses carry `Risk:`, which is no check).
    text = (
        "Merging is gated by seven required CI checks on the default branch: `code-gate` (the code-review verdict),\n"
        "`require-linked-issue`, `pytest`, `gitleaks`, `ruff`, `waiting-human-review`, and `risk-tier` (the PR's `Risk:`\n"
        "line and diff; a HIGH+ PR whose author lacks the releasing role (admin, not a `Bot` account, not the lane's bot login)\n"
        "stays red until a holder of that role approves the head SHA) — branch-protection enforced, no cooperation needed from you.\n"
    )
    assert _names(text) == [
        "code-gate",
        "require-linked-issue",
        "pytest",
        "gitleaks",
        "ruff",
        "waiting-human-review",
        "risk-tier",
    ]


def test_a_token_in_running_prose_after_the_list_is_not_an_item():
    text = "Two required checks (`alpha`, `beta`) are the target set; see `gamma` for more.\n"
    assert _names(text) == ["alpha", "beta"]


def test_fenced_code_is_not_scanned():
    text = "```\n`alpha` is a required check.\n```\n"
    assert _names(text) == []


# #2123: prose only. A claim in a tilde fence, an HTML comment or an indented code block is no
# claim, while list items and list continuations stay prose.
@pytest.mark.parametrize(
    "text",
    [
        "~~~\n`alpha` is a required check.\n~~~\n",
        "````\n```\n`alpha` is a required check.\n```\n````\n",
        "~~~~\n~~~\n`alpha` is a required check.\n~~~~\n",
        # A fence closes only on its own character, and only when nothing follows it.
        "```\n~~~\n`alpha` is a required check.\n```\n",
        "~~~\n```\n`alpha` is a required check.\n~~~\n",
        "```\n``` not a closing fence\n`alpha` is a required check.\n```\n",
    ],
)
def test_a_tilde_or_longer_fence_is_not_scanned_until_its_own_closing_fence(text):
    # The claim after the closing fence is the evidence the fence closed where it should.
    assert _names(text + "\n`beta` is a required check.\n") == ["beta"]


@pytest.mark.parametrize(
    "text",
    [
        "Intro.\n<!-- `alpha` is a required check. -->\n",
        "Intro.\n<!--\n`alpha` is a required check.\n-->\n",
        "Intro.\n<!-- note:\nthe required check `alpha` turns red. -->\nOutro.\n",
    ],
)
def test_an_html_comment_is_not_scanned(text):
    assert _names(text) == []


def test_a_claim_after_a_multi_line_comment_keeps_its_line_number():
    text = "<!--\nhidden\n-->\n`alpha` is a required check.\n"
    assert drift.claimed_required_checks("d.md", text) == [("d.md", 4, "alpha")]


def test_a_backticked_comment_opener_does_not_hide_the_claims_after_it():
    text = "Write `<!--` to open a comment.\n\n`alpha` is a required check.\n"
    assert drift.claimed_required_checks("d.md", text) == [("d.md", 3, "alpha")]


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("Write <!-- to open an HTML comment.\n\nLater: `alpha` is a required check.\n", 3),
        ("<!-- note\n\nSome text.\n\n`alpha` is a required check.\n", 5),
        ("<!-- a -->\n\nWrite <!-- here.\n\n`alpha` is a required check.\n", 5),
    ],
)
def test_a_comment_opener_with_no_closer_after_it_hides_nothing(text, line):
    # #2123 review: an unclosed `<!--` must not switch the scan off for the rest of the file.
    assert drift.claimed_required_checks("d.md", text) == [("d.md", line, "alpha")]


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("<!-- x --> `alpha` is a required check.\n", 1),
        ("Intro.\n\n<!-- x --> `alpha` is a required check.\n", 3),
        ("<!--x-->`alpha` is a required check.\n", 1),
        ("<!--\nnote\n--> `alpha` is a required check.\n", 3),
        ("Intro.\n\n    <!-- x --> `alpha` is a required check.\n", 3),
    ],
)
def test_prose_after_a_comment_on_the_same_line_is_scanned(text, line):
    # #2123 review: a blanked comment is no indentation, and a line that held a comment is
    # never taken for indented code (fail closed: a claim there is reported).
    assert drift.claimed_required_checks("d.md", text) == [("d.md", line, "alpha")]


@pytest.mark.parametrize(
    "text",
    [
        "Intro.\n\n    `alpha` is a required check.\n",
        "Intro.\n\n\t`alpha` is a required check.\n",
        "    `alpha` is a required check.\n",
        "Intro.\n\n    code\n\n    `alpha` is a required check.\n",
        # The paragraph before is plain text: its blanked comment is no indentation.
        "<!-- x --> Intro.\n\n    `alpha` is a required check.\n",
    ],
)
def test_an_indented_code_block_is_not_scanned(text):
    assert _names(text) == []


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ("Intro.\n\n   - `alpha` is a required check.\n", 3),
        ("- item one\n\n    `alpha` is a required check.\n", 3),
        ("- item one\n    `alpha` is a required check.\n", 2),
        ("1. item one\n\n    para\n\n    `alpha` is a required check.\n", 5),
        ("- item one\n  wrapped tail\n\n    `alpha` is a required check.\n", 4),
        ("* item one\n  wrapped tail\n\n    `alpha` is a required check.\n", 4),
    ],
)
def test_a_list_item_or_list_continuation_is_still_scanned(text, line):
    assert drift.claimed_required_checks("d.md", text) == [("d.md", line, "alpha")]


REAL_CLAIMS = drift.scan_docs(_root)


def test_the_real_docs_claim_exactly_these_required_checks():
    # A multiset, one entry per claim: a claim line lost to a skip rule changes the count even
    # when the same name is claimed elsewhere in the file. Line numbers stay out, so an edit
    # above a claim does not break the pin.
    assert sorted((path, name) for path, _, name in REAL_CLAIMS) == [
        (".github/scripts/risk_tier.md", "risk-tier"),
        ("AGENTS.md", "code-gate"),
        ("AGENTS.md", "gitleaks"),
        ("AGENTS.md", "pytest"),
        ("AGENTS.md", "require-linked-issue"),
        ("AGENTS.md", "risk-tier"),
        ("AGENTS.md", "ruff"),
        ("AGENTS.md", "waiting-human-review"),
        ("CONTEXT.md", "risk-tier"),
        ("docs/reference/ci-guard-meta-tests.md", "gitleaks"),
        ("docs/reference/ci-guard-meta-tests.md", "pytest"),
        ("docs/reference/failure-class-coverage.md", "pytest"),
        ("docs/reference/failure-class-coverage.md", "pytest"),
        ("docs/reference/failure-class-coverage.md", "ruff"),
        ("docs/reference/failure-class-coverage.md", "ruff"),
        ("docs/reference/github-repo-setup.md", "code-gate"),
        ("docs/reference/github-repo-setup.md", "gitleaks"),
        ("docs/reference/github-repo-setup.md", "pytest"),
        ("docs/reference/github-repo-setup.md", "require-linked-issue"),
        ("docs/reference/github-repo-setup.md", "risk-tier"),
        ("docs/reference/github-repo-setup.md", "ruff"),
        ("docs/reference/github-repo-setup.md", "waiting-human-review"),
        ("docs/reference/lane-host-setup.md", "risk-tier"),
        ("docs/reference/lane-host-setup.md", "risk-tier"),
        ("docs/reference/lane-host-setup.md", "risk-tier"),
        ("docs/reference/vendored-plugin-pins.md", "code-gate"),
        ("docs/security/threat-model.md", "pytest"),
    ]


def test_every_claimed_name_not_tracked_as_stale_is_in_the_documented_binding():
    # So a PR that drops a check from the binding while prose still names it fails `pytest`.
    binding = drift.parse_documented_binding(DOC)
    known = {(path, line, name) for path, line, name, _ in drift.KNOWN_STALE}
    host = set(drift.HOST_SCOPED_FILES)
    untracked = [
        c for c in REAL_CLAIMS if c not in known and c[0] not in host and c[2] not in binding
    ]
    assert untracked == []


def test_every_known_stale_entry_still_matches_a_claim_in_the_real_docs():
    assert drift.unmatched_known_stale(REAL_CLAIMS) == []


def test_a_known_stale_entry_whose_claim_is_gone_is_reported():
    entry = ("docs/x.md", 4, "alpha", 1)
    assert drift.unmatched_known_stale([("docs/x.md", 4, "alpha")], known=(entry,)) == []
    # The same name on another line of the same file is a different claim (#2123).
    assert drift.unmatched_known_stale([("docs/x.md", 9, "alpha")], known=(entry,)) == [entry]


def test_run_fails_on_a_same_name_claim_on_a_line_the_known_entry_does_not_name(capsys):
    live = _live(**{"code-gate": 3969106})
    doc = '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106}\n```\n'
    entry = ("docs/x.md", 3, "ghost", 77)
    claims = [("docs/x.md", 3, "ghost"), ("docs/x.md", 9, "ghost")]
    assert drift.run(doc, lambda: live, claims, known=(entry,)) == 1
    out = capsys.readouterr().out
    assert "  - docs/x.md:9: `ghost` is named as a required check, not required live\n" in out
    assert (
        "docs/x.md:3: `ghost` is named as a required check, not required live (tracked #77)" in out
    )


def test_run_fails_on_a_claimed_check_that_is_not_required_live(capsys):
    live = _live(**{"code-gate": 3969106})
    doc = '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106}\n```\n'
    claims = [("docs/a.md", 7, "code-gate"), ("docs/b.md", 12, "ghost")]
    assert drift.run(doc, lambda: live, claims) == 1
    out = capsys.readouterr().out
    assert "docs/b.md:12: `ghost` is named as a required check, not required live" in out
    assert "docs/a.md" not in out


def test_run_lists_a_host_scoped_claim_as_info_and_does_not_fail_on_it(capsys):
    # #2123: lane-host-setup.md says what a host repo should require, not what jarvis requires.
    live = _live(**{"code-gate": 3969106})
    doc = '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106}\n```\n'
    host = "docs/reference/lane-host-setup.md"
    assert drift.run(doc, lambda: live, [(host, 9, "ghost")]) == 0
    out = capsys.readouterr().out
    assert f"info: {host}:9: `ghost` host-scoped, not checked against jarvis's live set" in out
    assert "not required live" not in out


def test_every_host_scoped_file_is_a_scanned_file_that_carries_a_claim():
    assert drift.HOST_SCOPED_FILES
    for path in drift.HOST_SCOPED_FILES:
        assert (_root / path).is_file(), path
        assert path in drift.SCANNED_FILES or path.startswith(
            tuple(d + "/" for d in drift.SCANNED_DIRS)
        ), path
        assert any(claim[0] == path for claim in REAL_CLAIMS), path


def test_run_warns_on_a_tracked_stale_claim_and_exits_zero(capsys):
    live = _live(**{"code-gate": 3969106})
    doc = '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106}\n```\n'
    (path, _, name, issue) = entry = ("docs/x.md", 3, "ghost", 77)
    assert drift.run(doc, lambda: live, [(path, 3, name)], known=(entry,)) == 0
    assert (
        f"{path}:3: `{name}` is named as a required check, not required live (tracked #{issue})"
        in (capsys.readouterr().out)
    )


def test_main_fails_on_a_doc_claim_under_doc_root_that_is_not_required_live(
    monkeypatch, tmp_path, capsys
):
    doc = tmp_path / "binding.md"
    doc.write_text(
        '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106}\n```\n',
        encoding="utf-8",
    )
    root = _doc_root(tmp_path / "root")
    (root / "AGENTS.md").write_text("Here `ghost` is a required check.\n", encoding="utf-8")
    api = FakeApi(_routes(_live(**{"code-gate": 3969106}), _protection()))
    for key, value in {
        "GITHUB_REPOSITORY": "owner/repo",
        "DEFAULT_BRANCH": "main",
        "GH_TOKEN": "t0ken",
        "BINDING_DOC": str(doc),
        "DOC_ROOT": str(root),
    }.items():
        monkeypatch.setenv(key, value)
    assert drift.main(make_client=lambda token: api) == 1
    assert "AGENTS.md:1: `ghost` is named as a required check" in capsys.readouterr().out


def _doc_root(root):
    """A doc root holding every scanned file and directory, all empty of claims."""
    for name in drift.SCANNED_FILES:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("No claims here.\n", encoding="utf-8")
    for name in drift.SCANNED_DIRS:
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


# A scan that sees nothing must not read as "no claims" (#2138 review): a sparse checkout that
# drops a root, or a wrong DOC_ROOT / cwd, would otherwise print "No drift" having checked no doc.


@pytest.mark.parametrize("gone", ["AGENTS.md", "docs/reference"])
def test_a_missing_scan_root_is_an_error_naming_it(tmp_path, gone):
    root = _doc_root(tmp_path / "root")
    target = root / gone
    if target.is_dir():
        target.rmdir()
    else:
        target.unlink()
    with pytest.raises(drift.DocScanError, match=gone):
        drift.scan_docs(root)


def test_a_scan_that_finds_no_file_is_an_error(monkeypatch, tmp_path):
    monkeypatch.setattr(drift, "SCANNED_FILES", ())
    monkeypatch.setattr(drift, "SCANNED_DIRS", ("docs",))
    (tmp_path / "docs").mkdir()
    with pytest.raises(drift.DocScanError, match="no docs to scan"):
        drift.scan_docs(tmp_path)


def test_main_fails_closed_when_doc_root_is_missing_even_with_protection_in_step(
    monkeypatch, tmp_path, capsys
):
    doc = tmp_path / "binding.md"
    doc.write_text(
        '<!-- required-checks-binding -->\n```json\n{"code-gate": 3969106}\n```\n',
        encoding="utf-8",
    )
    api = FakeApi(_routes(_live(**{"code-gate": 3969106}), _protection()))
    for key, value in {
        "GITHUB_REPOSITORY": "owner/repo",
        "DEFAULT_BRANCH": "main",
        "GH_TOKEN": "t0ken",
        "BINDING_DOC": str(doc),
        "DOC_ROOT": str(tmp_path / "no-docs"),
    }.items():
        monkeypatch.setenv(key, value)
    assert drift.main(make_client=lambda token: api) == 1
    out = capsys.readouterr().out
    assert "Doc scan failed: scan roots missing" in out
    assert "AGENTS.md" in out
    assert "No drift" not in out
    assert api.calls == MAIN_CALLS


def test_the_workflow_sparse_checkout_covers_every_scanned_root():
    (checkout,) = [s for s in WORKFLOW["jobs"]["drift"]["steps"] if "uses" in s]
    entries = checkout["with"]["sparse-checkout"].split()
    for root in drift.SCANNED_ROOTS:
        assert any(root == e or root.startswith(e + "/") for e in entries), root
    assert len(drift.SCANNED_ROOTS) >= 7
