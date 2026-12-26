"""`exp run`, the experiment wrapper.

The criterion's hash and the class at start (D2), the context and the dirty flag (D3), an index file
per run (D15).
Each test runs the real CLI in a throwaway git repo (`exp_repo.py`).
"""

from __future__ import annotations

import copy
import hashlib
import os
import platform
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest

from exp_repo import (
    CRITERION,
    EXP_DIR,
    EXP,
    INPUT,
    SETTINGS,
    clean_env,
    exp,
    fake_gitleaks,
    git,
    index_files,
    load,
    make_repo,
    only_run,
    run_args,
    run_dirs,
    save,
)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def wait_for(predicate, what: str, timeout: float = 30) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


def test_run_leaves_record_run_folder_and_index(tmp_path):
    repo = make_repo(tmp_path)

    done = exp(repo, *run_args())

    assert done.returncode == 0, done.stderr
    assert "harness ran" in done.stdout, "the run's output is shown as it goes, not only stored"
    run_dir, record, index_path, index = only_run(repo)
    run_id = run_dir.name
    assert index_path.name == f"{run_id}.json"

    assert record["schema_version"] == 1
    assert record["run_id"] == run_id
    assert record["question_key"] == "q-key"
    assert record["status"] == "finished"
    assert record["class"] == "exploratory"
    assert record["start"]["class"] == "exploratory"
    assert record["start"]["criterion"] is None

    context = record["context"]
    assert context["code_version"] == {
        "commit": git(repo, "rev-parse", "HEAD"),
        "dirty": False,
        "dirty_paths": [],
    }
    assert context["inputs"] == [{"path": "input.tsv", "sha256": sha(INPUT), "bytes": len(INPUT)}]
    assert context["config"]["argv"] == [sys.executable, "harness.py"]
    assert context["environment"]["python"] == platform.python_version()
    assert context["environment"]["os"] == platform.system()
    assert context["model"] == "none"
    assert context["material"] == "bench"

    channels = record["end"]["channels"]
    assert sorted(channels) == ["events", "stderr", "stdout"]
    stdout_file = run_dir / "channels" / "stdout.txt"
    assert stdout_file.read_text(encoding="utf-8").splitlines() == ["harness ran"]
    assert channels["stdout"] == {
        "path": "channels/stdout.txt",
        "bytes": stdout_file.stat().st_size,
        "sha256": sha(stdout_file.read_bytes()),
    }
    assert (run_dir / "channels" / "events.csv").read_text(encoding="utf-8") == "t,value\n0,1\n"
    # Nothing on stderr: an explicit "0 events" marker, never an empty file.
    assert channels["stderr"] == {"path": "channels/stderr.none", "events": 0}
    assert (run_dir / "channels" / "stderr.none").read_bytes() == b"0 events\n"
    assert not (run_dir / "channels" / "stderr.txt").exists()
    assert record["end"]["exit_code"] == 0

    assert index == {
        "schema_version": 1,
        "run_id": run_id,
        "question_key": "q-key",
        "class": "exploratory",
        "status": "finished",
        "started_at": record["start"]["at"],
        "ended_at": record["end"]["at"],
        "record": f"experiments/runs/{run_id}/record.json",
        "criterion_sha256": None,
        "verdict": None,
        "limits": {"started_by": "human", "wall_clock_seconds": None, "uses": [], "approval": None},
    }


def test_run_from_a_subfolder_records_where_its_command_ran(tmp_path):
    # argv and input paths are relative to where the command ran; without that folder the
    # command cannot be replayed. The run itself still lands in the repo's runs_dir.
    repo = make_repo(tmp_path)
    sub = repo / "bench"
    sub.mkdir()
    (sub / "input.tsv").write_bytes(INPUT)
    (sub / "harness.py").write_bytes((repo / "harness.py").read_bytes())
    git(repo, "add", "bench")
    git(repo, "commit", "-q", "-m", "bench")

    done = exp(repo, *run_args(), cwd=sub)

    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    assert record["context"]["config"]["cwd"] == "bench"
    assert record["context"]["inputs"][0]["path"] == "bench/input.tsv"
    assert not (sub / "experiments").exists()


# The line a repo needs once it normalises line endings; placement/parser-bench.toml.example names it.
RUNS_ATTRIBUTE = "experiments/runs/** -text"


