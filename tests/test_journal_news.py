"""hooks/journal_news.py: a session is shown the decisions other sessions took.

Runs the script as a session runs it, against real git repos: a bare `origin` whose URL reads as
the config repo the test's operator.json names, a cloud checkout of it, a project beside the checkout, and a second clone
standing in for a device that records decisions after the cloud session has started.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "hooks" / "journal_news.py"
JOURNAL = "memory/octo-org/my-config/decisions.md"
SERVICE = "memory/Octo-Org/service/decisions.md"  # a device writes the owner as GitHub does
TAIL = "· why: none given · counter: agent, at journaling — none raised · confidence 0.7"

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "t",
            "GIT_AUTHOR_EMAIL": "t@t",
            "GIT_COMMITTER_NAME": "t",
            "GIT_COMMITTER_EMAIL": "t@t",
        },
    ).stdout


def put(repo: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "x")


class World:
    """`work/` holds a cloud session's clones; `pc` is another device's clone of the config repo.
    The bare origins sit at `<tmp>/<owner>/<repo>`, so a clone's origin URL names the repo."""

    def __init__(self, tmp: Path, journals: dict[str, str], branch: str = "master"):
        self.tmp, self.work, self.branch = tmp, tmp / "work", branch
        self.work.mkdir()
        self.config = self.repo(
            "Octo-Org/my-config",
            {".gitattributes": "memory/**/decisions.md merge=union\n", **journals},
        )
        self.service = self.repo("Octo-Org/service", {"README.md": "service\n"})
        self.pc = tmp / "pc"
        git(tmp, "clone", "-q", str(tmp / "Octo-Org" / "my-config"), str(self.pc))

    def repo(self, name: str, files: dict[str, str]) -> Path:
        bare = self.tmp / name
        bare.parent.mkdir(exist_ok=True)
        git(self.tmp, "init", "-q", "--bare", "-b", self.branch, str(bare))
        clone = self.work / name.split("/")[1]
        git(self.tmp, "clone", "-q", str(bare), str(clone))
        put(clone, files)
        git(clone, "push", "-q", "origin", f"HEAD:{self.branch}")
        return clone

    def decide(self, line: str, rel: str = JOURNAL) -> None:
        """Another device records a decision and its sync pushes it."""
        with (self.pc / rel).open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")
        git(self.pc, "commit", "-qam", "memory: sync")
        git(self.pc, "push", "-q", "origin", f"HEAD:{self.branch}")

    def run(self, *args: str, cwd: Path | None = None, **env: str) -> subprocess.CompletedProcess:
        base = {
            k: v
            for k, v in os.environ.items()
            if k not in ("JARVIS_MEMORY_STORE", "MY_CONFIG_CHECKOUT", "CLAUDE_CODE_REMOTE")
        }
        home = self.tmp / "home"
        (home / ".claude").mkdir(parents=True, exist_ok=True)
        (home / ".claude" / "operator.json").write_text(
            '{"config_repo": "Octo-Org/my-config"}', encoding="utf-8"
        )
        base.update(
            {
                "HOME": str(home),
                "USERPROFILE": str(home),
                "CLAUDE_PROJECT_DIR": str(self.work),
                "CLAUDE_CODE_REMOTE": "true",
                **env,
            }
        )
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=base,
            cwd=str(cwd or self.work),
            timeout=60,
        )


def entry(day: int, answer: str, extra: str = "") -> str:
    return f"- 2026-12-{day:02d} — {answer} {TAIL}{extra} · session abcd1234"


