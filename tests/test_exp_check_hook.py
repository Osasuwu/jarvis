"""The record checker as an advisory plugin hook.

Each finding has an enforcement level, only the confirmatory refusal in `exp run` blocks, and a hook
that cannot run says so visibly (D17). Every test runs the real command registered in
`hooks/hooks.json` through sh, with the stdin Claude Code sends a PostToolUse hook
(code.claude.com/docs/en/hooks.md), in a throwaway repo (`exp_repo.py`) and a temp memory store:
never the developer's own stores.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from exp_repo import EXP, EXP_DIR, REPO_ROOT, clean_env, exp, make_repo, only_run, run_args

HOOKS = REPO_ROOT / "hooks" / "hooks.json"
HOOK_FILE = "exp-check.py"
BASH = shutil.which("bash")
# Claude Code runs a command hook with `sh -c` on macOS and Linux (dash on Debian/Ubuntu, so the
# CI job) and Git Bash on Windows; running it under `sh` keeps bash-only syntax out of it.
SH = shutil.which("sh") or BASH
# `- <UTC time> · <host> · <repo or -> · `; a host name never starts with `-`, the empty fallback.
LOG_LINE = re.compile(r"- \d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ · [^\s·-][^\s·]* · [^\s·]+ · ")

pytestmark = pytest.mark.skipif(SH is None, reason="hook commands run under sh")


def registered(tool: str) -> str:
    """The exp-check command hooks.json runs after a call of this tool (its matcher lists the tool)."""
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["PostToolUse"]
    found = [
        h["command"]
        for entry in entries
        if tool in entry.get("matcher", "").split("|")
        for h in entry["hooks"]
        if HOOK_FILE in h["command"]
    ]
    assert len(found) == 1, f"one exp-check PostToolUse command for {tool}, got {len(found)}"
    return found[0]


def store_of(tmp_path: Path) -> Path:
    store = tmp_path / "store"
    (store / "memory").mkdir(parents=True, exist_ok=True)
    return store


def log_lines(store: Path) -> list[str]:
    log = store / "memory" / "exp-check" / "log.md"
    if not log.is_file():
        return []
    return [line for line in log.read_text(encoding="utf-8").splitlines() if line.startswith("- ")]


def run_hook(
    tmp_path: Path,
    tool: str,
    tool_input: dict,
    cwd: Path,
    plugin_root: Path = REPO_ROOT,
    path: str | None = None,
    raw: bytes | None = None,
) -> tuple[subprocess.CompletedProcess, dict | None]:
    payload = {
        "session_id": "test-session",
        "hook_event_name": "PostToolUse",
        "tool_name": tool,
        "tool_input": tool_input,
        "tool_response": {},
        "cwd": str(cwd),
    }
    env = {
        **clean_env(),
        "HOME": str(tmp_path / "home"),
        "USERPROFILE": str(tmp_path / "home"),
        "PYTHONUTF8": "1",
        "CLAUDE_PLUGIN_ROOT": plugin_root.as_posix(),
        "JARVIS_MEMORY_STORE": str(store_of(tmp_path)),
    }
    if path is not None:
        env["PATH"] = path
    proc = subprocess.run(
        [SH, "-c", registered(tool)],
        input=json.dumps(payload).encode() if raw is None else raw,
        capture_output=True,
        cwd=cwd,
        env=env,
        timeout=60,
    )
    out = proc.stdout.decode("utf-8").strip()
    return proc, (json.loads(out) if out else None)


def assert_never_blocks(proc: subprocess.CompletedProcess, out: dict | None) -> None:
    """Exit 0 (2 would feed stderr back as an error), no block decision, no stop."""
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    if out is not None:
        assert "decision" not in out, out
        assert out.get("continue", True) is True, out
        assert "stopReason" not in out, out


def shown(out: dict | None) -> tuple[str, str]:
    """(what the user sees, what the agent gets); the two must say the same."""
    assert out is not None, "the hook printed nothing"
    user = out["systemMessage"]
    agent = out["hookSpecificOutput"]["additionalContext"]
    assert out["hookSpecificOutput"]["hookEventName"] == "PostToolUse"
    assert agent == user
    return user, agent


def with_origin(repo: Path) -> Path:
    """Give the throwaway repo an `origin/HEAD` at its HEAD, so the commit-reachability part of the
    check runs and the repo's run commits are on the default branch."""
    for args in (
        ["update-ref", "refs/remotes/origin/master", "HEAD"],
        ["symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/master"],
    ):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    return repo


