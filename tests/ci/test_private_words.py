"""`.claude/hooks/private_words.py` keeps private words out of this public repo (#2337).

Every case runs the script as CI and the hook do: a subprocess, against a real git history. The
word list here is made up; the real one is a secret.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = next(p for p in Path(__file__).resolve().parents if (p / ".github" / "workflows").is_dir())
SCRIPT = ROOT / ".claude" / "hooks" / "private_words.py"
STEP = "Scan the PR for private words"
WORDS = (
    "# a comment, not the word: clean\n\nzebrahost\nлиса-\\d+\n"  # the words are on lines 3 and 4
)


def _git(cwd, *args):
    config = [
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.invalid",
        "-c",
        "commit.gpgsign=false",
    ]
    done = subprocess.run(
        ["git", "-C", str(cwd), *config, *args], check=True, capture_output=True, encoding="utf-8"
    )
    return done.stdout.strip()


def _commit(cwd, name, content, message="change"):
    (cwd / name).write_text(content, "utf-8", newline="\n")
    _git(cwd, "add", name)
    _git(cwd, "commit", "-q", "-m", message)
    return _git(cwd, "rev-parse", "HEAD")


def _run(cwd, *args, stdin="", home=None, **env):
    """The script's (exit code, stderr)."""
    done = _process(cwd, *args, stdin=stdin, home=home, **env)
    return done.returncode, done.stderr


def _process(cwd, *args, stdin="", home=None, python=("-I",), **env):
    """The finished script. `home` is empty, so no list of this device is found."""
    base = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("PRIVATE_", "JARVIS_", "PR_", "CLAUDE_"))
    }
    home = str(home or cwd)
    return subprocess.run(
        [sys.executable, *python, str(SCRIPT), *args],
        cwd=cwd,
        env={**base, "HOME": home, "USERPROFILE": home, "PYTHONUTF8": "1", **env},
        input=stdin,
        capture_output=True,
        encoding="utf-8",
    )


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    _git(path, "init", "-q", "-b", "main")
    _commit(path, "old.md", "zebrahost was here before\n")
    return path


def test_scan_names_the_place_and_never_the_word(repo):
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, "new.md", "clean\nssh ZebraHost\n")
    code, err = _run(repo, "scan", base, head, PRIVATE_WORDS=WORDS)
    assert code == 1
    assert f"{head[:8]} new.md:2: matches line 3 of the word list" in err
    assert "zebrahost" not in err.lower()


def test_scan_reads_only_what_the_range_adds(repo):
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, "old.md", "zebrahost was here before\n# a comment, not the word: clean\n")
    assert _run(repo, "scan", base, head, PRIVATE_WORDS=WORDS) == (0, "")


def test_scan_says_how_many_words_it_checked_and_which_list(repo):
    """An outdated secret is green too: the count and the hash are what tells it (sha256 of the
    two patterns joined by a newline, `printf 'zebrahost\\nлиса-\\\\d+' | sha256sum`)."""
    head = _git(repo, "rev-parse", "HEAD")
    done = _process(repo, "scan", head, head, PRIVATE_WORDS=WORDS)
    line = "private words: checked 2 words, list sha fbfd8051\n"
    assert (done.returncode, done.stdout) == (0, line)
    assert _process(repo, "tree", PRIVATE_WORDS=WORDS).stdout == line


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8"])
def test_scan_reads_a_file_git_takes_for_binary(repo, encoding):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "new.txt").write_bytes("clean\0\nлиса-7\n".encode(encoding))
    _git(repo, "add", "new.txt")
    _git(repo, "commit", "-q", "-m", "change")
    code, err = _run(repo, "scan", base, "HEAD", PRIVATE_WORDS=WORDS)
    assert (code, "new.txt:2: matches line 4" in err) == (1, True)
    code, err = _run(repo, "tree", "new.txt", PRIVATE_WORDS=WORDS)
    assert (code, "new.txt:2: matches line 4" in err) == (1, True)