def test_the_newest_decisions_come_first_without_claims_and_within_the_cap(tmp_path):
    lines = [entry(d, f"решение {d} " + "длинный ответ " * 40) for d in range(1, 21)]
    lines += [
        "- 2026-12-21 — claim: implement #9 — the contract — octo-org/my-config#9",
        "- 2026-12-21 — /implement claim octo-org/my-config#8: triage — why",
        "- 2026-12-21 — /implement end: held_for_human, PR 7",
        "- 2026-12-21 — #12 claim: pager — why",
        "- 2026-12-21 — outcome success — octo-org/my-config#9 — url — lesson",
        '- 2026-12-21 — review of 2026-11-01 "x" — process sound · confidence 0.6',
    ]
    lines += [entry(1, f"правило {n} " + "для всех " * 30, " · scope: all") for n in range(9)]
    w = World(tmp_path, {JOURNAL: "\n".join(lines) + "\n"})
    r = w.run("--repo-dir", str(w.config))
    assert r.returncode == 0, r.stderr
    shown = [ln for ln in r.stdout.splitlines() if ln.startswith("- ") and "правило" not in ln]
    assert shown and [ln[:26] for ln in shown] == [
        f"- 2026-12-{20 - i} — решение {20 - i} " for i in range(len(shown))
    ]
    assert all(TAIL[:6] not in ln for ln in shown)
    assert len(r.stdout.encode("utf-8")) <= 2_001  # the 2 KB of #501, and print's newline


def test_only_a_scope_all_decision_reaches_another_project(tmp_path):
    w = World(
        tmp_path,
        {
            JOURNAL: entry(1, "no new dependencies", " · scope: all")
            + "\n"
            + entry(2, "the ruleset names pytest")
            + "\n"
            + entry(3, "the field is written scope: all")
            + "\n",
            SERVICE: entry(2, "the cache is only a hint") + "\n",
        },
    )
    out = w.run("--repo-dir", str(w.service)).stdout
    assert "no new dependencies" in out and "the cache is only a hint" in out
    assert "ruleset" not in out and "the field is written" not in out


def test_every_scope_all_decision_is_shown_or_counted(tmp_path):
    """A standing rule that drops off the list in silence is the failure #501 is about."""
    rules = [
        entry(d, f"rule{d} " + "words of the rule " * 12, " · scope: all") for d in range(1, 6)
    ]
    w = World(
        tmp_path,
        {
            JOURNAL: rules[4] + "\n",
            SERVICE: entry(2, "cache") + "\n",
            "memory/octo-org/my-config/decisions-archive.md": "\n".join(rules[:4]) + "\n",
        },
    )
    out = w.run("--repo-dir", str(w.service)).stdout
    assert [f"rule{d}" in out for d in range(1, 6)] == [True] * 5
    for n in range(30):
        w.decide(entry(7, f"more{n} " + "words of the rule " * 12, " · scope: all"))
    out = w.run("--repo-dir", str(w.service)).stdout
    shown = sum(ln.startswith("- 2026") for ln in out.split("Newest decisions")[0].splitlines())
    assert f"and {35 - shown} older, not shown" in out


def test_a_reversed_decision_is_no_longer_shown(tmp_path):
    w = World(
        tmp_path,
        {
            JOURNAL: entry(1, "spaces are allowed", " · scope: all")
            + "\n"
            + entry(1, "tabs, not spaces")
            + "\n"
            + entry(5, "no spaces", ' · revisits 2026-12-01 "spaces are allowed": reversed')
            + "\n"
            + entry(7, 'the form is ` · revisits 2026-12-01 "tabs, not spaces": reversed`')
            + "\n"
            + entry(6, "tabs stay", ' · revisits 2026-12-01 "tabs, not spaces": held')
            + "\n"
        },
    )
    out = w.run("--repo-dir", str(w.config)).stdout
    assert "no spaces" in out and "spaces are allowed" not in out and "tabs, not spaces" in out


def test_a_checkout_older_than_a_rotation_does_not_show_archived_entries_as_new(tmp_path):
    old = [entry(d, f"decision {d}.") for d in range(1, 9)]
    w = World(tmp_path, {JOURNAL: "\n".join(old) + "\n"})
    (w.pc / JOURNAL).write_text("\n".join(old[6:]) + "\n", encoding="utf-8")
    put(w.pc, {"memory/octo-org/my-config/decisions-archive.md": "\n".join(old[:6]) + "\n"})
    w.decide(entry(9, "decision 9."))
    out = w.run("--repo-dir", str(w.config)).stdout
    assert [ln.split("decision ")[1] for ln in out.splitlines() if ln.startswith("- ")] == [
        "9.",
        "8.",
        "7.",
    ]