def real_run(tmp_path: Path, origin: bool = True):
    repo = make_repo(tmp_path)
    done = exp(repo, *run_args())
    assert done.returncode == 0, done.stderr
    if origin:
        with_origin(repo)
    return (repo, *only_run(repo))


def exp_call(sub: str) -> str:
    return f'python "{EXP.as_posix()}" {sub}'


# --- a record that violates the manifest gives a visible advisory finding ------------------


@pytest.mark.parametrize(
    ("tool", "make_input"),
    [
        ("Bash", lambda run_dir: {"command": exp_call("check")}),
        ("PowerShell", lambda run_dir: {"command": exp_call(f"verdict {run_dir.name} rejected")}),
        (
            "Edit",
            lambda run_dir: {
                "file_path": str(run_dir / "record.json"),
                "old_string": "a",
                "new_string": "b",
            },
        ),
        (
            "Write",
            lambda run_dir: {"file_path": str(run_dir / "channels" / "stderr.none"), "content": ""},
        ),
    ],
    ids=["bash-exp-check", "powershell-exp-verdict", "edit-record", "write-channel"],
)
def test_violating_record_shows_an_advisory_finding_to_user_and_agent(tmp_path, tool, make_input):
    repo, run_dir, *_ = real_run(tmp_path)
    (run_dir / "channels" / "stderr.none").unlink()

    proc, out = run_hook(tmp_path, tool, make_input(run_dir), cwd=repo)

    assert_never_blocks(proc, out)
    user, _ = shown(out)
    lines = user.splitlines()
    assert lines[0] == "exp-check: 1 advisory finding in 1 run (repo); nothing was blocked:"
    assert lines[1:] == [f"  [advisory] {run_dir.name}: missing-channel: stderr"]
    assert [line.split(" · ")[2:] for line in log_lines(store_of(tmp_path))] == [
        ["repo", "findings 1", "runs 1"]
    ]


def test_clean_runs_with_an_extra_channel_print_nothing_and_log_zero(tmp_path):
    # The harness writes `events.csv`, a channel the manifest does not list: extra channels are allowed.
    repo, run_dir, *_ = real_run(tmp_path)
    assert (run_dir / "channels" / "events.csv").is_file()

    proc, out = run_hook(tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo)

    assert_never_blocks(proc, out)
    assert out is None
    assert [line.split(" · ")[2:] for line in log_lines(store_of(tmp_path))] == [
        ["repo", "findings 0", "runs 1"]
    ]


def test_a_skipped_part_of_the_check_is_shown_even_with_no_findings(tmp_path):
    # No origin/HEAD: `exp check` skips commit reachability and says so; the hook must too.
    repo, *_ = real_run(tmp_path, origin=False)

    proc, out = run_hook(tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo)

    assert_never_blocks(proc, out)
    note = "commit reachability not checked: no origin/HEAD (set it: git remote set-head origin --auto)"
    assert shown(out)[0].splitlines() == [
        "exp-check: 0 advisory findings in 1 run (repo); nothing was blocked:",
        f"  [skipped] {note}",
    ]
    assert [line.split(" · ")[2:] for line in log_lines(store_of(tmp_path))] == [
        ["repo", "findings 0", "runs 1", f"skipped: {note}"]
    ]


