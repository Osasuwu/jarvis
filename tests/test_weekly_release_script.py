"""skills/weekly-release/release.py — the code /weekly-release runs, out of `python -c`.

`stdin-code-guard` denies a multi-line `python -c`, so the skill's steps call this script instead.
Its decisions are `scripts/weekly_release_engine.py`'s; the script wires files, ref sets and exit
codes around them. The one boundary stubbed is that engine: each test copies the real script into a
temp folder laid out like the plugin, with a fake engine in its `scripts/`, and runs it there as a
subprocess; the last test runs the real pair from another folder. The fake records what it was called
with, so the tests check what the script passes, not what a copy of the engine would decide.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "weekly-release" / "release.py"

FAKE_ENGINE = """
import json, os

def _log(name, *args):
    with open(os.path.join(os.path.dirname(__file__), "calls.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps([name, [sorted(a) if isinstance(a, set) else a for a in args]]) + "\\n")

def is_routine_host(device_config):
    _log("is_routine_host", device_config)
    return device_config.get("verdict") == "host"

def lint_release_notes(lines, refs):
    _log("lint_release_notes", lines, refs)
    return [f"uncited: {line}" for line in lines if "BAD" in line]

def format_experiments_section(lines, window_refs, lang="ru"):
    _log("format_experiments_section", lines, window_refs, lang)
    if any("BAD" in line for line in lines):
        raise ValueError("experiments section: uncited line")
    return "EXP[" + lang + "]" if lines else ""

RELEASE_TEXT = {"ru": {"footer": "FOOT[ru]"}, "en": {"footer": "FOOT[en]"}}

def primary_lang(token):
    _log("primary_lang", token)
    if token == "xx":
        raise ValueError("unsupported release language 'xx'")
    return token.split(",")[0] or "en"

def format_retraction_section(retractions, lang="?"):
    _log("format_retraction_section", retractions, lang)
    return "RETRACT" if retractions else ""

def format_window_disclosure(start, end, truncated, lang="?"):
    _log("format_window_disclosure", start, end, truncated, lang)
    return "DISCLOSE" if truncated else ""

def weekly_release_notification_for(repo, version, status):
    _log("weekly_release_notification_for", repo, version, status)
    return None if status == "none" else ("Сабж " + repo + " " + version, "")

def is_release_worthy(entries):
    _log("is_release_worthy", entries)
    return bool(entries)

def classify_bump(entries):
    _log("classify_bump", entries)
    return "minor" if len(entries) > 1 else "patch"

def trust_ramp_state(prior_releases):
    _log("trust_ramp_state", prior_releases)
    return "auto" if len(prior_releases) >= 2 else "draft"

def assemble_release_body(notes_body, remaining_section, full_changelog_url, footer="", retraction_section="",
                          disclosure_section="", experiments_section=""):
    _log("assemble_release_body", notes_body, remaining_section, full_changelog_url, footer,
         retraction_section, disclosure_section, experiments_section)
    return "BODY:" + notes_body
"""

GATHER = {
    "repos": [
        {
            "repo": "o/other",
            "lang": "ru,en",
            "window_refs": ["1"],
            "remaining_refs": ["2"],
            "retractions": [],
        },
        {
            "repo": "o/r",
            "lang": "en",
            "window_refs": ["10", "11"],
            "remaining_refs": ["20"],
            "retractions": [{"original_ref": "10", "revert_ref": "11", "title": "t"}],
            "window_start": "2026-12-01T00:00:00+00:00",
            "window_end": "2026-12-08T00:00:00+00:00",
            "window_truncated": True,
        },
    ],
    "errors": [],
}


def make_checkout(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()  # no __init__.py: `scripts/` is a namespace package
    copy = tmp_path / "skills" / "weekly-release" / "release.py"
    copy.parent.mkdir(parents=True)
    copy.write_bytes(SCRIPT.read_bytes())
    (tmp_path / "scripts" / "weekly_release_engine.py").write_text(FAKE_ENGINE, encoding="utf-8")
    (tmp_path / "gather.json").write_text(json.dumps(GATHER), encoding="utf-8")
    return tmp_path


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            str(cwd / "skills" / "weekly-release" / "release.py"),
            *args,
        ],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )


def calls(cwd: Path) -> list:
    log = cwd / "scripts" / "calls.jsonl"
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def test_gate_reads_device_config_and_refuses_off_host(tmp_path):
    cwd = make_checkout(tmp_path)
    (cwd / "config").mkdir()
    (cwd / "config" / "device.json").write_text(json.dumps({"verdict": "other"}), encoding="utf-8")

    refused = run(cwd, "gate")
    assert refused.returncode == 1
    assert refused.stdout.splitlines()[0] == (
        "refused: routines are host-only (config/device.json routine_host != true)."
    )
    assert calls(cwd) == [["is_routine_host", [{"verdict": "other"}]]]

    (cwd / "config" / "device.json").write_text(json.dumps({"verdict": "host"}), encoding="utf-8")
    allowed = run(cwd, "gate")
    assert (allowed.returncode, allowed.stdout.strip()) == (0, "routine host: ok")


def test_gate_without_device_config_is_a_usage_error_not_a_pass(tmp_path):
    cwd = make_checkout(tmp_path)
    result = run(cwd, "gate")
    assert result.returncode == 2
    assert calls(cwd) == []


def test_decide_reports_each_repo_from_the_engine_and_bumps_from_the_last_published_tag(tmp_path):
    # latest_tag is what Step 2 bumps from and Step 4's compare URL starts at: a pending draft's tag
    # is not in git yet, so it must be the newest *published* release, the draft named apart.
    cwd = make_checkout(tmp_path)
    gather = {
        "repos": [
            {"repo": "o/quiet", "first": "v0.1.0", "window_entries": [], "prior_releases": []},
            {
                "repo": "o/busy",
                "window_entries": [{"number": 5}, {"number": 6}],
                "prior_releases": [
                    {"tag_name": "v1.2.0", "published": False},
                    {"tag_name": "v1.1.0", "published": True},
                ],
            },
        ],
        "errors": [],
    }
    (cwd / "gather.json").write_text(json.dumps(gather), encoding="utf-8")

    result = run(cwd, "decide", "--gather", "gather.json")

    assert result.returncode == 0, result.stderr
    assert [json.loads(line) for line in result.stdout.splitlines()] == [
        {
            "repo": "o/quiet",
            "release_worthy": False,
            "bump": None,
            "first_version": "v0.1.0",
            "mode": "draft",
            "latest_tag": None,
            "pending_draft": None,
        },
        {
            "repo": "o/busy",
            "release_worthy": True,
            "bump": "minor",
            "first_version": None,
            "mode": "auto",
            "latest_tag": "v1.1.0",
            "pending_draft": "v1.2.0",
        },
    ]
    assert ["classify_bump", [[{"number": 5}, {"number": 6}]]] in calls(cwd)


def test_a_repo_not_gathered_whole_gets_no_decision_while_the_others_do(tmp_path):
    # Read as a decision, a failed read is "no release this week" or a second draft beside a pending one.
    cwd = make_checkout(tmp_path)
    error = "gh_merged_prs: HTTP 502: Bad Gateway"
    data = {
        "repos": [
            {"repo": "o/r", "window_entries": [], "prior_releases": [], "errors": [error]},
            {"repo": "o/other", "window_entries": [], "prior_releases": [], "errors": []},
        ],
        "errors": [f"o/r: {error}"],
    }
    (cwd / "gather.json").write_text(json.dumps(data), encoding="utf-8")
    (cwd / "notes.md").write_text("- fixed #10\n", encoding="utf-8")

    decided = run(cwd, "decide", "--gather", "gather.json")
    assert decided.returncode == 2
    assert [json.loads(line)["repo"] for line in decided.stdout.splitlines()] == ["o/other"]
    assert decided.stderr.splitlines() == [f"release.py: not gathered: o/r: {error}"]

    for args in (["lint"], ["assemble", "--out", "body.md"]):
        refused = run(cwd, *args, "--gather", "gather.json", "--repo", "o/r", "--notes", "notes.md")
        assert refused.returncode == 2
        assert refused.stderr.strip() == f"release.py: o/r was not gathered whole: {error}"


def test_decide_on_a_gather_without_a_repo_list_is_not_a_quiet_week(tmp_path):
    cwd = make_checkout(tmp_path)
    data = {"repos": [], "errors": ["repos.conf is empty, unreadable, or not found"]}
    (cwd / "gather.json").write_text(json.dumps(data), encoding="utf-8")
    result = run(cwd, "decide", "--gather", "gather.json")
    assert (result.returncode, result.stdout) == (2, "")
    assert "repos.conf is empty, unreadable, or not found" in result.stderr


def test_lint_checks_notes_against_window_and_remaining_against_the_union(tmp_path):
    cwd = make_checkout(tmp_path)
    (cwd / "notes.md").write_text("- fixed #10\n- BAD claim\n", encoding="utf-8")
    (cwd / "remaining.md").write_text("## Осталось\n- open #20\n", encoding="utf-8")

    result = run(
        cwd,
        "lint",
        "--gather",
        "gather.json",
        "--repo",
        "o/r",
        "--notes",
        "notes.md",
        "--remaining",
        "remaining.md",
    )

    assert result.returncode == 1
    assert result.stdout.splitlines() == ["uncited: - BAD claim"]
    assert calls(cwd) == [
        ["lint_release_notes", [["- fixed #10", "- BAD claim"], ["10", "11"]]],
        ["lint_release_notes", [["## Осталось", "- open #20"], ["10", "11", "20"]]],
    ]


def test_lint_clean_prints_ok(tmp_path):
    cwd = make_checkout(tmp_path)
    (cwd / "notes.md").write_text("- fixed #10\n", encoding="utf-8")
    result = run(cwd, "lint", "--gather", "gather.json", "--repo", "o/r", "--notes", "notes.md")
    assert (result.returncode, result.stdout.strip()) == (0, "ok")


def test_lint_of_a_repo_missing_from_the_gather_is_a_usage_error(tmp_path):
    cwd = make_checkout(tmp_path)
    (cwd / "notes.md").write_text("- fixed #10\n", encoding="utf-8")
    result = run(
        cwd, "lint", "--gather", "gather.json", "--repo", "o/missing", "--notes", "notes.md"
    )
    assert result.returncode == 2
    assert "o/missing is not in gather.json" in result.stderr


def test_a_failure_that_is_not_a_refusal_never_exits_1(tmp_path):
    # SKILL.md reads exit 1 as a refusal (gate refused, notes to rewrite, experiments refused), so
    # an unwritable --out or a notes file PowerShell's `>` wrote as UTF-16 must not exit 1.
    cwd = make_checkout(tmp_path)
    (cwd / "notes.md").write_text("- fixed #10\n", encoding="utf-8")
    (cwd / "notes16.md").write_text("- fixed #10\n", encoding="utf-16")

    no_dir = run(
        cwd,
        "assemble",
        "--gather",
        "gather.json",
        "--repo",
        "o/r",
        "--notes",
        "notes.md",
        "--out",
        str(cwd / "missing" / "body.md"),
    )
    utf16 = run(cwd, "lint", "--gather", "gather.json", "--repo", "o/r", "--notes", "notes16.md")

    assert (no_dir.returncode, utf16.returncode) == (2, 2), no_dir.stderr + utf16.stderr
    assert "Traceback" not in no_dir.stderr + utf16.stderr
    assert "notes16.md" in utf16.stderr


def test_assemble_builds_sections_from_the_gather_and_writes_the_body(tmp_path):
    cwd = make_checkout(tmp_path)
    (cwd / "notes.md").write_text("- fixed #10\n", encoding="utf-8")
    (cwd / "remaining.md").write_text("- open #20\n", encoding="utf-8")
    (cwd / "exp.md").write_text("- h → 3x → keep (#11)\n", encoding="utf-8")

    result = run(
        cwd,
        "assemble",
        "--gather",
        "gather.json",
        "--repo",
        "o/r",
        "--notes",
        "notes.md",
        "--remaining",
        "remaining.md",
        "--experiments",
        "exp.md",
        "--changelog-url",
        "https://github.com/o/r/compare/v1.0.0...v1.1.0",
        "--out",
        "body.md",
    )

    assert result.returncode == 0, result.stderr
    assert (cwd / "body.md").read_text(encoding="utf-8") == "BODY:- fixed #10\n"
    by_name = {name: args for name, args in calls(cwd)}
    assert by_name["format_experiments_section"] == [["- h → 3x → keep (#11)"], ["10", "11"], "en"]
    assert by_name["format_retraction_section"] == [
        [{"original_ref": "10", "revert_ref": "11", "title": "t"}],
        "en",
    ]
    assert by_name["format_window_disclosure"] == [
        "2026-12-01T00:00:00+00:00",
        "2026-12-08T00:00:00+00:00",
        True,
        "en",
    ]
    assert by_name["assemble_release_body"] == [
        "- fixed #10\n",
        "- open #20\n",
        "https://github.com/o/r/compare/v1.0.0...v1.1.0",
        "FOOT[en]",
        "RETRACT",
        "DISCLOSE",
        "EXP[en]",
    ]


def test_assemble_uses_russian_experiments_heading_for_a_bilingual_repo(tmp_path):
    cwd = make_checkout(tmp_path)
    (cwd / "notes.md").write_text("- fixed #1\n", encoding="utf-8")
    (cwd / "exp.md").write_text("- h → r → c (#1)\n", encoding="utf-8")
    result = run(
        cwd,
        "assemble",
        "--gather",
        "gather.json",
        "--repo",
        "o/other",
        "--notes",
        "notes.md",
        "--experiments",
        "exp.md",
        "--out",
        "body.md",
    )
    assert result.returncode == 0, result.stderr
    by_name = {name: args for name, args in calls(cwd)}
    assert by_name["format_experiments_section"][2] == "ru"


def test_assemble_refused_experiments_writes_nothing(tmp_path):
    cwd = make_checkout(tmp_path)
    (cwd / "notes.md").write_text("- fixed #10\n", encoding="utf-8")
    (cwd / "exp.md").write_text("- BAD line\n", encoding="utf-8")
    result = run(
        cwd,
        "assemble",
        "--gather",
        "gather.json",
        "--repo",
        "o/r",
        "--notes",
        "notes.md",
        "--experiments",
        "exp.md",
        "--out",
        "body.md",
    )
    assert result.returncode == 1
    assert result.stdout.strip() == "experiments section: uncited line"
    assert not (cwd / "body.md").exists()


def test_assemble_refuses_a_language_the_engine_has_no_headings_for(tmp_path):
    cwd = make_checkout(tmp_path)
    data = json.loads((cwd / "gather.json").read_text(encoding="utf-8"))
    data["repos"][0]["lang"] = "xx"
    (cwd / "gather.json").write_text(json.dumps(data), encoding="utf-8")
    (cwd / "notes.md").write_text("- fixed #10\n", encoding="utf-8")
    result = run(
        cwd,
        "assemble",
        "--gather",
        "gather.json",
        "--repo",
        data["repos"][0]["repo"],
        "--notes",
        "notes.md",
        "--out",
        "body.md",
    )
    assert (result.returncode, result.stdout.strip()) == (1, "unsupported release language 'xx'")
    assert not (cwd / "body.md").exists()


def test_subject_prints_the_engines_subject_or_an_empty_line(tmp_path):
    cwd = make_checkout(tmp_path)
    sent = run(cwd, "subject", "o/r", "v1.1.0", "draft")
    assert (sent.returncode, sent.stdout) == (0, "Сабж o/r v1.1.0\n")
    silent = run(cwd, "subject", "o/r", "v1.1.0", "none")
    assert (silent.returncode, silent.stdout) == (0, "\n")
    assert [args for _, args in calls(cwd)] == [
        ["o/r", "v1.1.0", "draft"],
        ["o/r", "v1.1.0", "none"],
    ]


def test_the_real_script_runs_this_repos_engine_from_a_folder_with_its_own_scripts(tmp_path):
    # The routine runs in the jarvis checkout, which has a `scripts/` too: a module there must not win.
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "weekly_release_engine.py").write_text(
        "raise SystemExit(99)\n", encoding="utf-8"
    )
    result = subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), "subject", "o/r", "v1.2.0", "draft"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "Draft awaiting publication: o/r v1.2.0"
