"""`exp analyze` and the analysis checks of `exp check`.

The analysis script and what it writes are stored under the run and named in the record.
Re-running the stored script on the stored channels reproduces the stored output, and
`exp check RUN_ID --reproduce` reports a run whose analysis no longer does; the hook and a plain
`exp check` never execute a stored script. A run with no analysis is valid unless its class at
start requires one (confirmatory). Every test drives the real CLI in a throwaway repo
(`exp_repo.py`) with the fake gitleaks, except the two that need the checker in-process.
"""

from __future__ import annotations

import hashlib
import json
import socket
import subprocess
import time

import pytest
from exp_repo import EXP_DIR, SETTINGS, exp, load, make_repo, only_run, run_args, save

# The analysis script under test: counts events.csv's rows into counts.txt, and does more on
# request, one `key` or `key=value` argument each.
ANALYSIS = """import json, os, pathlib, sys, time

channels = pathlib.Path(os.environ["EXP_CHANNELS_DIR"])
out = pathlib.Path(os.environ["EXP_ANALYSIS_DIR"])
opts = dict(a.split("=", 1) if "=" in a else (a, "") for a in sys.argv[1:])
if "sentinel" in opts:
    pathlib.Path(opts["sentinel"]).write_text("ran", encoding="utf-8")
if "patch-record" in opts:  # another command writing the record while the script runs
    record = pathlib.Path(opts["patch-record"])
    data = json.loads(record.read_text(encoding="utf-8"))
    data.update(json.loads(opts["patch"]))
    record.write_text(json.dumps(data), encoding="utf-8")
if "edit-self" in opts:  # the user editing the script file while it runs
    with open(opts["edit-self"], "a", encoding="utf-8", newline="\\n") as handle:
        handle.write("# edited while it ran\\n")
if "sleep-if" in opts and pathlib.Path(opts["sleep-if"]).exists():
    time.sleep(120)
rows = (channels / "events.csv").read_text(encoding="utf-8").splitlines()[1:]
text = f"rows={len(rows)}\\n"
if "extra" in opts:
    text += pathlib.Path(opts["extra"]).read_text(encoding="utf-8")
if "read" in opts:
    text += f"{opts['read']}={len((channels / opts['read']).read_bytes())}\\n"
if "token" in opts:
    text += opts["token"] + "\\n"
if "loud" in opts:
    for _ in range(300):
        sys.stdout.write("x" * 1023 + "\\n")
if "skip" not in opts:
    with (out / "counts.txt").open("w", encoding="utf-8", newline="\\n") as handle:
        handle.write(text)
if "binary" in opts:
    (out / "table.bin").write_bytes(b"\\x00\\xff" * 8)
if "figure" in opts and ("figure-if" not in opts or pathlib.Path(opts["figure-if"]).exists()):
    (out / "plot.png").write_bytes(b"\\x89PNG\\r\\n\\x1a\\n" + bytes(range(256)))
if "stray" in opts:
    (out / "notes.txt").write_text("not named\\n", encoding="utf-8")
sys.exit(int(opts.get("exit", "0")))
"""

# A second harness, for channels the shared one does not write: a binary one, which cannot be
# scanned and so is kept in unplaced/, and a personal one (listening history).
HARNESS2 = """import os, pathlib, sys

channels = pathlib.Path(os.environ["EXP_CHANNELS_DIR"])
(channels / "events.csv").write_text("t,value\\n0,1\\n", encoding="utf-8")
if "binary" in sys.argv:
    (channels / "data.bin").write_bytes(b"\\x00\\xff" * 8)
if "binary-analysis" in sys.argv:  # kept at unplaced/analysis, where local analysis files go
    (channels / "analysis").write_bytes(b"\\x00\\xff" * 8)
if "history" in sys.argv:
    (channels / "listening_history.txt").write_text("song a\\n", encoding="utf-8")
"""

EVENTS = b"t,value\n0,1\n"
EVENTS_CHANGED = b"t,value\n0,2\n"
ONE_ROW, NINE = b"rows=1\n", b"rows=9\n"
FIGURE = b"\x89PNG\r\n\x1a\n" + bytes(range(256))
TOKEN = "ghp_" + "a" * 36  # matches the fake gitleaks' github-pat rule
NOT_IN_GIT = """runs_dir = "experiments/runs"
index_dir = "experiments/index"

[storage]
summary_in_git = false
""" + SETTINGS.split('index_dir = "experiments/index"\n', 1)[1]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(
    tmp_path,
    cls: str = "exploratory",
    settings: str = SETTINGS,
    harness2: tuple[str, ...] | None = None,
    files: dict[str, str] | None = None,
    env: dict[str, str] | None = None,
):
    """A finished run: (repo, run folder, run id)."""
    repo = make_repo(tmp_path, settings, {"harness2.py": HARNESS2, **(files or {})})
    extra = ("--criterion", "criterion.md") if cls == "confirmatory" else ()
    argv = run_args(*extra, cls=cls)
    if harness2 is not None:
        argv[argv.index("harness.py")] = "harness2.py"
        argv.extend(harness2)
    done = exp(repo, *argv, env=env)
    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert record["status"] == "finished"
    return repo, run_dir, run_dir.name