def test_a_committed_run_keeps_the_bytes_its_record_hashes(tmp_path):
    example = (EXP_DIR / "placement" / "parser-bench.toml.example").read_text(encoding="utf-8")
    assert f"#    {RUNS_ATTRIBUTE}\n" in example, "the set-up steps no longer name the line"
    assert_a_committed_run_keeps_its_bytes(
        tmp_path, f"* text=auto eol=lf\n{RUNS_ATTRIBUTE}\n".encode()
    )


def assert_a_committed_run_keeps_its_bytes(tmp_path, attributes: bytes) -> None:
    # Runs are committed as evidence, so git must store each channel byte for byte: under
    # `* text=auto eol=lf` a CRLF line would be rewritten and its sha256 would no longer match.
    repo = make_repo(tmp_path)
    (repo / ".gitattributes").write_bytes(attributes)
    git(repo, "add", ".gitattributes")
    git(repo, "commit", "-q", "-m", "attributes")

    done = exp(repo, *run_args(harness=("crlf",)))
    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    git(repo, "add", "experiments")
    git(repo, "commit", "-q", "-m", "run")

    channels = record["end"]["channels"]
    assert b"\r\n" in (run_dir / channels["stdout"]["path"]).read_bytes(), (
        "the harness wrote no CRLF"
    )
    for name, entry in channels.items():
        path = (run_dir / entry["path"]).relative_to(repo).as_posix()
        blob = subprocess.run(
            ["git", "cat-file", "blob", f"HEAD:{path}"], cwd=repo, capture_output=True, check=True
        ).stdout
        if "sha256" in entry:
            assert sha(blob) == entry["sha256"], (
                f"{name}: committed bytes differ from the recorded hash"
            )
        else:
            assert blob == b"0 events\n", (
                f"{name}: the committed marker is not exactly '0 events' + LF"
            )


def test_failing_command_is_recorded_as_failed_with_its_exit_code(tmp_path):
    repo = make_repo(tmp_path)

    done = exp(repo, *run_args(harness=("fail",)))

    assert done.returncode == 3, "the wrapper passes the command's exit code through"
    _, record, _, index = only_run(repo)
    assert record["status"] == index["status"] == "failed"
    assert record["end"]["exit_code"] == 3


def test_dirty_tree_is_flagged_not_refused(tmp_path):
    repo = make_repo(tmp_path)
    changed = INPUT + b"R02.1\tholds\n"
    (repo / "input.tsv").write_bytes(changed)

    done = exp(repo, *run_args())

    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    assert record["context"]["code_version"]["dirty"] is True
    assert record["context"]["code_version"]["dirty_paths"] == ["input.tsv"]
    assert record["context"]["inputs"][0]["sha256"] == sha(changed)


def test_dirty_paths_are_the_real_file_names(tmp_path):
    # git quotes non-ASCII names and writes a rename as "old -> new" unless asked for -z output.
    repo = make_repo(tmp_path)
    (repo / "заметка 1.md").write_bytes(b"x\n")
    git(repo, "mv", "criterion.md", "criterion-2.md")

    done = exp(repo, *run_args())

    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    assert record["context"]["code_version"]["dirty_paths"] == [
        "criterion-2.md",
        "criterion.md",
        "заметка 1.md",
    ]


def test_a_missing_criterion_file_is_refused_before_any_run_folder(tmp_path):
    repo = make_repo(tmp_path)

    done = exp(repo, *run_args("--criterion", "no-such-criterion.md", cls="confirmatory"))

    assert done.returncode == 2
    assert "no-such-criterion.md" in done.stderr
    assert run_dirs(repo) == [] and index_files(repo) == [], (
        "a refused run leaves nothing for `exp check` to trip on"
    )


def test_a_command_that_cannot_start_leaves_a_run_the_checker_accepts(tmp_path):
    repo = make_repo(tmp_path)
    args = run_args()
    args[args.index("--") + 1 :] = ["no-such-program-7f3a9c"]

    done = exp(repo, *args)

    assert done.returncode == 127
    _, record, _, _ = only_run(repo)
    assert record["status"] == "failed"
    checked = exp(repo, "check")
    assert checked.returncode == 0, checked.stdout


