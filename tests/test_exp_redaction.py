"""Redaction before a channel leaves the device (D8).

A gitleaks directory scan plus a per-channel allow-list; a channel that cannot be scanned
stays local; the record's hash is over the stored (redacted) bytes; the redaction log lists what
was removed, without values. Agent prompts and tool output, and listening history, go only to the
personal store.

Each test runs the real CLI in a throwaway git repo (`exp_repo.py`). The scanner is
`fake_gitleaks.py`, which speaks gitleaks 8's report format, so these tests run where gitleaks is
not installed; `test_the_real_gitleaks_removes_a_planted_token` runs the real one where it is.
Every secret is a random `ghp_` token made at test time, never a real one. Every store is a
folder under `tmp_path`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import string
import sys
from pathlib import Path

import pytest
from exp_repo import SETTINGS, exp, git, make_repo, only_run

HARNESS = """import json, os, pathlib, sys

channels = pathlib.Path(os.environ["EXP_CHANNELS_DIR"])
spec = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
for name, body in spec.get("files", {}).items():
    (channels / name).write_bytes(bytes.fromhex(body))
sys.stdout.buffer.write(bytes.fromhex(spec.get("stdout", "")))
sys.stdout.flush()
"""

STORES = """
[storage.stores.personal]
root = "${EXP_TEST_PERSONAL}"
id = "test-personal"

[storage.stores.shared]
root = "${EXP_TEST_SHARED}"
id = "test-shared"
backup = false
"""


def token() -> str:
    """A fresh fake GitHub token: matches gitleaks' github-pat rule, belongs to nobody."""
    alphabet = string.ascii_letters + string.digits
    return "ghp_" + "".join(secrets.choice(alphabet) for _ in range(36))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def repo_with(tmp_path: Path, settings: str = SETTINGS) -> Path:
    return make_repo(tmp_path, settings, files={"redact_harness.py": HARNESS})


def run(
    repo: Path, files: dict[str, bytes], stdout: bytes = b"", env: dict[str, str] | None = None
):
    """`exp run` over a harness that writes exactly these channel files and this stdout."""
    spec = repo.parent / "spec.json"
    spec.write_text(
        json.dumps({"files": {k: v.hex() for k, v in files.items()}, "stdout": stdout.hex()}),
        encoding="utf-8",
    )
    args = [
        "run",
        "--key",
        "q-key",
        "--class",
        "exploratory",
        "--input",
        "input.tsv",
        "--model",
        "none",
        "--material",
        "bench",
        "--",
        sys.executable,
        "redact_harness.py",
        str(spec),
    ]
    return exp(repo, *args, env=env)


def stores(tmp_path: Path) -> tuple[dict[str, str], Path, Path]:
    """Two temp stores with their markers, and the env that points the settings at them."""
    personal, shared = tmp_path / "personal", tmp_path / "shared"
    for folder, store_id in ((personal, "test-personal"), (shared, "test-shared")):
        folder.mkdir()
        (folder / ".exp-store").write_text(store_id + "\n", encoding="utf-8")
    return {"EXP_TEST_PERSONAL": str(personal), "EXP_TEST_SHARED": str(shared)}, personal, shared


def every_file_bytes(*folders: Path) -> list[tuple[Path, bytes]]:
    out = []
    for folder in folders:
        out.extend((p, p.read_bytes()) for p in folder.rglob("*") if p.is_file())
    assert out, folders
    return out


# A secret in a channel -----------------------------------------------------------------------------------------


def test_a_planted_secret_is_removed_from_the_stored_channel_and_logged_without_its_value(tmp_path):
    repo = repo_with(tmp_path)
    secret = token()

    done = run(
        repo,
        {"events.csv": f"t,value\n0,1\nkey={secret}\n".encode()},
        stdout=f"saw {secret}\n".encode(),
    )

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    events = b"t,value\n0,1\nkey=[REDACTED:github-pat]\n"
    stdout = b"saw [REDACTED:github-pat]\n"
    assert (run_dir / "channels" / "events.csv").read_bytes() == events
    assert (run_dir / "channels" / "stdout.txt").read_bytes() == stdout
    assert record["end"]["channels"]["events"] == {
        "path": "channels/events.csv",
        "bytes": len(events),
        "sha256": sha(events),
        "redaction": {
            "scanner": "gitleaks 8.24.3",
            "removed": [{"rule": "github-pat", "line": 3}],
            "allowed": [],
        },
    }
    assert record["end"]["channels"]["stdout"]["redaction"]["removed"] == [
        {"rule": "github-pat", "line": 1}
    ]
    for path, data in every_file_bytes(run_dir, repo / "experiments" / "index"):
        assert secret.encode() not in data, path