def test_findings_past_ten_are_counted_not_listed(tmp_path):
    repo, run_dir, record, *_ = real_run(tmp_path)
    runs = run_dir.parent
    for i in range(11):
        twin = runs / f"{run_dir.name}-{i:02d}"
        shutil.copytree(run_dir, twin)
        (twin / "channels" / "stderr.none").unlink()

    proc, out = run_hook(tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo)

    assert_never_blocks(proc, out)
    lines = shown(out)[0].splitlines()
    # 11 runs with no index file and no stderr channel: 22 findings in 12 runs.
    assert lines[0] == "exp-check: 22 advisory findings in 12 runs (repo); nothing was blocked:"
    assert len(lines) == 12
    assert lines[11] == f"  ... and 12 more: {exp_call('check')}"


@pytest.mark.parametrize(
    ("tool", "tool_input"),
    [
        ("Bash", {"command": f'cat "{EXP.as_posix()}"'}),
        (
            "Bash",
            {"command": f"grep -n main {EXP.as_posix()} {(EXP_DIR / 'exp_check.py').as_posix()}"},
        ),
        ("Bash", {"command": "ls experiments"}),
        # The name passes the shell prefilter, so the hook itself must see it is outside experiments/.
        ("Edit", {"file_path": "docs/experiments.md", "old_string": "a", "new_string": "b"}),
    ],
    ids=["read-exp-py", "grep-exp-py", "ls-experiments", "edit-outside-experiments"],
)
def test_calls_that_do_not_touch_the_records_are_ignored(tmp_path, tool, tool_input):
    repo, run_dir, *_ = real_run(tmp_path)
    (run_dir / "channels" / "stderr.none").unlink()  # a finding the hook would show if it ran
    if "file_path" in tool_input:
        tool_input = {**tool_input, "file_path": str(repo / tool_input["file_path"])}

    proc, out = run_hook(tmp_path, tool, tool_input, cwd=repo)

    assert_never_blocks(proc, out)
    assert out is None
    assert log_lines(store_of(tmp_path)) == []


def test_edit_in_a_repo_that_never_adopted_the_layer_is_ignored(tmp_path):
    # An `experiments/` folder without `experiments/exp.toml`: not this layer, so no "could not run"
    # and no adoption-log line (a shell call to exp.py still reports, test_manifest_removed_...).
    repo = make_repo(tmp_path)
    (repo / "experiments" / "exp.toml").unlink()
    notes = repo / "experiments" / "notes.md"

    proc, out = run_hook(tmp_path, "Write", {"file_path": str(notes), "content": "x"}, cwd=repo)

    assert_never_blocks(proc, out)
    assert out is None
    assert log_lines(store_of(tmp_path)) == []


# --- channels with units and time base --------------------------------------------


def test_manifest_channel_without_unit_or_time_base_is_an_advisory_finding(tmp_path):
    settings = (
        'runs_dir = "experiments/runs"\nindex_dir = "experiments/index"\n\n'
        '[manifest]\ncontext = ["code_version"]\n\n'
        '[manifest.channels.stdout]\ntime_base = "none"\n\n'
        '[manifest.channels.stderr]\nunit = "text lines"\ntime_base = ""\n\n'
        '[manifest.channels.events]\nunit = "  "\ntime_base = "row"\n'
    )
    repo = with_origin(make_repo(tmp_path, settings=settings))

    proc, out = run_hook(tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo)

    assert_never_blocks(proc, out)
    lines = shown(out)[0].splitlines()
    assert lines[0] == "exp-check: 3 advisory findings in 0 runs (repo); nothing was blocked:"
    assert lines[1:] == [
        "  [advisory] experiments/exp.toml: manifest-incomplete: channel stdout has no unit",
        "  [advisory] experiments/exp.toml: manifest-incomplete: channel stderr has no time_base",
        "  [advisory] experiments/exp.toml: manifest-incomplete: channel events has no unit",
    ]


