"""Per-device memory sync setup: `scripts/setup_memory_sync.py`.

Every test runs the script on tmp git repos with HOME pointed at a tmp dir: a bare repo stands in
for the config repo, a project repo with an `origin` stands in for the project whose memory syncs.
"""

from __future__ import annotations

import importlib.util
import json
import os
import socket
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "scripts" / "setup_memory_sync.py"
_spec = importlib.util.spec_from_file_location("setup_memory_sync", SCRIPT)
setup = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(setup)

ID = ("-c", "user.name=t", "-c", "user.email=t@t")
LOCAL = Path(".claude") / "settings.local.json"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


@pytest.fixture
def env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    for k in list(os.environ):
        if k.startswith("GIT_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("JARVIS_MEMORY_STORE", raising=False)

    store_origin = tmp_path / "my-config.git"
    seed = tmp_path / "seed"
    git(tmp_path, "init", "-q", "--bare", "-b", "master", str(store_origin))
    git(tmp_path, "init", "-q", "-b", "master", str(seed))
    write(seed / "CLAUDE.md", "rules\n")
    write(seed / "skills" / "x" / "SKILL.md", "skill\n")
    write(seed / "memory" / "Other" / "repo" / "MEMORY.md", "other project\n")
    git(seed, "add", "--", "CLAUDE.md", "skills", "memory")
    git(seed, *ID, "commit", "-q", "-m", "seed")
    git(seed, "push", "-q", str(store_origin), "master")

    project = tmp_path / "proj"
    git(tmp_path, "init", "-q", "-b", "main", str(project))
    write(project / "README.md", "p\n")
    git(project, "add", "--", "README.md")
    git(project, *ID, "commit", "-q", "-m", "p")
    git(project, "remote", "add", "origin", "https://github.com/Foo/bar.git")

    class Env:
        pass

    e = Env()
    e.home, e.project, e.store_origin, e.tmp = home, project, store_origin, tmp_path
    e.store = home / ".claude" / "memory-store"
    e.mem = e.store / "memory" / "foo" / "bar"  # origin Foo/bar, keyed lowercase (#70)
    return e


def run(e, *extra: str) -> int:
    return setup.main(["--repo", str(e.project), "--store-url", str(e.store_origin), *extra])


def settings(checkout: Path) -> dict:
    return json.loads((checkout / LOCAL).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/Foo/bar.git",
        "https://github.com/Foo/bar",
        "git@github.com:Foo/bar.git",
        "ssh://git@github.com/Foo/bar.git",
        "https://user@example.com/Foo/bar/",
    ],
)
def test_origin_url_forms_give_owner_and_repo(url):
    assert setup.owner_repo(url) == ("Foo", "bar")


def test_points_the_checkout_and_its_worktrees_at_the_store(env):
    wt = env.project.parent / "proj-wt"
    git(env.project, "worktree", "add", "-q", "-b", "wt", str(wt))
    write(env.project / LOCAL, json.dumps({"permissions": {"allow": ["Bash(ls)"]}}))
    assert run(env) == 0
    for checkout in (env.project, wt):
        assert settings(checkout)["autoMemoryDirectory"] == env.mem.as_posix(), checkout
    assert settings(env.project)["permissions"] == {"allow": ["Bash(ls)"]}
    assert env.mem.is_dir()
    assert (env.store / "memory" / "Other" / "repo" / "MEMORY.md").is_file()
    assert not (env.store / "skills").exists()  # sparse: the store checks out memory/ only
    assert git(env.store, "rev-parse", "--abbrev-ref", "@{upstream}").strip() == "origin/master"


def test_the_store_follows_the_config_repos_own_default_branch(env):
    git(env.tmp / "seed", "push", "-q", str(env.store_origin), "master:main")
    git(env.store_origin, "symbolic-ref", "HEAD", "refs/heads/main")
    assert run(env) == 0
    assert git(env.store, "rev-parse", "--abbrev-ref", "HEAD", "@{upstream}").split() == [
        "main",
        "origin/main",
    ]
    assert (env.store / "memory" / "Other" / "repo" / "MEMORY.md").is_file()


