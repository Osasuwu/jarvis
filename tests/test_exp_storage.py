"""Per-repo storage routing and the retention budget of `exp run`.

Placement per repo (D5), a store checked at write and again at lookup (D6), a size budget per class
(D18). Each test runs the real CLI in a throwaway git repo (`exp_repo.py`), most of them with the
example settings `placement/parser-bench.toml.example`; every store is a folder under `tmp_path`.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from exp_repo import EXP_DIR, SETTINGS, exp, fake_gitleaks, git, make_repo, only_run, run_args

EXAMPLE = (EXP_DIR / "placement" / "parser-bench.toml.example").read_text(encoding="utf-8")
# A repo that keeps the record, the index and the raw data of its runs in a local, git-ignored folder.
LOCAL_ONLY = (
    SETTINGS.replace('"experiments/', '"data/experiments/')
    + "\n[storage]\nsummary_in_git = false\n"
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def events(rows: int) -> bytes:
    """What the harness's "big" mode writes, worked out here rather than read back."""
    return ("t,value\n" + "".join(f"{i},{i % 7}\n" for i in range(rows))).encode("utf-8")


def make_store(path: Path, store_id: str) -> Path:
    """A store as set up once by hand: its folder and the marker naming it."""
    path.mkdir(parents=True)
    (path / ".exp-store").write_text(store_id + "\n", encoding="utf-8")
    return path


def archive(tmp_path: Path) -> tuple[dict[str, str], Path]:
    """The env pointing `${EXP_ARCHIVE}` at a temp folder, and the example's store inside it."""
    root = tmp_path / "archive"
    store = make_store(root / "parser-bench", "parser-bench-archive")
    return {"EXP_ARCHIVE": str(root)}, store


HEAVY_ROWS = 200_000  # 1.7 MB of events: over the example's 1 MiB heavy_bytes, under every budget


def test_a_heavy_channel_lands_in_the_store_under_its_run_id(tmp_path):
    repo = make_repo(tmp_path, EXAMPLE)
    env, store = archive(tmp_path)

    done = exp(repo, *run_args(harness=("big", str(HEAVY_ROWS))), env=env)

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    run_id = run_dir.name
    expected = events(HEAVY_ROWS)
    assert len(expected) > 1_048_576
    stored = store / run_id / "channels" / "events.csv"
    assert stored.read_bytes() == expected
    assert not (run_dir / "channels" / "events.csv").exists(), (
        "a routed channel leaves no copy in git"
    )
    assert record["end"]["channels"]["events"] == {
        "store": "archive",
        "address": f"{run_id}/channels/events.csv",
        "bytes": len(expected),
        "sha256": sha(expected),
        "backup": True,
    }
    # The summary stays in the run folder, in git.
    assert record["end"]["channels"]["stdout"]["path"] == "channels/stdout.txt"
    assert (run_dir / "channels" / "stdout.txt").is_file()
    assert exp(repo, "check", env=env).returncode == 0


def test_with_heavy_bytes_0_a_light_channel_goes_to_the_store_too_and_no_backup_is_recorded(
    tmp_path,
):
    settings = EXAMPLE
    for old, new in (
        ("heavy_bytes = 1_048_576\n", "heavy_bytes = 0\n"),
        ("backup = true\n", "backup = false\n"),
        ("[storage.route]\n", '[storage.route]\nstdout = "run-folder"\nstderr = "run-folder"\n'),
    ):
        assert settings.count(old) == 1, old
        settings = settings.replace(old, new)
    repo = make_repo(tmp_path, settings)
    env, store = archive(tmp_path)

    done = exp(repo, *run_args(harness=("big", "1")), env=env)  # one row

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    run_id = run_dir.name
    raw = b"t,value\n0,0\n"
    assert (store / run_id / "channels" / "events.csv").read_bytes() == raw
    assert record["end"]["channels"]["events"] == {
        "store": "archive",
        "address": f"{run_id}/channels/events.csv",
        "bytes": len(raw),
        "sha256": sha(raw),
        "backup": False,
    }
    # The summary channels stay in git.
    assert record["end"]["channels"]["stdout"]["path"] == "channels/stdout.txt"


