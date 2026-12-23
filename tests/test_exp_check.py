"""`exp check`, the record checker.

What it rejects, and what it does not: an in-flight index file is valid (D15). Each case starts from a
real run made by `exp run` in a throwaway repo (`exp_repo.py`), breaks exactly one thing, and
expects exactly one finding naming its case.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import time

import pytest
from exp_repo import (
    EXP,
    EXP_DIR,
    UNUSABLE,
    clean_env,
    exp,
    index_files,
    load,
    make_repo,
    only_run,
    run_args,
    run_dirs,
    save,
    set_fields,
)


def wait_for(predicate, what: str, timeout: float = 30) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


def real_run(tmp_path, *extra: str, cls: str = "exploratory"):
    repo = make_repo(tmp_path)
    done = exp(repo, *run_args(*extra, cls=cls))
    assert done.returncode == 0, done.stderr
    return (repo, *only_run(repo))


def findings(done: subprocess.CompletedProcess) -> list[str]:
    return [line for line in done.stdout.splitlines() if line.startswith("20")]


def checker_cases() -> tuple[str, ...]:
    """`exp_check.CASES`, the cases the advisory hook levels; a case emitted outside it is unlisted."""
    if str(EXP_DIR) not in sys.path:
        sys.path.insert(0, str(EXP_DIR))
    import exp_check

    return exp_check.CASES


def test_checker_passes_a_real_run(tmp_path):
    repo, run_dir, *_ = real_run(tmp_path)

    done = exp(repo, "check")

    assert done.returncode == 0, done.stdout + done.stderr
    assert findings(done) == []
    assert "1 run checked, 0 findings" in done.stdout


def break_schema_version(run_dir, record, index_path, index):
    record["schema_version"] = 7
    save(run_dir / "record.json", record)


def break_index(run_dir, record, index_path, index):
    index_path.unlink()


def break_confirmed(run_dir, record, index_path, index):
    # A record that claims confirmatory but carries no criterion hash from its start.
    record["class"] = record["start"]["class"] = "confirmatory"
    record["verdict"] = {"value": "confirmed", "at": record["end"]["at"]}
    save(run_dir / "record.json", record)


def break_channel_missing(run_dir, record, index_path, index):
    (run_dir / "channels" / "stderr.none").unlink()


def break_channel_empty(run_dir, record, index_path, index):
    (run_dir / "channels" / "stdout.txt").write_bytes(b"")


def break_context_empty(run_dir, record, index_path, index):
    record["context"]["material"] = ""
    save(run_dir / "record.json", record)


def break_context_missing(run_dir, record, index_path, index):
    del record["context"]["model"]
    save(run_dir / "record.json", record)


# A file damaged outside the tool: it parses, but not to an object, or not to an entry the
# index reader keeps. Each is a finding, never a traceback.


def break_record_not_object(run_dir, record, index_path, index):
    save(run_dir / "record.json", [1])


def break_index_not_object(run_dir, record, index_path, index):
    save(index_path, [1])


def break_index_not_utf8(run_dir, record, index_path, index):
    index_path.write_bytes(b"\xff\xfe{}")


def break_index_run_id(run_dir, record, index_path, index):
    del index["run_id"]
    save(index_path, index)


@pytest.mark.parametrize(
    ("breaker", "case", "detail"),
    [
        (break_schema_version, "unknown-schema-version", "record schema_version 7 (supported: 1)"),
        (break_index, "no-index-file", "experiments/index/{run_id}.json"),
        (
            break_confirmed,
            "confirmed-without-criterion",
            'verdict "confirmed" without a criterion hash written at run start',
        ),
        (break_channel_missing, "missing-channel", "stderr"),
        (
            break_channel_empty,
            "empty-channel",
            'stdout (channels/stdout.txt is 0 bytes; write channels/stdout.none with "0 events")',
        ),
        (break_context_empty, "missing-context-field", "material is empty"),
        (break_context_missing, "missing-context-field", "model is missing"),
        (break_record_not_object, "unreadable", "record record.json: not a JSON object (list)"),
        (
            break_index_not_object,
            "skipped-index-entry",
            "index {run_id}.json: not a JSON object (list); `exp lookup`, the rerun check and the budget skip it",
        ),
        (
            break_index_not_utf8,
            "unreadable",
            "index {run_id}.json: 'utf-8' codec can't decode byte 0xff in position 0: invalid start byte",
        ),
        (
            break_index_run_id,
            "skipped-index-entry",
            "index {run_id}.json: no run_id; `exp lookup`, the rerun check and the budget skip it",
        ),
    ],
    ids=[
        "schema-version",
        "no-index",
        "confirmed",
        "channel-missing",
        "channel-empty",
        "context-empty",
        "context-missing",
        "record-not-object",
        "index-not-object",
        "index-not-utf8",
        "index-no-run-id",
    ],
)
def test_checker_rejects_each_case_with_a_message_naming_it(tmp_path, breaker, case, detail):
    repo, run_dir, record, index_path, index = real_run(tmp_path)
    breaker(run_dir, record, index_path, index)

    done = exp(repo, "check")

    assert done.returncode == 1, done.stdout + done.stderr
    assert findings(done) == [f"{run_dir.name}: {case}: {detail.format(run_id=run_dir.name)}"]
    assert case in checker_cases()


def test_confirmed_on_a_confirmatory_run_with_its_criterion_passes(tmp_path):
    repo, run_dir, *_ = real_run(tmp_path, "--criterion", "criterion.md", cls="confirmatory")
    assert (
        exp(
            repo,
            "verdict",
            run_dir.name,
            "confirmed",
            "--no-analysis",
            "the analysis is not under test here: test_exp_analysis.py",
        ).returncode
        == 0
    )

    done = exp(repo, "check")

    assert done.returncode == 0, done.stdout
    assert findings(done) == []


def test_confirmed_on_a_run_switched_to_exploratory_is_rejected(tmp_path):
    repo, run_dir, *_ = real_run(tmp_path, "--criterion", "criterion.md", cls="confirmatory")
    assert exp(repo, "exploratory", run_dir.name, "--reason", "peeked").returncode == 0
    record = load(run_dir / "record.json")
    # Set by hand, past `exp verdict`; no_analysis as `exp verdict --no-analysis` writes it.
    record["verdict"] = {
        "value": "confirmed",
        "at": record["end"]["at"],
        "no_analysis": "the analysis is not under test here: test_exp_analysis.py",
    }
    save(run_dir / "record.json", record)

    done = exp(repo, "check")

    assert done.returncode == 1
    assert findings(done) == [
        f'{run_dir.name}: confirmed-without-criterion: verdict "confirmed" on a run that is exploratory'
    ]


def test_checker_accepts_schema_versions_n_and_n_minus_1_only(tmp_path, monkeypatch):
    repo, run_dir, record, index_path, index = real_run(tmp_path)
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_check
    import exp_record

    monkeypatch.setattr(exp_record, "SCHEMA_VERSION", 3)
    settings = exp_record.load_settings(repo)

    found, _ = exp_check.check(settings)
    assert [(f.case, f.detail) for f in found] == [
        ("unknown-schema-version", "record schema_version 1 (supported: 2, 3)"),
        ("unknown-schema-version", "index schema_version 1 (supported: 2, 3)"),
    ], "a version-1 record and index file are N-2 once N is 3"
    for version in (2, 3):
        record["schema_version"] = index["schema_version"] = version
        save(run_dir / "record.json", record)
        save(index_path, index)
        assert exp_check.check(settings) == ([], 1), f"version {version} is N or N-1 once N is 3"


def test_killed_run_leaves_an_in_flight_index_file_the_checker_accepts(tmp_path):
    repo = make_repo(tmp_path)
    sentinel = tmp_path / "release"
    proc = subprocess.Popen(
        [sys.executable, str(EXP), *run_args(harness=("wait", str(sentinel)))],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=clean_env(),
    )
    try:
        wait_for(lambda: index_files(repo), "the index file")
        stdout_file = run_dirs(repo)[0] / "channels" / "stdout.txt"
        wait_for(
            lambda: stdout_file.is_file() and stdout_file.stat().st_size > 0,
            "the harness's first line",
        )
        proc.kill()  # the wrapper dies mid-run, with no chance to finalise
        proc.wait(timeout=30)
    finally:
        sentinel.write_text("go", encoding="utf-8")  # lets the orphaned harness exit
        proc.communicate(timeout=30)

    run_dir, record, _, index = only_run(repo)
    assert record["status"] == index["status"] == "in-flight"
    assert record["end"] is None
    # Channels written up to the kill are on disk.
    assert (run_dir / "channels" / "stdout.txt").read_text(encoding="utf-8").splitlines() == [
        "harness ran"
    ]

    done = exp(repo, "check")

    assert done.returncode == 0, done.stdout + done.stderr
    assert findings(done) == []
    assert "1 run checked, 0 findings" in done.stdout


def test_an_index_object_with_neither_run_id_nor_schema_version_gets_both_findings(tmp_path):
    # A bad schema version must not hide that the index reader skips the file.
    repo, run_dir, record, index_path, index = real_run(tmp_path)
    save(index_path, {})

    done = exp(repo, "check")

    assert done.returncode == 1, done.stdout + done.stderr
    assert findings(done) == [
        f"{run_dir.name}: skipped-index-entry: index {run_dir.name}.json: no run_id; `exp lookup`, the rerun check and the budget skip it",
        f"{run_dir.name}: unknown-schema-version: index schema_version None (supported: 1)",
    ]


def test_the_index_file_check_reports_is_the_one_lookup_leaves_out(tmp_path):
    # One rule for both: `exp lookup` reads the index through `exp_record.index_entries`.
    repo, run_dir, record, index_path, index = real_run(tmp_path)
    del index["run_id"]
    save(index_path, index)

    lookup = exp(repo, "lookup", "q-key")
    check = exp(repo, "check")

    assert lookup.stdout.splitlines()[-1] == "exp lookup: q-key: 0 runs, 0 problems", lookup.stdout
    assert f"skipped index file experiments/index/{run_dir.name}.json: no run_id" in lookup.stderr
    assert [f.split(": ")[1] for f in findings(check)] == ["skipped-index-entry"]


def test_in_flight_run_is_still_checked_for_its_index_file(tmp_path):
    """In-flight relaxes only the channels, written at the end; everything written at start is checked."""
    repo, run_dir, record, index_path, index = real_run(tmp_path)
    record["status"], record["end"] = "in-flight", None
    save(run_dir / "record.json", record)
    index_path.unlink()
    (run_dir / "channels" / "stderr.none").unlink()

    done = exp(repo, "check")

    assert done.returncode == 1
    assert findings(done) == [
        f"{run_dir.name}: no-index-file: experiments/index/{run_dir.name}.json"
    ]


# An entry the index reader keeps but the budget cannot read. `exp run` still starts past it
# and does not count it (fail-open on purpose); `exp check` names it, by the budget's
# own rule, so both name the same entries for the same reason.

AGENT = {"CLAUDECODE": "1"}


@pytest.mark.parametrize(("end_ago", "fields", "reason"), UNUSABLE, ids=[r for _, _, r in UNUSABLE])
def test_an_index_entry_the_budget_cannot_read_is_named_by_check_as_run_names_it(
    tmp_path, end_ago, fields, reason
):
    repo = make_repo(tmp_path)
    first = exp(repo, *run_args(), env=AGENT)
    assert first.returncode == 0, first.stderr
    run_dir, _, index_path, index = only_run(repo)
    if end_ago is None:
        del index["ended_at"]
    set_fields(index, fields)
    save(index_path, index)

    check = exp(repo, "check")
    run = exp(repo, *run_args(), env=AGENT)

    assert check.returncode == 1, check.stdout + check.stderr
    assert findings(check) == [
        f"{run_dir.name}: budget-unusable-entry: index {run_dir.name}.json: {reason}; "
        "`exp run` does not count it against the limits"
    ]
    assert run.returncode == 0, run.stderr
    assert (
        f"exp run: warning: index entry {run_dir.name} not counted against the limits: {reason}\n"
        in run.stderr
    )
    assert "budget-unusable-entry" in checker_cases()


def test_an_index_file_with_no_run_folder_is_no_record_and_still_read_for_the_budget(tmp_path):
    # `exp run` counts an index file whose run folder is not here (a run merged from another
    # worktree or device), so `exp check` reads it too, by the same rule.
    repo = make_repo(tmp_path)
    first = exp(repo, *run_args(), env=AGENT)
    assert first.returncode == 0, first.stderr
    run_dir, _, index_path, index = only_run(repo)
    index["started_at"] = "yesterday"
    save(index_path, index)
    shutil.rmtree(run_dir)

    check = exp(repo, "check")
    run = exp(repo, *run_args(), env=AGENT)

    assert findings(check) == [
        f"{run_dir.name}: no-record: experiments/runs/{run_dir.name}/record.json",
        f"{run_dir.name}: budget-unusable-entry: index {run_dir.name}.json: started_at is not a time (ValueError); "
        "`exp run` does not count it against the limits",
    ]
    reason = "started_at is not a time (ValueError)"
    assert (
        f"exp run: warning: index entry {run_dir.name} not counted against the limits: {reason}\n"
        in run.stderr
    )


def test_an_index_file_with_no_run_folder_and_nothing_else_wrong_is_no_record_alone(tmp_path):
    repo = make_repo(tmp_path)
    first = exp(repo, *run_args(), env=AGENT)
    assert first.returncode == 0, first.stderr
    run_dir, *_ = only_run(repo)
    shutil.rmtree(run_dir)

    check = exp(repo, "check")

    assert check.returncode == 1, check.stdout + check.stderr
    assert findings(check) == [
        f"{run_dir.name}: no-record: experiments/runs/{run_dir.name}/record.json"
    ]


def test_a_human_run_with_a_damaged_time_is_not_a_budget_finding(tmp_path):
    # The budget reads agent-started entries only, so check names no others: same rule, same set.
    repo = make_repo(tmp_path)
    first = exp(repo, *run_args())
    assert first.returncode == 0, first.stderr
    _, _, index_path, index = only_run(repo)
    index["started_at"] = "yesterday"
    save(index_path, index)

    check = exp(repo, "check")
    run = exp(repo, *run_args(), env=AGENT)

    assert check.returncode == 0, check.stdout + check.stderr
    assert findings(check) == []
    assert "not counted against the limits" not in run.stderr