def test_an_empty_config_repo_is_refused_before_the_store_is_made(env, capsys):
    empty = env.tmp / "empty.git"
    git(env.tmp, "init", "-q", "--bare", str(empty))
    assert setup.main(["--repo", str(env.project), "--store-url", str(empty)]) == 1
    assert "push a first commit" in capsys.readouterr().err
    assert not env.store.exists() and not (env.project / LOCAL).exists()


@pytest.mark.parametrize(
    ("config", "said"),
    [
        (None, "no config repo is named"),
        ("{", "cannot read which repo holds the memory"),
        (
            '{"config_repo": "octo-org/my-config"}',
            "cloning https://github.com/octo-org/my-config.git (sparse: memory/)",
        ),
    ],
    ids=["none", "broken", "named"],
)
def test_the_store_is_cloned_from_the_named_config_repo(env, monkeypatch, capsys, config, said):
    monkeypatch.setattr(setup.operator_conf, "PLUGIN_FILE", env.tmp / "absent.json")
    monkeypatch.setattr(setup, "visibility", lambda repo: "private")
    if config is not None:
        write(env.home / ".claude" / "operator.json", config)
    code = setup.main(["--repo", str(env.project), "--dry-run"])
    out = capsys.readouterr()
    assert said in out.out + out.err
    assert code == (0 if "octo-org" in said else 1)
    assert not env.store.exists() and not (env.project / LOCAL).exists()


@pytest.mark.parametrize(
    ("seen", "code", "said"),
    [
        ("public", 1, "octo-org/my-config is public"),
        ("", 0, "could not check that octo-org/my-config is private"),
    ],
    ids=["public", "unknown"],
)
def test_a_public_config_repo_is_refused(env, monkeypatch, capsys, seen, code, said):
    monkeypatch.setattr(setup.operator_conf, "PLUGIN_FILE", env.tmp / "absent.json")
    write(env.home / ".claude" / "operator.json", '{"config_repo": "octo-org/my-config"}')
    monkeypatch.setattr(setup, "visibility", lambda repo: seen)
    assert setup.main(["--repo", str(env.project), "--dry-run"]) == code
    out = capsys.readouterr()
    assert said in out.out + out.err
    assert ("cloning" in out.out) == (code == 0)


def test_an_existing_store_needs_no_config_repo(env, monkeypatch):
    assert run(env) == 0
    monkeypatch.setattr(setup.operator_conf, "PLUGIN_FILE", env.tmp / "absent.json")
    assert setup.main(["--repo", str(env.project)]) == 0


def test_the_missing_union_lines_are_printed_and_not_written(env, capsys):
    assert run(env) == 0
    (line,) = [ln for ln in capsys.readouterr().out.splitlines() if ".gitattributes" in ln]
    assert all(f"{pattern} merge=union" in line for pattern, _ in setup.UNION)
    assert not (env.store / ".gitattributes").exists()
    rules = [f"{pattern} merge=union" for pattern, _ in setup.UNION]
    write(env.store / ".gitattributes", "\n".join(rules[1:]) + "\n")
    assert run(env) == 0
    (line,) = [ln for ln in capsys.readouterr().out.splitlines() if ".gitattributes" in ln]
    assert line.endswith(f"in the config repo: {rules[0]}")
    write(env.store / ".gitattributes", "\n".join(rules) + "\n")
    assert run(env) == 0
    assert ".gitattributes" not in capsys.readouterr().out


@pytest.mark.skipif(not (REPO_ROOT / "memory").is_dir(), reason="this repo holds no memory store")
def test_this_repos_own_store_lacks_no_union_line():
    assert setup.missing_unions(REPO_ROOT) == []