def test_with_the_summary_out_of_git_everything_stays_in_the_ignored_folder(tmp_path):
    repo = make_repo(
        tmp_path, LOCAL_ONLY, files={".gitignore": "data/\n"}
    )  # committed with the repo

    done = exp(repo, *run_args())

    assert done.returncode == 0, done.stderr
    runs = sorted((repo / "data" / "experiments" / "runs").iterdir())
    assert len(runs) == 1
    assert (runs[0] / "channels" / "events.csv").is_file()
    assert (repo / "data" / "experiments" / "index" / f"{runs[0].name}.json").is_file()
    assert (
        not (repo / "experiments" / "runs").exists()
        and not (repo / "experiments" / "index").exists()
    )
    assert git(repo, "status", "--porcelain", "-uall") == "", "nothing of the run is visible to git"


def test_with_the_summary_out_of_git_a_folder_that_is_not_git_ignored_refuses_the_run(tmp_path):
    repo = make_repo(tmp_path, LOCAL_ONLY)

    done = exp(repo, *run_args())

    assert done.returncode == 2
    assert "data/experiments/runs is not git-ignored: nothing written" in done.stderr
    assert not (repo / "data").exists()
    assert "harness ran" not in done.stdout, "the command does not start"


# Each a setting the user believes is on, misspelt: without the stop the run goes on with the default.
@pytest.mark.parametrize(
    "old, new, message",
    [
        (
            "[manifest]\n",
            'index = "x"\n[manifest]\n',
            ": unknown key 'index' (keys: runs_dir, index_dir, manifest, storage, redaction, limits, closure)",
        ),
        (
            "[manifest]\n",
            "[manifest]\nchanels = []\n",
            " [manifest]: unknown key 'chanels' (keys: context, channels)",
        ),
        (
            "summary_in_git",
            "summary_in_gti",
            " [storage]: unknown key 'summary_in_gti' (keys: stores, raw_store, "
            "heavy_bytes, route, budget, downsample, summary_in_git)",
        ),
        (
            "[storage]\n",
            '[storage.stores.a]\nroot = "r"\nid = "i"\nbackups = false\n[storage]\n',
            " [storage.stores.a]: unknown key 'backups' (keys: root, id, backup)",
        ),
        (
            "[storage]\n",
            "[limits]\ndaily_second = 60\n[storage]\n",
            " [limits]: unknown key 'daily_second' "
            "(keys: wall_clock_seconds, daily_seconds, per_key_seconds, approvals_dir)",
        ),
        (
            "[storage]\n",
            "[closure]\ntimebox_day = 3\n[storage]\n",
            " [closure]: unknown key 'timebox_day' (keys: timebox_days)",
        ),
        (
            "[storage]\n",
            '[redaction]\npersonal_stores = "a"\n[storage]\n',
            " [redaction]: unknown key 'personal_stores' (keys: personal_store, personal, allow)",
        ),
    ],
    ids=["top", "manifest", "storage", "store", "limits", "closure", "redaction"],
)
def test_a_key_no_loader_reads_stops_the_run_and_is_named(tmp_path, old, new, message):
    repo = make_repo(tmp_path, LOCAL_ONLY.replace(old, new), {".gitignore": "data/\n"})

    done = exp(repo, *run_args())

    assert (done.returncode, done.stderr.strip()) == (2, f"exp run: experiments/exp.toml{message}")
    assert not (repo / "data").exists() and "harness ran" not in done.stdout


def unmounted(tmp_path: Path, how: str) -> dict[str, str]:
    """The example's store in one of the ways it can be absent on a device."""
    root = tmp_path / "archive"
    if how == "variable unset":
        return {}
    folder = root / "parser-bench"
    if how == "folder missing":
        root.mkdir()
    elif how == "empty mount point":
        folder.mkdir(parents=True)
    elif how == "another store's marker":
        make_store(folder, "service-archive")
    return {"EXP_ARCHIVE": str(root)}