def test_an_abbreviated_option_is_refused_not_guessed(tmp_path):
    # `--clas` must not pass for `--class`: the refusal's switch hint strips only `--class`.
    repo = make_repo(tmp_path)
    args = run_args(cls="confirmatory")
    args[args.index("--class")] = "--clas"

    done = exp(repo, *args)

    assert done.returncode == 2
    assert run_dirs(repo) == []


def test_a_mandatory_context_field_left_empty_is_warned_at_start(tmp_path):
    repo = make_repo(tmp_path)
    args = run_args()
    del args[args.index("--model") : args.index("--model") + 2]

    done = exp(repo, *args)

    assert done.returncode == 0, "a warning, not a refusal"
    warnings = [line for line in done.stderr.splitlines() if "warning" in line]
    assert len(warnings) == 1 and "model" in warnings[0] and "exp check" in warnings[0], done.stderr


def test_criterion_hash_and_class_are_written_at_start_and_index_is_in_flight(tmp_path):
    repo = make_repo(tmp_path)
    sentinel = tmp_path / "release"
    args = run_args(
        "--criterion", "criterion.md", cls="confirmatory", harness=("wait", str(sentinel))
    )
    proc = subprocess.Popen(
        [sys.executable, str(EXP), *args],
        cwd=repo,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=clean_env(),
    )
    try:
        wait_for(lambda: index_files(repo), "the index file")
        run_dir = run_dirs(repo)[0]
        stdout_file = run_dir / "channels" / "stdout.txt"
        wait_for(
            lambda: stdout_file.is_file() and stdout_file.stat().st_size > 0,
            "the harness's first line",
        )

        record = load(run_dir / "record.json")
        index = load(index_files(repo)[0])
        assert record["status"] == index["status"] == "in-flight"
        assert record["end"] is None
        assert record["start"]["class"] == "confirmatory"
        assert record["start"]["criterion"] == {
            "path": "criterion.md",
            "sha256": sha(CRITERION),
            "copy": "criterion.md",
        }
        assert index["criterion_sha256"] == sha(CRITERION)
        assert (run_dir / "criterion.md").read_bytes() == CRITERION
    finally:
        sentinel.write_text("go", encoding="utf-8")
        out, err = proc.communicate(timeout=60)

    assert proc.returncode == 0, err
    record = load(run_dir / "record.json")
    assert record["status"] == load(index_files(repo)[0])["status"] == "finished"
    assert record["start"]["criterion"]["sha256"] == sha(CRITERION), (
        "the start block is not rewritten at the end"
    )


def test_a_criterion_outside_the_checkout_is_recorded_relative_to_it(tmp_path):
    repo = make_repo(tmp_path)
    (tmp_path / "outside.md").write_bytes(CRITERION)

    done = exp(repo, *run_args("--criterion", str(tmp_path / "outside.md"), cls="confirmatory"))

    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    assert record["start"]["criterion"]["path"] == "../outside.md"


def test_an_index_in_git_names_a_run_kept_outside_the_checkout_relative_to_it(tmp_path):
    repo = make_repo(tmp_path, SETTINGS.replace('"experiments/runs"', '"../runs"'))

    done = exp(repo, *run_args())

    assert done.returncode == 0, done.stderr
    (index,) = index_files(repo)
    assert load(index)["record"] == f"../runs/{index.stem}/record.json"