def script(tmp_path, name: str = "an.py"):
    path = tmp_path / name
    if not path.exists():
        path.write_text(ANALYSIS, encoding="utf-8", newline="\n")
    return path


def analyze(
    repo, tmp_path, run_id, *args: str, outputs=("counts.txt",), figures=(), env=None, name="an.py"
):
    flags = [f for out in outputs for f in ("--output", out)] + [
        f for fig in figures for f in ("--figure", fig)
    ]
    return exp(
        repo,
        "analyze",
        run_id,
        "--script",
        str(script(tmp_path, name)),
        *flags,
        "--",
        *args,
        env=env,
    )


def findings(done: subprocess.CompletedProcess) -> list[str]:
    return [line for line in done.stdout.splitlines() if line.startswith("20")]


def record_of(run_dir):
    return load(run_dir / "record.json")


def entry(name: str, data: bytes, local: bool = False) -> dict:
    where = "unplaced/analysis" if local else "analysis"
    return {
        "name": name,
        "path": f"{where}/{name}",
        "bytes": len(data),
        "sha256": sha(data),
        "local": local,
    }


def in_process(monkeypatch):
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_advisory
    import exp_analysis
    import exp_check
    import exp_record

    return exp_advisory, exp_analysis, exp_check, exp_record


# --- the analysis is stored under the run and named in the record --------------------------


def test_analyze_stores_the_script_and_its_output_and_the_record_names_them(tmp_path):
    repo, run_dir, run_id = run(tmp_path)

    done = analyze(repo, tmp_path, run_id)

    assert done.returncode == 0, done.stderr
    assert (run_dir / "analysis" / "an.py").read_bytes() == ANALYSIS.encode("utf-8")
    assert (run_dir / "analysis" / "counts.txt").read_bytes() == b"rows=1\n"
    analysis = record_of(run_dir)["analysis"]
    assert analysis["script"] == {"path": "analysis/an.py", "sha256": sha(ANALYSIS.encode("utf-8"))}
    assert analysis["args"] == []
    assert analysis["outputs"] == [entry("counts.txt", b"rows=1\n")]
    assert analysis["figures"] == []
    assert sorted(analysis["inputs"]) == ["events", "stdout"], (
        "stderr is the empty marker: no input"
    )
    assert analysis["inputs"]["events"] == {"sha256": sha(EVENTS), "local": False}
    assert analysis["environment"]["host"]
    assert "analysis/counts.txt" in done.stdout

    checked = exp(repo, "check", run_id, "--reproduce")

    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert findings(checked) == []


def refuse_in_flight(repo, run_dir, run_id):
    record = record_of(run_dir)
    record["status"] = "in-flight"
    save(run_dir / "record.json", record)
    return (), {}, "is still in flight"


def refuse_aborted(repo, run_dir, run_id):
    # `exp lookup` lists such a run apart as no complete result: nothing to rest a verdict on.
    record = record_of(run_dir)
    record["status"] = "aborted"
    save(run_dir / "record.json", record)
    return (), {}, "was aborted: its channels are no complete result"


def refuse_in_flight_past_its_limit(repo, run_dir, run_id):
    # Aborted by `exp_record.is_aborted`: the wrapper died, so waiting for the end is no way out.
    record = record_of(run_dir)
    record["status"] = "in-flight"
    record["start"]["at"] = "2020-01-01T00:00:00+00:00"
    record["start"]["limits"]["wall_clock_seconds"] = 60
    save(run_dir / "record.json", record)
    return (), {}, "is still in flight: it is past its wall-clock limit and will not end"


def refuse_with_verdict(repo, run_dir, run_id):
    assert exp(repo, "verdict", run_id, "rejected").returncode == 0
    return (), {}, "already has the verdict"


def refuse_token(repo, run_dir, run_id):
    return (f"token={TOKEN}",), {}, "secret-scan finding in counts.txt (rule github-pat, line 2)"


def refuse_scan_failed(repo, run_dir, run_id):
    return (), {"FAKE_GITLEAKS_FAIL": "1"}, "the secret scan failed"


def refuse_exit(repo, run_dir, run_id):
    return ("exit=4",), {}, "the script exited 4"


def refuse_unwritten(repo, run_dir, run_id):
    return ("skip",), {}, "the script did not write counts.txt"


def refuse_hash_mismatch(repo, run_dir, run_id):
    (run_dir / "channels" / "events.csv").write_bytes(EVENTS_CHANGED)
    return (
        (),
        {},
        f"channel events: hash-mismatch: channels/events.csv: recorded {sha(EVENTS)[:12]}",
    )


