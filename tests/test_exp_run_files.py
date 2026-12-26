"""Run-folder files that are not channels.

`exp run` scans and places the files at the top of a run's `channels/`. Anything else
a harness writes into the git-tracked run folder (a file under `channels/<sub>/`, a file beside
`channels/`, a file it drops into `unplaced/`, a changed criterion copy, an empty-channel marker
holding other bytes) must not reach git unscanned: it is kept in the run folder's git-ignored
`unplaced/` and named in the record (`end.stray`, or the channel's `unplaced` entry).

Each test runs the real CLI in a throwaway git repo (`exp_repo.py`), with the fake scanner every
`exp` call gets. Every secret is a random `ghp_` token made at test time, never a real one.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import socket
import string
import sys
from pathlib import Path

import pytest
from exp_repo import EXP_DIR, SETTINGS, exp, git, make_repo, only_run

# Writes each spec file at its path relative to the run folder, and each link as a directory link.
HARNESS = """import json, os, pathlib, sys

run_dir = pathlib.Path(os.environ["EXP_RUN_DIR"])
spec = json.loads(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"))
for rel, body in spec.get("files", {}).items():
    path = run_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes.fromhex(body))
for rel, target in spec.get("links", {}).items():
    (run_dir / rel).parent.mkdir(parents=True, exist_ok=True)
    os.symlink(target, run_dir / rel, target_is_directory=True)
for rel, target in spec.get("junctions", {}).items():
    import _winapi
    (run_dir / rel).parent.mkdir(parents=True, exist_ok=True)
    _winapi.CreateJunction(target, str(run_dir / rel))
"""

NOT_A_CHANNEL = "not a channel: only the files at the top of channels/ are scanned and placed"


def is_junction(path: Path) -> bool:
    return hasattr(os.path, "isjunction") and os.path.isjunction(path)  # Python 3.12 and later


def token() -> str:
    """A fresh fake GitHub token: matches gitleaks' github-pat rule, belongs to nobody."""
    alphabet = string.ascii_letters + string.digits
    return "ghp_" + "".join(secrets.choice(alphabet) for _ in range(36))


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def run(
    tmp_path: Path,
    files: dict[str, bytes],
    links: dict[str, str] | None = None,
    criterion: bool = False,
    junctions: dict[str, str] | None = None,
    repo_files: dict[str, str] | None = None,
):
    """`exp run` over a harness that writes exactly these run-folder files; the repo and the result."""
    repo = make_repo(tmp_path, SETTINGS, files={"files_harness.py": HARNESS})
    for name, text in (
        repo_files or {}
    ).items():  # untracked: `git add .` would take them, and a leak with them
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    spec = tmp_path / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "files": {k: v.hex() for k, v in files.items()},
                "links": links or {},
                "junctions": junctions or {},
            }
        ),
        encoding="utf-8",
    )
    extra = ["--criterion", "criterion.md"] if criterion else []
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
        *extra,
        "--",
        sys.executable,
        "files_harness.py",
        str(spec),
    ]
    return repo, exp(repo, *args)