def test_scan_reads_a_word_a_later_commit_removes(repo):
    base = _git(repo, "rev-parse", "HEAD")
    _commit(repo, "new.md", "zebrahost\n")
    head = _commit(repo, "new.md", "clean\n")
    assert _run(repo, "scan", base, head, PRIVATE_WORDS=WORDS)[0] == 1


@pytest.mark.parametrize(
    ("name", "message", "env"),
    [
        ("zebrahost.md", "change", {}),
        ("new.md", "change\n\nseen on zebrahost", {}),
        ("new.md", "change", {"PR_TITLE": "move Лиса-7"}),
        ("new.md", "change", {"PR_BODY": "one\ntwo лиса-7"}),
    ],
    ids=["path", "message", "title", "body"],
)
def test_scan_reads_paths_messages_and_the_pr_text(repo, name, message, env):
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, name, "clean\n", message)
    assert _run(repo, "scan", base, head, PRIVATE_WORDS=WORDS, **env)[0] == 1


@pytest.mark.parametrize("words", ["", "  \n", "zebra(\n"], ids=["unset", "blank", "bad-regex"])
def test_scan_without_a_usable_list_is_red(repo, words):
    base = _git(repo, "rev-parse", "HEAD")
    head = _commit(repo, "new.md", "clean\n")
    code, err = _run(repo, "scan", base, head, PRIVATE_WORDS=words)
    assert code == 1
    assert "zebra(" not in err


def test_scan_of_an_unreadable_range_is_red(repo):
    assert _run(repo, "scan", "0" * 40, "HEAD", PRIVATE_WORDS=WORDS)[0] == 1


@pytest.mark.parametrize("name", ["zebrahost.md", "лиса-7.md"])
@pytest.mark.parametrize(
    "content", [b"", b"\x00\x01", b"one\nzebrahost\n"], ids=["empty", "binary", "text"]
)
def test_scan_reads_every_new_path_and_never_prints_a_private_one(repo, name, content):
    base = _git(repo, "rev-parse", "HEAD")
    (repo / name).write_bytes(content)
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", "change")
    code, err = _run(repo, "scan", base, "HEAD", PRIVATE_WORDS=WORDS)
    assert (code, "file 1 of the commit: matches line" in err) == (1, True)
    assert "zebrahost" not in err
    assert "лиса" not in err


def test_scan_reads_the_new_path_of_a_pure_rename_and_not_a_deleted_one(repo):
    _commit(repo, "clean.md", "some clean text\n")
    base = _git(repo, "rev-parse", "HEAD")
    _git(repo, "mv", "clean.md", "zebrahost.md")
    _git(repo, "commit", "-q", "-m", "rename")
    renamed = _git(repo, "rev-parse", "HEAD")
    assert _run(repo, "scan", base, renamed, PRIVATE_WORDS=WORDS)[0] == 1
    _git(repo, "rm", "-q", "zebrahost.md")
    _git(repo, "commit", "-q", "-m", "remove")
    assert _run(repo, "scan", renamed, "HEAD", PRIVATE_WORDS=WORDS) == (0, "")


def test_tree_reads_what_is_already_there(repo):
    code, err = _run(repo, "tree", PRIVATE_WORDS=WORDS)
    assert (code, "old.md:1: matches line 3" in err) == (1, True)


def _hook(repo, command, **env):
    call = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    return _run(repo, stdin=call, **{"PRIVATE_WORDS": WORDS, **env})[0]


def test_hook_blocks_a_push_of_commits_no_remote_has(repo):
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert _hook(repo, "git push origin HEAD") == 0  # the old word is already public
    _commit(repo, "new.md", "zebrahost\n")
    assert _hook(repo, "git -C . push -u origin HEAD") == 2
    assert _hook(repo, "git status") == 0