@pytest.mark.parametrize(
    ("manifest", "missing"),
    [
        (
            '[manifest]\ncontext = []\n\n[manifest.channels.stdout]\nunit = "text lines"\ntime_base = "none"\n',
            "context fields",
        ),
        ('[manifest]\ncontext = ["code_version"]\n', "channels"),
    ],
    ids=["no-context", "no-channels"],
)
def test_manifest_without_context_fields_or_channels_is_an_advisory_finding(
    tmp_path, manifest, missing
):
    # The manifest lists the minimum channels *and* context fields: each one on its own.
    settings = 'runs_dir = "experiments/runs"\nindex_dir = "experiments/index"\n\n' + manifest
    repo = with_origin(make_repo(tmp_path, settings=settings))

    proc, out = run_hook(tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo)

    assert_never_blocks(proc, out)
    assert shown(out)[0].splitlines()[1:] == [
        f"  [advisory] experiments/exp.toml: manifest-incomplete: lists no {missing}"
    ]


def test_the_example_manifest_is_complete(monkeypatch):
    """The settings file a repo starts from passes the manifest's own check."""
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_advisory

    manifest = exp_advisory.read_manifest(EXP_DIR / "placement" / "parser-bench.toml.example")
    assert manifest["channels"], "the example lists no channels"
    assert exp_advisory.check_manifest(manifest) == []


# --- D17: enforcement levels ----------------------------------------------------------------------


def test_every_checker_finding_is_advisory(monkeypatch):
    # The one blocking check, the confirmatory refusal, is `exp run`'s exit 3: test_exp_run.py.
    monkeypatch.syspath_prepend(str(EXP_DIR))
    import exp_advisory
    import exp_check

    cases = [*exp_check.CASES, *exp_advisory.MANIFEST_CASES]
    assert cases, "no checker cases to walk"
    assert {case: exp_advisory.level(case) for case in cases} == {
        case: "advisory" for case in cases
    }


# --- the hook says when it could not run ----------------------------------------------------


def assert_could_not_run(tmp_path, proc, out, reason: str) -> None:
    assert_never_blocks(proc, out)
    user, _ = shown(out)
    assert user == f"exp-check could not run: {reason}; the experiment records were not checked."
    lines = log_lines(store_of(tmp_path))
    assert len(lines) == 1 and lines[0].endswith(f" · could not run: {reason}"), lines
    assert LOG_LINE.match(lines[0]), f"time · host · repo fields malformed: {lines[0]}"


def test_manifest_removed_says_it_could_not_run(tmp_path):
    repo, *_ = real_run(tmp_path)
    (repo / "experiments" / "exp.toml").unlink()

    proc, out = run_hook(tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo)

    assert_could_not_run(
        tmp_path, proc, out, "no manifest: experiments/exp.toml is missing in repo"
    )


def test_manifest_parse_error_says_it_could_not_run(tmp_path):
    repo, *_ = real_run(tmp_path)
    (repo / "experiments" / "exp.toml").write_text("[manifest\ncontext = [", encoding="utf-8")

    proc, out = run_hook(tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo)

    assert_never_blocks(proc, out)
    user = shown(out)[0]
    # The rest of the line is tomllib's own message, which differs between Python versions.
    assert user.startswith("exp-check could not run: experiments/exp.toml: "), user
    assert user.endswith("; the experiment records were not checked."), user
    lines = log_lines(store_of(tmp_path))
    assert len(lines) == 1, lines
    fields = lines[0].split(" · ")
    assert fields[2] == "repo" and fields[3].startswith("could not run: experiments/exp.toml: "), (
        lines
    )


def plugin_copy(tmp_path: Path) -> Path:
    """The plugin's hook and experiment layer, copied, so a test can break one file of it."""
    root = tmp_path / "plugin"
    (root / "hooks").mkdir(parents=True)
    shutil.copy2(REPO_ROOT / "hooks" / HOOK_FILE, root / "hooks" / HOOK_FILE)
    shutil.copytree(
        EXP_DIR, root / "skills" / "experiment", ignore=shutil.ignore_patterns("__pycache__")
    )
    return root


def test_broken_checker_says_it_could_not_run(tmp_path):
    repo, *_ = real_run(tmp_path)
    plugin = plugin_copy(tmp_path)
    checker = plugin / "skills" / "experiment" / "exp_check.py"
    checker.write_text(
        checker.read_text(encoding="utf-8")
        + "\n\ndef check(settings, run_ids=None):\n    raise KeyError('runs_dir')\n",
        encoding="utf-8",
    )

    proc, out = run_hook(
        tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo, plugin_root=plugin
    )

    assert_could_not_run(tmp_path, proc, out, "the checker failed: KeyError: 'runs_dir'")