@pytest.mark.parametrize(
    "breaker",
    [
        refuse_in_flight,
        refuse_aborted,
        refuse_in_flight_past_its_limit,
        refuse_with_verdict,
        refuse_token,
        refuse_scan_failed,
        refuse_exit,
        refuse_unwritten,
        refuse_hash_mismatch,
    ],
)
def test_analyze_is_refused_and_stores_nothing(tmp_path, breaker):
    repo, run_dir, run_id = run(tmp_path)
    args, env, why = breaker(repo, run_dir, run_id)

    done = analyze(repo, tmp_path, run_id, *args, env=env)

    assert done.returncode == 2, done.stdout + done.stderr
    assert why in done.stderr
    assert not (run_dir / "analysis").exists()
    assert not (run_dir / "unplaced" / "analysis").exists()
    assert "analysis" not in record_of(run_dir)


@pytest.mark.parametrize("name", ["sub/counts.txt", "..", "sub\\counts.txt", "an.py"])
def test_analyze_refuses_a_name_that_is_not_a_plain_file_name(tmp_path, name):
    repo, run_dir, run_id = run(tmp_path)

    done = analyze(repo, tmp_path, run_id, outputs=(name,))

    assert done.returncode == 2, done.stdout + done.stderr
    assert f"--output {name!r}: " in done.stderr
    assert not (run_dir / "analysis").exists()
    assert "analysis" not in record_of(run_dir)


@pytest.mark.parametrize("name", ["out", "channels", "stdout.txt", "stderr.txt"])
def test_a_script_named_like_a_work_folder_entry_is_stored_and_reproduces(tmp_path, name):
    # The re-run's work folder holds channels/, out/, stdout.txt and stderr.txt: a script of the
    # same name must neither collide with them nor be truncated by them.
    repo, run_dir, run_id = run(tmp_path)

    done = analyze(repo, tmp_path, run_id, name=name)

    assert done.returncode == 0, done.stdout + done.stderr
    assert (run_dir / "analysis" / name).read_bytes() == ANALYSIS.encode("utf-8")
    assert record_of(run_dir)["analysis"]["outputs"] == [entry("counts.txt", b"rows=1\n")]
    checked = exp(repo, "check", run_id, "--reproduce")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert findings(checked) == []


def test_analyze_needs_an_output_or_a_figure(tmp_path):
    repo, run_dir, run_id = run(tmp_path)

    done = analyze(repo, tmp_path, run_id, outputs=())

    assert done.returncode == 2, done.stdout + done.stderr
    assert "name at least one --output or --figure the script writes" in done.stderr
    assert not (run_dir / "analysis").exists()


def test_binary_output_and_figure_stay_local_and_are_never_scanned(tmp_path):
    repo, run_dir, run_id = run(tmp_path)
    log = tmp_path / "scans.log"

    done = analyze(
        repo,
        tmp_path,
        run_id,
        "binary",
        "figure",
        outputs=("counts.txt", "table.bin"),
        figures=("plot.png",),
        env={"FAKE_GITLEAKS_LOG": str(log)},
    )

    assert done.returncode == 0, done.stderr
    analysis = record_of(run_dir)["analysis"]
    assert analysis["outputs"] == [
        entry("counts.txt", b"rows=1\n"),
        entry("table.bin", b"\x00\xff" * 8, local=True),
    ]
    assert analysis["figures"] == [entry("plot.png", FIGURE, local=True)]
    assert (run_dir / "unplaced" / "analysis" / "plot.png").read_bytes() == FIGURE
    assert (run_dir / "unplaced" / ".gitignore").read_text(encoding="utf-8") == "*\n"
    # One scan, of the script and counts.txt: the two binary files never reach the scanner.
    assert log.read_text(encoding="utf-8").splitlines() == [json.dumps(["c0000.txt", "c0001.txt"])]
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    untracked = sorted(
        line[3:] for line in status.splitlines() if "/analysis/" in line or "/unplaced/" in line
    )
    assert untracked == [
        f"experiments/runs/{run_id}/analysis/an.py",
        f"experiments/runs/{run_id}/analysis/counts.txt",
    ]


def test_a_binary_channel_kept_unplaced_is_read_and_reproduces_on_its_host(tmp_path):
    repo, run_dir, run_id = run(tmp_path, harness2=("binary",))
    assert "unplaced" in record_of(run_dir)["end"]["channels"]["data"], (
        "the binary channel is kept unplaced"
    )

    done = analyze(repo, tmp_path, run_id, "read=data.bin")

    assert done.returncode == 0, done.stderr
    analysis = record_of(run_dir)["analysis"]
    assert analysis["inputs"]["data"] == {"sha256": sha(b"\x00\xff" * 8), "local": True}
    # An input kept off git: everything derived from it is kept off git too.
    assert analysis["outputs"] == [entry("counts.txt", b"rows=1\ndata.bin=16\n", local=True)]
    assert sorted(p.name for p in (run_dir / "analysis").iterdir()) == ["an.py"]
    checked = exp(repo, "check", run_id, "--reproduce")
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert findings(checked) == []


def test_a_personal_channel_with_no_personal_store_makes_every_output_local(tmp_path):
    repo, run_dir, run_id = run(tmp_path, harness2=("history",))

    done = analyze(repo, tmp_path, run_id, "read=listening_history.txt")

    assert done.returncode == 0, done.stderr
    analysis = record_of(run_dir)["analysis"]
    assert analysis["outputs"] == [
        entry("counts.txt", b"rows=1\nlistening_history.txt=7\n", local=True)
    ]
    assert sorted(p.name for p in (run_dir / "analysis").iterdir()) == ["an.py"]