def test_a_decision_this_session_queued_is_shown_before_ci_folds_it(tmp_path):
    w = World(tmp_path, {JOURNAL: entry(1, "the old one") + "\n"})
    put(
        w.config,
        {
            "memory/inbox/s.md": f"octo-org/my-config/decisions.md {entry(3, 'said in a cloud session')}\n"
            f"gaps.md {entry(3, 'a gap')}\n"
        },
    )
    out = w.run("--repo-dir", str(w.config)).stdout
    assert "said in a cloud session" in out and "a gap" not in out
    assert (
        f"queued ones: `{(w.config / 'memory' / 'inbox').as_posix()}`" in out
    )  # the journal it names lacks them


def test_a_second_look_prints_only_what_another_device_recorded_since(tmp_path):
    w = World(tmp_path, {JOURNAL: entry(1, "the old one") + "\n"})
    seen = str(tmp_path / "seen")
    assert "the old one" in w.run("--repo-dir", str(w.config), "--seen", seen).stdout
    w.decide(entry(2, "drop the third round"))
    first = w.run(
        "--repo-dir", str(w.config)
    ).stdout  # the file it names holds what the checkout lacks
    named = first.split("whole entries are in `git ")[1].split("`")[0].split()
    assert "drop the third round" in git(tmp_path, *named)
    second = w.run("--repo-dir", str(w.config), "--seen", seen)
    assert "drop the third round" in second.stdout and "the old one" not in second.stdout
    third = w.run("--repo-dir", str(w.config), "--seen", seen)
    assert third.returncode == 0 and "no decisions recorded since the last look" in third.stdout


def test_a_failed_fetch_does_not_claim_that_nothing_is_new(tmp_path):
    w = World(tmp_path, {JOURNAL: entry(1, "the old one") + "\n"})
    seen = str(tmp_path / "seen")
    w.run("--repo-dir", str(w.config), "--seen", seen)
    shutil.move(str(tmp_path / "Octo-Org" / "my-config"), str(tmp_path / "gone"))
    r = w.run("--repo-dir", str(w.config), "--seen", seen)
    assert r.returncode == 1 and "could not fetch" in r.stderr
    assert (w.config / JOURNAL).as_posix() in w.run(
        "--repo-dir", str(w.config)
    ).stdout  # not a ref nobody fetched
    assert "no decisions recorded" not in r.stdout and "the old one" not in r.stdout


def test_a_store_on_main_is_fetched_and_named_by_its_own_default_branch(tmp_path):
    w = World(tmp_path, {JOURNAL: entry(1, "the old one", " · scope: all") + "\n"}, branch="main")
    w.decide(entry(2, "drop the third round"))
    r = w.run("--repo-dir", str(w.config))
    assert r.returncode == 0, r.stderr
    assert "drop the third round" in r.stdout and " show origin/main:memory/" in r.stdout
    git(w.config, "remote", "set-head", "origin", "--delete")  # as in a cloud session's clone
    w.decide(entry(3, "drop the fourth round"))
    r = w.run("--repo-dir", str(w.config))
    assert r.returncode == 0 and "drop the fourth round" in r.stdout, r.stderr


def test_a_store_whose_config_repo_is_not_the_named_one_binds_no_other_project(tmp_path):
    w = World(
        tmp_path,
        {
            JOURNAL: entry(1, "no new dependencies", " · scope: all") + "\n",
            SERVICE: entry(2, "the cache is only a hint") + "\n",
        },
    )
    home = tmp_path / "home2"
    (home / ".claude").mkdir(parents=True)
    (home / ".claude" / "operator.json").write_text(
        "{}", encoding="utf-8"
    )  # broken: no config repo is known
    r = w.run(
        "--repo-dir",
        str(w.service),
        JARVIS_MEMORY_STORE=str(w.pc),
        HOME=str(home),
        USERPROFILE=str(home),
    )
    assert (
        r.returncode == 0
        and "the cache is only a hint" in r.stdout
        and "new dependencies" not in r.stdout
    )
    assert "decisions that bind every project are not shown" in r.stderr