def test_confirmatory_run_without_criterion_is_refused_and_names_the_switch(tmp_path):
    repo = make_repo(tmp_path)

    refused = exp(repo, *run_args(cls="confirmatory"))

    assert refused.returncode == 3
    assert "refused: a confirmatory run needs its criterion" in refused.stderr
    assert "harness ran" not in refused.stdout, "the command must not run"
    assert run_dirs(repo) == [] and index_files(repo) == [], "a refused run leaves nothing"
    # The refusal names the switch as a command line; run exactly that line.
    hint = refused.stderr.strip().splitlines()[-1].strip()
    switched = shlex.split(hint)
    assert switched[0] == "python" and switched[1].endswith("exp.py") and switched[2] == "run"
    assert switched[switched.index("--class") + 1] == "exploratory"
    assert "confirmatory" not in switched
    done = subprocess.run(
        [sys.executable, *switched[1:]],
        cwd=repo,
        capture_output=True,
        text=True,
        env=clean_env(),
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    assert record["class"] == record["start"]["class"] == "exploratory"
    assert record["question_key"] == "q-key"


def test_switch_to_exploratory_makes_confirmed_unavailable(tmp_path):
    repo = make_repo(tmp_path)
    assert exp(repo, *run_args("--criterion", "criterion.md", cls="confirmatory")).returncode == 0
    run_dir, _, index_path, _ = only_run(repo)
    run_id = run_dir.name

    switched = exp(repo, "exploratory", run_id, "--reason", "criterion read after the data")

    assert switched.returncode == 0, switched.stderr
    record, index = load(run_dir / "record.json"), load(index_path)
    assert record["class"] == index["class"] == "exploratory"
    assert record["start"]["class"] == "confirmatory", (
        "the start block keeps what the run started as"
    )
    assert record["class_switch"]["from"] == "confirmatory"
    assert record["class_switch"]["to"] == "exploratory"
    assert record["class_switch"]["reason"] == "criterion read after the data"

    refused = exp(repo, "verdict", run_id, "confirmed")

    assert refused.returncode == 3
    assert '"confirmed" is unavailable' in refused.stderr
    assert load(run_dir / "record.json")["verdict"] is None
    rejected = exp(
        repo,
        "verdict",
        run_id,
        "rejected",
        "--no-analysis",
        "the analysis is not under test here: test_exp_analysis.py",
    )
    assert rejected.returncode == 0, rejected.stderr
    assert (
        load(run_dir / "record.json")["verdict"]["value"]
        == load(index_path)["verdict"]
        == "rejected"
    )


def test_a_run_still_in_flight_cannot_be_switched(tmp_path):
    # The wrapper saves its own copy of the record when the run ends, which would erase the switch.
    repo = make_repo(tmp_path)
    assert exp(repo, *run_args("--criterion", "criterion.md", cls="confirmatory")).returncode == 0
    run_dir, record, _, _ = only_run(repo)
    record["status"] = "in-flight"
    save(run_dir / "record.json", record)

    done = exp(repo, "exploratory", run_dir.name, "--reason", "peeked")

    assert done.returncode == 2
    assert "in flight" in done.stderr
    assert load(run_dir / "record.json")["class"] == "confirmatory"


def test_confirmed_is_available_on_a_confirmatory_run_with_its_criterion(tmp_path):
    repo = make_repo(tmp_path)
    assert exp(repo, *run_args("--criterion", "criterion.md", cls="confirmatory")).returncode == 0
    run_dir, _, index_path, _ = only_run(repo)

    done = exp(
        repo,
        "verdict",
        run_dir.name,
        "confirmed",
        "--no-analysis",
        "the analysis is not under test here: test_exp_analysis.py",
    )

    assert done.returncode == 0, done.stderr
    assert (
        load(run_dir / "record.json")["verdict"]["value"]
        == load(index_path)["verdict"]
        == "confirmed"
    )


# --- a run's setup compares equal on a Windows clone, a Linux runner and any other host ----


def exp_record_module(monkeypatch):
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_record

    return exp_record


def test_portable_path_is_relative_with_dotdot_outside_the_root_and_absolute_across_drives(
    monkeypatch,
):
    exp_record = exp_record_module(monkeypatch)
    win_root = PureWindowsPath("C:/work/Src/parser")

    assert (
        exp_record.portable_path(PureWindowsPath(r"C:\work\Src\data\set.csv"), win_root)
        == "../data/set.csv"
    )
    assert exp_record.portable_path(
        PureWindowsPath(r"c:\WORK\src\parser\bench\cfg.toml"), win_root
    ) == ("bench/cfg.toml"), "Windows paths compare case-insensitively"
    assert (
        exp_record.portable_path(PureWindowsPath(r"D:\data\set.csv"), win_root) == "D:/data/set.csv"
    )
    posix_root = PurePosixPath("/home/runner/work/parser")
    assert (
        exp_record.portable_path(PurePosixPath("/home/runner/work/data/set.csv"), posix_root)
        == "../data/set.csv"
    )
    assert (
        exp_record.portable_path(PurePosixPath("/home/runner/work/Parser/x"), posix_root)
        == "../Parser/x"
    ), "POSIX paths compare case-sensitively"


DATA = b"t,value\n0,1\n1,0\n"
CONFIG = "n = 30\n"


def test_two_clones_of_one_setup_on_different_hosts_and_roots_give_equal_setups(
    tmp_path, monkeypatch
):
    exp_record = exp_record_module(monkeypatch)
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(name)
    # A Windows-style clone, its input in a folder beside the repo ...
    here = make_repo(tmp_path / "pc", files={"cfg.toml": CONFIG})
    (tmp_path / "pc" / "data").mkdir()
    (tmp_path / "pc" / "data" / "set.csv").write_bytes(DATA)
    # ... and a clone on another host, the same input bytes under another mount.
    there = tmp_path / "node" / "scratch" / "job" / "parser"
    there.parent.mkdir(parents=True)
    git(tmp_path, "clone", "-q", str(here), str(there))
    (tmp_path / "mnt" / "shared").mkdir(parents=True)
    (tmp_path / "mnt" / "shared" / "set.csv").write_bytes(DATA)

    def capture(root, python, host, system, data):
        monkeypatch.setattr(platform, "node", lambda: host)
        monkeypatch.setattr(platform, "system", lambda: system)
        command = [python, str(root / "harness.py"), "ok"]
        return exp_record.capture_context(
            root, root, command, [data], ["cfg.toml"], "none", "bench"
        )

    pc = capture(here, r"C:\Python312\python3.12.exe", "pc-1", "Windows", "../data/set.csv")
    node = capture(
        there,
        "/usr/bin/python3.12",
        "node042",
        "Linux",
        str(tmp_path / "mnt" / "shared" / "set.csv"),
    )

    assert pc["config"]["argv_portable"][1] == node["config"]["argv_portable"][1] == "harness.py", (
        "an in-repo token is repo-relative"
    )
    assert pc["inputs"][0]["path"] == "../data/set.csv"
    assert pc["environment"]["host"] != node["environment"]["host"], "host stays as provenance"
    assert (
        exp_record.setup(pc)
        == exp_record.setup(node)
        == {
            "code_version": {"commit": git(here, "rev-parse", "HEAD"), "dirty": False},
            "config": {
                "argv": ["python", "harness.py", "ok"],
                "cwd": ".",
                "files": [{"path": "cfg.toml", "sha256": sha(CONFIG.encode())}],
            },
            "inputs": [{"sha256": sha(DATA), "bytes": len(DATA)}],
            "environment": {"python": ".".join(platform.python_version_tuple()[:2])},
            "model": "none",
            "material": "bench",
        }
    )


SETUP_BASE = {
    "code_version": {"commit": "a" * 40, "dirty": False, "dirty_paths": []},
    "config": {
        "argv": ["/usr/bin/python3", "/home/user/repo/bench/run.py", "--n", "30"],
        "argv_portable": ["python3", "bench/run.py", "--n", "30"],
        "cwd": "bench",
        "files": [{"path": "bench/cfg.toml", "sha256": "1" * 64, "bytes": 10}],
    },
    "inputs": [
        {"path": "data/in.csv", "sha256": "2" * 64, "bytes": 20},
        {"path": "../shared/set.csv", "sha256": "3" * 64, "bytes": 30},
    ],
    "environment": {
        "python": "3.12.1",
        "implementation": "CPython",
        "os": "Linux",
        "machine": "x86_64",
        "host": "ci",
    },
    "model": "none",
    "material": "bench",
}


def varied(where: tuple, value) -> dict:
    context = copy.deepcopy(SETUP_BASE)
    target = context
    for step in where[:-1]:
        target = target[step]
    target[where[-1]] = value
    return context


def test_setup_differs_on_what_the_run_depends_on_and_not_on_where_it_ran(monkeypatch):
    exp_record = exp_record_module(monkeypatch)
    base = exp_record.setup(SETUP_BASE)
    differs = {
        "a config file's bytes": (("config", "files", 0, "sha256"), "4" * 64),
        "an in-repo input's path": (("inputs", 0, "path"), "data/other.csv"),
        "an in-repo input's bytes": (("inputs", 0, "sha256"), "5" * 64),
        "an outside input's bytes": (("inputs", 1, "sha256"), "6" * 64),
        "an outside input's size": (("inputs", 1, "bytes"), 31),
        "the commit": (("code_version", "commit"), "b" * 40),
        "the dirty flag": (("code_version", "dirty"), True),
        "the cwd": (("config", "cwd"), "."),
        "an argv harness token": (("config", "argv_portable", 1), "bench/other.py"),
        "the program": (("config", "argv_portable", 0), "bench/run.sh"),
        "an outside file's bytes in argv": (
            ("config", "argv_portable", 3),
            "<file sha256:0123456789ab>",
        ),
        "the model": (("model",), "gpt"),
        "the material": (("material",), "field"),
        "the Python minor version": (("environment", "python"), "3.13.1"),
    }
    equal = {
        "the Python patch level": (("environment", "python"), "3.12.7"),
        "the os": (("environment", "os"), "Windows"),
        "the machine": (("environment", "machine"), "AMD64"),
        "the host": (("environment", "host"), "laptop"),
        "the implementation": (("environment", "implementation"), "PyPy"),
        "the argv as typed": (
            ("config", "argv"),
            [r"C:\Program Files\Python\python3.EXE", "run.py", "--n", "30"],
        ),
        "an outside input's written path": (("inputs", 1, "path"), "D:/shared/set.csv"),
        "the dirty paths": (("code_version", "dirty_paths"), ["x.py"]),
    }

    assert [
        what
        for what, (where, value) in differs.items()
        if exp_record.setup(varied(where, value)) == base
    ] == []
    assert [
        what
        for what, (where, value) in equal.items()
        if exp_record.setup(varied(where, value)) != base
    ] == []


def test_setup_of_a_record_written_before_argv_portable_compares_its_argv_with_the_program_cut(
    monkeypatch,
):
    """A record written before argv_portable existed has `config.argv` alone: `setup` compares it with
    only its first token cut to the program's name, so old records still compare with each other."""
    exp_record = exp_record_module(monkeypatch)
    old = copy.deepcopy(SETUP_BASE)
    del old["config"]["argv_portable"]
    old["config"]["argv"] = ["/usr/bin/python3", "bench/run.py", "--n", "30"]

    def again(where: tuple, value) -> dict:
        context = copy.deepcopy(old)
        target = context
        for step in where[:-1]:
            target = target[step]
        target[where[-1]] = value
        return context

    base = exp_record.setup(old)

    assert base["config"]["argv"] == ["python", "bench/run.py", "--n", "30"]
    assert (
        exp_record.setup(again(("config", "argv", 0), r"C:\Program Files\Python\python3.EXE"))
        == base
    )
    assert exp_record.setup(again(("config", "argv", 1), "bench/other.py")) != base


# --- argv as typed, argv_portable for the setup ------------------------------------------


def capture_in(exp_record, root, command, cwd=None):
    return exp_record.capture_context(root, cwd or root, command, [], [], "none", "bench")


def scrub_git_env(monkeypatch):
    for name in [k for k in os.environ if k.startswith("GIT_")]:
        monkeypatch.delenv(name)


def symlink_or_skip(link: Path, target, *, folder: bool = False) -> None:
    """Make `link` point at `target`, or skip where the OS refuses (Windows without the right)."""
    try:
        link.symlink_to(target, target_is_directory=folder)
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"cannot create a symlink here: {exc}")


