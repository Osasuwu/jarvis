"""CATALOG.md is what another person's agent takes parts by, so what it says has to be true.

README once sent people to a script that no longer existed (#1851). Here every published part must be
there, every path must exist, and a hook marked `copy` has to work with only the files its row names.
"""

import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CATALOG = (ROOT / "CATALOG.md").read_text(encoding="utf-8")
ROWS = [line for line in CATALOG.splitlines() if line.startswith("|")]
COPIES = {
    files[0]: files
    for row in ROWS
    if "| copy: `hooks/" in row
    for files in [re.findall(r"`(hooks/[\w-]+\.py)`", row.split("| copy: ")[1])]
}


def bash(command: str) -> dict:
    return {
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }


def start(source: str) -> dict:
    return {"hook_event_name": "SessionStart", "source": source, "session_id": "s1"}


# hook: (argument, event it speaks up on, exit code, words of its answer, event it lets through)
CASES = {
    "stdin-code-guard": (
        "",
        bash("python - <<'EOF'\nprint(1)\nEOF"),
        2,
        "run that file",
        bash("python a.py"),
    ),
    "merge-push-guard": (
        "",
        bash("git push origin main"),
        2,
        "BLOCKED",
        bash("git push -u origin feat/x"),
    ),
    "git-add-guard": ("", bash("git add -A"), 2, "BLOCKED", bash("git add src/a.py")),
    "stack-merge-guard": (
        "",
        bash("gh pr merge $N -d"),
        2,
        "BLOCKED",
        bash("gh pr merge 7 --squash"),
    ),
    "stale-worktree-check": ("", start("startup"), 0, "behind", None),
    "post-compact-reminder": ("", start("compact"), 0, "Post-compaction", start("startup")),
    "instructions-load-check": ("start", start("startup"), 0, "missing.md", None),
}


def git(cwd: Path, *args: str) -> None:
    identity = ("-c", "user.name=a", "-c", "user.email=a@example.com")
    subprocess.run(["git", *identity, *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A repo one commit behind its remote, in a home whose CLAUDE.md imports a file that is not there."""
    home, repo, other = tmp_path / "home", tmp_path / "repo", tmp_path / "other"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "CLAUDE.md").write_text("@~/missing.md\n", encoding="utf-8")
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "origin.git")
    git(tmp_path, "clone", "-q", "origin.git", "other")
    git(other, "checkout", "-q", "-B", "main")
    git(other, "commit", "-q", "--allow-empty", "-m", "one")
    git(other, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", "origin.git", "repo")
    (other / "AGENTS.md").write_text("new rule\n", encoding="utf-8")
    git(other, "add", "AGENTS.md")
    git(other, "commit", "-q", "-m", "two")
    git(other, "push", "-q", "origin", "main")
    (repo / ".claude" / "hooks").mkdir(parents=True)
    return repo


def registered() -> str:
    block = re.search(r'```json\n(\{"hooks".*?)```', CATALOG, re.DOTALL)
    return json.loads(block[1])["hooks"]["PreToolUse"][0]["hooks"][0]["command"]


def run(project: Path, name: str, argument: str, event: dict) -> subprocess.CompletedProcess:
    command = registered().replace("stdin-code-guard.py", f"{name}.py") + (
        argument and f" {argument}"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "JARVIS"))}
    home = str(project.parent / "home")
    env |= {"CLAUDE_PROJECT_DIR": str(project), "HOME": home, "USERPROFILE": home}
    return subprocess.run(
        ["bash", "-c", command],
        input=json.dumps(event | {"cwd": str(project)}),
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_every_published_part_is_in_the_catalogue():
    hooks = set(
        re.findall(r"/hooks/([\w-]+\.py)", (ROOT / "hooks/hooks.json").read_text(encoding="utf-8"))
    )
    parts = [f"hooks/{name}" for name in hooks]
    parts += [p.relative_to(ROOT).as_posix() for p in ROOT.glob("skills/*/SKILL.md")]
    parts += [p.relative_to(ROOT).as_posix() for p in ROOT.glob("agents/*.md")]
    assert len(parts) > 30
    assert [part for part in sorted(parts) if f"]({part})" not in CATALOG] == []


@pytest.mark.parametrize("page", ["README.md", "CATALOG.md", "llms.txt", "docs/file-hierarchy.md"])
def test_every_path_the_page_names_is_there(page):
    text = (ROOT / page).read_text(encoding="utf-8")
    links = [link for link in re.findall(r"\]\(([^)\s#]+)", text) if "://" not in link]
    named = re.findall(r"`((?:hooks|agents|skills|scripts|reference|docs|config)/[\w./-]+)`", text)
    assert links
    missing = [p for p in links if not ((ROOT / page).parent / p).exists()]
    assert missing + [p for p in named if page == "CATALOG.md" and not (ROOT / p).exists()] == []


def test_every_hook_marked_copy_is_tried_here():
    assert {Path(first).stem for first in COPIES} == set(CASES)


@pytest.mark.parametrize("first", COPIES)
def test_a_copied_hook_works_with_the_files_its_row_names(first, project):
    name = Path(first).stem
    argument, trigger, code, words, clean = CASES[name]
    for path in COPIES[first]:
        shutil.copy(ROOT / path, project / ".claude" / "hooks")
    said = run(project, name, argument, trigger)
    assert (said.returncode, words in said.stdout + said.stderr) == (code, True), said
    if clean:
        silent = run(project, name, argument, clean)
        assert (silent.returncode, silent.stdout + silent.stderr) == (0, "")


def test_the_registration_lets_everything_through_when_the_script_is_gone(project):
    assert run(project, "stdin-code-guard", "", bash("python - <<'EOF'\n1\nEOF")).returncode == 0


def test_the_picture_shows_what_the_hook_says_now(project):
    shutil.copy(ROOT / "hooks" / "stdin-code-guard.py", project / ".claude" / "hooks")
    said = run(project, "stdin-code-guard", "", bash("python - <<'EOF'\n1\nEOF")).stderr
    drawn = (ROOT / "docs" / "images" / "hook.svg").read_text(encoding="utf-8")
    drawn = html.unescape(re.sub(r"<[^>]+>", " ", drawn))
    said, drawn = (re.sub(r"\s+", " ", re.sub(r"/\S+\.py", "", text)) for text in (said, drawn))
    assert said.split(" Imports")[0].strip() in drawn
