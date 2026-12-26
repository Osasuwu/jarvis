"""hooks/journal_news.py: a session is shown the decisions other sessions took.

Runs the script as a session runs it, against real git repos: a bare `origin` whose URL reads as
the config repo the test's operator.json names, a cloud checkout of it, a project beside the checkout, and a second clone
standing in for a device that records decisions after the cloud session has started.
"""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import subprocess
import sys
import types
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

    def run(
        self, *args: str, cwd: Path | None = None, script: Path = SCRIPT, **env: str
    ) -> subprocess.CompletedProcess:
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
            [sys.executable, str(script), *args],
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
        r.returncode == 1
        and "the cache is only a hint" in r.stdout
        and "new dependencies" not in r.stdout
    )
    # The notice itself says it: a hook that shows the notice has no stderr anyone reads.
    assert r.stdout.startswith(
        "Decisions could not be read, so some may be missing here: the decisions that bind every "
        f"project ({home / '.claude' / 'operator.json'}: needs a JSON object with a config_repo)."
    )
    assert "could not read: the decisions that bind every project" in r.stderr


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


def load(name: str):
    spec = importlib.util.spec_from_file_location(
        name.replace("-", "_").removesuffix(".py") + "_under_test", REPO_ROOT / "hooks" / name
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_repo_journal_git_is_too_slow_for_is_named_not_replaced_by_the_shared_one(
    tmp_path, monkeypatch, capsys
):
    w = World(
        tmp_path,
        {JOURNAL: "", SERVICE: entry(1, "from the journal the repo no longer writes") + "\n"},
    )
    put(
        w.service,
        {
            "docs/decisions/2026-12-02-x.md": "---\nstatus: confirmed\n---\n## Ответ\n\nthe new one\n"
        },
    )
    git(w.service, "push", "-q", "origin", "HEAD:master")
    (tmp_path / "home" / ".claude").mkdir(parents=True)
    (tmp_path / "home" / ".claude" / "operator.json").write_text(
        '{"config_repo": "Octo-Org/my-config"}', encoding="utf-8"
    )
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("JARVIS_MEMORY_STORE", str(w.pc))
    news = load("journal_news.py")
    real = subprocess.run

    def slow_archive(cmd, **kwargs):
        if "archive" in cmd:
            raise subprocess.TimeoutExpired(cmd, 3)
        return real(cmd, **kwargs)

    monkeypatch.setattr(news.subprocess, "run", slow_archive)
    assert news.notice(w.service) == (
        f"Decisions could not be read, so some may be missing here: docs/decisions of {w.service.as_posix()} "
        "(git archive: TimeoutExpired)."
    )
    seen = tmp_path / "seen"
    seen.write_text("kept\n", encoding="utf-8")
    monkeypatch.setattr(
        sys, "stdout", io.TextIOWrapper(io.BytesIO())
    )  # main reconfigures it; capsys's has no such method
    monkeypatch.setattr(sys, "stderr", io.TextIOWrapper(io.BytesIO()))
    assert news.main(["--repo-dir", str(w.service), "--seen", str(seen)]) == 1
    out, err = (
        (s.flush(), s.buffer.getvalue().decode("utf-8"))[1] for s in (sys.stdout, sys.stderr)
    )
    assert out == "" and err.startswith("could not read: docs/decisions of ")
    assert seen.read_text(encoding="utf-8") == "kept\n"


# The public copy of these tests (publish/) has only the hooks that are published.
SHOWS = [
    n
    for n in ("memory-sync.py", "cloud-session.py", "repo-context.py")
    if (REPO_ROOT / "hooks" / n).is_file()
]


@pytest.mark.parametrize("name", SHOWS)
def test_every_hook_that_shows_the_decisions_says_when_it_could_not(name, tmp_path, monkeypatch):
    def broken(path):
        raise ValueError("bad journal")

    monkeypatch.setitem(sys.modules, "journal_news", types.SimpleNamespace(notice=broken))
    hook = load(name)
    text = hook.newest_decisions(tmp_path) if name == "repo-context.py" else hook.newest_decisions()
    assert text == (
        "The newest decisions could not be read (ValueError: bad journal); to see them, run "
        f"`python {SCRIPT.as_posix()} --repo-dir <repo>`."
    )


def test_a_cloud_session_with_no_checkout_shows_the_shipped_journal_and_never_claims_it_is_current(
    tmp_path,
):
    w = World(tmp_path, {JOURNAL: entry(1, "unused") + "\n"})
    released = tmp_path / "released"
    for part in ("hooks", "scripts"):
        shutil.copytree(
            REPO_ROOT / part, released / part, ignore=shutil.ignore_patterns("__pycache__")
        )
    for rel, text in (
        (JOURNAL, entry(1, "no new dependencies", " · scope: all")),
        (SERVICE, entry(2, "a hint")),
    ):
        journal = released / rel
        journal.parent.mkdir(parents=True, exist_ok=True)
        journal.write_text(text + "\n", encoding="utf-8")
        (journal.parent / "MEMORY.md").write_text("- index\n", encoding="utf-8")
    shutil.rmtree(w.config)
    shutil.rmtree(w.pc)  # it sits beside `work`, where a checkout is looked for
    args = ("--repo-dir", str(w.service), "--seen", str(tmp_path / "seen"))
    script = released / "hooks" / "journal_news.py"
    first, second = w.run(*args, script=script), w.run(*args, script=script)
    assert "no new dependencies" in first.stdout and "a hint" in first.stdout
    assert "read-only copy shipped" in first.stdout and "git -C" not in first.stdout
    assert [first.returncode, second.returncode] == [
        1,
        1,
    ] and "Later decisions may be missing" in second.stderr
    assert second.stdout == ""  # not "no decisions recorded since the last look"
    where = w.run("where", script=released / "hooks" / "memory_inbox.py")
    assert (
        where.returncode == 3
        and f"to read only: {(released / 'memory').as_posix()} (a read-only copy" in where.stdout
    )
    device = w.run(*args, script=script, CLAUDE_CODE_REMOTE="")
    assert device.returncode == 3 and "a hint" not in device.stdout


def test_the_checkouts_own_script_does_not_call_its_memory_a_copy(tmp_path):
    w = World(
        tmp_path,
        {
            JOURNAL: entry(1, "no new dependencies", " · scope: all") + "\n",
            "memory/octo-org/my-config/MEMORY.md": "- index\n",
        },
    )
    for part in ("hooks", "scripts"):
        shutil.copytree(
            REPO_ROOT / part, w.config / part, ignore=shutil.ignore_patterns("__pycache__")
        )
    r = w.run("--repo-dir", str(w.service), script=w.config / "hooks" / "journal_news.py")
    assert (
        r.returncode == 0 and "no new dependencies" in r.stdout and "copy shipped" not in r.stdout
    )


# ---- --about: was this decided before? ------------------------------------------------------

WHITELIST = entry(2, "settings carry the whitelist as one soft rule")
REVERSAL = entry(
    4,
    "the forbidden list moves to a hard rule",
    ' · revisits 2026-12-02 "settings carry the whitelist": reversed',
)


def about(world, topic: str, repo_dir: Path):
    return world.run("--about", topic, cwd=repo_dir)


def test_about_finds_a_reversed_decision_of_another_project_and_marks_it(tmp_path):
    """A search shows a decision that a later one reversed."""
    world = World(
        tmp_path,
        {
            JOURNAL.replace("decisions.md", "decisions-archive.md"): WHITELIST + "\n",
            JOURNAL: entry(3, "the parser caches its tokens") + "\n" + REVERSAL + "\n",
            SERVICE: entry(5, "retries back off twice") + "\n",
        },
    )
    out = about(world, "whitelist rule in settings", world.service)
    lines = out.stdout.splitlines()
    assert out.returncode == 0, out.stderr
    assert lines[1].startswith(
        "- 2026-12-02 — settings carry the whitelist as one soft rule [reversed] (`"
    )
    assert lines[1].endswith("memory/octo-org/my-config/decisions-archive.md`)")
    assert "parser caches" not in out.stdout
    assert "Read 4 decisions: " in lines[-1] and "/Octo-Org/service (1)" in lines[-1]


def test_about_marks_every_entry_a_bare_revisit_may_have_reversed(tmp_path):
    """An entry reversed by the legacy form came back as if it still held."""
    world = World(
        tmp_path,
        {
            JOURNAL: "\n".join(
                [
                    entry(2, "small PR merged by the second reviewer"),
                    entry(2, "retries back off twice"),
                    entry(5, "anyone merges a green PR", " · revisits 2026-12-02: reversed"),
                ]
            )
            + "\n"
        },
    )
    out = about(world, "second reviewer", world.service).stdout
    assert "second reviewer [maybe reversed: a later entry reverses one of this date] (`" in out


def test_about_matches_a_russian_word_in_another_case(tmp_path):
    world = World(tmp_path, {JOURNAL: entry(3, "кнопка закладок у заголовка остаётся") + "\n"})
    assert "- 2026-12-03 — кнопка закладок" in about(world, "новые закладки", world.service).stdout


def test_about_sees_what_another_device_has_just_recorded(tmp_path):
    world = World(tmp_path, {JOURNAL: entry(3, "the parser caches its tokens") + "\n"})
    world.decide(entry(6, "the doorbell rings before the door opens"))
    assert (
        "- 2026-12-06 — the doorbell rings before the door opens (`"
        in about(world, "doorbell", world.service).stdout
    )


def test_about_reads_the_own_journals_of_the_clones_in_a_folder(tmp_path):
    """A Duet thread starts beside its clones, not in one; a decision file's body is searched, not its title alone."""
    world = World(tmp_path, {JOURNAL: entry(3, "the parser caches its tokens") + "\n"})
    mill = world.repo(
        "Octo-Org/mill",
        {
            "docs/decisions/2026-11-02-paper-first.md": "---\nstatus: superseded\n---\n\n## Answer\n\nPaper first.\n\n## Why\n\nThe envelope arrives stamped.\n",
            "docs/decisions/2026-Q4.md": "## 2026-11-05 — nightly runs stay\n\ncost\n\n## 2026-11-06 — lathe speed\n\nchatter\n",
        },
    )
    prepared = about(world, "is the envelope stamped", world.work).stdout
    assert (
        f"- 2026-11-02 — Paper first. [superseded] (`{mill.as_posix()}/docs/decisions/2026-11-02-paper-first.md`)"
        in prepared
    )
    assert (
        "Paper first." in about(world, "envelope", world.service).stdout
    )  # a clone beside the one it runs in
    chatter = about(world, "chatter", world.work).stdout
    assert "- 2026-11-06 — lathe speed (`" in chatter and "nightly runs" not in chatter


def test_about_with_nothing_near_says_so_and_a_failed_fetch_is_not_a_clean_answer(tmp_path):
    world = World(tmp_path, {JOURNAL: entry(3, "the parser caches its tokens") + "\n"})
    nothing = about(world, "doorbell", world.service)
    assert nothing.returncode == 0
    assert nothing.stdout.startswith(
        'no recorded decision shares a word with "doorbell"\nRead 1 decisions: '
    )
    shutil.rmtree(tmp_path / "Octo-Org" / "my-config")
    cut_off = about(world, "doorbell", world.service)
    assert cut_off.returncode == 1 and "could not fetch: shared memory" in cut_off.stderr