def test_argv_is_recorded_as_typed(tmp_path, monkeypatch):
    """`config.argv` is the command exactly as typed, so a replay runs what ran."""
    exp_record = exp_record_module(monkeypatch)
    scrub_git_env(monkeypatch)
    repo = make_repo(tmp_path)
    command = [sys.executable, str(repo / "harness.py"), "./input.tsv", "ok"]

    context = capture_in(exp_record, repo, command)

    assert context["config"]["argv"] == command
    assert context["config"]["argv_portable"] == [
        "python",
        "harness.py",
        "input.tsv",
        "ok",
    ]


def test_two_in_repo_scripts_of_one_name_give_different_setups(tmp_path, monkeypatch):
    """`./bench/run.sh` and `./tools/run.sh`, both tracked by git, are two programs: a tracked
    argv[0] is its repo-relative path, not its bare name."""
    exp_record = exp_record_module(monkeypatch)
    scrub_git_env(monkeypatch)
    repo = make_repo(tmp_path)
    for folder in ("bench", "tools"):
        (repo / folder).mkdir()
        (repo / folder / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    git(repo, "add", "bench/run.sh", "tools/run.sh")
    git(repo, "commit", "-q", "-m", "scripts")

    bench = capture_in(exp_record, repo, ["./bench/run.sh", "--n", "30"])
    tools = capture_in(exp_record, repo, ["./tools/run.sh", "--n", "30"])

    assert exp_record.setup(bench) != exp_record.setup(tools)
    assert bench["config"]["argv_portable"][0] == "bench/run.sh"
    assert tools["config"]["argv_portable"][0] == "tools/run.sh"


def test_one_venv_python_named_four_ways_gives_the_program_name_and_equal_setups(
    tmp_path, monkeypatch
):
    """One venv setup reads the same on every device: Linux `.venv/bin/python` (a symlink out of
    the repo), the Windows layout `.venv/Scripts/python.exe` (a real untracked file here, so the
    test runs on Linux) and either by its absolute path are all the program `python`.
    argv[0] is mapped by its path only when git tracks that file; a symlink is never followed."""
    exp_record = exp_record_module(monkeypatch)
    scrub_git_env(monkeypatch)
    repo = make_repo(tmp_path)
    outside = tmp_path / "toolchain" / "python3.12"
    outside.parent.mkdir()
    outside.write_bytes(b"interpreter")
    (repo / ".venv" / "bin").mkdir(parents=True)
    symlink_or_skip(repo / ".venv" / "bin" / "python", outside)
    (repo / ".venv" / "Scripts").mkdir()
    (repo / ".venv" / "Scripts" / "python.exe").write_bytes(b"interpreter")

    forms = [
        ".venv/bin/python",
        ".venv/Scripts/python.exe",
        str(repo / ".venv" / "bin" / "python"),
        str(repo / ".venv" / "Scripts" / "python.exe"),
    ]
    contexts = [capture_in(exp_record, repo, [form, "harness.py", "ok"]) for form in forms]

    assert [c["config"]["argv_portable"][0] for c in contexts] == ["python"] * len(forms)
    assert all(exp_record.setup(c) == exp_record.setup(contexts[0]) for c in contexts)


def test_a_tracked_script_typed_by_an_absolute_path_through_a_linked_folder_keeps_its_repo_path(
    tmp_path, monkeypatch
):
    """A folder symlink above the repo (`home -> real`, the repo at `real/repo`) does not hide a
    tracked script: its absolute path through the link is still `bench/run.sh`. The folders are
    resolved and the last part is kept as typed, never followed: an untracked link `bench/latest`
    to that script is the program `latest`, as the venv's `python` link is `python`."""
    exp_record = exp_record_module(monkeypatch)
    scrub_git_env(monkeypatch)
    repo = make_repo(tmp_path / "real")
    symlink_or_skip(tmp_path / "home", tmp_path / "real", folder=True)
    (repo / "bench").mkdir()
    (repo / "bench" / "run.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    git(repo, "add", "bench/run.sh")
    git(repo, "commit", "-q", "-m", "script")

    typed = str(tmp_path / "home" / "repo" / "bench" / "run.sh")
    context = capture_in(exp_record, repo, [typed, "--n", "30"])

    assert context["config"]["argv"][0] == typed, "argv stays as typed"
    assert context["config"]["argv_portable"][0] == "bench/run.sh"

    symlink_or_skip(repo / "bench" / "latest", "run.sh")
    latest = capture_in(exp_record, repo, [str(tmp_path / "home" / "repo" / "bench" / "latest")])
    assert latest["config"]["argv_portable"][0] == "latest", "the last part is not followed"


def test_every_python_interpreter_name_is_the_program_python(tmp_path, monkeypatch):
    """`python`, `python3` and `python3.N`, with or without `.exe`, are one program: `setup` already
    compares the Python major.minor, so the interpreter's file name must not split one setup."""
    exp_record = exp_record_module(monkeypatch)
    scrub_git_env(monkeypatch)
    repo = make_repo(tmp_path)
    names = [
        "python",
        "python3",
        "python3.12",
        "python.exe",
        "python3.EXE",
        "python3.13.exe",
        "/usr/bin/python3.12",
        r"C:\Python312\python.exe",
    ]

    portable = [
        capture_in(exp_record, repo, [name, "harness.py"])["config"]["argv_portable"][0]
        for name in names
    ]

    assert portable == ["python"] * len(names)
    assert [
        exp_record.program_name(n) for n in ("pythonw", "python3-config", "ipython", "pypy3")
    ] == ["pythonw", "python3-config", "ipython", "pypy3"], (
        "only the interpreter's own names fold; other programs keep theirs"
    )


def test_one_outside_file_named_two_ways_on_two_clones_gives_equal_setups(tmp_path, monkeypatch):
    """The same data file beside one clone (`../data/set.csv`) and on another root's mount (an
    absolute path) is the same input: argv_portable names it by its bytes."""
    exp_record = exp_record_module(monkeypatch)
    scrub_git_env(monkeypatch)
    here = make_repo(tmp_path / "pc")
    (tmp_path / "pc" / "data").mkdir()
    (tmp_path / "pc" / "data" / "set.csv").write_bytes(DATA)
    there = tmp_path / "node" / "parser"
    there.parent.mkdir(parents=True)
    git(tmp_path, "clone", "-q", str(here), str(there))
    mount = tmp_path / "mnt" / "shared" / "set.csv"
    mount.parent.mkdir(parents=True)
    mount.write_bytes(DATA)

    pc = capture_in(exp_record, here, ["python3", "harness.py", "../data/set.csv"])
    node = capture_in(exp_record, there, ["python3", "harness.py", str(mount)])

    assert exp_record.setup(pc) == exp_record.setup(node)
    assert pc["config"]["argv"][2] == "../data/set.csv", "argv stays as typed"
    assert (
        pc["config"]["argv_portable"][2]
        == node["config"]["argv_portable"][2]
        == f"<file sha256:{sha(DATA)[:12]}>"
    )


def test_a_plain_word_that_matches_a_folder_name_stays_as_typed(tmp_path, monkeypatch):
    """`test` is a word (a subcommand, a mode), not a path, even when the folder the run starts in
    holds a `test` folder: only a token with a separator or a file extension is read as a path."""
    exp_record = exp_record_module(monkeypatch)
    scrub_git_env(monkeypatch)
    repo = make_repo(tmp_path)
    (repo / "bench" / "test").mkdir(parents=True)

    context = capture_in(exp_record, repo, ["python3", "../harness.py", "test"], cwd=repo / "bench")

    assert exp_record.setup(context)["config"]["argv"] == ["python", "harness.py", "test"]
    assert context["config"]["argv_portable"] == ["python", "harness.py", "test"]


def loop_raising_python() -> str:
    """Python 3.11 and 3.12 raise RuntimeError on a symlink loop in `Path.resolve`; 3.13 does not:
    run the CLI under 3.12 when this machine has it, else under the test's own Python."""
    return shutil.which("python3.12") or sys.executable


def test_a_symlink_loop_in_the_command_does_not_break_the_run(tmp_path):
    repo = make_repo(tmp_path)
    symlink_or_skip(repo / "loop", "loop")
    argv = run_args(harness=("ok", "./loop"))

    done = subprocess.run(
        [loop_raising_python(), str(EXP), *argv],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        env={**clean_env(), "EXP_GITLEAKS": str(fake_gitleaks())},
    )

    assert "Traceback" not in done.stderr, done.stderr
    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    assert record["context"]["config"]["argv_portable"][-1] == "./loop", (
        "an unresolvable token stays as typed"
    )


def test_a_symlink_loop_given_as_an_input_is_refused_without_a_traceback(tmp_path):
    repo = make_repo(tmp_path)
    symlink_or_skip(repo / "loop", "loop")
    argv = run_args()
    argv[argv.index("input.tsv")] = "loop"

    done = subprocess.run(
        [loop_raising_python(), str(EXP), *argv],
        cwd=repo,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        env={**clean_env(), "EXP_GITLEAKS": str(fake_gitleaks())},
    )

    assert "Traceback" not in done.stderr, done.stderr
    assert done.returncode != 0
    assert "loop" in done.stderr
