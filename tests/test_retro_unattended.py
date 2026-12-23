"""`retro` unattended mode.

A scheduled task runs `retro` with nobody at the keyboard over a date window, grouped by repo,
one report per project in that project's memory directory. `sessions.py` picks the window's
sessions and the report paths; these tests build throwaway transcripts and git repos and run it.
The skill-text tests pin what only the text can carry: who may start it, and that an unattended
run asks nothing and changes nothing outbound.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "retro"
SKILL = SKILL_DIR / "SKILL.md"


def load():
    spec = importlib.util.spec_from_file_location("retro_sessions", SKILL_DIR / "sessions.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["retro_sessions"] = module
    spec.loader.exec_module(module)
    return module


rs = load()

END = date(2026, 11, 14)  # window 2026-11-08 .. 2026-11-14, UTC


def repo(path: Path, origin: str) -> Path:
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    subprocess.run(["git", "-C", str(path), "remote", "add", "origin", origin], check=True)
    return path


def transcript(projects: Path, name: str, cwd: Path, *stamps: str) -> Path:
    path = projects / "proj" / f"{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps({"type": "user", "cwd": str(cwd), "timestamp": s}) for s in stamps]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def run(projects: Path, store: Path, capsys) -> list[list[str]]:
    rs.main(["--end", END.isoformat(), "--projects-dir", str(projects), "--store", str(store)])
    return [line.split("\t") for line in capsys.readouterr().out.splitlines()]


def test_window_reads_only_sessions_inside_it(tmp_path, capsys):
    checkout = repo(tmp_path / "jarvis", "https://github.com/Osasuwu/jarvis.git")
    projects = tmp_path / "projects"
    inside = transcript(projects, "inside", checkout, "2026-11-08T00:00:00Z")
    edge = transcript(projects, "edge", checkout, "2026-11-14T23:59:59Z")
    transcript(projects, "before", checkout, "2026-11-07T23:59:59Z")
    transcript(projects, "after", checkout, "2026-11-15T00:00:00Z")
    rows = run(projects, tmp_path / "store", capsys)
    listed = {Path(r[1]) for r in rows if r[0] == "session"}
    assert listed == {inside, edge}
    assert [r[3] for r in rows if r[0] == "project"] == ["2 sessions"]


def test_each_repo_gets_one_report_in_its_own_memory_dir(tmp_path, capsys):
    store = tmp_path / "store"
    synced = store / "memory" / "osasuwu" / "jarvis"
    synced.mkdir(parents=True)
    jarvis = repo(tmp_path / "jarvis", "git@github.com:Osasuwu/Jarvis.git")
    other = repo(tmp_path / "other", "https://github.com/Osasuwu/other")
    projects = tmp_path / "projects"
    for n in range(2):
        transcript(projects, f"j{n}", jarvis, "2026-11-10T12:00:00Z")
    transcript(projects, "o", other, "2026-11-10T12:00:00Z")
    rows = run(projects, store, capsys)
    reports = {r[1]: Path(r[2]) for r in rows if r[0] == "project"}
    assert reports == {
        "osasuwu/jarvis": synced / "retro" / "2026-11-14.md",
        "osasuwu/other": projects
        / rs.project_key(str(other))
        / "memory"
        / "retro"
        / "2026-11-14.md",
    }


def test_deleted_worktree_resolves_to_its_main_checkout(tmp_path, capsys):
    checkout = repo(tmp_path / "service", "https://github.com/Octo-Org/service.git")
    gone = checkout / ".claude" / "worktrees" / "gone"
    projects = tmp_path / "projects"
    transcript(projects, "w", gone, "2026-11-10T12:00:00Z")
    rows = run(projects, tmp_path / "store", capsys)
    assert [r[1] for r in rows if r[0] == "project"] == ["octo-org/service"]


def groups(rows: list[list[str]]) -> dict[str, list[list[str]]]:
    """The `session` rows under each `project` key, and under `no-repo` for sessions outside any repo."""
    out: dict[str, list[list[str]]] = {}
    current = None
    for r in rows:
        if r[0] == "project":
            current = r[1]
        elif r[0] == "no-repo":
            current = "no-repo"
        if r[0] in ("project", "no-repo"):
            out[current] = []
        elif r[0] == "session":
            out[current].append(r)
    return out


def test_session_outside_any_repo_is_listed_under_no_repo(tmp_path, capsys):
    # The sweep reads every transcript a device has, repo or not.
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    projects = tmp_path / "projects"
    path = transcript(projects, "s", scratch, "2026-11-10T12:00:00Z", "2026-11-10T13:00:00Z")
    rows = run(projects, tmp_path / "store", capsys)
    assert [r for r in rows if r[0] == "project"] == []
    assert ["no-repo", "1 sessions"] in rows
    assert groups(rows)["no-repo"] == [
        [
            "session",
            str(path),
            "2026-11-10T12:00:00+00:00",
            "2026-11-10T13:00:00+00:00",
            str(path.stat().st_size),
            "main",
        ]
    ]


def subagent(
    projects: Path, session: str, name: str, cwd: Path, *stamps: str, nest: str = ""
) -> Path:
    """A subagent transcript as Claude Code lays it out: `<project>/<session>/subagents/[...]/agent-*.jsonl`."""
    path = projects / "proj" / session / "subagents" / nest / f"agent-{name}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps({"type": "user", "isSidechain": True, "cwd": str(cwd), "timestamp": s})
        for s in stamps
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_subagent_transcripts_are_listed_and_marked(tmp_path, capsys):
    # Subagent transcripts, workflow-nested ones included, each marked `subagent`;
    # a workflow's `journal.jsonl` is not a transcript.
    checkout = repo(tmp_path / "jarvis", "https://github.com/Osasuwu/jarvis.git")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    projects = tmp_path / "projects"
    parent = transcript(projects, "sid", checkout, "2026-11-10T12:00:00Z")
    child = subagent(projects, "sid", "a1", checkout, "2026-11-10T12:05:00Z")
    nested = subagent(
        projects, "sid", "a2", checkout, "2026-11-10T12:06:00Z", nest="workflows/wf_1"
    )
    journal = nested.parent / "journal.jsonl"
    journal.write_text(json.dumps({"timestamp": "2026-11-10T12:07:00Z"}) + "\n", encoding="utf-8")
    loose = subagent(projects, "other", "a3", scratch, "2026-11-10T12:08:00Z")
    rows = run(projects, tmp_path / "store", capsys)
    kinds = {k: {Path(r[1]): r[5] for r in v} for k, v in groups(rows).items()}
    assert kinds == {
        "osasuwu/jarvis": {parent: "main", child: "subagent", nested: "subagent"},
        "no-repo": {loose: "subagent"},
    }
    assert [r[3] for r in rows if r[0] == "project"] == ["3 sessions"]


# The read-up-to cursor. It sits beside the device's transcripts, outside
# the synced store; `transcript()` puts them in `<tmp>/projects`, so the cursor is `<tmp>/retro-cursor`.


def test_cursor_lists_exactly_the_transcripts_newer_than_it(tmp_path, capsys):
    # The cursor is older than the 7-day window: a week the run missed is still read.
    checkout = repo(tmp_path / "jarvis", "https://github.com/Osasuwu/jarvis.git")
    projects = tmp_path / "projects"
    (tmp_path / "retro-cursor").write_text("2026-11-01T12:00:00+00:00\n", encoding="utf-8")
    transcript(projects, "before", checkout, "2026-11-01T11:59:59Z")
    transcript(projects, "at", checkout, "2026-11-01T12:00:00Z")
    missed = transcript(projects, "missed", checkout, "2026-11-03T09:00:00Z")
    spans = transcript(projects, "spans", checkout, "2026-11-01T11:00:00Z", "2026-11-05T10:00:00Z")
    transcript(projects, "after-end", checkout, "2026-11-15T00:00:00Z")
    rows = run(projects, tmp_path / "store", capsys)
    listed = {Path(r[1]): r[2] for r in rows if r[0] == "session"}
    assert listed == {missed: "2026-11-03T09:00:00+00:00", spans: "2026-11-05T10:00:00+00:00"}
    assert rows[0] == ["window", "2026-11-01T12:00:00+00:00", "2026-11-15T00:00:00+00:00"]


def test_listing_leaves_the_cursor_and_advance_moves_it_to_the_newest_read(tmp_path, capsys):
    checkout = repo(tmp_path / "jarvis", "https://github.com/Osasuwu/jarvis.git")
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    projects = tmp_path / "projects"
    cursor = tmp_path / "retro-cursor"
    transcript(projects, "a", checkout, "2026-11-09T08:00:00Z", "2026-11-11T08:00:00Z")
    subagent(projects, "a", "x", checkout, "2026-11-11T09:30:00Z")
    transcript(projects, "b", scratch, "2026-11-12T07:15:00.250Z")
    rows = run(projects, tmp_path / "store", capsys)
    assert rows[-1] == ["cursor", "2026-11-12T07:15:00.250000+00:00", str(cursor)]
    assert not cursor.exists()  # a run that fails after the listing reads the same week again
    rs.main(["--advance", rows[-1][1], "--projects-dir", str(projects)])
    assert cursor.read_text(encoding="utf-8").strip() == "2026-11-12T07:15:00.250000+00:00"
    capsys.readouterr()
    again = run(projects, tmp_path / "store", capsys)
    assert [r for r in again if r[0] == "session"] == []
    assert again[-1] == ["cursor", "-", str(cursor)]


def test_advance_never_moves_the_cursor_back(tmp_path):
    projects = tmp_path / "projects"
    projects.mkdir()
    cursor = tmp_path / "retro-cursor"
    cursor.write_text("2026-11-12T00:00:00+00:00\n", encoding="utf-8")
    rs.main(["--advance", "2026-11-11T00:00:00+00:00", "--projects-dir", str(projects)])
    assert cursor.read_text(encoding="utf-8").strip() == "2026-11-12T00:00:00+00:00"


def test_advance_refuses_a_timestamp_without_a_timezone(tmp_path, capsys):
    # A naive cursor cannot be compared with the UTC record stamps: every later listing would crash.
    projects = tmp_path / "projects"
    projects.mkdir()
    with pytest.raises(SystemExit) as stop:
        rs.main(["--advance", "2026-11-12T00:00:00", "--projects-dir", str(projects)])
    assert stop.value.code == 2
    assert "timezone" in capsys.readouterr().err
    assert not (tmp_path / "retro-cursor").exists()


def test_explicit_days_read_a_fixed_window_whatever_the_cursor(tmp_path, capsys):
    checkout = repo(tmp_path / "jarvis", "https://github.com/Osasuwu/jarvis.git")
    projects = tmp_path / "projects"
    (tmp_path / "retro-cursor").write_text("2026-11-12T00:00:00+00:00\n", encoding="utf-8")
    early = transcript(projects, "early", checkout, "2026-11-09T00:00:00Z")
    rs.main(
        [
            "--end",
            END.isoformat(),
            "--days",
            "7",
            "--projects-dir",
            str(projects),
            "--store",
            str(tmp_path / "store"),
        ]
    )
    rows = [line.split("\t") for line in capsys.readouterr().out.splitlines()]
    assert [Path(r[1]) for r in rows if r[0] == "session"] == [early]
    # Advancing to a fixed window's newest would skip whatever lies between the cursor and the window.
    assert rows[-1][1] == "-"


def test_cursor_is_per_device_not_in_the_synced_store(tmp_path, capsys):
    # The store is the clone every device syncs; the cursor stays beside this device's transcripts.
    checkout = repo(tmp_path / "jarvis", "https://github.com/Osasuwu/jarvis.git")
    store = tmp_path / "store"
    (store / "memory" / "osasuwu" / "jarvis").mkdir(parents=True)
    projects = tmp_path / "projects"
    transcript(projects, "a", checkout, "2026-11-10T12:00:00Z")
    rows = run(projects, store, capsys)
    rs.main(["--advance", rows[-1][1], "--projects-dir", str(projects), "--store", str(store)])
    assert rows[-1][2] == str(tmp_path / "retro-cursor")
    assert (tmp_path / "retro-cursor").is_file()
    assert [p for p in store.rglob("*") if p.is_file()] == []


def test_unreadable_cursor_stops_the_listing(tmp_path, capsys):
    # Falling back to 7 days would silently skip the weeks between the cursor and the window.
    projects = tmp_path / "projects"
    projects.mkdir()
    for bad in ("not a time", "2026-11-12T00:00:00"):  # the second has no timezone
        (tmp_path / "retro-cursor").write_text(bad + "\n", encoding="utf-8")
        code = rs.main(
            [
                "--end",
                END.isoformat(),
                "--projects-dir",
                str(projects),
                "--store",
                str(tmp_path / "store"),
            ]
        )
        out, err = capsys.readouterr()
        assert (code, out) == (2, ""), bad
        assert str(tmp_path / "retro-cursor") in err


def frontmatter() -> str:
    return SKILL.read_text(encoding="utf-8").split("---")[1]


def unattended_rules() -> str:
    text = SKILL.read_text(encoding="utf-8")
    m = re.search(r"\*\*Unattended, .+? are the run's only writes\.\*\*[^\n]*", text)
    assert m, "the unattended rules paragraph is missing"
    return m.group(0)


def test_model_invocable_so_the_scheduler_can_reach_it():
    assert "disable-model-invocation" not in frontmatter()


def test_description_names_who_may_start_it():
    assert re.search(
        r"Invoke only when the user typed /retro, or a scheduled task or the weekly routine asks "
        r"for it, never on your own initiative",
        frontmatter(),
    )


def test_unattended_run_asks_nothing_and_defers_to_pending():
    rules = unattended_rules()
    assert "It asks nothing" in rules
    assert "`- [ ]` line under `## Pending`" in rules


def test_unattended_run_makes_no_outbound_change():
    rules = unattended_rules()
    assert "no outbound change" in rules
    for surface in ("issue", "PR", "comment", "message", "commit"):
        assert re.search(rf"\b{surface}\b", rules), surface


def test_unattended_reads_only_the_listed_sessions():
    text = SKILL.read_text(encoding="utf-8")
    assert '"${CLAUDE_SKILL_DIR}/sessions.py"' in text
    assert "read no transcript it did not list" in text


def test_unattended_run_advances_the_cursor_only_after_its_reports():
    # Listing never moves the cursor, so the skill's last step must, or every
    # run re-reads from the same point; before the reports, a failed run would lose its week.
    text = SKILL.read_text(encoding="utf-8")
    step4 = text[text.index("4. **Deliver the candidates**") : text.index("## Reference")]
    reports = step4.index("write each project's report")
    advance = step4.index('"${CLAUDE_SKILL_DIR}/sessions.py" --advance <timestamp>')
    assert reports < advance
    after = step4[advance:]
    assert "`cursor` line" in after
    # A `--days` listing's cursor line reads `-`: advancing then would have no timestamp to move to.
    assert "skip it when that line reads `-`" in after