def test_a_device_reads_its_store_with_the_lines_it_has_not_pushed(tmp_path):
    w = World(tmp_path, {JOURNAL: entry(1, "the old one") + "\n"})
    store = tmp_path / "store"
    git(tmp_path, "clone", "-q", str(tmp_path / "Octo-Org" / "my-config"), str(store))
    with (store / JOURNAL).open("a", encoding="utf-8") as fh:
        fh.write(entry(3, "written here, not pushed") + "\n")
    w.decide(entry(2, "written on the other device"))
    out = w.run(
        "--repo-dir", str(w.config), JARVIS_MEMORY_STORE=str(store), CLAUDE_CODE_REMOTE=""
    ).stdout
    assert "written here, not pushed" in out and "written on the other device" in out


def test_a_folder_of_adrs_does_not_hide_the_shared_journal(tmp_path):
    w = World(tmp_path, {JOURNAL: "- old\n", SERVICE: entry(2, "the cache is only a hint") + "\n"})
    put(w.service, {"docs/decisions/0001-use-x.md": "# Use X\n\n## Decision\n\nUse X.\n"})
    git(w.service, "push", "-q", "origin", "HEAD:master")
    assert "the cache is only a hint" in w.run("--repo-dir", str(w.service)).stdout


def test_a_repo_with_its_own_journal_shows_the_default_branch_not_a_stale_work_tree(tmp_path):
    w = World(
        tmp_path,
        {JOURNAL: "- old\n", SERVICE: entry(20, "left behind in the shared memory") + "\n"},
    )
    service2 = tmp_path / "service2"
    git(tmp_path, "clone", "-q", str(tmp_path / "Octo-Org" / "service"), str(service2))
    put(
        service2,
        {
            "docs/decisions/README.md": "format\n",
            "docs/decisions/2026-12-10-two-themes.md": "---\nstatus: confirmed\n---\n## Ответ\n\nОбе темы равны.\n",
            "docs/decisions/2026-12-11-new-font.md": "---\nstatus: proposed\n---\n## Ответ\n\nШрифт 16 пикселей.\n",
            "docs/decisions/2026-12-11-spare-font.md": "---\nstatus: accepted\n---\n## Ответ\n\nЗапасной шрифт моноширинный.\n",
            "docs/decisions/2026-12-09-old-font.md": "---\nstatus: superseded\n---\n## Ответ\n\nШрифт 14 пикселей.\n",
            "docs/decisions/2026-Q4.md": "# Decision journal\n\n## 2026-12-12 — cache before index\n",
        },
    )
    git(service2, "push", "-q", "origin", "HEAD:master")
    git(w.service, "fetch", "-q", "origin")  # fetched, not checked out
    seen = str(tmp_path / "seen")
    out = w.run("--repo-dir", str(w.service), "--seen", seen).stdout
    command = (
        out.split("whole entries are in `git ")[1].split("`")[0].replace("<file>", "2026-Q4.md")
    )
    assert "cache before index" in git(tmp_path, *command.split())
    assert (
        out.index("cache before index")
        < out.index("[proposed, not settled] Шрифт 16 пикселей")
        < out.index("Обе темы равны")
    )
    assert (
        "— [accepted by the agent] Запасной шрифт моноширинный" in out
    )  # in force, not waiting for a signature
    assert "left behind" not in out and "README" not in out and "Шрифт 14 пикселей" not in out
    put(service2, {"docs/decisions/2026-12-13-later.md": "status: confirmed\n## Ответ\n\nПозже.\n"})
    git(service2, "push", "-q", "origin", "HEAD:master")
    assert (
        "Позже." in w.run("--repo-dir", str(w.service), "--seen", seen).stdout
    )  # it fetches the repo itself


def test_with_no_journal_in_reach_it_says_so(tmp_path):
    w = World(tmp_path, {JOURNAL: "- old\n"})
    r = w.run("--repo-dir", str(w.service), CLAUDE_CODE_REMOTE="")  # a device with no store
    assert r.returncode == 3 and "no journal" in r.stderr