@pytest.mark.parametrize(
    "how, reason",
    [
        ("variable unset", "${EXP_ARCHIVE} is not set on this device"),
        ("folder missing", "does not exist (not mounted?)"),
        ("empty mount point", "has no .exp-store marker"),
        ("another store's marker", "names store 'service-archive', not 'parser-bench-archive'"),
    ],
)
def test_an_unavailable_store_is_not_written_and_the_wrapper_says_so(tmp_path, how, reason):
    repo = make_repo(tmp_path, EXAMPLE)
    env = unmounted(tmp_path, how)
    before = sorted(p for p in tmp_path.rglob("*") if "archive" in p.parts)

    done = exp(repo, *run_args(harness=("big", str(HEAVY_ROWS))), env=env)

    assert done.returncode == 0, "the run itself is not blocked (D4)"
    assert "store archive is unavailable: " in done.stderr and reason in done.stderr  # at start
    assert (
        how == "variable unset" or f"(here: {tmp_path / 'archive' / 'parser-bench'})" in done.stderr
    )
    assert "channel events.csv was not written to store archive: " in done.stderr  # at write
    assert sorted(p for p in tmp_path.rglob("*") if "archive" in p.parts) == before, (
        "nothing written to the store"
    )
    run_dir, record, _, _ = only_run(repo)
    kept = run_dir / "unplaced" / "events.csv"
    assert kept.read_bytes() == events(HEAVY_ROWS)
    entry = record["end"]["channels"]["events"]
    assert entry["path"] == "unplaced/events.csv"
    assert entry["unplaced"]["store"] == "archive" and reason in entry["unplaced"]["reason"]
    assert tmp_path.name not in entry["unplaced"]["reason"], (
        "the record is in git: no device path, so no user name"
    )
    assert entry["sha256"] == sha(events(HEAVY_ROWS))
    visible = git(repo, "status", "--porcelain", "-uall")
    assert "channels/stdout.txt" in visible, "git sees the run folder"
    assert "unplaced" not in visible, "but not the unplaced raw data"


def test_a_manifest_channel_routed_to_a_store_is_not_missing_for_the_checker(tmp_path):
    settings = EXAMPLE.replace("[storage.route]\n", '[storage.route]\nstdout = "archive"\n')
    assert settings != EXAMPLE
    repo = make_repo(tmp_path, settings)
    env, store = archive(tmp_path)

    assert exp(repo, *run_args(), env=env).returncode == 0
    run_dir, record, _, _ = only_run(repo)
    assert record["end"]["channels"]["stdout"]["store"] == "archive"
    assert not (run_dir / "channels" / "stdout.txt").exists()

    checked = exp(repo, "check", env=env)
    assert checked.returncode == 0, checked.stdout
    assert checked.stdout.splitlines()[-1] == "exp check: 1 run checked, 0 findings"


def heavy_run(tmp_path: Path) -> tuple[Path, dict[str, str], Path, str]:
    """A finished run whose events channel is in the temp store."""
    repo = make_repo(tmp_path, EXAMPLE)
    env, store = archive(tmp_path)
    assert exp(repo, *run_args(harness=("big", str(HEAVY_ROWS))), env=env).returncode == 0
    run_dir, _, _, _ = only_run(repo)
    return repo, env, store, run_dir.name


def test_lookup_of_an_intact_prior_run_reports_no_problem(tmp_path):
    repo, env, _, run_id = heavy_run(tmp_path)

    done = exp(repo, "lookup", "q-key", env=env)

    assert done.returncode == 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert lines[0].startswith(f"{run_id} exploratory finished verdict=none started=")
    assert lines[-1] == "exp lookup: q-key: 1 run, 0 problems"
    assert (
        exp(repo, "lookup", "other-key", env=env).stdout.splitlines()[-1]
        == "exp lookup: other-key: 0 runs, 0 problems"
    )