def test_hook_reads_the_branch_a_push_names_and_no_other(repo):
    _git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(repo, "switch", "-q", "-c", "topic/private")
    _commit(repo, "new.md", "zebrahost\n")
    _git(repo, "switch", "-q", "main")
    assert _hook(repo, "git push origin main") == 0
    assert _hook(repo, "git push origin topic/private-not-this") == 0
    assert _hook(repo, "git push origin topic/private:main") == 2
    assert _hook(repo, "git push --all origin") == 2


def test_hook_blocks_a_github_write_to_this_repo_only(repo):
    body = repo / "body.md"
    body.write_text("seen on zebrahost\n", "utf-8")
    assert _hook(repo, "gh issue create --title x --body 'on zebrahost'") == 2
    assert _hook(repo, "gh pr create --title x --body-file body.md") == 2
    assert _hook(repo, "gh api repos/Osasuwu/jarvis/issues -F body=@body.md") == 2
    assert _hook(repo, "gh api repos/Osasuwu/other/issues -F body=@body.md") == 0
    assert _hook(repo, "gh issue create --title x --body clean") == 0
    assert _hook(repo, "gh pr merge 1 --squash --body 'on zebrahost'") == 2
    assert _hook(repo, "gh pr list --search zebrahost") == 0


@pytest.mark.parametrize(
    ("command", "code"),
    [
        ("gh issue create -R Osasuwu/jarvis -b zebrahost && gh pr view 1 -R o/other", 2),
        ("gh issue create -b zebrahost; gh issue comment 1 -R o/other -b clean", 2),
        ("gh issue create --title x --body 'zebrahost, see repos/o/other/issues'", 2),
        ("gh issue create --body \"$(cat <<'E'\nzebrahost's --repo o/other\nE\n)\"", 2),
        ("gh -R github.com/Osasuwu/jarvis issue create -b zebrahost", 2),
        ('bash -c "gh issue create -b zebrahost"', 2),
        ("gh issue create -R o/other -b 'zebrahost, as in repos/Osasuwu/jarvis/issues'", 0),
        ("gh pr view 1 -R Osasuwu/jarvis && gh issue comment 1 -R o/other -b zebrahost", 0),
    ],
)
def test_hook_reads_the_target_of_each_gh_call_and_not_of_its_text(repo, command, code):
    assert _hook(repo, command) == code


def _hook_error(repo, command, **env):
    call = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    return _run(repo, stdin=call, **{"PRIVATE_WORDS": WORDS, **env})


@pytest.mark.parametrize(
    ("command", "name"),
    [
        ("gh issue create --body-file gone.md", "gone.md"),
        ("gh issue create -F $BODY", "$BODY"),
        ("gh api repos/Osasuwu/jarvis/issues -F body=@gone.md", "gone.md"),
        ("make body > made.md && gh pr create --body-file=made.md", "made.md"),
    ],
)
def test_hook_blocks_a_body_file_it_cannot_read(repo, command, name):
    assert _hook_error(repo, command) == (
        2,
        f"private words: file {name} could not be read, so what it sends was not checked. "
        "Write it in an earlier call and name it by its full path\n",
    )


@pytest.mark.parametrize(
    "command",
    [
        "gh issue create --body-file -",
        "gh api repos/Osasuwu/jarvis/issues -F draft=false",
        "gh issue create -R o/other --body-file gone.md",
        "cat > gone.md <<'E'\nclean\nE\ngh issue create --body-file gone.md",
        "grep -F 'gh pr create' gone.md",
        "glab issue create -F gone.md",
    ],
    ids=["stdin", "field", "other-repo", "heredoc", "text", "other-cli"],
)
def test_hook_passes_a_call_that_sends_no_unread_file(repo, command):
    assert _hook(repo, command) == 0


@pytest.mark.parametrize(
    "command",
    [
        "cd sub && gh issue create --body-file body.md",
        "gh issue create --body-file 'sub/a body.md'",
        'gh issue create --body "$(cat sub/body.md)"',
        "gh issue create -F $SUB/body.md",
    ],
    ids=["after-cd", "space", "cat", "variable"],
)
def test_hook_finds_the_body_file_however_it_is_named(repo, command):
    (repo / "sub").mkdir()
    for name in ("body.md", "a body.md"):
        (repo / "sub" / name).write_text("clean\nzebrahost\n", "utf-8")
    code, err = _hook_error(repo, command, SUB="sub")
    assert (code, "body.md:2: matches line 3" in err) == (2, True)