def test_the_local_settings_stay_untracked_and_reach_new_worktrees(env):
    assert run(env) == 0
    git(env.project, "check-ignore", "-q", str(LOCAL))  # raises unless ignored
    include = (env.project / ".worktreeinclude").read_text(encoding="utf-8").splitlines()
    assert ".claude/settings.local.json" in include
    git(env.project, "check-ignore", "-q", ".worktreeinclude")
    assert git(env.project, "status", "--porcelain") == ""


def test_a_rerun_writes_nothing(env):
    assert run(env) == 0
    files = {p: p.read_bytes() for p in (env.project / ".claude").iterdir()}
    include = (env.project / ".worktreeinclude").read_bytes()
    exclude = (env.project / ".git" / "info" / "exclude").read_bytes()
    assert run(env) == 0
    assert {p: p.read_bytes() for p in (env.project / ".claude").iterdir()} == files
    assert (env.project / ".worktreeinclude").read_bytes() == include
    assert (env.project / ".git" / "info" / "exclude").read_bytes() == exclude


def test_changed_settings_are_backed_up_first(env):
    write(env.project / LOCAL, json.dumps({"autoMemoryDirectory": "C:/old"}))
    assert run(env) == 0
    backups = list((env.project / ".claude").glob("settings.local.json.bak-*"))
    assert [json.loads(b.read_text(encoding="utf-8")) for b in backups] == [
        {"autoMemoryDirectory": "C:/old"}
    ]


def test_a_repo_without_origin_is_refused(env, capsys):
    git(env.project, "remote", "remove", "origin")
    assert run(env) != 0
    assert "origin" in capsys.readouterr().err
    assert not (env.project / LOCAL).exists()


def test_a_tracked_worktreeinclude_is_not_edited(env, capsys):
    write(env.project / ".worktreeinclude", ".env\n")
    git(env.project, "add", "--", ".worktreeinclude")
    git(env.project, *ID, "commit", "-q", "-m", "wti")
    assert run(env) == 0
    assert (env.project / ".worktreeinclude").read_text(encoding="utf-8") == ".env\n"
    assert ".claude/settings.local.json" in capsys.readouterr().out


def test_dry_run_writes_nothing(env):
    assert run(env, "--dry-run") == 0
    assert not env.store.exists()
    assert not (env.project / LOCAL).exists()
    assert not (env.project / ".worktreeinclude").exists()


def test_migrate_copies_old_memory_and_never_overwrites(env):
    old = env.home / ".claude" / "projects" / setup.project_key(env.project) / "memory"
    write(old / "MEMORY.md", "old index\n")
    write(old / "new.md", "only in the old dir\n")
    write(old / "same.md", "same\n")
    assert run(env) == 0
    write(env.mem / "MEMORY.md", "store index\n")
    write(env.mem / "same.md", "same\n")
    assert run(env, "--migrate") == 0
    assert (env.mem / "new.md").read_text(encoding="utf-8") == "only in the old dir\n"
    assert (env.mem / "MEMORY.md").read_text(encoding="utf-8") == "store index\n"
    host = socket.gethostname()
    assert (env.mem / f"MEMORY.{host}.md").read_text(encoding="utf-8") == "old index\n"
    assert not (env.mem / f"same.{host}.md").exists()
    assert sorted(p.name for p in old.iterdir()) == ["MEMORY.md", "new.md", "same.md"]
    # A second differing copy from this host (a rerun, a second old directory) keeps the first.
    write(old / "MEMORY.md", "old index, edited\n")
    assert run(env, "--migrate") == 0
    assert run(env, "--migrate") == 0
    assert (env.mem / f"MEMORY.{host}.md").read_text(encoding="utf-8") == "old index\n"
    assert (env.mem / f"MEMORY.{host}-2.md").read_text(encoding="utf-8") == "old index, edited\n"
    assert sorted(p.name for p in env.mem.glob("MEMORY*")) == sorted(
        ["MEMORY.md", f"MEMORY.{host}.md", f"MEMORY.{host}-2.md"]
    )