def corrupt_stored(repo, env, store, run_id):
    path = store / run_id / "channels" / "events.csv"
    path.write_bytes(path.read_bytes() + b"9,9\n")
    found = sha(events(HEAVY_ROWS) + b"9,9\n")[:12]
    return (
        env,
        f"  events: hash-mismatch: archive:{run_id}/channels/events.csv: recorded {sha(events(HEAVY_ROWS))[:12]}, found {found}",
    )


def delete_stored(repo, env, store, run_id):
    (store / run_id / "channels" / "events.csv").unlink()
    return env, f"  events: unreachable: archive:{run_id}/channels/events.csv is missing"


def unmount_store(repo, env, store, run_id):
    (store / ".exp-store").unlink()
    return (
        env,
        "  events: unreachable: store archive: ${EXP_ARCHIVE}/parser-bench has no .exp-store marker (not mounted, not synced, or not this store)",
    )


def unset_store(repo, env, store, run_id):
    return {}, "  events: unreachable: store archive: ${EXP_ARCHIVE} is not set on this device"


def edit_run_folder_channel(repo, env, store, run_id):
    path = repo / "experiments" / "runs" / run_id / "channels" / "stdout.txt"
    recorded = sha(path.read_bytes())[:12]
    rewritten = b"rewritten\n"
    path.write_bytes(rewritten)
    return (
        env,
        f"  stdout: hash-mismatch: channels/stdout.txt: recorded {recorded}, found {sha(rewritten)[:12]}",
    )


@pytest.mark.parametrize(
    "breaker",
    [corrupt_stored, delete_stored, unmount_store, unset_store, edit_run_folder_channel],
    ids=lambda f: f.__name__,
)
def test_lookup_reports_a_prior_run_whose_raw_data_changed_or_is_unreachable(tmp_path, breaker):
    repo, env, store, run_id = heavy_run(tmp_path)
    env, problem = breaker(repo, env, store, run_id)

    done = exp(repo, "lookup", "q-key", env=env)

    assert done.returncode == 1, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert lines[0].startswith(f"{run_id} exploratory finished ")
    assert lines[1:-1] == [problem]
    assert lines[-1] == "exp lookup: q-key: 1 run, 1 problem"


def test_lookup_reports_a_channel_that_never_reached_its_store(tmp_path):
    repo = make_repo(tmp_path, EXAMPLE)
    assert (
        exp(repo, *run_args(harness=("big", str(HEAVY_ROWS)))).returncode == 0
    )  # ${EXP_ARCHIVE} unset
    run_dir, _, _, _ = only_run(repo)

    done = exp(repo, "lookup", "q-key")

    assert done.returncode == 1, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    assert lines[1:-1] == ["  events: unplaced: unplaced/events.csv: never reached store archive"]
    assert lines[-1] == "exp lookup: q-key: 1 run, 1 problem"


def test_a_light_channel_stays_in_the_run_folder(tmp_path):
    repo = make_repo(tmp_path, EXAMPLE)
    env, store = archive(tmp_path)

    done = exp(repo, *run_args(), env=env)

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert record["end"]["channels"]["events"]["path"] == "channels/events.csv"
    assert (run_dir / "channels" / "events.csv").is_file()
    assert not (store / run_dir.name).exists()


SMALL_BUDGET = 100_000


def budgeted(limit: int, method: str | None) -> str:
    """The example settings with a small exploratory budget and, if given, a method for events."""
    settings = EXAMPLE.replace("exploratory = 104_857_600\n", f"exploratory = {limit}\n")
    if method:
        settings = settings.replace(
            "[storage.downsample]\n", f'[storage.downsample]\nevents = "{method}"\n'
        )
    assert settings.count(f"exploratory = {limit}\n") == 1 and (
        method is None or f'events = "{method}"' in settings
    )
    return settings


def every_kth(data: bytes, k: int) -> bytes:
    header, *rows = data.splitlines(keepends=True)
    return header + b"".join(rows[::k])