def test_checker_that_will_not_import_says_it_could_not_run(tmp_path):
    repo, *_ = real_run(tmp_path)
    plugin = plugin_copy(tmp_path)
    (plugin / "skills" / "experiment" / "exp_check.py").write_text(
        "import exp_no_such_module\n", encoding="utf-8"
    )

    proc, out = run_hook(
        tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo, plugin_root=plugin
    )

    assert_could_not_run(
        tmp_path,
        proc,
        out,
        "the checker failed: ModuleNotFoundError: No module named 'exp_no_such_module'",
    )


def test_hook_script_missing_says_it_could_not_run(tmp_path):
    repo, *_ = real_run(tmp_path)
    plugin = plugin_copy(tmp_path)
    (plugin / "hooks" / HOOK_FILE).unlink()
    (store_of(tmp_path) / "memory" / "exp-check").mkdir()

    proc, out = run_hook(
        tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo, plugin_root=plugin
    )

    assert_could_not_run(tmp_path, proc, out, "hooks/exp-check.py not found")


def test_hook_script_crash_says_it_could_not_run(tmp_path):
    repo, *_ = real_run(tmp_path)
    plugin = plugin_copy(tmp_path)
    (plugin / "hooks" / HOOK_FILE).write_text("import sys\nsys.exit(5)\n", encoding="utf-8")
    (store_of(tmp_path) / "memory" / "exp-check").mkdir()

    proc, out = run_hook(
        tmp_path, "Bash", {"command": exp_call("check")}, cwd=repo, plugin_root=plugin
    )

    assert_could_not_run(tmp_path, proc, out, "hooks/exp-check.py exited 5")


def path_without_python(tmp_path: Path) -> str:
    """A PATH with the few tools the wrapper uses (cat, date, hostname) and no python: one shim
    each, exec-ing the tool where the shell finds it (on Linux python3 sits in that same /usr/bin)."""
    shims = tmp_path / "no-python-path"
    shims.mkdir()
    for name in ("cat", "date", "hostname"):
        found = subprocess.run(
            [SH, "-c", f"command -v {name}"], capture_output=True, text=True, env=clean_env()
        )
        real = found.stdout.strip()
        assert found.returncode == 0 and real, f"{name} not found for the shim"
        shim = shims / name
        shim.write_bytes(f'#!/bin/sh\nexec "{real}" "$@"\n'.encode())
        shim.chmod(0o755)
    return str(shims)


def test_no_python_says_it_could_not_run(tmp_path):
    repo, *_ = real_run(tmp_path)
    (store_of(tmp_path) / "memory" / "exp-check").mkdir()

    proc, out = run_hook(
        tmp_path,
        "Bash",
        {"command": exp_call("check")},
        cwd=repo,
        path=path_without_python(tmp_path),
    )

    assert_could_not_run(tmp_path, proc, out, "no python on PATH")


@pytest.mark.parametrize(
    ("raw", "reason"),
    [
        (b'["exp.py check"]', "the hook input is not a JSON object: a JSON list, not an object"),
        (b"exp.py check {not json", "the hook input is not a JSON object: "),
    ],
    ids=["json-list", "not-json"],
)
def test_hook_input_that_is_not_a_json_object_says_it_could_not_run(tmp_path, raw, reason):
    repo, *_ = real_run(tmp_path)

    proc, out = run_hook(tmp_path, "Bash", {}, cwd=repo, raw=raw)

    assert_never_blocks(proc, out)
    user, _ = shown(out)
    assert user.startswith(f"exp-check could not run: {reason}"), user
    assert user.endswith("; the experiment records were not checked."), user
    lines = log_lines(store_of(tmp_path))
    assert len(lines) == 1 and f" · - · could not run: {reason}" in lines[0], lines