PERSONAL_STORE = (
    SETTINGS
    + """
[storage.stores.personal]
root = "${EXP_TEST_PERSONAL}"
id = "test-personal"

[redaction]
personal_store = "personal"
"""
)


def test_a_personal_channel_placed_in_the_personal_store_makes_every_output_local(tmp_path):
    # The channel is placed (in the personal store, out of git), not kept in unplaced/: only the
    # personal-name rule keeps what the analysis derives from it out of git.
    personal = tmp_path / "personal"
    personal.mkdir()
    (personal / ".exp-store").write_text("test-personal\n", encoding="utf-8")
    env = {"EXP_TEST_PERSONAL": str(personal)}
    repo, run_dir, run_id = run(tmp_path, settings=PERSONAL_STORE, harness2=("history",), env=env)
    channel = record_of(run_dir)["end"]["channels"]["listening_history"]
    assert channel["store"] == "personal" and "unplaced" not in channel, channel

    done = analyze(repo, tmp_path, run_id, "read=listening_history.txt", env=env)

    assert done.returncode == 0, done.stderr
    analysis = record_of(run_dir)["analysis"]
    assert analysis["inputs"]["listening_history"] == {"sha256": sha(b"song a\n"), "local": False}
    assert analysis["outputs"] == [
        entry("counts.txt", b"rows=1\nlistening_history.txt=7\n", local=True)
    ]
    assert sorted(p.name for p in (run_dir / "analysis").iterdir()) == ["an.py"]
    checked = exp(repo, "check", run_id, "--reproduce", env=env)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert findings(checked) == []


def test_the_stored_script_is_the_copy_that_ran_not_the_file_edited_since(tmp_path):
    # The script may run for an hour; an edit to its file meanwhile is not what made the outputs.
    repo, run_dir, run_id = run(tmp_path)
    original = script(tmp_path)

    done = analyze(repo, tmp_path, run_id, f"edit-self={original}")

    assert done.returncode == 0, done.stderr
    assert original.read_bytes() != ANALYSIS.encode("utf-8"), (
        "the script edited its file while it ran"
    )
    assert (run_dir / "analysis" / "an.py").read_bytes() == ANALYSIS.encode("utf-8")
    assert record_of(run_dir)["analysis"]["script"]["sha256"] == sha(ANALYSIS.encode("utf-8"))


def test_a_record_change_made_while_the_script_runs_is_kept(tmp_path):
    # Another command (`exp extend`, `exp_judge judge`) writing the record meanwhile is not erased.
    repo, run_dir, run_id = run(tmp_path)
    patch = json.dumps({"extension": {"reason": "written while the script ran"}})

    done = analyze(
        repo, tmp_path, run_id, f"patch-record={run_dir / 'record.json'}", f"patch={patch}"
    )

    assert done.returncode == 0, done.stderr
    record = record_of(run_dir)
    assert record["extension"] == {"reason": "written while the script ran"}
    assert record["analysis"]["outputs"] == [entry("counts.txt", ONE_ROW)]


def test_a_verdict_given_while_the_script_runs_refuses_the_analysis(tmp_path):
    # The stored analysis is the one the verdict was drawn from: one stored after it would not be.
    repo, run_dir, run_id = run(tmp_path)
    patch = json.dumps({"verdict": {"value": "rejected", "at": "2026-12-21T00:00:00+00:00"}})

    done = analyze(
        repo, tmp_path, run_id, f"patch-record={run_dir / 'record.json'}", f"patch={patch}"
    )

    assert done.returncode == 2, done.stdout + done.stderr
    assert 'already has the verdict "rejected"' in done.stderr
    assert not (run_dir / "analysis").exists()
    record = record_of(run_dir)
    assert record["verdict"]["value"] == "rejected"
    assert "analysis" not in record


def test_a_channel_kept_at_unplaced_analysis_is_never_deleted(tmp_path):
    # A binary channel named `analysis` is kept out of git as the file unplaced/analysis, its only
    # copy, at the path the analysis's local folder takes: the analysis is refused, the file stays.
    repo, run_dir, run_id = run(tmp_path, harness2=("binary-analysis",))
    kept = run_dir / "unplaced" / "analysis"
    assert record_of(run_dir)["end"]["channels"]["analysis"]["path"] == "unplaced/analysis"
    assert kept.read_bytes() == b"\x00\xff" * 8

    done = analyze(repo, tmp_path, run_id)

    assert kept.is_file() and kept.read_bytes() == b"\x00\xff" * 8, (
        "the channel's only copy was deleted"
    )
    assert done.returncode == 2, done.stdout + done.stderr
    assert "unplaced/analysis is not an analysis folder" in done.stderr
    assert not (run_dir / "analysis").exists()
    assert "analysis" not in record_of(run_dir)
    assert findings(exp(repo, "check", run_id)) == []