def test_a_channel_over_its_class_budget_is_downsampled_and_the_record_says_how(tmp_path):
    repo = make_repo(tmp_path, budgeted(SMALL_BUDGET, "lines"))
    env, store = archive(tmp_path)
    original = events(HEAVY_ROWS)
    k = next(k for k in range(2, HEAVY_ROWS) if len(every_kth(original, k)) <= SMALL_BUDGET)
    expected = every_kth(original, k)

    done = exp(repo, *run_args(harness=("big", str(HEAVY_ROWS))), env=env)

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    entry = record["end"]["channels"]["events"]
    assert entry["budget"] == {
        "class": "exploratory",
        "limit": SMALL_BUDGET,
        "action": "downsampled",
        "method": "lines",
        "every": k,
        "original_bytes": len(original),
        "original_sha256": sha(original),
    }
    # Down-sampled under 1 MiB, it is light now: it stays in the run folder.
    assert (run_dir / "channels" / "events.csv").read_bytes() == expected
    assert entry["path"] == "channels/events.csv"
    assert entry["bytes"] == len(expected) and entry["sha256"] == sha(expected)
    assert not (store / run_dir.name).exists()


@pytest.mark.parametrize(
    "limit, method", [(SMALL_BUDGET, None), (5, "lines")], ids=["no-method", "no-sampling-fits"]
)
def test_a_channel_over_its_class_budget_is_refused_and_the_record_says_so(tmp_path, limit, method):
    repo = make_repo(tmp_path, budgeted(limit, method))
    env, store = archive(tmp_path)
    original = events(HEAVY_ROWS)

    done = exp(repo, *run_args(harness=("big", str(HEAVY_ROWS))), env=env)

    assert done.returncode == 0, "the run itself is not blocked (D4)"
    assert (
        f"channel events.csv refused: {len(original)} bytes, over the exploratory budget of {limit}"
        in done.stderr
    )
    run_dir, record, _, _ = only_run(repo)
    assert record["end"]["channels"]["events"] == {
        "refused": True,
        "budget": {
            "class": "exploratory",
            "limit": limit,
            "action": "refused",
            "original_bytes": len(original),
            "original_sha256": sha(original),
        },
    }
    assert not (run_dir / "channels" / "events.csv").exists()
    assert not list(run_dir.rglob("events.csv*")), "no partial down-sample left behind"
    assert not (store / run_dir.name).exists()
    looked = exp(repo, "lookup", "q-key", env=env)
    assert looked.stdout.splitlines()[-1] == "exp lookup: q-key: 1 run, 0 problems", looked.stdout


@pytest.mark.parametrize(
    "rows, limit, every",
    [
        # One huge row makes size/limit larger than the row count; keeping only row 0 still fits.
        ([b"0\n", b"1\n", b"x" * 10_000 + b"\n"], 12, 3),
        # Not even the header and row 0 fit: refused before anything is written.
        ([b"0\n", b"1\n", b"2\n"], 9, None),
    ],
    ids=["one-huge-row", "header-and-first-row-too-big"],
)
def test_downsampling_keeps_header_and_row_0_as_a_last_resort(
    tmp_path, monkeypatch, rows, limit, every
):
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_store

    data = b"t,value\n" + b"".join(rows)
    path = tmp_path / "events.csv"
    path.write_bytes(data)

    assert exp_store.downsample_lines(path, limit) == every
    assert path.read_bytes() == (b"t,value\n0\n" if every else data)
    assert [p.name for p in tmp_path.iterdir()] == ["events.csv"]


@pytest.mark.parametrize("why", ["unplaced", "refused"])
def test_the_checker_accepts_a_manifest_channel_kept_unplaced_or_refused(tmp_path, why):
    if why == "unplaced":  # routed to the store, with ${EXP_ARCHIVE} unset
        settings = EXAMPLE.replace("[storage.route]\n", '[storage.route]\nstdout = "archive"\n')
    else:  # "harness ran\n" is over a 5-byte budget, with no method to down-sample it
        settings = budgeted(5, None)
    repo = make_repo(tmp_path, settings)

    assert exp(repo, *run_args()).returncode == 0
    run_dir, record, _, _ = only_run(repo)
    entry = record["end"]["channels"]["stdout"]
    assert ("unplaced" in entry) if why == "unplaced" else entry.get("refused") is True
    assert not (run_dir / "channels" / "stdout.txt").exists()

    checked = exp(repo, "check")
    assert checked.returncode == 0, checked.stdout
    assert checked.stdout.splitlines()[-1] == "exp check: 1 run checked, 0 findings"