def test_migrate_from_takes_a_former_checkouts_memory_too(env):
    """The same repo cloned at another path earlier left its memory under another key."""
    old = env.home / ".claude" / "projects" / setup.project_key(env.project) / "memory"
    former = env.home / ".claude" / "projects" / "C--Users-dev-GitHub-bar" / "memory"
    write(old / "MEMORY.md", "current index\n")
    write(former / "MEMORY.md", "former index\n")
    write(former / "topic.md", "former topic\n")
    write(former / "raw" / "deep" / "note.md", "nested\n")
    assert run(env, "--migrate", "--from", str(former)) == 0
    host = socket.gethostname()
    assert (env.mem / "MEMORY.md").read_text(encoding="utf-8") == "current index\n"
    assert (env.mem / f"MEMORY.{host}.md").read_text(encoding="utf-8") == "former index\n"
    assert (env.mem / "topic.md").read_text(encoding="utf-8") == "former topic\n"
    assert (env.mem / "raw" / "deep" / "note.md").read_text(encoding="utf-8") == "nested\n"
    assert sorted(p.relative_to(former).as_posix() for p in former.rglob("*") if p.is_file()) == [
        "MEMORY.md",
        "raw/deep/note.md",
        "topic.md",
    ]


@pytest.mark.parametrize(
    "checkout, key",
    [
        (r"C:\Users\me\my-config", "C--Users-me-my-config"),
        (
            r"C:\Users\me\my-config\.claude\worktrees\quiet-lovelace-0a1b2c",
            "C--Users-me-my-config--claude-worktrees-quiet-lovelace-0a1b2c",
        ),
    ],
)
def test_project_key_matches_claude_codes_directory_naming(checkout, key):
    """Keys in the shape Claude Code gives them under ~/.claude/projects on Windows."""
    assert setup.project_key(Path(checkout)) == key


def test_the_store_is_where_the_hook_looks_for_it(env, monkeypatch):
    """The hook syncs $JARVIS_MEMORY_STORE when set; setup must clone and point there too."""
    elsewhere = env.home.parent / "elsewhere" / "store"
    monkeypatch.setenv("JARVIS_MEMORY_STORE", str(elsewhere))
    assert run(env) == 0
    assert (
        settings(env.project)["autoMemoryDirectory"]
        == (elsewhere.resolve() / "memory" / "foo" / "bar").as_posix()
    )
    assert (elsewhere / ".git").is_dir()
    assert not env.store.exists()