def test_the_allow_list_keeps_a_finding_in_its_own_channel_only(tmp_path):
    repo = repo_with(tmp_path, SETTINGS + '\n[redaction.allow]\nevents = ["github-pat"]\n')
    secret = token()

    done = run(repo, {"events.csv": f"id\n{secret}\n".encode()}, stdout=f"{secret}\n".encode())

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert (run_dir / "channels" / "events.csv").read_bytes() == f"id\n{secret}\n".encode()
    assert record["end"]["channels"]["events"]["redaction"] == {
        "scanner": "gitleaks 8.24.3",
        "removed": [],
        "allowed": [{"rule": "github-pat", "line": 2}],
    }
    assert (run_dir / "channels" / "stdout.txt").read_bytes() == b"[REDACTED:github-pat]\n"


def test_a_channel_cannot_steer_the_scanner_by_its_file_name(tmp_path):
    # gitleaks reads `.gitleaks.toml` and `.gitleaksignore` from the folder it scans, and its
    # default rules skip some file names: a harness must not be able to switch a rule off.
    repo = repo_with(tmp_path)
    log = tmp_path / "scans.log"
    secret = token()

    done = run(
        repo,
        {
            ".gitleaksignore": f"{secret}\n".encode(),
            ".gitleaks.toml": b"title = 'x'\n",
            "go.sum": b"a\n",
        },
        env={"FAKE_GITLEAKS_LOG": str(log)},
    )

    assert done.returncode == 0, done.stderr
    scanned = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert scanned, "the scanner never ran"
    names = {name for call in scanned for name in call}
    assert names, scanned
    assert not names & {".gitleaksignore", ".gitleaks.toml", "go.sum"}, names
    run_dir, _, _, _ = only_run(repo)
    # The fake, like gitleaks, obeys a `.gitleaksignore` in the folder it scans: only the neutral
    # names keep this one from switching the finding off.
    assert (run_dir / "channels" / ".gitleaksignore").read_bytes() == b"[REDACTED:github-pat]\n"


def test_an_inline_allow_comment_does_not_keep_a_secret(tmp_path):
    # gitleaks skips a line marked `gitleaks:allow`; only the repo's allow-list may keep a finding.
    repo = repo_with(tmp_path)
    secret = token()

    done = run(repo, {"events.csv": f"key={secret} # gitleaks:allow\n".encode()})

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert (
        run_dir / "channels" / "events.csv"
    ).read_bytes() == b"key=[REDACTED:github-pat] # gitleaks:allow\n"
    assert record["end"]["channels"]["events"]["redaction"]["removed"] == [
        {"rule": "github-pat", "line": 1}
    ]


REAL_GITLEAKS = shutil.which("gitleaks")


# CI installs a pinned gitleaks and sets REQUIRE_REAL_GITLEAKS (skills-tests.yml): there a
# missing gitleaks fails this test instead of skipping it.
@pytest.mark.skipif(
    REAL_GITLEAKS is None and not os.environ.get("REQUIRE_REAL_GITLEAKS"),
    reason="gitleaks is not installed on this device: the real-scanner check did not "
    "run (the fake-scanner tests above still ran)",
)
def test_the_real_gitleaks_removes_a_planted_token(tmp_path):
    assert REAL_GITLEAKS, "REQUIRE_REAL_GITLEAKS is set, but gitleaks is not on PATH"
    repo = repo_with(tmp_path)
    secret = token()

    done = run(
        repo, {"events.csv": f"t,value\n0,{secret}\n".encode()}, env={"EXP_GITLEAKS": REAL_GITLEAKS}
    )

    assert done.returncode == 0, done.stderr
    # The real `gitleaks version` output reads as a version at or past the minimum: no warning.
    assert "exp run: warning:" not in done.stderr.split(" in-flight ")[0], done.stderr
    run_dir, record, _, _ = only_run(repo)
    stored = (run_dir / "channels" / "events.csv").read_bytes()
    assert secret.encode() not in stored
    assert stored == b"t,value\n0,[REDACTED:github-pat]\n"
    redaction = record["end"]["channels"]["events"]["redaction"]
    assert redaction["removed"] == [{"rule": "github-pat", "line": 2}]
    assert re.fullmatch(r"gitleaks \d+\.\d+\.\d+", redaction["scanner"]), redaction["scanner"]


