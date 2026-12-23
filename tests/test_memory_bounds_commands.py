"""Runs the shell commands documented in reference/memory-bounds.md.

User-level CLAUDE.md § Memory points agents at that file for the decisions.md append and rotation
commands, so the commands are executed as written — extracted from the reference's fenced
`sh` blocks — against synthetic journals in a temp dir. Never touches real memory files.
"""

import re
import shutil
import subprocess
from pathlib import Path

REFERENCE = Path(__file__).resolve().parent.parent / "reference" / "memory-bounds.md"

POINTER = "Older entries: decisions-archive.md — grep it for anything before the first entry below."
HEADER = "# Decisions\n"  # 12 bytes


def _snippet(section: str) -> str:
    """The first ```sh block under `## <section>`, minus any `cd` line."""
    text = REFERENCE.read_text(encoding="utf-8")
    body = text.split(f"## {section}", 1)[1]
    block = re.search(r"```sh\n(.*?)```", body, re.S).group(1)
    return "\n".join(line for line in block.splitlines() if not line.startswith("cd "))


def _run(script: str, cwd: Path) -> subprocess.CompletedProcess:
    bash = shutil.which("bash")
    assert bash, "bash is required to run the documented commands"
    return subprocess.run(
        [bash, "-c", script], cwd=cwd, capture_output=True, text=True, encoding="utf-8"
    )


def _entry(n: int) -> bytes:
    """One journal line of exactly 500 bytes, dated so the rotation regex sees it."""
    head = f"- 2026-01-{n:03d} entry{n:03d} "
    return (head + "x" * (499 - len(head)) + "\n").encode()


def _entries(lines: list[bytes]) -> list[int]:
    return [
        int(m.group(1)) for m in (re.match(rb"- 2026-01-\d+ entry(\d+)", l) for l in lines) if m
    ]


def test_rotation_keeps_newest_20000_bytes_and_archives_the_rest(tmp_path):
    journal = tmp_path / "decisions.md"
    archive = tmp_path / "decisions-archive.md"
    rotate = _snippet("Rotating `decisions.md`")

    # Under the 50 000-byte threshold: nothing moves.
    small = HEADER.encode() + b"".join(_entry(i) for i in range(1, 81))  # 40 012 B
    journal.write_bytes(small)
    assert _run(rotate, tmp_path).returncode == 0
    assert journal.read_bytes() == small
    assert not archive.exists()

    # 60 012 B: the live file keeps pointer (91 B) + the newest 39 entries = 19 591 B.
    journal.write_bytes(HEADER.encode() + b"".join(_entry(i) for i in range(1, 121)))
    assert _run(rotate, tmp_path).returncode == 0
    live = journal.read_bytes().splitlines(keepends=True)
    assert live[0].decode() == POINTER + "\n"
    assert _entries(live) == list(range(82, 121))
    assert journal.stat().st_size == 19_591
    assert archive.read_bytes() == HEADER.encode() + b"".join(_entry(i) for i in range(1, 82))

    # Second rotation: the old pointer is dropped, not archived; the archive stays chronological.
    with journal.open("ab") as f:
        f.write(b"".join(_entry(i) for i in range(121, 201)))  # live is now 59 591 B
    assert _run(rotate, tmp_path).returncode == 0
    assert _entries(journal.read_bytes().splitlines()) == list(range(162, 201))
    assert journal.read_bytes().splitlines()[0].decode() == POINTER
    arch = archive.read_bytes()
    assert POINTER.encode() not in arch
    assert _entries(arch.splitlines()) == list(range(1, 162))
    assert len(arch) == 80_512


def test_rotation_cuts_on_an_entry_boundary_not_mid_entry(tmp_path):
    # Two-line `## <date>` blocks: a 485-byte heading line, then a 15-byte body line.
    def block(n: int) -> bytes:
        head = f"## 2026-02-{n:03d} "
        return (head + "h" * (484 - len(head)) + "\n" + "b" * 14 + "\n").encode()

    journal = tmp_path / "decisions.md"
    journal.write_bytes(b"".join(block(i) for i in range(1, 121)))  # 60 000 B
    assert _run(_snippet("Rotating `decisions.md`"), tmp_path).returncode == 0
    # 91 + 39 * 500 = 19 591 B; entry 81's body line would still fit under 20 000 B, but
    # starting the live file there would orphan it from its heading.
    assert journal.read_bytes() == (POINTER + "\n").encode() + b"".join(
        block(i) for i in range(82, 121)
    )
    assert (tmp_path / "decisions-archive.md").read_bytes() == b"".join(
        block(i) for i in range(1, 82)
    )


def test_append_adds_one_line_without_gluing_onto_an_unterminated_last_line(tmp_path):
    journal = tmp_path / "decisions.md"
    journal.write_bytes(b"- 2026-01-001 earlier entry")  # no trailing newline
    result = _run(_snippet("Appending a decision without reading the file"), tmp_path)
    assert result.returncode == 0
    assert journal.read_text(encoding="utf-8").splitlines() == [
        "- 2026-01-001 earlier entry",
        "- 2026-10-07 — <answer> · why: <user's reason>"
        " · counter: <user|agent|critic>, <before lock|at journaling> — <objection> → <answer>"
        " · rejected: <alt> (<reason>) · predicts: <observable result> by 2026-11-07 · reversible"
        " · confidence 0.8",
    ]
    # The snippet's last command reports the new entry's size in bytes, newline included.
    # 236 chars + newline; six middots +1 B each, two em dashes and one arrow +2 B each
    assert result.stdout.strip() == "249"