@pytest.mark.parametrize("hook", ["memory-sync", "memory-bounds-check"])
def test_a_store_named_with_a_tilde_is_the_same_place_for_setup_and_hook(env, monkeypatch, hook):
    """settings.json `env` hands the variable over unexpanded; a hook that reads `~` as a folder
    name finds no store and says nothing."""
    monkeypatch.setenv("JARVIS_MEMORY_STORE", "~/store")
    spec = importlib.util.spec_from_file_location("hook", REPO_ROOT / "hooks" / f"{hook}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.store_dir() == setup.store_dir() == env.home / "store"


def test_a_tracked_local_settings_file_is_refused_before_anything_is_written(env, capsys):
    """Writing it would commit this device's store path into the project."""
    write(env.project / LOCAL, "{}\n")
    git(env.project, "add", "-f", "--", str(LOCAL))
    git(env.project, *ID, "commit", "-q", "-m", "tracked local settings")
    assert run(env) == 1
    err = capsys.readouterr().err
    assert f"{env.project / LOCAL} is tracked" in err
    assert (env.project / LOCAL).read_text(encoding="utf-8") == "{}\n"
    assert not env.store.exists()


def test_invalid_settings_json_is_refused_before_anything_is_written(env, capsys):
    wt = env.project.parent / "proj-wt"
    git(env.project, "worktree", "add", "-q", "-b", "wt", str(wt))
    write(wt / LOCAL, "{not json\n")
    assert run(env) == 1
    assert f"{wt / LOCAL} is not valid JSON" in capsys.readouterr().err
    assert not (env.project / LOCAL).exists()
    assert (wt / LOCAL).read_text(encoding="utf-8") == "{not json\n"
    assert not env.store.exists()


def test_a_worktree_git_refuses_is_named_even_when_git_writes_non_utf8(env, capsys):
    """Git on a localized Windows writes its errors in that codepage (a worktree owned by Administrators
    gets "dubious ownership"); decoding them as strict UTF-8 crashed with AttributeError."""
    wt = env.project.parent / "proj-wt"
    git(env.project, "worktree", "add", "-q", "-b", "wt", str(wt))
    (wt / ".git").unlink()  # git for Windows marks it hidden, which refuses an overwrite
    (wt / ".git").write_bytes(b"gitdir: " + str(env.tmp).encode() + b"/\xc0\xe4\xec\xe8\xed\n")
    assert run(env) == 1
    err = capsys.readouterr().err
    assert f"failed in {wt}: fatal:" in err
    assert not (env.project / LOCAL).exists()
    assert not env.store.exists()


def test_a_settings_file_with_a_bom_is_read(env):
    """Windows editors write a BOM; json.loads rejects one."""
    (env.project / LOCAL).parent.mkdir(parents=True)
    (env.project / LOCAL).write_bytes(b'\xef\xbb\xbf{"permissions": {"allow": ["Bash(ls)"]}}\n')
    assert run(env) == 0
    assert settings(env.project) == {
        "permissions": {"allow": ["Bash(ls)"]},
        "autoMemoryDirectory": env.mem.as_posix(),
    }


def push_to_store(e, files: dict[str, str]) -> None:
    """Commit `files` to the store's origin at exactly these paths. The index is written directly,
    so two spellings of one directory stay two even on a case-insensitive filesystem."""
    clone = e.tmp / "pusher"
    git(e.tmp, "clone", "-q", str(e.store_origin), str(clone))
    for path, text in files.items():
        blob = subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=clone,
            input=text,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        git(clone, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
    git(clone, *ID, "commit", "-q", "-m", "store content")
    git(clone, "push", "-q", "origin", "master")


def names(d: Path) -> list[str]:
    """Child names as stored on disk: `exists()` cannot tell spellings apart on Windows."""
    return sorted(p.name for p in d.iterdir())


def test_origins_differing_only_in_case_share_one_memory_dir(env):
    """GitHub names are case-insensitive; two devices' origins may spell one repo two ways (#70)."""
    assert run(env) == 0
    assert (
        settings(env.project)["autoMemoryDirectory"]
        == (env.store.resolve() / "memory" / "foo" / "bar").as_posix()
    )
    git(env.project, "remote", "set-url", "origin", "git@github.com:fOO/BAR.git")
    assert run(env) == 0
    assert (
        settings(env.project)["autoMemoryDirectory"]
        == (env.store.resolve() / "memory" / "foo" / "bar").as_posix()
    )
    assert names(env.store / "memory") == ["Other", "foo"]
    assert names(env.store / "memory" / "foo") == ["bar"]


def test_a_differently_cased_store_dir_is_reused_not_split(env):
    """A spelling another device already created stays the one, so no device's settings go stale."""
    push_to_store(env, {"memory/Foo/Bar/MEMORY.md": "from another device\n"})
    git(env.project, "remote", "set-url", "origin", "https://github.com/foo/bar.git")
    assert run(env) == 0
    assert (
        settings(env.project)["autoMemoryDirectory"]
        == (env.store.resolve() / "memory" / "Foo" / "Bar").as_posix()
    )
    assert names(env.store / "memory") == ["Foo", "Other"]
    assert names(env.store / "memory" / "Foo") == ["Bar"]


def test_two_spellings_in_the_store_are_refused(env, capsys):
    """Already split: picking one would hide the other's memory, so a person merges them."""
    push_to_store(env, {"memory/Foo/Bar/a.md": "a\n", "memory/foo/bar/b.md": "b\n"})
    assert run(env) == 1
    err = capsys.readouterr().err
    assert "memory/Foo/Bar" in err and "memory/foo/bar" in err, err
    assert not (env.project / LOCAL).exists()