def test_with_the_summary_out_of_git_the_folder_may_lie_outside_the_checkout(tmp_path):
    outside = (tmp_path / "data-root").as_posix()
    settings = LOCAL_ONLY.replace(
        'runs_dir = "data/experiments/runs"', f'runs_dir = "{outside}/runs"'
    )
    settings = settings.replace(
        'index_dir = "data/experiments/index"', f'index_dir = "{outside}/index"'
    )
    assert settings.count(outside) == 2
    repo = make_repo(
        tmp_path, settings
    )  # no .gitignore: git cannot track a folder outside the checkout

    done = exp(repo, *run_args())

    assert done.returncode == 0, done.stderr
    assert len(list((tmp_path / "data-root" / "runs").iterdir())) == 1
    assert len(list((tmp_path / "data-root" / "index").iterdir())) == 1


def test_lookup_skips_an_unreadable_index_file_and_says_so(tmp_path):
    repo, env, _, run_id = heavy_run(tmp_path)
    (repo / "experiments" / "index" / "broken.json").write_text("{", encoding="utf-8")
    (repo / "experiments" / "index" / "listed.json").write_text("[]", encoding="utf-8")

    done = exp(repo, "lookup", "q-key", env=env)

    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.splitlines()[-1] == "exp lookup: q-key: 1 run, 0 problems"
    # Each warning names why the file was skipped.
    assert (
        "exp lookup: warning: skipped index file experiments/index/broken.json: unreadable (JSONDecodeError)"
        in done.stderr
    )
    assert (
        "exp lookup: warning: skipped index file experiments/index/listed.json: not a JSON object (list)"
        in done.stderr
    )


def channels_dir(tmp_path: Path, files: dict[str, bytes]):
    """The example settings over a throwaway repo, and a run folder holding these channel files."""
    import exp_record

    repo = make_repo(tmp_path, EXAMPLE)
    settings = exp_record.load_settings(repo)
    run_dir = settings.run_dir("r1")
    (run_dir / "channels").mkdir(parents=True)
    for name, data in files.items():
        (run_dir / "channels" / name).write_bytes(data)
    return settings, run_dir


