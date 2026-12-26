"""The `retro` member's workaround sweep.

The sweep reads the transcripts `sessions.py` lists and appends one `gap` line with source `sweep`
per manual workaround to the store-wide ledger `memory/gaps.md`. `gaps.py` is its only write
path: these tests run it against a throwaway store. The line format is the one the ledger's own
header fixes (`gaps.py`'s docstring has it); a reader that splits on ` · ` breaks on any drift.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "retro"
SKILL = SKILL_DIR / "SKILL.md"


def load():
    spec = importlib.util.spec_from_file_location("retro_gaps", SKILL_DIR / "gaps.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["retro_gaps"] = module
    spec.loader.exec_module(module)
    return module


gp = load()

HEADER = "# Gap ledger\n\nAn entry is one line.\n\n    - gap · <YYYY-MM-DD> · <session|sweep> · …\n"
SENTENCE = "No disk usage tool was connected, so the session wrote its own folder-size scanner."


def store_with_ledger(tmp_path: Path, text: str = HEADER) -> Path:
    store = tmp_path / "store"
    (store / "memory").mkdir(parents=True)
    (store / "memory" / "gaps.md").write_text(text, encoding="utf-8", newline="\n")
    return store


def main_transcript(tmp_path: Path, session: str = "0a1b2c3d") -> Path:
    path = tmp_path / "projects" / "C--Users-dev-GitHub-jarvis" / f"{session}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}\n", encoding="utf-8")
    return path


def append(
    store: Path,
    transcript: Path,
    capsys,
    *,
    key="disk-usage-by-folder",
    sentence=SENTENCE,
    project="osasuwu/jarvis",
) -> tuple[int, str]:
    code = gp.main(
        [
            "append",
            "--store",
            str(store),
            "--transcript",
            str(transcript),
            "--project",
            project,
            "--key",
            key,
            "--sentence",
            sentence,
            "--date",
            "2026-12-07",
            "--device",
            "desk",
        ]
    )
    return code, capsys.readouterr().out


def ledger_lines(store: Path) -> list[str]:
    return (store / "memory" / "gaps.md").read_text(encoding="utf-8").splitlines()


def test_append_writes_one_gap_line_in_the_ledger_format(tmp_path, capsys):
    store = store_with_ledger(tmp_path)
    code, out = append(store, main_transcript(tmp_path), capsys)
    expected = (
        "- gap · 2026-12-07 · sweep · 0a1b2c3d · desk · "
        "osasuwu/jarvis · disk-usage-by-folder · " + SENTENCE
    )
    assert code == 0
    assert ledger_lines(store) == HEADER.splitlines() + [expected]
    assert out == f"appended\t{expected}\n"


def test_entry_starts_on_its_own_line_when_the_ledger_lacks_a_final_newline(tmp_path, capsys):
    store = store_with_ledger(tmp_path, HEADER.rstrip("\n"))
    append(store, main_transcript(tmp_path), capsys)
    lines = ledger_lines(store)
    assert lines[-2] == HEADER.splitlines()[-1]
    assert lines[-1].startswith("- gap · 2026-12-07 · sweep · ")


def test_subagent_transcript_counts_as_its_parent_session(tmp_path):
    # Its find is the session's: de-duplication by key + session must merge it with the session's own.
    project = tmp_path / "projects" / "C--Users-dev-GitHub-jarvis"
    direct = project / "1111aaaa" / "subagents" / "agent-a1b2.jsonl"
    nested = project / "2222bbbb" / "subagents" / "workflows" / "w9" / "agent-c3d4.jsonl"
    assert gp.session_id(direct) == "1111aaaa"
    assert gp.session_id(nested) == "2222bbbb"
    assert gp.session_id(project / "3333cccc.jsonl") == "3333cccc"


def test_same_key_and_session_from_the_sweep_is_appended_once(tmp_path, capsys):
    # A session-written line for the same key and session does not count: how often
    # sessions record their own gaps is the share of sweep finds that also have one, so both must stand.
    session = "0a1b2c3d"
    own = (
        f"- gap · 2026-12-05 · session · {session} · desk · osasuwu/jarvis · "
        "disk-usage-by-folder · The session scanned folders by hand."
    )
    store = store_with_ledger(tmp_path, HEADER + own + "\n")
    transcript = main_transcript(tmp_path, session)
    assert append(store, transcript, capsys)[0] == 0
    before = ledger_lines(store)
    code, out = append(store, transcript, capsys, sentence="Another wording of the same find.")
    assert code == 0
    assert out == f"duplicate\tdisk-usage-by-folder\t{session}\n"
    assert ledger_lines(store) == before
    assert [line.split(" · ")[2] for line in before if line.startswith("- gap · ")] == [
        "session",
        "sweep",
    ]


def test_fields_that_would_break_the_format_or_quote_content_are_refused(tmp_path, capsys):
    # One rejection per limit, each named; every other field stays valid. Header: no quoted content
    # (no transcript, prompt, file or tool-output text, no path, secret or personal data).
    cases = [
        ({"sentence": 'The session ran "scan.ps1" by hand.'}, "sentence: quote"),
        ({"sentence": "The session read it with `cat` by hand."}, "sentence: quote"),
        (
            {"sentence": "The session scraped the page at https:example.com by hand."},
            "sentence: url",
        ),
        ({"sentence": "The session wrote a scanner under C:\\Users by hand."}, "sentence: path"),
        ({"sentence": "The session wrote a scanner under tools/scan by hand."}, "sentence: path"),
        ({"sentence": "The session scanned folders · then sorted them."}, "sentence: separator"),
        ({"sentence": "The session scanned folders\nby hand."}, "sentence: line break"),
        ({"sentence": "The session mailed someone@example.org by hand."}, "sentence: email"),
        (
            {"sentence": "The session pasted ghp_abcdefghijklmnopqrstuvwxyz0123 by hand."},
            "sentence: secret",
        ),
        ({"sentence": "x" * 301}, "sentence: longer than 300 characters"),
        ({"sentence": " "}, "sentence: empty"),
        ({"key": "Disk-Usage"}, "key: not lowercase words joined by -"),
        ({"key": "disk usage"}, "key: not lowercase words joined by -"),
        ({"project": "jarvis"}, "project: not owner/repo or -"),
    ]
    store = store_with_ledger(tmp_path)
    transcript = main_transcript(tmp_path)
    failures = []
    for fields, reason in cases:
        code, out = append(store, transcript, capsys, **fields)
        if (code, out) != (2, f"refused\t{reason}\n"):
            failures.append((fields, reason, code, out))
    assert failures == []
    assert ledger_lines(store) == HEADER.splitlines()


def test_an_apostrophe_inside_a_word_is_not_a_quote(tmp_path, capsys):
    store = store_with_ledger(tmp_path)
    code, _ = append(
        store,
        main_transcript(tmp_path),
        capsys,
        sentence="The session couldn't find a disk usage tool, so it scanned by hand.",
    )
    assert code == 0
    assert ledger_lines(store)[-1].endswith(
        "The session couldn't find a disk usage tool, so it scanned by hand."
    )


def test_a_no_repo_session_is_appended_with_project_dash(tmp_path, capsys):
    # `no-repo` sessions are in the sweep's scope; the header's project field for them is `-`.
    store = store_with_ledger(tmp_path)
    code, _ = append(store, main_transcript(tmp_path), capsys, project="-")
    assert code == 0
    assert ledger_lines(store)[-1].split(" · ")[5] == "-"


def test_absent_ledger_is_reported_and_not_created(tmp_path, capsys):
    # The run must say so. Creating the file would add one without the header, on one device only.
    store = tmp_path / "store"
    (store / "memory").mkdir(parents=True)
    path = store / "memory" / "gaps.md"
    code, out = append(store, main_transcript(tmp_path), capsys)
    assert (code, out) == (3, f"ledger\tabsent\t{path}\n")
    assert not path.exists()


def test_unreadable_ledger_is_reported_and_left_alone(tmp_path, capsys):
    store = tmp_path / "store"
    (store / "memory").mkdir(parents=True)
    path = store / "memory" / "gaps.md"
    path.write_bytes(b"# Gap ledger\n\xff\xfe broken\n")
    code, out = append(store, main_transcript(tmp_path), capsys)
    assert code == 3
    assert out.startswith(f"ledger\tunreadable\t{path}\t")
    assert path.read_bytes() == b"# Gap ledger\n\xff\xfe broken\n"


def test_status_names_the_ledger_and_each_key_with_its_sessions_and_state(tmp_path, capsys):
    # The sweep reuses an existing key for the same capability (header: the same key on every line).
    lines = [
        "- gap · 2026-12-01 · session · s1 · desk · osasuwu/jarvis · transcript-search · One.",
        "- gap · 2026-12-02 · sweep · s2 · laptop · - · transcript-search · Two.",
        "- gap · 2026-12-02 · sweep · s2 · laptop · - · transcript-search · Two again.",
        "- proposed · transcript-search · octo-org/my-claude-config#300",
        "- gap · 2026-12-03 · sweep · s3 · desk · osasuwu/jarvis · read-docx-text · Three.",
        "- not an entry · read-docx-text",
    ]
    store = store_with_ledger(tmp_path, HEADER + "\n".join(lines) + "\n")
    assert gp.main(["status", "--store", str(store)]) == 0
    out = capsys.readouterr().out.splitlines()
    path = store / "memory" / "gaps.md"
    assert out == [
        f"ledger\tok\t{path}\t5 entries",
        "key\tread-docx-text\t1 gap lines\t1 sessions\topen",
        "key\ttranscript-search\t3 gap lines\t2 sessions\tproposed",
    ]


def test_status_of_an_absent_ledger_exits_3(tmp_path, capsys):
    store = tmp_path / "store"
    (store / "memory").mkdir(parents=True)
    assert gp.main(["status", "--store", str(store)]) == 3
    assert capsys.readouterr() == (f"ledger\tabsent\t{store / 'memory' / 'gaps.md'}\n", "")


def test_a_device_without_a_store_is_told_so_and_gets_no_folder(tmp_path, capsys):
    # A folder made at the store's path would stop setup_memory_sync.py, which clones into it.
    store = tmp_path / "store"
    for args in (
        ["status"],
        [
            "append",
            "--transcript",
            str(main_transcript(tmp_path)),
            "--project",
            "-",
            "--key",
            "disk-usage-by-folder",
            "--sentence",
            SENTENCE,
        ],
    ):
        assert gp.main([*args, "--store", str(store)]) == 3
        out, err = capsys.readouterr()
        assert out == f"ledger\tabsent\t{store / 'memory' / 'gaps.md'}\n"
        assert err.startswith(f"no memory store at {store} ")
    assert not store.exists()


def test_digest_reads_a_subagent_transcript_and_redacts_secrets(tmp_path):
    # Subagent records carry isSidechain: a digest that dropped them would leave every subagent
    # transcript `sessions.py` lists empty.
    path = tmp_path / "agent-a1.jsonl"
    records = [
        {"type": "user", "isSidechain": True, "message": {"content": "Find the folder sizes."}},
        {
            "type": "assistant",
            "isSidechain": True,
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "name": "Bash",
                        "input": {"command": "echo ghp_abcdefghijklmnopqrstuvwxyz0123"},
                    }
                ]
            },
        },
        {"type": "assistant", "isMeta": True, "message": {"content": "meta"}},
    ]
    path.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    text, _ = gp.digest(path)
    assert text.splitlines() == [
        "U: Find the folder sizes.",
        'T: Bash {"command": "echo [REDACTED-GH-TOKEN]"}',
    ]


def test_digest_counts_torn_lines_and_still_writes_the_rest(tmp_path, capsys):
    path, out = tmp_path / "s.jsonl", tmp_path / "1.txt"
    path.write_text(
        json.dumps({"type": "user", "message": {"content": "Go."}}) + '\n{"type": "assi\n[1]\n\n',
        encoding="utf-8",
    )
    assert gp.main(["digest", str(path), str(out)]) == 0
    assert out.read_text(encoding="utf-8") == "U: Go."
    assert (
        capsys.readouterr().err
        == f"digest: 2 lines are not JSON records and were left out: {path}\n"
    )


def test_digest_of_an_unrecognised_transcript_fails_instead_of_reading_as_no_workaround(
    tmp_path, capsys
):
    path, out = tmp_path / "s.jsonl", tmp_path / "1.txt"
    path.write_text(
        json.dumps({"kind": "human", "body": "a renamed schema"}) + "\n", encoding="utf-8"
    )
    assert gp.main(["digest", str(path), str(out)]) == 1
    assert not out.exists()
    assert (
        capsys.readouterr().err
        == f"digest: no user or assistant content found, nothing written: {path}\n"
    )


# --- skill text: what only the text can carry -------------------------------------------------


def skill() -> str:
    return SKILL.read_text(encoding="utf-8")


def test_unattended_writes_name_the_ledger_and_the_sweep_report():
    # Whoever starts an unattended run holds it to its named writes; an unnamed write is one nobody checks.
    m = re.search(r"\*\*Unattended, (.+?) are the run's only writes\.\*\*", skill())
    assert m, "the unattended writes sentence is missing"
    writes = m.group(1)
    for write in ("report files", "cursor", "`gap` lines", "sweep report"):
        assert write in writes, write


def test_sweep_appends_through_gaps_py_before_the_cursor_moves():
    # A run that stops before its appends must re-read the same transcripts next week.
    text = skill()
    append = text.index('"${CLAUDE_SKILL_DIR}/gaps.py" append')
    advance = text.index('"${CLAUDE_SKILL_DIR}/sessions.py" --advance <timestamp>')
    assert append < advance


def test_clean_deletes_a_folder_of_digests_and_nothing_when_it_holds_anything_else(
    tmp_path, capsys
):
    folder = tmp_path / "digests"
    folder.mkdir()
    for n in (1, 2):
        (folder / f"{n}.txt").write_text("x", encoding="utf-8")
    (folder / "notes.md").write_text("mine", encoding="utf-8")
    assert gp.main(["clean", str(folder)]) == 1
    assert "notes.md" in capsys.readouterr().err and len(list(folder.iterdir())) == 3
    (folder / "notes.md").unlink()
    assert gp.main(["clean", str(folder)]) == 0
    assert not folder.exists()
    assert gp.main(["clean", str(folder)]) == 1