@pytest.mark.parametrize("version", ["8.18.4", "v8.18.4", "8.9.0", "7.6.1"])
def test_a_gitleaks_older_than_the_dir_subcommand_is_warned_about_at_the_start(tmp_path, version):
    # `gitleaks dir` arrived in 8.19.0 (gitleaks release v8.19.0, gitleaks#1504); an older one
    # fails every scan, so every channel stays local. 8.9.0 sorts after 8.19.0 as text.
    repo = repo_with(tmp_path)

    done = run(repo, {"events.csv": b"t\n0\n"}, env={"FAKE_GITLEAKS_VERSION": version})

    assert done.returncode == 0, done.stderr
    start = done.stderr.split(" in-flight ")[0]
    shown = version.lstrip("v")
    assert (
        f"exp run: warning: gitleaks {shown} is older than 8.19.0, the first with the `dir` subcommand"
        in start
    )


@pytest.mark.parametrize("version", ["8.19.0", "8.30.1", "v8.20.0", "9.0.0"])
def test_a_gitleaks_with_the_dir_subcommand_gets_no_warning(tmp_path, version):
    repo = repo_with(tmp_path)

    done = run(repo, {"events.csv": b"t\n0\n"}, env={"FAKE_GITLEAKS_VERSION": version})

    assert done.returncode == 0, done.stderr
    assert "exp run: warning:" not in done.stderr.split(" in-flight ")[0], done.stderr


def test_a_gitleaks_whose_version_cannot_be_read_is_warned_about_at_the_start(tmp_path):
    # A source build prints no version; whether it has `dir` cannot be told before a scan fails.
    repo = repo_with(tmp_path)

    done = run(
        repo,
        {"events.csv": b"t\n0\n"},
        env={"FAKE_GITLEAKS_VERSION": "version is set by build process"},
    )

    assert done.returncode == 0, done.stderr
    start = done.stderr.split(" in-flight ")[0]
    assert (
        "exp run: warning: could not read the gitleaks version (version is set by build process)"
        in start
    )


# A channel that cannot be scanned -----------------------------------------------------------------------------------------


def test_a_channel_the_scanner_cannot_read_stays_local_and_the_record_says_so(tmp_path):
    repo = repo_with(tmp_path)
    frames = b"\x00\x01\x02binary frame\xff\xfe"

    done = run(repo, {"frames.bin": frames, "events.csv": b"t\n0\n"})

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert not (run_dir / "channels" / "frames.bin").exists()
    assert (run_dir / "unplaced" / "frames.bin").read_bytes() == frames
    entry = record["end"]["channels"]["frames"]
    assert entry["path"] == "unplaced/frames.bin"
    assert entry["sha256"] == sha(frames)
    assert entry["unplaced"]["store"] == "run-folder"
    assert entry["unplaced"]["reason"] == "not scannable: not UTF-8 text"
    untracked = git(repo, "status", "--porcelain", "--untracked-files=all")
    assert "channels/events.csv" in untracked, untracked  # the listing does show the run folder
    assert "unplaced/frames.bin" not in untracked, "git ignores what stays local"
    # The text channel next to it goes into the run folder as before.
    assert record["end"]["channels"]["events"]["path"] == "channels/events.csv"
    assert exp(repo, "check").returncode == 0


def test_without_a_scanner_no_channel_leaves_the_device_and_the_start_says_so(tmp_path):
    repo = repo_with(tmp_path)
    missing = tmp_path / "no-such-gitleaks.exe"

    done = run(
        repo, {"events.csv": b"t\n0\n"}, stdout=b"hello\n", env={"EXP_GITLEAKS": str(missing)}
    )

    assert done.returncode == 0, done.stderr
    assert "exp run: warning: no secret scanner" in done.stderr.split(" in-flight ")[0]
    assert f"EXP_GITLEAKS={missing}" in done.stderr, (
        "the person at the device sees what the variable holds"
    )
    run_dir, record, _, _ = only_run(repo)
    assert sorted(p.name for p in (run_dir / "channels").iterdir()) == ["stderr.none"]
    reason = "not scanned: no secret scanner (EXP_GITLEAKS names no file on this device)"
    for name in ("events", "stdout"):
        assert record["end"]["channels"][name]["unplaced"]["reason"] == reason, name
        assert (run_dir / record["end"]["channels"][name]["path"]).is_file()