def test_a_reanalysis_failing_after_its_files_are_placed_leaves_the_stored_one_whole(tmp_path):
    # The record's save fails after the new files are in place: the analysis the record names
    # stays as it was, and nothing of the new one is left behind.
    repo, run_dir, run_id = run(tmp_path)
    assert analyze(repo, tmp_path, run_id).returncode == 0
    first = record_of(run_dir)["analysis"]
    before = sorted(p.name for p in run_dir.iterdir())
    more = tmp_path / "more.txt"
    more.write_text("more\n", encoding="utf-8")
    (run_dir / "record.json.tmp").mkdir()  # rec.write_json cannot write the record

    done = analyze(repo, tmp_path, run_id, f"extra={more}", "figure", figures=("plot.png",))

    assert done.returncode == 1, done.stdout + done.stderr
    assert "record.json.tmp" in done.stderr
    assert sorted(p.name for p in (run_dir / "analysis").iterdir()) == ["an.py", "counts.txt"]
    assert (run_dir / "analysis" / "counts.txt").read_bytes() == ONE_ROW
    assert not (run_dir / "unplaced" / "analysis").exists()
    assert record_of(run_dir)["analysis"] == first
    left = sorted(
        p.name for p in run_dir.iterdir() if p.name not in ("unplaced", "record.json.tmp")
    )
    assert left == before
    unplaced = run_dir / "unplaced"
    assert not unplaced.exists() or [p.name for p in unplaced.iterdir()] == [".gitignore"]
    (run_dir / "record.json.tmp").rmdir()
    checked = exp(repo, "check", run_id)
    assert checked.returncode == 0, checked.stdout + checked.stderr
    assert findings(checked) == []


def test_a_file_no_flag_names_is_not_stored_and_is_named(tmp_path):
    repo, run_dir, run_id = run(tmp_path)

    done = analyze(repo, tmp_path, run_id, "stray")

    assert done.returncode == 0, done.stderr
    assert (
        "exp analyze: not stored, no --output or --figure names them: notes.txt"
        in done.stderr.splitlines()
    )
    assert [p.name for p in run_dir.rglob("notes.txt")] == []


def test_with_the_summary_out_of_git_nothing_is_scanned(tmp_path):
    files = {".gitignore": "experiments/runs/\nexperiments/index/\n"}
    repo, run_dir, run_id = run(tmp_path, settings=NOT_IN_GIT, files=files)
    log = tmp_path / "scans.log"

    done = analyze(repo, tmp_path, run_id, f"token={TOKEN}", env={"FAKE_GITLEAKS_LOG": str(log)})

    assert done.returncode == 0, done.stderr
    assert not log.exists()
    assert record_of(run_dir)["analysis"]["outputs"] == [
        entry("counts.txt", f"rows=1\n{TOKEN}\n".encode())
    ]


def test_a_script_printing_far_more_than_a_pipe_holds_finishes(tmp_path):
    repo, run_dir, run_id = run(tmp_path)

    done = analyze(repo, tmp_path, run_id, "loud")

    assert done.returncode == 0, done.stderr
    assert record_of(run_dir)["analysis"]["outputs"] == [entry("counts.txt", b"rows=1\n")]


# --- `exp check` reports an analysis that no longer reproduces ----------------------------