def test_two_channel_files_sharing_a_name_each_keep_their_record_entry(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_check
    import exp_store

    env, store = archive(tmp_path)
    monkeypatch.setenv("EXP_ARCHIVE", env["EXP_ARCHIVE"])
    settings, run_dir = channels_dir(tmp_path, {"events.csv": b"t\n1\n", "events.json": b"[1]\n"})
    settings.storage.route["events"] = "archive"

    out = exp_store.place_channels(run_dir, "r1", "exploratory", settings)

    assert set(out) == {"events.csv", "events.json"}
    for name, data in (("events.csv", b"t\n1\n"), ("events.json", b"[1]\n")):
        assert out[name]["address"] == f"r1/channels/{name}" and out[name]["sha256"] == sha(data)
        assert (store / "r1" / "channels" / name).read_bytes() == data
    assert exp_check.kept_elsewhere({"end": {"channels": out}}) == {"events"}


@pytest.mark.parametrize("how", ["store refuses", "placement fails", "scan fails"])
def test_an_error_keeps_the_device_path_out_of_the_record(tmp_path, monkeypatch, capsys, how):
    """An OSError names its file by the resolved path, the user's home folder included."""
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_redact
    import exp_store

    env, store = archive(tmp_path)
    monkeypatch.setenv("EXP_ARCHIVE", env["EXP_ARCHIVE"])
    monkeypatch.setenv("EXP_GITLEAKS", str(fake_gitleaks()))
    settings, run_dir = channels_dir(tmp_path, {"events.csv": b"t\n1\n"})
    settings.storage.route["events"] = "archive"

    def refused(*_, **__):
        raise PermissionError(13, "Permission denied", str(store / "r1"))

    site = {
        "store refuses": (exp_store.shutil, "copyfile"),
        "placement fails": (exp_store, "apply_budget"),
        "scan fails": (exp_redact, "scan"),
    }[how]
    monkeypatch.setattr(*site, refused)
    entry = exp_redact.place_channels(run_dir, "r1", "exploratory", settings)["events"]

    said = {
        "store refuses": "write failed",
        "placement fails": "placement failed",
        "scan fails": "not scanned",
    }[how]
    assert entry["unplaced"]["reason"] == f"{said}: Permission denied"
    assert repr(str(store / "r1")) in capsys.readouterr().err, (
        "the path is still said to the person at the device"
    )


def test_a_partial_copy_that_cannot_be_removed_is_named_and_the_channel_is_kept(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_store

    env, store = archive(tmp_path)
    monkeypatch.setenv("EXP_ARCHIVE", env["EXP_ARCHIVE"])
    settings, run_dir = channels_dir(tmp_path, {"events.csv": b"t\n1\n"})
    settings.storage.route["events"] = "archive"

    def dropped(_, part):  # the share goes away in the middle: the part is there and stays held
        Path(part).mkdir()
        raise OSError(5, "Input/output error", str(part))

    monkeypatch.setattr(exp_store.shutil, "copyfile", dropped)
    entry = exp_store.place_channels(run_dir, "r1", "exploratory", settings)["events"]

    assert entry["unplaced"]["reason"] == "write failed: Input/output error"
    assert "a partial copy may be left in store archive" in capsys.readouterr().err


def test_a_message_the_raiser_wrote_itself_is_not_recorded(tmp_path, monkeypatch):
    """`tempfile` puts the folders it tried, the user's own among them, into the message."""
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import errno
    import os

    import exp_record

    exc = FileNotFoundError(errno.ENOENT, f"No usable temporary directory found in ['{tmp_path}']")
    assert exp_record.error_text(exc) == os.strerror(errno.ENOENT)


@pytest.mark.parametrize("kind", ["SameFileError", "SpecialFileError"])
def test_an_error_shutil_words_itself_is_recorded_by_its_type(tmp_path, monkeypatch, kind):
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import shutil

    import exp_record

    assert exp_record.error_text(getattr(shutil, kind)(f"{tmp_path} is not a plain file")) == kind


def test_a_filesystem_error_while_placing_keeps_the_channel_out_of_git_and_recorded(
    tmp_path, monkeypatch
):
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_store

    settings, run_dir = channels_dir(tmp_path, {"events.csv": b"t\n1\n"})

    def share_dropped(*_):
        raise OSError("share dropped")

    monkeypatch.setattr(exp_store, "apply_budget", share_dropped)
    out = exp_store.place_channels(run_dir, "r1", "exploratory", settings)
    entry = out["events"]
    assert entry["path"] == "unplaced/events.csv" and entry["sha256"] == sha(b"t\n1\n")
    assert entry["unplaced"]["reason"] == "placement failed: share dropped"
    assert (run_dir / "unplaced" / "events.csv").read_bytes() == b"t\n1\n"

    # When the file cannot even be moved aside, the record still says what happened.
    (run_dir / "channels" / "stdout.txt").write_bytes(b"x\n")
    monkeypatch.setattr(exp_store, "unplace", share_dropped)
    entry = exp_store.place_channels(run_dir, "r1", "exploratory", settings)["stdout"]
    assert entry == {"path": "channels/stdout.txt", "error": "placement failed: share dropped"}
    assert exp_store.verify_channel(entry, run_dir, settings) == (
        "unplaced",
        "channels/stdout.txt: placement failed: share dropped",
    )