def addable(repo: Path) -> dict[str, bytes]:
    """Every file `git add .` would pick up now: untracked and not ignored, with its bytes."""
    names = git(repo, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    out = {name: (repo / name).read_bytes() for name in names if name and (repo / name).is_file()}
    assert any(name.endswith("/record.json") for name in out), (
        out
    )  # the listing does see the run folder
    return out


def assert_no_secret_reaches_git(repo: Path, secret: str) -> None:
    leaked = [name for name, data in addable(repo).items() if secret.encode() in data]
    assert leaked == [], leaked


def stray(path: str, data: bytes, reason: str = NOT_A_CHANNEL, root: str = "stray") -> dict:
    return {
        "from": path,
        "path": f"unplaced/{root}/{path}",
        "bytes": len(data),
        "sha256": sha(data),
        "reason": reason,
        "host": socket.gethostname(),
    }


def can_symlink(tmp_path: Path) -> None:
    """Skip where a directory symlink cannot be made (Windows without the right); CI's Linux can."""
    probe = tmp_path / "probe-link"
    try:
        os.symlink(tmp_path, probe, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"cannot create a symlink here: {exc}")
    probe.unlink()


def warning(path: str) -> str:
    return f"exp run: {path} is not a channel; kept out of git in unplaced/stray/{path} on {socket.gethostname()}"


def test_a_file_in_a_channels_subfolder_is_kept_out_of_git_and_named_in_the_record(tmp_path):
    secret = token()
    nested = f"key={secret}\n".encode()

    repo, done = run(
        tmp_path, {"channels/trial-01/events.csv": nested, "channels/events.csv": b"t\n0\n"}
    )

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert not (run_dir / "channels" / "trial-01").exists()
    assert (
        run_dir / "unplaced" / "stray" / "channels" / "trial-01" / "events.csv"
    ).read_bytes() == nested
    assert record["end"]["stray"] == [stray("channels/trial-01/events.csv", nested)]
    assert warning("channels/trial-01/events.csv") in done.stderr.splitlines()
    assert_no_secret_reaches_git(repo, secret)
    # The top-level channel beside it is placed as before, and the record still checks clean.
    assert record["end"]["channels"]["events"]["path"] == "channels/events.csv"
    assert exp(repo, "check").returncode == 0


def test_a_file_outside_channels_is_kept_out_of_git_and_named_in_the_record(tmp_path):
    secret = token()
    notes, plot = f"{secret}\n".encode(), b"x,y\n1,2\n"

    repo, done = run(tmp_path, {"notes.txt": notes, "plots/a.txt": plot}, criterion=True)

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert record["end"]["stray"] == [stray("notes.txt", notes), stray("plots/a.txt", plot)]
    for path in ("notes.txt", "plots/a.txt"):
        assert warning(path) in done.stderr.splitlines(), path
        assert not (run_dir / path).exists(), path
    assert not (run_dir / "plots").exists()
    assert_no_secret_reaches_git(repo, secret)
    # The wrapper's own files stay: the record and the unchanged criterion copy.
    assert (run_dir / "criterion.md").is_file()
    assert record["start"]["criterion"]["copy"] == "criterion.md"


def test_a_file_the_harness_drops_into_unplaced_is_kept_out_of_git(tmp_path):
    # No channel is kept local here, so the wrapper never writes `unplaced/.gitignore` itself; and
    # the harness's own `.gitignore` there ignores nothing. Its `unplaced/stray/notes.txt` sits
    # where its `notes.txt` is moved to: neither may overwrite the other.
    secret = token()
    leak, ignore, old, notes = f"{secret}\n".encode(), b"# ignores nothing\n", b"old\n", b"new\n"

    repo, done = run(
        tmp_path,
        {
            "unplaced/leak.txt": leak,
            "unplaced/.gitignore": ignore,
            "unplaced/stray/notes.txt": old,
            "notes.txt": notes,
        },
    )

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert record["end"]["stray"] == [
        stray("notes.txt", notes),
        stray("unplaced/.gitignore", ignore),
        stray("unplaced/leak.txt", leak),
        stray("unplaced/stray/notes.txt", old),
    ]
    for entry in record["end"]["stray"]:
        assert sha((run_dir / entry["path"]).read_bytes()) == entry["sha256"], entry["from"]
    assert (run_dir / "unplaced" / ".gitignore").read_bytes().strip() == b"*"
    assert_no_secret_reaches_git(repo, secret)


def test_a_criterion_copy_the_harness_changes_is_kept_out_of_git(tmp_path):
    secret = token()
    changed = f"# Criterion\n\n{secret}\n".encode()

    repo, done = run(tmp_path, {"criterion.md": changed}, criterion=True)

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert record["end"]["stray"] == [
        stray("criterion.md", changed, "the criterion's copy changed during the run")
    ]
    assert not (run_dir / "criterion.md").exists()
    assert_no_secret_reaches_git(repo, secret)


def test_an_empty_marker_holding_other_bytes_is_kept_out_of_git(tmp_path):
    secret = token()

    repo, done = run(
        tmp_path,
        {"channels/events.none": f"{secret}\n".encode(), "channels/other.none": b"0 events\n"},
    )

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    channels = record["end"]["channels"]
    assert channels["events"]["path"] == "unplaced/events.none"
    assert (
        channels["events"]["unplaced"]["reason"]
        == 'not stored: an empty-channel marker holding more than "0 events"'
    )
    assert channels["other"] == {"path": "channels/other.none", "events": 0}
    assert (run_dir / "channels" / "other.none").is_file()
    # The wrapper's own `unplaced/.gitignore`, written for the kept marker, is not a stray file.
    assert "stray" not in record["end"], record["end"]["stray"]
    assert_no_secret_reaches_git(repo, secret)


def test_a_linked_folder_in_channels_is_kept_out_of_git_and_named_in_the_record(tmp_path):
    can_symlink(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()

    repo, done = run(tmp_path, {}, links={"channels/linked": str(outside)})

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert record["end"]["stray"] == [
        {
            "from": "channels/linked",
            "path": "unplaced/stray/channels/linked",
            "symlink": True,
            "reason": NOT_A_CHANNEL,
            "host": socket.gethostname(),
        }
    ]
    assert not os.path.lexists(run_dir / "channels" / "linked")
    assert os.path.islink(run_dir / "unplaced" / "stray" / "channels" / "linked")
    assert not any(name.endswith("linked") for name in addable(repo))


@pytest.mark.parametrize("kind", ["symlink", "junction"])
@pytest.mark.parametrize("where, root", [("unplaced", "stray"), ("unplaced/stray", "stray-1")])
def test_a_linked_unplaced_folder_does_not_carry_a_secret_out_of_the_run_folder(
    tmp_path, kind, where, root
):
    # A link the harness makes at unplaced/ or unplaced/stray/ would take every stray file through it,
    # into a git-tracked folder elsewhere in the repo.
    if kind == "junction" and sys.platform != "win32":
        pytest.skip("a junction is a Windows link")
    if kind == "symlink":
        can_symlink(tmp_path)
    secret = token()
    notes = f"key={secret}\n".encode()
    marker = f"0 events {secret}\n".encode()  # a channel placement keeps local, in unplaced/
    elsewhere = tmp_path / "repo" / "elsewhere"
    link = {where: str(elsewhere)}

    repo, done = run(
        tmp_path,
        {"notes.txt": notes, "channels/events.none": marker},
        repo_files={"elsewhere/keep.txt": "kept\n"},
        **({"links": link} if kind == "symlink" else {"junctions": link}),
    )

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert [p.name for p in elsewhere.rglob("*")] == ["keep.txt"]
    assert_no_secret_reaches_git(repo, secret)
    unplaced = run_dir / "unplaced"
    assert unplaced.is_dir() and not unplaced.is_symlink() and not is_junction(unplaced)
    assert record["end"]["channels"]["events"]["path"] == "unplaced/events.none"
    assert (unplaced / "events.none").read_bytes() == marker
    assert (unplaced / root / "notes.txt").read_bytes() == notes
    moved = unplaced / root / where
    assert moved.is_symlink() or is_junction(moved)
    assert record["end"]["stray"] == [
        stray("notes.txt", notes, root=root),
        {
            "from": where,
            "path": f"unplaced/{root}/{where}",
            "symlink": True,
            "reason": NOT_A_CHANNEL,
            "host": socket.gethostname(),
        },
    ]


def test_a_link_inside_unplaced_stray_is_moved_before_any_file_goes_through_it(tmp_path):
    can_symlink(tmp_path)
    secret = token()
    nested = f"key={secret}\n".encode()
    deep = "channels/trial-01/a-name-longer-than-the-link-path.csv"
    elsewhere = tmp_path / "repo" / "elsewhere"

    repo, done = run(
        tmp_path,
        {deep: nested, "unplaced/stray/kept.txt": b"k\n"},
        links={"unplaced/stray/channels": str(elsewhere)},
        repo_files={"elsewhere/keep.txt": "kept\n"},
    )

    assert done.returncode == 0, done.stderr
    run_dir, record, _, _ = only_run(repo)
    assert [p.name for p in elsewhere.rglob("*")] == ["keep.txt"]
    assert (run_dir / "unplaced" / "stray" / deep).read_bytes() == nested  # moved, not deleted
    assert (run_dir / "unplaced" / "stray" / "unplaced" / "stray" / "channels").is_symlink()
    assert_no_secret_reaches_git(repo, secret)


def test_a_link_that_appears_during_the_walk_carries_nothing_out(tmp_path, monkeypatch):
    can_symlink(tmp_path)
    run_dir, outside = tmp_path / "run", tmp_path / "outside"
    outside.mkdir()
    leak = run_dir / "notes.txt"
    leak.parent.mkdir()
    leak.write_text(f"key={token()}\n", encoding="utf-8")
    walk = os.walk

    def walk_then_link(top, *args, **kwargs):  # a process the harness left running makes the link
        yield from walk(top, *args, **kwargs)
        (run_dir / "unplaced").mkdir(exist_ok=True)
        os.symlink(outside, run_dir / "unplaced" / "stray", target_is_directory=True)

    monkeypatch.setattr(os, "walk", walk_then_link)
    found = keep_stray(monkeypatch, run_dir, {})

    assert list(outside.iterdir()) == []
    assert not leak.exists()
    assert [(e["from"], e.get("removed")) for e in found] == [("notes.txt", True)]


def keep_stray(monkeypatch, run_dir: Path, channels: dict) -> list[dict]:
    """`keep_stray` called directly, as `exp run` calls it once the channels are placed."""
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_redact

    (run_dir / "record.json").write_text("{}\n", encoding="utf-8")
    return exp_redact.keep_stray(run_dir, {"start": {}, "end": {"channels": channels}})


def test_a_file_that_cannot_be_moved_is_deleted_rather_than_left_for_git(
    tmp_path, monkeypatch, capsys
):
    run_dir = tmp_path / "run"
    leak = run_dir / "channels" / "trial-01" / "events.csv"
    leak.parent.mkdir(parents=True)
    leak.write_text(f"key={token()}\n", encoding="utf-8")
    replace = os.replace

    def held_open(src, dst):  # as Windows refuses to move a file another process holds open
        if Path(src) == leak:
            raise PermissionError("held open")
        return replace(src, dst)

    monkeypatch.setattr(os, "replace", held_open)
    found = keep_stray(monkeypatch, run_dir, {})

    assert not leak.exists()
    assert found == [
        {
            "from": "channels/trial-01/events.csv",
            "removed": True,
            "error": "held open",
            "reason": NOT_A_CHANNEL,
            "host": socket.gethostname(),
        }
    ]
    assert "channels/trial-01/events.csv" in capsys.readouterr().err


@pytest.mark.parametrize("deletable", [True, False])
def test_a_stray_file_error_keeps_the_device_path_out_of_the_record(
    tmp_path, monkeypatch, capsys, deletable
):
    run_dir = tmp_path / "run"
    leak = run_dir / "notes.txt"
    leak.parent.mkdir()
    leak.write_text("x\n", encoding="utf-8")
    replace = os.replace

    def refused(src, dst):
        if Path(src) == leak:
            raise PermissionError(13, "Permission denied", str(src), None, str(dst))
        return replace(src, dst)

    monkeypatch.setattr(os, "replace", refused)
    if not deletable:
        monkeypatch.syspath_prepend(str(EXP_DIR))
        import exp_redact

        def held(path):
            raise PermissionError(13, "Permission denied", str(path))

        monkeypatch.setattr(exp_redact, "remove_file", held)
    (found,) = keep_stray(monkeypatch, run_dir, {})

    assert found["error"] == (
        "Permission denied" if deletable else "Permission denied; delete: Permission denied"
    )
    assert repr(str(leak)) in capsys.readouterr().err, (
        "the path is still said to the person at the device"
    )


def test_a_channel_file_the_record_does_not_place_is_kept_out_of_git(tmp_path, monkeypatch):
    # One written after placement listed the folder, and one whose placement failed outright.
    run_dir = tmp_path / "run"
    (run_dir / "channels").mkdir(parents=True)
    for name in ("placed.csv", "failed.csv", "late.csv"):
        (run_dir / "channels" / name).write_text("t\n0\n", encoding="utf-8")
    channels = {
        "placed": {"path": "channels/placed.csv", "bytes": 6},
        "failed": {"path": "channels/failed.csv", "error": "placement failed: disk full"},
    }

    found = keep_stray(monkeypatch, run_dir, channels)

    assert [e["from"] for e in found] == ["channels/failed.csv", "channels/late.csv"]
    assert sorted(p.name for p in (run_dir / "channels").iterdir()) == ["placed.csv"]