def test_an_output_that_no_longer_reproduces_is_reported_only_by_reproduce(tmp_path):
    repo, run_dir, run_id = run(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text("first\n", encoding="utf-8")
    assert analyze(repo, tmp_path, run_id, f"extra={outside}").returncode == 0
    outside.write_text("second\n", encoding="utf-8")

    plain = exp(repo, "check", run_id)
    again = exp(repo, "check", run_id, "--reproduce")

    assert plain.returncode == 0, plain.stdout
    assert findings(plain) == []
    assert again.returncode == 1, again.stdout + again.stderr
    stored, remade = sha(b"rows=1\nfirst\n")[:12], sha(b"rows=1\nsecond\n")[:12]
    assert findings(again) == [
        f"{run_id}: analysis-not-reproducing: output counts.txt: stored {stored}, re-made {remade}"
    ]


def test_a_figure_the_rerun_does_not_make_is_reported(tmp_path):
    repo, run_dir, run_id = run(tmp_path)
    switch = tmp_path / "draw"
    switch.write_text("", encoding="utf-8")
    assert (
        analyze(
            repo, tmp_path, run_id, "figure", f"figure-if={switch}", figures=("plot.png",)
        ).returncode
        == 0
    )
    switch.unlink()

    done = exp(repo, "check", run_id, "--reproduce")

    assert done.returncode == 1, done.stdout + done.stderr
    assert findings(done) == [
        f"{run_id}: analysis-not-reproducing: figure plot.png was not re-made"
    ]


def test_a_changed_stored_output_is_reported_by_a_plain_check(tmp_path):
    repo, run_dir, run_id = run(tmp_path)
    assert analyze(repo, tmp_path, run_id).returncode == 0
    (run_dir / "analysis" / "counts.txt").write_bytes(NINE)

    done = exp(repo, "check")

    assert done.returncode == 1, done.stdout
    assert findings(done) == [
        f"{run_id}: analysis-changed: analysis/counts.txt: recorded {sha(ONE_ROW)[:12]}, found {sha(NINE)[:12]}"
    ]


def test_a_changed_channel_makes_the_analysis_unrunnable(tmp_path):
    repo, run_dir, run_id = run(tmp_path)
    assert analyze(repo, tmp_path, run_id).returncode == 0
    (run_dir / "channels" / "events.csv").write_bytes(EVENTS_CHANGED)

    done = exp(repo, "check", run_id, "--reproduce")

    assert done.returncode == 1, done.stdout + done.stderr
    assert findings(done) == [
        f"{run_id}: analysis-unrunnable: channel events: hash-mismatch: channels/events.csv: "
        f"recorded {sha(EVENTS)[:12]}, found {sha(EVENTS_CHANGED)[:12]}"
    ]


def test_a_local_input_on_another_host_makes_the_analysis_unrunnable(tmp_path):
    repo, run_dir, run_id = run(tmp_path, harness2=("binary",))
    assert analyze(repo, tmp_path, run_id, "read=data.bin").returncode == 0
    record = record_of(run_dir)
    record["end"]["channels"]["data"]["unplaced"]["host"] = "elsewhere"
    save(run_dir / "record.json", record)

    done = exp(repo, "check", run_id, "--reproduce")

    assert done.returncode == 1, done.stdout + done.stderr
    assert findings(done) == [
        f"{run_id}: analysis-unrunnable: channel data is kept on elsewhere, not on {socket.gethostname()}"
    ]


def test_a_local_analysis_file_is_checked_only_on_its_host(tmp_path):
    repo, run_dir, run_id = run(tmp_path)
    assert (
        analyze(repo, tmp_path, run_id, "binary", outputs=("counts.txt", "table.bin")).returncode
        == 0
    )
    (run_dir / "unplaced" / "analysis" / "table.bin").unlink()

    here = exp(repo, "check", run_id)
    record = record_of(run_dir)
    record["analysis"]["environment"]["host"] = "elsewhere"
    save(run_dir / "record.json", record)
    away = exp(repo, "check", run_id)

    assert findings(here) == [f"{run_id}: analysis-changed: unplaced/analysis/table.bin is gone"]
    assert away.returncode == 0, away.stdout
    assert findings(away) == []


def test_inputs_other_than_the_ones_the_analysis_read_make_it_unrunnable(tmp_path):
    repo, run_dir, run_id = run(tmp_path)
    assert analyze(repo, tmp_path, run_id).returncode == 0
    record = record_of(run_dir)
    record["analysis"]["inputs"]["events"]["sha256"] = sha(EVENTS_CHANGED)
    save(run_dir / "record.json", record)

    done = exp(repo, "check", run_id, "--reproduce")

    assert done.returncode == 1, done.stdout + done.stderr
    assert findings(done) == [
        f"{run_id}: analysis-unrunnable: the stored channels are not the ones the analysis read: channel "
        f"events: read at {sha(EVENTS_CHANGED)[:12]}, stored now at {sha(EVENTS)[:12]}"
    ]


def test_a_channel_added_or_dropped_since_the_analysis_is_named(tmp_path):
    repo, run_dir, run_id = run(tmp_path)
    assert analyze(repo, tmp_path, run_id).returncode == 0
    record = record_of(run_dir)
    record["analysis"]["inputs"]["gone"] = record["analysis"]["inputs"].pop("stdout")
    save(run_dir / "record.json", record)

    done = exp(repo, "check", run_id, "--reproduce")

    assert done.returncode == 1, done.stdout + done.stderr
    assert findings(done) == [
        f"{run_id}: analysis-unrunnable: the stored channels are not the ones the analysis read: channel "
        "gone: read by the analysis, no longer stored; channel stdout: stored, not read by the analysis"
    ]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda a: "analyzed", "not a JSON object (str)"),
        (
            lambda a: {**a, "script": {**a["script"], "path": "analysis/.."}},
            "script is not {path under analysis/, sha256}",
        ),
        (
            lambda a: {**a, "outputs": [{**a["outputs"][0], "path": "channels/counts.txt"}]},
            "an entry of outputs is not {name, path, bytes, sha256, local}",
        ),
    ],
    ids=["not-an-object", "script-outside", "output-outside"],
)
def test_a_malformed_analysis_is_unreadable_and_never_run(tmp_path, change, why):
    repo, run_dir, run_id = run(tmp_path)
    sentinel = tmp_path / "executed"
    assert analyze(repo, tmp_path, run_id, f"sentinel={sentinel}").returncode == 0
    sentinel.unlink()
    record = record_of(run_dir)
    record["analysis"] = change(record["analysis"])
    save(run_dir / "record.json", record)

    done = exp(repo, "check", run_id, "--reproduce")

    assert done.returncode == 1, done.stdout + done.stderr
    assert findings(done) == [f"{run_id}: unreadable: record analysis: {why}"]
    assert not sentinel.exists()