def test_a_scanner_that_fails_keeps_every_scanned_channel_local(tmp_path):
    repo = repo_with(tmp_path)

    done = run(repo, {"events.csv": b"t\n0\n"}, env={"FAKE_GITLEAKS_FAIL": "1"})

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert (
        record["end"]["channels"]["events"]["unplaced"]["reason"]
        == "not scanned: gitleaks failed (exit 7)"
    )
    assert not (run_dir / "channels" / "events.csv").exists()


def test_a_scanner_that_cannot_start_keeps_every_channel_local_and_the_run_ends(tmp_path):
    repo = repo_with(tmp_path)
    not_a_program = tmp_path / "gitleaks.txt"
    not_a_program.write_text("not a program\n", encoding="utf-8")
    secret = token()

    done = run(
        repo, {"events.csv": f"{secret}\n".encode()}, env={"EXP_GITLEAKS": str(not_a_program)}
    )

    assert done.returncode == 0, done.stderr
    assert "Traceback" not in done.stderr, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert record["status"] == "finished", record["status"]
    reason = record["end"]["channels"]["events"]["unplaced"]["reason"]
    assert reason.startswith("not scanned: gitleaks could not start ("), reason
    assert not (run_dir / "channels" / "events.csv").exists()


def test_a_channel_written_after_the_scan_stays_local(tmp_path):
    repo = repo_with(tmp_path)
    secret = token()
    env = {
        "FAKE_GITLEAKS_LATE": str(repo / "experiments" / "runs"),
        "FAKE_GITLEAKS_LATE_TEXT": f"{secret}\n",
    }

    done = run(repo, {"events.csv": b"t\n0\n"}, env=env)

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert not (run_dir / "channels" / "late.txt").exists()
    entry = record["end"]["channels"]["late"]
    assert entry["path"] == "unplaced/late.txt"
    assert (
        entry["unplaced"]["reason"] == "not stored: the channel was written after the secret scan"
    )
    assert record["end"]["channels"]["events"]["path"] == "channels/events.csv"


def test_a_channel_kept_local_keeps_its_key_next_to_a_namesake(tmp_path):
    repo = repo_with(tmp_path)

    done = run(repo, {"events.csv": b"t\n0\n", "events.bin": b"\x00\x01"})

    assert done.returncode == 0, done.stderr
    _, record, _, _ = only_run(repo)
    channels = record["end"]["channels"]
    assert channels["events.bin"]["path"] == "unplaced/events.bin"
    assert channels["events.csv"]["path"] == "channels/events.csv"
    assert "events" not in channels


def test_a_channel_kept_local_is_budgeted_like_any_other(tmp_path):
    repo = repo_with(tmp_path, SETTINGS + "\n[storage.budget]\nexploratory = 8\n")
    frames = b"\x00" * 64

    done = run(repo, {"frames.bin": frames})

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    entry = record["end"]["channels"]["frames"]
    assert entry["refused"] is True
    assert entry["budget"]["action"] == "refused" and entry["budget"]["original_sha256"] == sha(
        frames
    )
    assert not (run_dir / "unplaced" / "frames.bin").exists()


def test_a_finding_left_after_redaction_keeps_the_channel_local(tmp_path):
    repo = repo_with(tmp_path)
    secret = token()

    done = run(repo, {"events.csv": f"{secret}\n".encode()}, env={"FAKE_GITLEAKS_BAD_SECRET": "1"})

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    entry = record["end"]["channels"]["events"]
    assert entry["unplaced"]["reason"] == "not stored: a finding was still there after redaction"
    assert not (run_dir / "channels" / "events.csv").exists()


def test_a_repo_that_keeps_experiments_local_scans_nothing(tmp_path):
    settings = (
        SETTINGS.replace('runs_dir = "experiments/runs"', 'runs_dir = "data/runs"').replace(
            'index_dir = "experiments/index"', 'index_dir = "data/index"'
        )
        + "\n[storage]\nsummary_in_git = false\n"
    )
    repo = make_repo(
        tmp_path, settings, files={"redact_harness.py": HARNESS, ".gitignore": "data/\n"}
    )
    log = tmp_path / "scans.log"
    secret = token()
    frames = b"\x00binary"

    done = run(
        repo,
        {"frames.bin": frames},
        stdout=f"{secret}\n".encode(),
        env={"FAKE_GITLEAKS_LOG": str(log)},
    )

    assert done.returncode == 0, done.stderr
    assert not log.exists(), "nothing leaves the device, so nothing is scanned"
    run_dir = next((repo / "data" / "runs").iterdir())
    assert (run_dir / "channels" / "frames.bin").read_bytes() == frames
    assert (run_dir / "channels" / "stdout.txt").read_bytes() == f"{secret}\n".encode()