@pytest.mark.parametrize(
    ("repo_name", "files", "code"),
    [
        ("jarvis", [{"path": "a.md", "content": "one\ntwo zebrahost"}], 2),
        ("jarvis", [{"path": "a.md", "content": "clean"}], 0),
        ("other", [{"path": "a.md", "content": "zebrahost"}], 0),
    ],
    ids=["word", "clean", "other-repo"],
)
def test_hook_reads_all_an_mcp_github_write_sends(repo, repo_name, files, code):
    sent = {"owner": "Osasuwu", "repo": repo_name, "files": files}
    call = json.dumps({"tool_name": "mcp__github__push_files", "tool_input": sent})
    assert _run(repo, stdin=call, PRIVATE_WORDS=WORDS)[0] == code


@pytest.mark.parametrize("stdin", ["", "not json", "[]", '{"tool_input": "x"}'])
def test_hook_blocks_an_input_it_cannot_read(repo, stdin):
    assert _run(repo, stdin=stdin, PRIVATE_WORDS=WORDS)[0] == 2


def test_hook_reads_its_input_as_utf8_whatever_the_locale(repo):
    call = {"tool_name": "Bash", "tool_input": {"command": "gh issue create -b лиса-7"}}
    done = _process(
        repo,
        stdin=json.dumps(call, ensure_ascii=False),
        python=(),  # -I would ignore the next two variables
        PYTHONUTF8="0",
        PYTHONIOENCODING="cp1252",
        PRIVATE_WORDS=WORDS,
    )
    assert (done.returncode, "command line 1: matches line 4" in done.stderr) == (2, True)


def test_hook_blocks_a_write_when_the_named_list_is_not_there(repo):
    unset = {"PRIVATE_WORDS": "", "JARVIS_PRIVATE_WORDS": "gone.txt"}
    assert _hook_error(repo, "gh issue create -b clean", **unset) == (
        2,
        "private words: JARVIS_PRIVATE_WORDS names no file: gone.txt\n",
    )
    assert _hook(repo, "git status", **unset) == 0


def test_hook_finds_the_list_on_the_device_and_says_so_without_one(repo, tmp_path):
    _commit(repo, "new.md", "zebrahost\n")
    for command, said in [("git push", True), ("gh issue create -b x", True), ("ls", False)]:
        call = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
        done = _process(repo, stdin=call)
        assert (done.returncode, done.stderr) == (0, ""), command
        notice = "private words: no word list on this device, so this text was not checked."
        context = {"hookEventName": "PreToolUse", "additionalContext": notice}
        want = json.dumps({"hookSpecificOutput": context}) + "\n" if said else ""
        assert done.stdout == want, command
    listed = tmp_path / "home" / "jarvis-private" / "config" / "public-words.txt"
    listed.parent.mkdir(parents=True)
    listed.write_text(WORDS, "utf-8")
    home = tmp_path / "home"
    assert _hook(repo, "git push", PRIVATE_WORDS="", home=home) == 2


def test_the_required_check_runs_the_scan_with_the_secret():
    doc = yaml.safe_load((ROOT / ".github/workflows/gitleaks.yml").read_text("utf-8"))
    assert "edited" in doc[True]["pull_request"]["types"]  # YAML reads the key `on` as True
    (step,) = [s for s in doc["jobs"]["gitleaks"]["steps"] if s.get("name") == STEP]
    assert step["env"]["PRIVATE_WORDS"] == "${{ secrets.PRIVATE_WORDS }}"
    assert step["env"]["PR_BODY"] == "${{ github.event.pull_request.body }}"
    assert " .claude/hooks/private_words.py scan " in step["run"]
    assert "${{" not in step["run"]
    assert "continue-on-error" not in step