def test_reproduce_needs_a_run_id(tmp_path):
    repo, run_dir, run_id = run(tmp_path)
    assert analyze(repo, tmp_path, run_id).returncode == 0

    done = exp(repo, "check", "--reproduce")

    assert done.returncode == 2, done.stdout + done.stderr
    assert "--reproduce runs stored analysis scripts: name the runs" in done.stderr


def test_only_reproduce_executes_the_stored_script(tmp_path, monkeypatch):
    repo, run_dir, run_id = run(tmp_path)
    sentinel = tmp_path / "executed"
    assert analyze(repo, tmp_path, run_id, f"sentinel={sentinel}").returncode == 0
    sentinel.unlink()
    exp_advisory, *_ = in_process(monkeypatch)

    plain = exp(repo, "check", run_id)
    assert plain.returncode == 0, plain.stdout
    assert not sentinel.exists(), "a plain exp check ran the stored script"
    report = exp_advisory.report(repo)
    assert (report.could_not_run, report.findings, report.runs) == (None, [], 1)
    assert not sentinel.exists(), "the hook's report() ran the stored script"
    again = exp(repo, "check", run_id, "--reproduce")
    assert again.returncode == 0, again.stdout + again.stderr
    assert sentinel.read_text(encoding="utf-8") == "ran"


def test_ctrl_c_while_the_script_runs_stops_it(tmp_path, monkeypatch):
    # On POSIX the script has its own process group, so the terminal's SIGINT never reaches it:
    # left alone it would run on past the limit, into a temp folder that is being removed.
    _, exp_analysis, _, _ = in_process(monkeypatch)
    import exp_limits

    started, late = tmp_path / "started", tmp_path / "late"
    slow = tmp_path / "slow.py"
    slow.write_text(
        "import pathlib, sys, time\n"
        "pathlib.Path(sys.argv[1]).write_text('', encoding='utf-8')\n"
        "time.sleep(4)\n"
        "pathlib.Path(sys.argv[2]).write_text('', encoding='utf-8')\n",
        encoding="utf-8",
    )

    def interrupted(child, seconds):
        deadline = time.monotonic() + 60
        while not started.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        raise KeyboardInterrupt

    monkeypatch.setattr(exp_limits, "wait", interrupted)
    work = tmp_path / "work"
    work.mkdir()

    with pytest.raises(KeyboardInterrupt):
        exp_analysis.execute(slow, [str(started), str(late)], {}, work, "run-1")

    assert started.exists()
    time.sleep(6)
    assert not late.exists(), "the script ran on after Ctrl-C"


def test_a_rerun_past_the_time_limit_makes_the_analysis_unrunnable(tmp_path, monkeypatch):
    repo, run_dir, run_id = run(tmp_path)
    slow = tmp_path / "slow"
    assert analyze(repo, tmp_path, run_id, f"sleep-if={slow}").returncode == 0
    slow.write_text("", encoding="utf-8")
    _, exp_analysis, exp_check, exp_record = in_process(monkeypatch)
    monkeypatch.setattr(exp_analysis, "TIMEOUT", 3)

    found, checked = exp_check.check(exp_record.load_settings(repo), [run_id], reproduce=True)

    assert checked == 1
    assert [(f.case, f.detail) for f in found] == [
        ("analysis-unrunnable", "the script was killed at the 3s limit")
    ]


def test_the_checker_lists_every_analysis_case(monkeypatch):
    # The advisory hook levels the cases exp_check lists; an analysis case missing there is unlisted.
    _, exp_analysis, exp_check, _ = in_process(monkeypatch)

    assert [case for case in exp_check.CASES if case.startswith("analysis-")] == [
        "analysis-missing",
        "analysis-changed",
        "analysis-not-reproducing",
        "analysis-unrunnable",
    ]
    assert set(exp_analysis.CASES) <= set(exp_check.CASES)


# --- which runs owe an analysis -------------------------------------------------------------

MISSING = (
    "analysis-missing: a run that started confirmatory owes a stored analysis: "
    "`exp analyze` it before the verdict, or `exp verdict --no-analysis REASON`"
)


@pytest.mark.parametrize("cls", ["smoke", "exploratory"])
def test_a_run_whose_class_needs_no_analysis_is_valid_without_one(tmp_path, cls):
    repo, run_dir, run_id = run(tmp_path, cls)

    done = exp(repo, "check")

    assert done.returncode == 0, done.stdout
    assert findings(done) == []


def test_a_confirmatory_run_with_no_analysis_is_reported(tmp_path):
    repo, run_dir, run_id = run(tmp_path, "confirmatory")
    assert record_of(run_dir)["start"]["analysis_required"] is True

    done = exp(repo, "check")

    assert done.returncode == 1, done.stdout
    assert findings(done) == [f"{run_id}: {MISSING}"]


def test_a_record_written_before_the_requirement_owes_no_analysis(tmp_path):
    repo, run_dir, run_id = run(tmp_path, "confirmatory")
    record = record_of(run_dir)
    del record["start"]["analysis_required"]
    save(run_dir / "record.json", record)

    done = exp(repo, "check")

    assert done.returncode == 0, done.stdout
    assert findings(done) == []