# What the record hashes -----------------------------------------------------------------------------------------


def test_the_record_hash_is_over_the_redacted_bytes_in_the_store(tmp_path):
    settings = SETTINGS + "\n[storage]\n" + '[storage.route]\nevents = "personal"\n' + STORES
    repo = repo_with(tmp_path, settings)
    env, personal, _ = stores(tmp_path)
    secret = token()

    done = run(repo, {"events.csv": f"a,{secret}\nb,2\n".encode()}, env=env)

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    stored = (personal / run_dir.name / "channels" / "events.csv").read_bytes()
    assert stored == b"a,[REDACTED:github-pat]\nb,2\n"
    entry = record["end"]["channels"]["events"]
    assert entry["sha256"] == sha(stored)
    assert entry["bytes"] == len(stored)
    lookup = exp(repo, "lookup", "q-key", env=env)
    assert lookup.returncode == 0, lookup.stdout
    assert lookup.stdout.splitlines()[-1] == "exp lookup: q-key: 1 run, 0 problems"


# Personal channels -----------------------------------------------------------------------------------------

PERSONAL = ("agent_prompts", "tool_output", "listening_history")  # exp_redact.PERSONAL, spelled out


def test_agent_prompts_tool_output_and_listening_history_go_only_to_the_personal_store(tmp_path):
    # Every other channel goes to the shared store (heavy_bytes = 0), and the route tries to keep one
    # personal channel in git: neither may hold a personal channel.
    settings = SETTINGS + (
        '\n[storage]\nraw_store = "shared"\nheavy_bytes = 0\n'
        '[storage.route]\nagent_prompts = "run-folder"\nstdout = "run-folder"\n'
        + STORES
        + '\n[redaction]\npersonal_store = "personal"\n'
    )
    repo = repo_with(tmp_path, settings)
    env, personal, shared = stores(tmp_path)
    files = {f"{name}.jsonl": f'{{"n": "{name}"}}\n'.encode() for name in PERSONAL}

    done = run(repo, {**files, "events.csv": b"t\n0\n"}, stdout=b"done\n", env=env)

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    channels = record["end"]["channels"]
    for name in PERSONAL:
        assert channels[name]["store"] == "personal", (name, channels[name])
        assert (personal / run_dir.name / "channels" / f"{name}.jsonl").read_bytes() == files[
            f"{name}.jsonl"
        ]
    assert channels["events"]["store"] == "shared"
    assert sorted(p.name for p in (shared / run_dir.name / "channels").iterdir()) == ["events.csv"]
    assert sorted(p.name for p in (run_dir / "channels").iterdir()) == ["stderr.none", "stdout.txt"]


def test_with_no_personal_store_a_personal_channel_stays_local(tmp_path):
    repo = repo_with(tmp_path)

    done = run(repo, {"tool_output.txt": b"ran ls\n"})

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    entry = record["end"]["channels"]["tool_output"]
    assert entry["path"] == "unplaced/tool_output.txt"
    assert entry["unplaced"]["reason"] == (
        "not stored: agent prompts, tool output and listening history go only to the personal store, "
        "and experiments/exp.toml [redaction] sets no personal_store"
    )
    assert not (run_dir / "channels" / "tool_output.txt").exists()


def test_a_personal_store_that_is_not_a_store_is_refused_before_the_run(tmp_path):
    repo = repo_with(tmp_path, SETTINGS + '\n[redaction]\npersonal_store = "personal"\n')

    done = run(repo, {"events.csv": b"t\n0\n"})

    assert done.returncode == 2
    assert done.stderr.strip() == (
        "exp run: experiments/exp.toml [redaction]: personal_store 'personal' is not a store in [storage.stores]"
    )
    assert not (repo / "experiments" / "runs").exists()


def test_a_redaction_setting_that_is_not_a_table_is_refused_before_the_run(tmp_path):
    repo = repo_with(tmp_path, "redaction = 1\n" + SETTINGS)

    done = run(repo, {"events.csv": b"t\n0\n"})

    assert done.returncode == 2
    assert (
        done.stderr.strip()
        == "exp run: experiments/exp.toml [redaction]: redaction must be a table"
    )
    assert not (repo / "experiments" / "runs").exists()