def test_a_confirmatory_run_demoted_to_exploratory_still_owes_its_analysis(tmp_path):
    repo, run_dir, run_id = run(tmp_path, "confirmatory")
    assert exp(repo, "exploratory", run_id, "--reason", "peeked").returncode == 0

    done = exp(repo, "check")

    assert findings(done) == [f"{run_id}: {MISSING}"]


def test_an_aborted_run_owes_no_analysis(tmp_path):
    repo, run_dir, run_id = run(tmp_path, "confirmatory")
    record = record_of(run_dir)
    record["status"] = "aborted"
    save(run_dir / "record.json", record)

    done = exp(repo, "check")

    assert done.returncode == 0, done.stdout
    assert findings(done) == []


def test_a_run_closed_by_a_timeout_owes_no_analysis(tmp_path):
    repo, run_dir, run_id = run(tmp_path, "confirmatory")
    record = record_of(run_dir)
    record["start"]["timebox"]["due"] = "2020-01-01T00:00:00+00:00"
    save(run_dir / "record.json", record)
    assert exp(repo, "timeout", run_id, "--reason", "abandoned").returncode == 0

    done = exp(repo, "check")

    assert done.returncode == 0, done.stdout
    assert findings(done) == []


def test_verdict_on_a_run_owing_its_analysis_needs_a_reason(tmp_path):
    repo, run_dir, run_id = run(tmp_path, "confirmatory")

    refused = exp(repo, "verdict", run_id, "rejected")

    assert refused.returncode == 3, refused.stdout + refused.stderr
    assert f"exp verdict: refused: run {run_id} owes a stored analysis" in refused.stderr
    assert record_of(run_dir)["verdict"] is None

    done = exp(
        repo, "verdict", run_id, "rejected", "--no-analysis", "the channels were read by hand"
    )

    assert done.returncode == 0, done.stderr
    assert record_of(run_dir)["verdict"]["no_analysis"] == "the channels were read by hand"
    checked = exp(repo, "check")
    assert checked.returncode == 0, checked.stdout
    assert findings(checked) == []


def test_verdict_on_a_timed_out_run_in_flight_points_to_no_analysis(tmp_path):
    # Such a run cannot be analyzed, so `exp analyze` is no way out of the refusal.
    repo, run_dir, run_id = run(tmp_path, "confirmatory")
    record = record_of(run_dir)
    record["status"] = "in-flight"
    record["start"]["timebox"]["due"] = "2020-01-01T00:00:00+00:00"
    save(run_dir / "record.json", record)
    assert exp(repo, "timeout", run_id, "--reason", "abandoned").returncode == 0
    assert analyze(repo, tmp_path, run_id).returncode == 2, "an in-flight run cannot be analyzed"

    refused = exp(repo, "verdict", run_id, "rejected")

    assert refused.returncode == 3, refused.stdout + refused.stderr
    assert refused.stderr.strip() == (
        f"exp verdict: refused: run {run_id} owes a stored analysis (it started confirmatory), and it is "
        "still in flight, so it cannot be analyzed: give --no-analysis REASON"
    )
    done = exp(repo, "verdict", run_id, "rejected", "--no-analysis", "the run never ended")
    assert done.returncode == 0, done.stderr


def test_verdict_on_an_aborted_run_points_to_no_analysis_and_makes_it_complete(tmp_path):
    # `exp analyze` refuses an aborted run, so the refusal names --no-analysis; the verdict it then
    # takes makes the run complete for `exp lookup` (is_aborted), and no check finding follows.
    repo, run_dir, run_id = run(tmp_path, "confirmatory")
    record = record_of(run_dir)
    record["status"] = "aborted"
    save(run_dir / "record.json", record)
    before = exp(repo, "lookup", "q-key")
    assert before.stdout.splitlines()[-1] == "exp lookup: q-key: 0 runs, 0 problems, 1 aborted"

    refused = exp(repo, "verdict", run_id, "rejected")

    assert refused.returncode == 3, refused.stdout + refused.stderr
    assert refused.stderr.strip() == (
        f"exp verdict: refused: run {run_id} owes a stored analysis (it started confirmatory), and it was "
        "aborted: its channels are no complete result, so it cannot be analyzed: give --no-analysis REASON"
    )
    done = exp(repo, "verdict", run_id, "rejected", "--no-analysis", "killed at the limit")
    assert done.returncode == 0, done.stderr
    after = exp(repo, "lookup", "q-key")
    assert "aborted (no complete result):" not in after.stdout
    assert after.stdout.splitlines()[-1] == "exp lookup: q-key: 1 run, 0 problems"
    checked = exp(repo, "check")
    assert findings(checked) == []


def test_verdict_after_the_analysis_needs_no_reason(tmp_path):
    repo, run_dir, run_id = run(tmp_path, "confirmatory")
    assert analyze(repo, tmp_path, run_id).returncode == 0

    done = exp(repo, "verdict", run_id, "confirmed")

    assert done.returncode == 0, done.stderr
    checked = exp(repo, "check")
    assert checked.returncode == 0, checked.stdout
    assert findings(checked) == []
