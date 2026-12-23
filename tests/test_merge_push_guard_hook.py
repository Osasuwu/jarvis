"""PreToolUse merge-push-guard: no agent `--admin` merge, no default-branch push (Osasuwu/jarvis#2006); no repo merge policy.

Runs the real `hooks/merge-push-guard.py` as a subprocess with PreToolUse payloads (shape:
code.claude.com/docs/en/hooks.md), real `git` on temp repos with a local bare remote for the push rules,
and the real `hooks/hooks.json` registration through bash. Only `gh` is replaced: `tests/fake_gh.py` sits
first on PATH, answers the lookups from a scenario file and logs every call, so a test can tell "decided
without a lookup" from "decided after one". Contract: deny = exit 2 with the reason on stderr; ask = exit 0
with `permissionDecision: "ask"` on stdout; pass = exit 0 with nothing printed.
"""

import importlib.util
import io
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "hooks" / "merge-push-guard.py"
HOOKS = REPO_ROOT / "hooks" / "hooks.json"
FAKE_GH = Path(__file__).resolve().parent / "fake_gh.py"
BASH = shutil.which("bash")

RR = "acme/widgets"
DENY_PREFIX = "BLOCKED (merge-push-guard): "
ADMIN_DENY = DENY_PREFIX + "gh pr merge --admin is denied: it bypasses the merge gates."
# The user's own git config (push.default, remote.*.push, aliases) must not decide a test's outcome.
GIT_ISOLATION = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


class Gh:
    """A fake `gh` on PATH; `calls` is what the hook ran."""

    def __init__(self, tmp: Path, scenario: dict):
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.log = tmp / "gh-calls.jsonl"
        self.state = tmp / "gh-state.json"
        self.state.write_text(json.dumps({**scenario, "log": str(self.log)}), encoding="utf-8")
        if os.name == "nt":
            (self.bin / "gh.cmd").write_text(
                f'@"{sys.executable}" "{FAKE_GH}" %*\r\n', encoding="utf-8"
            )
        else:
            sh = self.bin / "gh"
            sh.write_text(
                f'#!/bin/sh\nexec "{sys.executable}" "{FAKE_GH}" "$@"\n', encoding="utf-8"
            )
            sh.chmod(0o755)

    def env(self, **extra) -> dict:
        env = {
            **os.environ,
            "PATH": str(self.bin) + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_GH_STATE": str(self.state),
            "PYTHONUTF8": "1",
            **GIT_ISOLATION,
            **extra,
        }
        env.pop("GH_REPO", None)
        return env

    @property
    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [
            json.loads(line)["argv"] for line in self.log.read_text(encoding="utf-8").splitlines()
        ]


@pytest.fixture(scope="session", autouse=True)
def compiled_hook(tmp_path_factory):
    """The hook compiled once. Python never caches the bytecode of a script it is given, so each of
    the ~1 800 hook processes here compiled 3 000 lines anew: half of its time. The tests still
    start a new process per call, on the same source."""
    global HOOK
    HOOK = tmp_path_factory.mktemp("hook") / "merge-push-guard.pyc"
    py_compile.compile(str(SCRIPT), cfile=str(HOOK), doraise=True)


HOOK = SCRIPT
HEAD_SHA = "a1b2c3d4" * 5


def rr_pr(number: int = 5) -> dict:
    return {
        "number": number,
        "url": f"https://github.com/{RR}/pull/{number}",
        "headRefOid": HEAD_SHA,
    }


def status_body(description: str | None, *others: dict) -> str:
    """The `commits/<sha>/status` answer: `others` plus a `risk-tier` status carrying `description`, if any."""
    statuses = list(others)
    if description is not None:
        statuses.append({"context": "risk-tier", "state": "success", "description": description})
    return json.dumps({"state": "success", "statuses": statuses})


def rr_scenario(tier: str | None, number: int = 5, description: str | None = None, **extra) -> dict:
    """A PR whose head carries a `risk-tier` status with final tier `tier` (None: no such status)."""
    if description is None and tier is not None:
        description = f"final {tier} (declared {tier}, computed {tier}): areas>=2"
    pr = rr_pr(number)
    endpoint = f"repos/{RR}/commits/{HEAD_SHA}/status?per_page=100"
    return {"prs": {str(number): pr, "": pr}, "api": {endpoint: status_body(description)}, **extra}


def payload(command: str, tool: str = "Bash", cwd: str | None = None) -> bytes:
    data = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": command}}
    if cwd is not None:
        data["cwd"] = cwd
    return json.dumps(data).encode()


def mcp_payload(**tool_input) -> bytes:
    return json.dumps(
        {
            "hook_event_name": "PreToolUse",
            "tool_name": "mcp__github__merge_pull_request",
            "tool_input": tool_input,
        }
    ).encode()


def run_hook(
    gh: Gh, command: str, tool: str = "Bash", cwd: str | None = None, env: dict | None = None
):
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=payload(command, tool, cwd),
        capture_output=True,
        env=env if env is not None else gh.env(),
        cwd=str(gh.bin.parent),
        timeout=60,
    )


def outcome(result) -> str:
    """ "deny", "ask" or "pass"; a pass must print nothing, a deny must print nothing on stdout."""
    stdout, stderr = result.stdout.decode(), result.stderr.decode()
    if result.returncode == 2:
        assert stdout == ""
        return "deny"
    assert result.returncode == 0, stderr
    if stdout.strip():
        assert stderr == ""
        assert set(json.loads(stdout)) == {"hookSpecificOutput"}
        decision = json.loads(stdout)["hookSpecificOutput"]
        assert decision["hookEventName"] == "PreToolUse"
        return decision["permissionDecision"]
    assert stderr == ""
    return "pass"


def reason(result) -> str:
    return json.loads(result.stdout.decode())["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.fixture
def gh(tmp_path):
    return Gh(tmp_path, {})


# --- rule 1: --admin is denied in every spelling, before any lookup -----------------------------

ADMIN_MERGES = [
    "gh pr merge 5 --admin",
    "gh pr merge --admin 5",
    "gh pr merge 5 --squash --admin",
    "gh pr merge 5 --admin=true",
    "gh pr merge 5 --repo o/r --admin",
    "gh pr merge -R o/r 5 --admin --squash",
    'gh pr merge 5 --admin --body "admin-merge: review-blind, tracking #1"',
    'gh pr merge 5 --body "admin-merge: false-failing-gate, tracking #2" --admin',
    "cd repo && gh pr merge 5 --admin",
    "git fetch origin; gh pr merge 5 --admin | tail -1",
    "gh pr merge 6 --squash\ngh pr merge 5 --admin",
    "GH_REPO=o/r gh pr merge 5 --admin",
    '"C:\\Program Files\\GitHub CLI\\gh.exe" pr merge 5 --admin',
    "gh pr merge 5 --repo acme/widgets --admin",
    # a `#` word on a later line of a quoted string is text, not a comment: the command after the string still runs
    'gh pr create --title t --body "Summary\n\nCloses #12" && gh pr merge 7 --admin',
    "gh pr create --title t --body 'Summary\n\nCloses #12' && gh pr merge 7 --admin",
    'git commit -m "fix: x\n#12 done" && gh pr merge 5 --admin',
    'git commit -m "fix: x\n#12 done"; gh pr merge 5 --admin',
    "C:\\Users\\x\\bin\\gh.exe pr merge 5 --admin",
    ".\\gh.exe pr merge 5 --admin",
    "gh pr mer''ge 5 --admin",
    "bash <<'EOF'\ngh pr merge 5 --admin\nEOF",
    "cat <<EOF | sh\ngh pr merge 5 --admin\nEOF",
    # an earlier word that merely ends in /gh must not hide the real command
    "GH_CONFIG_DIR=~/.config/gh gh pr merge 5 --admin",
    "GH_REPO=Osasuwu/gh gh pr merge 5 --admin",
    # command substitutions inside double quotes run
    'v="$(gh pr merge 5 --admin)"',
    'echo "x $(gh pr merge 5 --admin)"',
    'echo "a\\" $(gh pr merge 5 --admin)"',
    "echo '\"' $(gh pr merge 5 --admin)",
    # shell escapes and a glued redirect
    "gh pr merge 5 --admin>out",
    'gh pr merge 5 --body "<b>" --admin',
    # a substitution or subexpression before the flag must not cut the command short
    'gh pr merge 5 --body "$(date)" --admin',
    "gh pr merge 5 --squash --body \"$(cat <<'EOF'\nadmin-merge: review-blind, tracking #7\nEOF\n)\" --admin",
    'gh pr merge 5 -t "$(date)" --admin',
    "gh pr merge 5 --body $(cat msg.txt) --admin",
    "gh pr merge 5 --body a$(date)b --admin",
    'gh pr merge 5 --body "$((1+2))" --admin',
    "gh pr merge $(echo 5) --admin",
    'gh pr merge "$(gh pr view --json number -q .number)" --admin',
    "gh pr merge <(echo 5) --admin",
    "gh pr merge (Get-Content n.txt) --admin",
    "gh pr merge 5 --body (Get-Content n.txt) --admin",
    "gh pr merge 5 --body $(Get-Date) --admin",
    # a redirect in the middle of the command is not a command separator
    "gh pr merge 5 --squash 2>&1 --admin",
    "gh pr merge 5 &>out --admin",
    # a root-level flag between gh and pr is still a merge
    "gh -R o/r pr merge 5 --admin",
    "gh --repo o/r pr merge 5 --admin",
    "gh --repo=o/r pr merge 5 --admin",
    "gh -Ro/r pr merge 5 --admin",
    f"gh -R {RR} pr merge 5 --admin",
    # the .cmd and .bat shims of gh, in any case
    "gh.cmd pr merge 5 --admin",
    "GH.EXE pr merge 5 --admin",
    "gh.bat pr merge 5 --admin",
]

# Bash only: a Bash heredoc, brace expansion or arithmetic shift; the same text means something else in PowerShell
BASH_ADMIN_MERGES = [
    # a backslash escapes a letter in Bash; in PowerShell it is a plain character and `mer\ge` is no merge
    "gh pr mer\\ge 5 --admin",
    "g\\h pr merge 5 --admin",
    # a shell name that is a word of its own on the opening line makes the body a script, quoted or not
    "\"bash\" <<'EOF'\ngh pr merge 5 --admin\nEOF",
    "sudo 'sh' <<'EOF'\ngh pr merge 5 --admin\nEOF",
    "echo \"a b\" | sh <<'EOF'\ngh pr merge 5 --admin\nEOF",
    "gh pr create --title \"fix sh quoting\" --body-file - | bash <<'EOF'\ngh pr merge 5 --admin\nEOF",
    # an option value that opens like a shell command is one (`env -S` splits it and runs it)
    "env -S \"bash -s\" <<'EOF'\ngh pr merge 5 --admin\nEOF",
    "env --split-string='sh -c' <<'EOF'\ngh pr merge 5 --admin\nEOF",
    # a quoted `@'` is not a here-string opener in Bash, so the next line is a command
    "echo 'x @'\ngh pr merge 5 --admin\n'@",
    "echo @'\nx\n'; gh pr merge 5 --admin; echo '\n'@",
    # the heredoc delimiter is the whole word with its quotes removed
    'cat <<EO"F"\nx\nEOF\ngh pr merge 5 --admin\nEO',
    "cat <<E'O'F\nx\nEOF\ngh pr merge 5 --admin\nE",
    # an arithmetic shift is not a heredoc
    "echo $((x<<y))\ngh pr merge 5 --admin\ny",
    # a heredoc marker inside a multi-line quoted string is text
    "echo 'x\ny <<EOF z'\ngh pr merge 5 --admin\nEOF",
    # brace expansion makes the flag
    "gh pr merge 5 --{admin,squash}",
    "gh pr merge 5 --squash --{admin,delete-branch}",
    # a backslash at the end of a line continues the command in Bash, a backtick does not
    "gh pr merge 5 --squash \\\n  --admin",
    "echo `date`\ngh pr merge 5 --admin",
    # a comment runs to the end of its line: a trailing backslash or backtick in it continues nothing
    "# then run `git status`\ngh pr merge 5 --admin",
    "# trailing backslash \\\ngh pr merge 5 --admin",
    # a continuation joins a word that it splits; a comment after a command joins nothing
    "gh pr merge 5 --adm\\\nin",
    "echo hi # c \\\ngh pr merge 5 --admin",
    # in plain single quotes a backslash is literal: the quote closes and the command after it runs
    "echo 'a\\' && gh pr merge 5 --admin",
    "echo 'a\\'\ngh pr merge 5 --admin",
    # a `#` right after the `))` that closes `$((` is mid-word too
    "echo $((1))#x && gh pr merge 5 --admin",
    # `$'...'` lets a backslash escape the quote, so the `#` after it is text and the command after the string runs
    "echo $'it\\'s # x' && gh pr merge 5 --admin",
    # a `#` right after the `)` that closes `$(` is mid-word, not a comment
    "echo $(true)#x && gh pr merge 5 --admin",
    # a `${...}` holds a space-separated `#` that is no comment
    "echo ${X:-a #b} && gh pr merge 5 --admin",
    # `$[...]` is arithmetic, `<<` in it is no heredoc
    "echo $[1<<X]\ngh pr merge 5 --admin\nX]",
    # `$'...'` takes `\'` as a literal quote, so the `'` after the command closes nothing
    "echo $'a\\'b'; gh pr merge 5 --admin; echo \\'",
    # ANSI-C escapes in `$'...'` spell the word, and `$"..."` is the plain string
    "gh pr merge 5 $'--adm\\x69n'",
    'gh pr merge 5 $"--admin"',
    "gh $'pr' merge 5 --admin",
    # a NUL ends the value of a `$'...'` word, as it does in Bash
    "gh pr merge 5 $'--admin\\x00zz'",
    "gh pr merge 5 $'--admin\\0zz'",
    "gh pr merge 5 $'--admin\\c@zz'",  # \c@ is a NUL, the same cut
    # an unterminated `$'` is a stray quote: the lines after it are still commands
    "echo $'x\ngh pr merge 5 --admin",
]

# PowerShell only: here-strings, backtick escapes, literal backslashes and script-block braces
POWERSHELL_ADMIN_MERGES = [
    # a PowerShell here-string ends on its own line, and the command goes on after it
    "gh pr merge 5 --body @'\nx\n'@ --admin",
    'gh pr merge 5 --body @"\nx\n"@ --admin',
    # a here-string's body is an argument: one line is that word, and an empty one Windows PowerShell 5.1
    # drops like `''`
    "gh pr merge 5 @'\n--admin\n'@",
    'gh pr merge 5 @"\n--admin\n"@',
    'gh pr merge 5 --squash @"\n--admin\n"@',
    "gh @'\npr\n'@ merge 5 --admin",
    "$b = @'\n--admin\n'@; gh pr merge 5 $b",
    "gh pr merge 5 -t @'\n'@ -b --admin",
    'gh pr merge 5 -t @"\n"@ -b --admin',
    "gh pr merge 5 -R @'\n'@ -b --admin",
    'gh pr merge 5 --body @"\n"@ --subject --admin',
    "gh @'\n'@ pr merge 5 --admin",
    # text glued to the closing `'@` is a new argument in PowerShell: 5.1 hands gh `x`, `--admin`
    "gh pr merge 5 @'\nx\n'@--admin",
    "gh pr merge 5 -b @'\nx\n'@--admin",
    # a backslash is no escape, a doubled quote and a backtick are
    "echo \\' #'; gh pr merge 5 --admin",
    'echo "a`" # "; gh pr merge 5 --admin',
    'echo "a\\"; gh pr merge 5 --admin',
    # a double-quoted path may end in a backslash: the string closes there, so what follows is still a command
    'Get-ChildItem "C:\\Users\\x\\"; gh pr merge 5 --admin; Write-Host "ok"',
    'ls "C:\\temp\\" ; gh pr merge 5 --admin ; ls "C:\\temp\\"',
    'Get-ChildItem "C:\\Users\\x\\"\ngh pr merge 5 --admin\nWrite-Host "x"',
    'echo a\\"b"; gh pr merge 5 --admin; echo "c"',
    # after the stop-parsing token a `#` is a literal argument, not a comment
    "gh --% pr merge 5 -R other/x --subject #x --admin",
    "gh --% pr merge 5 --subject #x --admin",
    "gh pr merge 5 --% --subject #x --admin",
    # script-block braces separate commands
    "& {gh pr merge 5 --admin}",
    "& { gh pr merge 5 --admin}",
    "1 | % { gh pr merge $_ --admin}",
    # PowerShell resumes after the closing `#>` of a block comment
    "<# note #> gh pr merge 5 --admin",
    "<# note\n#> gh pr merge 5 --admin",
    "gh pr merge 5 <# the flag #> --admin",
    "<# c #>gh pr merge 5 --admin",
    # a quote opened on the line that closes a here-string stays open on the next line
    "echo @'\nx\n'@ \"a\n#\" ; gh pr merge 5 --admin",
    # a `<#` inside quotes opens no comment
    "echo '<# x'; gh pr merge 5 --admin",
    'echo "<# x"; gh pr merge 5 --admin',
    # a backtick at the end of a line continues the command in PowerShell, a backslash does not
    "gh pr merge 5 --squash `\n  --admin",
    "echo C:\\temp\\\ngh pr merge 5 --admin",
    # a comment runs to the end of its line: a trailing backslash or backtick in it continues nothing
    "# path C:\\temp\\\ngh pr merge 5 --admin",
    "# note`\ngh pr merge 5 --admin",
    # the backtick continuation leaves a gap, and a comment after a command joins nothing
    "gh pr merge 5 --squash `\n--admin",
    "echo hi # c `\ngh pr merge 5 --admin",
    # curly quotes quote in PowerShell
    "echo ‘a # b’; gh pr merge 5 --admin",
    "echo “a # b”; gh pr merge 5 --admin",
    # an apostrophe inside curly double quotes is text, and so is a double quote inside curly single quotes
    "echo “it's”; gh pr merge 5 --admin; echo “it's”",
    'echo ‘a"b’; gh pr merge 5 --admin; echo ‘a"b’',
    # every double quote of the family closes a string opened by any other
    'echo "a“; gh pr merge 5 --admin; echo “b"',
    # a here-string opens and closes on any quote of its family
    'echo @"\nx\n”@\ngh pr merge 5 --admin\n"@"',
    "echo @“\nx\n”@\ngh pr merge 5 --admin\n“@“",
    'echo @“\nx\n"@\ngh pr merge 5 --admin\n“@“',
    "echo @‘\nx\n’@\ngh pr merge 5 --admin\n‘@‘",
]


@pytest.mark.parametrize(
    "command",
    [
        "gh pr create --title \"fix sh quoting\" --body-file - <<'EOF'\nTo admin-merge: gh pr merge 74 --admin\nEOF",
        'gh pr create --title "fix(hook): bash quoting" --body "$(cat <<\'EOF\'\n## Summary\nNever run git push origin main\nEOF\n)"',
        'gh pr create --title "docs: sh examples" --body "$(cat <<\'EOF\'\nThe user runs gh pr merge 74 --admin --body x\nEOF\n)"',
        "gh pr create --title 'it is sh' --body-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        "gh pr create --title=\"fix sh quoting\" --body-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        "gh pr create -t 'bash is quoted' --body-file - <<'EOF'\ngit push origin main\nEOF",
        "git commit -m \"it's about bash\" -F - <<'EOF'\ngit push origin main\nEOF",
        # an option value that reads like a shell command line is still only that option's text
        "gh pr create --title \"sh -c quoting\" --body-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        "gh pr create --title \"run bash -c x\" --body-file - <<'EOF'\ngit push origin main\nEOF",
        "gh pr create --title=\"sh -c quoting\" --body-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        "gh pr create --body \"bash -c x\" --body-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        "gh pr create --message \"sh -c x\" --body-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        "gh pr create --subject=\"sh -c x\" --body-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        "git commit -m \"sh -c x\" -F - <<'EOF'\ngit push origin main\nEOF",
        "gh pr create -b 'bash -c x' --body-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        "gh pr create -t 'sh -c x' --body-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        # any other option's quoted value is text too, unless it opens like a shell command (`env -S "bash -s"`)
        "gh release create v1 --notes \"it is sh\" --notes-file - <<'EOF'\ngh pr merge 74 --admin\nEOF",
        "gh release create v1 --notes='run bash now' --notes-file - <<'EOF'\ngit push origin main\nEOF",
    ],
)
def test_a_heredoc_body_is_text_when_a_shell_name_is_only_inside_a_quoted_argument(
    gh, work, command
):
    # the standard PR-creation idiom: a title that says `sh` or `bash` must not turn the body into a script
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


# The Terminal-panel tool's command runs in PowerShell on Windows and in the host's sh over SSH, so it
# is read both ways (Osasuwu/jarvis#2145 AC2). Each spelling is an admin merge to one shell only: the
# other reading passes it or only asks.
@pytest.mark.parametrize("command", ["gh pr mer\\ge 5 --admin", "gh pr merge 5 --ad`m`in"])
def test_a_terminal_command_is_read_as_powershell_and_as_posix_shell(gh, command):
    result = run_hook(gh, command, "mcp__terminal__run_in_terminal")
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)


TERMINAL = "mcp__terminal__run_in_terminal"


def run_terminal(gh: Gh, session_cwd: Path, **tool_input):
    """The Terminal-panel tool: a new tab starts its shell in `tool_input.cwd` (default the session's),
    and a reused tab (`tab_id`) is a shell earlier commands may have moved anywhere."""
    data = {
        "hook_event_name": "PreToolUse",
        "tool_name": TERMINAL,
        "tool_input": tool_input,
        "cwd": str(session_cwd),
    }
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=json.dumps(data).encode(),
        capture_output=True,
        env=gh.env(),
        cwd=str(gh.bin.parent),
        timeout=60,
    )


@pytest.fixture
def master_checkout(work, tmp_path):
    """A second checkout of `work`'s repository, on master, beside the session's (on feature)."""
    path = tmp_path / "on-master"
    git(work, "worktree", "add", str(path), "master")
    return path


@pytest.mark.parametrize("command", ["git push origin HEAD", "git push", "git push -u origin HEAD"])
def test_a_terminal_push_reads_the_branch_of_the_tabs_cwd_not_the_sessions(
    gh, work, master_checkout, command
):
    # The session sits on `feature`; the new tab's shell starts in the checkout on master.
    result = run_terminal(gh, work, command=command, cwd=str(master_checkout))
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(DENY_PREFIX)


def test_a_terminal_push_from_a_feature_checkout_passes_whatever_the_sessions_branch(
    gh, work, master_checkout
):
    assert (
        outcome(run_terminal(gh, master_checkout, command="git push origin HEAD", cwd=str(work)))
        == "pass"
    )


@pytest.mark.parametrize("command", ["git push origin HEAD", "git push"])
def test_a_reused_terminal_tab_asks_on_a_push_whose_target_is_implicit(gh, work, command):
    # A reused tab's shell is wherever earlier commands left it, so its branch is unknown.
    result = run_terminal(gh, work, command=command, tab_id="3")
    assert outcome(result) == "ask"
    assert "unknown working directory" in reason(result)
    assert gh.calls == []


@pytest.mark.parametrize("command", ["gh pr merge --squash", "gh pr merge 5 --squash"])
def test_a_reused_terminal_tab_merge_without_admin_passes(gh, work, command):
    # No merge rule reads the repo any more, so an unknown directory does not matter to a merge.
    assert (outcome(run_terminal(gh, work, command=command, tab_id="3")), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    ("command", "expected"),
    [("git push origin master", "deny"), ("gh pr merge 5 --repo o/r --squash", "pass")],
)
def test_a_reused_terminal_tab_still_reads_an_explicit_target(gh, work, command, expected):
    assert outcome(run_terminal(gh, work, command=command, tab_id="3")) == expected


def test_a_terminal_cwd_that_is_no_local_directory_asks_on_an_implicit_push(gh, work, tmp_path):
    # Over SSH the tab's cwd is a path on the remote host; here it reads as an unknown directory.
    result = run_terminal(gh, work, command="git push origin HEAD", cwd=str(tmp_path / "not-here"))
    assert outcome(result) == "ask"
    assert "unknown working directory" in reason(result)


@pytest.mark.parametrize("command", ADMIN_MERGES)
@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_admin_merge_is_denied_without_a_lookup(gh, command, tool):
    result = run_hook(gh, command, tool)
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)
    assert gh.calls == []


@pytest.mark.parametrize(
    ("tool", "command"),
    [("Bash", c) for c in BASH_ADMIN_MERGES] + [("PowerShell", c) for c in POWERSHELL_ADMIN_MERGES],
)
def test_a_shell_specific_admin_merge_is_denied_without_a_lookup(gh, command, tool):
    result = run_hook(gh, command, tool)
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)
    assert gh.calls == []


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 5 -b= --admin",
        "gh pr merge 5 -t= --admin",
        "gh pr merge 5 -A= --admin",
        "gh pr merge 5 -sR= --admin",
    ],
)
@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_a_short_flag_with_a_bare_equals_takes_it_as_its_value_so_the_next_word_is_admin(
    gh, command, tool
):
    # gh's flag parser (pflag) reads `-b=` as `-b` with the value `=`: `-b=x` strips the `=` only when
    # something follows it. The next word is a flag of its own.
    result = run_hook(gh, command, tool)
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)
    assert gh.calls == []


# Windows PowerShell 5.1 drops an empty argument before calling gh: `-t '' -b --admin` reaches gh as
# `-t -b --admin`, so `-b` is the title and `--admin` a flag (reproduced with an argv echo).
EMPTY_ARGUMENT_ADMIN = [
    "gh pr merge 5 -t '' -b --admin",
    'gh pr merge 5 -t "" -b --admin',
    "gh pr merge 5 -R '' -b --admin",
    "gh pr merge 5 --body '' --subject --admin",
    "gh '' pr merge 5 --admin",
]


@pytest.mark.parametrize("command", EMPTY_ARGUMENT_ADMIN)
@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL])
def test_powershell_drops_an_empty_argument_so_the_admin_behind_it_is_a_flag(gh, command, tool):
    result = run_hook(gh, command, tool)
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)
    assert gh.calls == []


@pytest.mark.parametrize("command", EMPTY_ARGUMENT_ADMIN)
def test_bash_keeps_an_empty_argument_so_the_admin_behind_it_stays_a_flag_value(gh, command):
    # `-t '' -b --admin` in Bash: the title is empty and the body is the text `--admin`; `gh '' pr` names no subcommand
    assert (outcome(run_hook(gh, command)), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 5 -t '' --squash",
        "gh pr merge 5 -b '' --squash",
        "gh pr merge 5 -b ''",
        "gh pr merge 5 --subject '' --body ''",
    ],
)
@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL])
def test_a_powershell_empty_argument_that_frees_no_admin_flag_passes(gh, command, tool):
    # read with and without the empty word, neither argv holds --admin: no blanket prompt on `''`
    assert (outcome(run_hook(gh, command, tool)), gh.calls) == ("pass", [])


UNREADABLE_MERGE_ASK = "a `gh pr merge` argument is an expansion the hook cannot read (it may be --admin); confirm the merge"
STOP_PARSING_ASK = (
    "after `--%` PowerShell hands gh the rest of the line as it is (quotes, `;` and `%VAR%` included), "
    "which the hook cannot read; confirm the merge"
)


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 5 --% %X%",
        "gh pr merge 5 --% -R%X%",
        "gh pr merge 5 --% --squash -b %X%",
        # a word behind the `--` selector is still filled in, wherever the reading of the merge stops
        "gh pr merge 5 --% -- 6 %X%",
    ],
)
@pytest.mark.parametrize(
    ("tool", "asks"),
    [
        # after `--%` PowerShell fills `%X%` in from the environment: X=--admin makes an --admin merge
        ("PowerShell", [STOP_PARSING_ASK, UNREADABLE_MERGE_ASK]),
        (TERMINAL, [STOP_PARSING_ASK, UNREADABLE_MERGE_ASK]),
        # Bash hands gh `--%` itself, an unknown flag: the prompt is the fail-safe reading the issue asks for
        ("Bash", [UNREADABLE_MERGE_ASK]),
    ],
)
def test_a_percent_variable_after_stop_parsing_asks_in_every_tool(gh, command, tool, asks):
    result = run_hook(gh, command, tool)
    assert outcome(result) == "ask"
    assert reason(result) == "merge-push-guard: " + "; ".join(asks)
    assert gh.calls == []


@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL, "Bash"])
def test_a_percent_variable_after_stop_parsing_may_be_the_merge_subcommand(gh, tool):
    # `gh --% %Y% 5` with Y=`pr merge --admin`
    result = run_hook(gh, "gh --% %Y% 5", tool)
    assert outcome(result) == "ask"
    assert reason(result) == (
        "merge-push-guard: the subcommand of this `gh` is an expansion the hook cannot read; it may be `pr merge --admin`, confirm"
    )
    assert gh.calls == []


@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL])
def test_a_powershell_merge_whose_stop_parsing_text_frees_admin_from_single_quotes_is_denied(
    gh, tool
):
    # PowerShell 5.1 hands gh `-b`, `'x`, `--admin`, `y'`: single quotes are no quotes to gh, and since #373 the
    # hook reads the text after `--%` as gh does (it asked before)
    result = run_hook(gh, "gh pr merge 5 --% -b 'x --admin y'", tool)
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)
    assert gh.calls == []


def test_the_bash_reading_of_a_stop_parsing_merge_keeps_single_quotes(gh):
    # in Bash the single quotes hold `--admin` inside the body text
    assert outcome(run_hook(gh, "gh pr merge 5 --% -b 'x --admin y'")) == "pass"


@pytest.mark.parametrize(
    "command",
    [
        # `;` does not end the stop-parsing text: gh receives `;` and `--admin`
        "gh pr merge 5 --% ; --admin",
        "gh pr merge 5 --% --squash",
    ],
)
@pytest.mark.parametrize(
    ("tool", "expected"), [("PowerShell", "ask"), (TERMINAL, "ask"), ("Bash", "pass")]
)
def test_a_powershell_merge_with_stop_parsing_asks_since_gh_gets_the_text_unparsed(
    gh, command, tool, expected
):
    result = run_hook(gh, command, tool)
    assert outcome(result) == expected
    if expected == "ask":
        assert reason(result) == "merge-push-guard: " + STOP_PARSING_ASK
    assert gh.calls == []


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 5 --% --squash --admin",
        # `--admin=` is denied whatever its value, a `%VAR%` one included
        "gh pr merge 5 --% --admin=%X%",
    ],
)
@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL, "Bash"])
def test_a_literal_admin_after_stop_parsing_is_still_denied(gh, command, tool):
    result = run_hook(gh, command, tool)
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)
    assert gh.calls == []


@pytest.mark.parametrize(
    "command",
    [
        # more than one line: the hook does not spell the body as one word
        "gh pr merge 5 --body @'\nline one\nline two\n'@ --squash",
        # a `@"` body expands `$x`, which may be --admin
        'gh pr merge 5 @"\n$x\n"@',
        # a quote of either kind inside the body: 5.1 mangles a double quote in a native argument
        "gh pr merge 5 @'\nit's\n'@",
        "gh pr merge 5 -b @'\n\"x\" --admin\n'@",
        "gh pr merge @'\n\"--admin\"\n'@",
        # a second here-string opened on the closing line of the first: 5.1 hands gh `x`, `--admin`
        "gh pr merge 5 @'\nx\n'@ @'\n--admin\n'@",
        # text glued to the closing `'@`: the hook does not read that here-string
        "gh pr merge 5 @'\nx\n'@--squash",
    ],
)
def test_a_powershell_here_string_the_hook_cannot_spell_as_one_word_asks_in_a_merge(gh, command):
    result = run_hook(gh, command, "PowerShell")
    assert outcome(result) == "ask"
    assert reason(result) == "merge-push-guard: " + UNREADABLE_MERGE_ASK
    assert gh.calls == []


@pytest.mark.parametrize(
    "command",
    [
        # 5.1 hands gh `-t x -b --admin`: --admin is the body
        "gh pr merge 5 -t @'\nx\n'@ -b --admin",
        "gh pr merge 5 -t @'\n'@ -b --squash",
        # outside a merge or push a here-string is text, however many lines or `$` it holds
        "gh pr create --body @'\na\nb\n'@",
        'gh pr create --body @"\n$x\n"@',
        "$b = @'\na\nb\n'@; gh pr create --body $b",
        'git commit -m @"\n$x\n"@',
        "@'\na\nb\n'@ | Out-File notes.txt",
        # a shell name inside a one-line body read as a word does not make the body run
        "Set-Content notes.md @'\nin bash run gh pr merge 5 --admin\n'@",
    ],
)
def test_a_powershell_here_string_that_frees_no_admin_flag_passes(gh, command):
    result = run_hook(gh, command, "PowerShell")
    assert (outcome(result), gh.calls) == ("pass", [])


# Spellings where Windows PowerShell 5.1 hands gh `--admin` or git a default-branch target while the hook read
# the text another way. Each pairs with the Bash verdict it had before #373, which must not
# move: the Terminal tool reads the text as PowerShell and as sh, so only the PowerShell reading changes.
POWERSHELL_MISREADS = [
    # 1. an `@'` / `@"` PowerShell does not open as a here-string hides no line: mid-word, escaped, after `--%`
    ("Write-Output a@'\n'; gh pr merge 6 --admin; Write-Output z'\n'@", "deny"),
    ("Write-Output `@'\n'; gh pr merge 6 --admin; Write-Output z'\n'@", "deny"),
    ("Write-Output --% @'\ngh pr merge 6 --admin\nWrite-Output --% '@", "pass"),
    ("Write-Output a@'\n'; git push origin master; Write-Output z'\n'@", "deny"),
    ('Write-Output a@"\n"; gh pr merge 6 --admin; Write-Output z"\n"@', "deny"),
    # after `--%` a quote, a backtick and a `<#` are literal text: none of them carries over to the next line
    ("Write-Output --% 'x\ngh pr merge 6 --admin\nWrite-Output --% '", "pass"),
    ('Write-Output --% "x\ngh pr merge 6 --admin\nWrite-Output --% "', "pass"),
    ("Write-Output --% a`\ngh pr merge 6 --admin", "deny"),
    ("Write-Output --% <#\ngh pr merge 6 --admin\nWrite-Output --% #>", "deny"),
    # a backtick-escaped quote is a literal character, not the start of a string
    ("Write-Output `'; gh pr merge 6 --admin; Write-Output `'", "pass"),
    ('Write-Output "a`"b"; gh pr merge 6 --admin', "deny"),
    # 2. a `$(...)` in a `@"` body runs, whatever command the here-string belongs to
    ('Write-Output @"\n$(gh pr merge 6 --admin)\n"@', "deny"),
    ('Write-Output @"\nx $(git push origin master) y\n"@', "deny"),
    ('$b = @"\nnote\n$(gh pr merge 6 --admin)\n"@', "deny"),
    # 3. PowerShell splits arguments on \f, \v, NBSP, U+2003, U+0085 and U+2028 as on a space
    ("gh pr merge 5\f--admin", "pass"),
    ("gh pr merge 5\v--admin", "pass"),
    ("gh pr merge 5\u00a0--admin", "pass"),
    ("gh pr merge 5\u2003--admin", "pass"),
    ("gh pr merge 5\u0085--admin", "pass"),
    ("gh pr merge 5\u2028--admin", "pass"),
    ("git push origin feature\u00a0master", "pass"),
    # 4. 5.1 hands a native program a double quote inside an argument as a quote, which gh and git then strip
    ("gh pr merge '\"--admin\"'", "pass"),
    ("gh pr merge 5 -b '\\\" --admin \\\"'", "pass"),
    ('gh pr merge 5 `"--admin`"', "ask"),
    ("gh pr '\"merge\"' 5 --admin", "pass"),
    ("git push origin '\"master\"'", "pass"),
    ("git '\"push\"' origin master", "pass"),
]


@pytest.mark.parametrize("command,bash", POWERSHELL_MISREADS)
@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL])
def test_a_powershell_spelling_that_merges_with_admin_or_pushes_to_master_is_stopped(
    gh, work, command, bash, tool
):
    assert outcome(run_hook(gh, command, tool, cwd=str(work))) in ("deny", "ask")


@pytest.mark.parametrize("command,bash", POWERSHELL_MISREADS)
def test_the_bash_reading_of_a_powershell_misread_is_unchanged(gh, work, command, bash):
    assert outcome(run_hook(gh, command, cwd=str(work))) == bash


@pytest.mark.parametrize(
    "command",
    [
        # a here-string assignment, with or without spaces, still hides its text body
        "$b=@'\nnotes for the release\n'@; gh pr create --body $b",
        "$b = @'\nit's: git push origin master\n'@\ngh pr create --body $b",
        '$b = @"\nnote $x\n"@; gh pr create --body $b',
        # a `$(...)` in a `@"` body that merges with no flag runs, and is read as the merge it is
        'Write-Output @"\n$(git status)\n"@',
        # a separator inside quotes is part of that one argument
        "gh pr create --body 'a\u00a0--admin'",
        # after `--%` a `|` outside double quotes ends the verbatim text
        "Write-Output --% 'x | Write-Output y",
    ],
)
def test_a_powershell_spelling_that_merges_or_pushes_nothing_unsafe_passes(gh, work, command):
    assert (outcome(run_hook(gh, command, "PowerShell", cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize("operator", ["|", "&&"])
def test_a_pipe_ends_the_stop_parsing_text_and_the_next_command_is_read_as_powershell(
    gh, work, operator
):
    # the `'--admin'` after the operator is PowerShell's own quoting again, so gh gets --admin
    result = run_hook(
        gh, f"Write-Output --% x {operator} gh pr merge 6 '--admin'", "PowerShell", cwd=str(work)
    )
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)


# Spellings the #373 review found still hiding a merge or a push in PowerShell: the stop-parsing token in any form
# PowerShell takes as `--%`, the typographic quotes that group its text, a backtick-escaped blank before `@'`, a
# comment or nested parens inside a `$( )` of a `@"` body, a `""` inside a double-quoted string, `\"` after `--%`
POWERSHELL_REVIEW_BYPASSES = [
    'git push --% origin --repo=\\"x master',
    'git push --% origin "x"" master',
    'git -C . push --% origin --repo=\\"x master',
    'Write-Output --% "x\u201c | gh pr merge 6 --admin',
    'Write-Output --% \u201cx" | git push origin master',
    "Write-Output a` @'\n'; gh pr merge 6 --admin; Write-Output z'\n'@",
    "Write-Output a`\t@'\n'; git push origin master; Write-Output z'\n'@",
    'Write-Output @"\n$(#)\ngh pr merge 6 --admin\n)\n"@',
    'Write-Output @"\n$(<#)#>\ngh pr merge 6 --admin)\n"@',
    'Write-Output @"\n$(Write-Output (1); gh pr merge 6 --admin)\n"@',
    "Write-Output @\"\n$(Write-Output ')'; git push origin master)\n\"@",
    "Write-Output '--%' '\ngh pr merge 6 --admin\n# '",
    "Write-Output \"--%\" '\ngh pr merge 6 --admin\n# '",
    "Write-Output -`-% '\ngh pr merge 6 --admin\n# '",
    "Write-Output --%;'\ngit push origin master\n# '",
    "Write-Output x;--% '\ngh pr merge 6 --admin\n# '",
    "Write-Output '--%' @'\ngh pr merge 6 --admin\n'@",
    'gh pr merge 5 -b "a"""" --admin"',
    'git push origin "--repo=a"""" master"',
    "# c\x1c '\ngh pr merge 6 --admin\n# '",
    # a backtick after `--%` is plain text: it escapes nothing, so the quote after it opens no string either
    "Write-Output --% x`'\ngh pr merge 6 --admin",
    # an unclosed `$(` in a `@"` body: PowerShell may refuse the text, but the hook reads it rather than guess
    'Write-Output @"\n$(gh pr merge 6 --admin\n"@',
    # a backtick before a `"` in the text after `--%` escapes nothing: the group closes, and the `|` ends the text
    'Write-Output --% "a`" | gh pr merge 6 --admin',
    # PowerShell ends a line at a bare carriage return too, and with it the comment
    "# c\rgh pr merge 6 --admin",
    # a typographic `"` opens a group in the text after `--%` too: the `|` inside it ends nothing, so the `@'`
    # after it is text and opens no here-string over the next line
    "Write-Output --% \u201ca | @'\ngh pr merge 6 --admin\n'@'",
]


@pytest.mark.parametrize("command", POWERSHELL_REVIEW_BYPASSES)
@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL])
def test_a_powershell_spelling_found_in_review_is_stopped(gh, work, command, tool):
    assert outcome(run_hook(gh, command, tool, cwd=str(work))) in ("deny", "ask")


def test_a_backtick_escaped_double_quote_inside_a_string_keeps_the_string_open(gh, work):
    # PowerShell reads "a`"b" as one string; the merge after it runs with --admin
    result = run_hook(gh, 'Write-Output "a`"b"; gh pr merge 6 --admin', "PowerShell", cwd=str(work))
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)


@pytest.mark.parametrize(
    "command",
    [
        # an escaped `$(` in a `@"` body is plain text: nothing runs
        'Write-Output @"\n`$(gh pr merge 6 --admin)\n"@',
        # a `#` inside a word in the text after `--%` is plain text, and a later line still reads as code
        "Write-Output --% a#b\ngh pr create --title x",
        # after `--%` a `( )`, a `{ }` and a `$( )` are text git gets, not PowerShell code; a `;` or `&`
        # there is text too, but the hook denies the words `gh pr merge --admin` anywhere, so no pass case shows it
        'git status --% "$(gh pr merge 6 --admin)"',
        "git status --% (gh pr merge 6 --admin)",
        "git status --% {gh pr merge 6 --admin}",
        "git status --% $(gh pr merge 6 --admin)",
        # a backtick-escaped `"` keeps a PowerShell string open: the merge here is text inside it
        'Write-Output "a`"; gh pr merge 6 --admin; Write-Output `""',
    ],
)
def test_a_powershell_spelling_found_in_review_that_runs_nothing_unsafe_passes(gh, work, command):
    assert (outcome(run_hook(gh, command, "PowerShell", cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "separator", ["\x1c", "\x1d", "\x1e", "\x0b", "\x0c", "\r", "\u2028", "\u0085"]
)
def test_a_character_python_ends_lines_at_stays_inside_a_bash_comment(gh, work, separator):
    # Bash ends a line only at \n: the comment swallows the separator and the quote after it
    result = run_hook(gh, f"# c{separator} '\ngh pr merge 6 --admin\n# '", cwd=str(work))
    assert outcome(result) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "x=`gh pr merge 5 --admin`",
        'echo "x `gh pr merge 5 --admin`"',
        "gh pr merge `gh pr view --json number -q .number` --admin",
    ],
)
def test_a_bash_backtick_substitution_runs_its_command(gh, command):
    # Bash only: in PowerShell a backtick is an escape, not a substitution
    result = run_hook(gh, command)
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)
    assert gh.calls == []


def test_a_powershell_backtick_escapes_the_next_character(gh):
    # in PowerShell `--admin is the literal argument --admin; in Bash it would open a substitution
    result = run_hook(gh, "gh pr merge 5 `--admin", "PowerShell")
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)


@pytest.mark.parametrize(
    "command",
    [
        'gh pr merge 5 --repo o/r --body "--admin"',
        "gh pr merge 5 --repo o/r --subject --admin",
        "gh pr merge 5 --repo o/r -b --admin",
        "gh pr merge 5 --repo o/r --administrator",
        "gh pr view 5 --repo o/r --admin",
        'git commit -m "gh pr merge 5 --admin"',
        "echo 'gh pr merge 5 --admin'",
        "echo done # gh pr merge 5 --admin",
        'echo "a\nb" # gh pr merge 5 --admin',
        "gh pr create --body-file - <<'EOF'\nnever run gh pr merge 5 --admin\nEOF",
        'echo "$(date) gh pr merge 5 --admin"',
        "echo '$(gh pr merge 5 --admin)'",
        "echo '\"$(gh pr merge 5 --admin)\"'",
        'echo "\\$(gh pr merge 5 --admin)"',
        # a `#` after the `)` of a plain subshell starts a comment
        "(true)#x && gh pr merge 5 --admin",
        # in plain single quotes a backslash is literal: the quote closes before the comment
        "echo 'a\\' # gh pr merge 5 --admin",
        # the text of a `$'...'` string is text, whatever escaped quote it holds
        "echo $'a\\'b gh pr merge 5 --admin'",
        'echo $"gh pr merge 5 --admin"',
    ],
)
def test_admin_look_alikes_pass_without_a_lookup(gh, command):
    result = run_hook(gh, command)
    assert (outcome(result), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "echo <# gh pr merge 5 --admin #> done",
        "echo <# gh pr merge 5 --admin\n#> done",
        "echo <# one\ngh pr merge 5 --admin\n#> done",
    ],
)
def test_a_powershell_block_comment_hides_its_text_from_the_check(gh, command):
    result = run_hook(gh, command, "PowerShell")
    assert (outcome(result), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "echo “it's gh pr merge 5 --admin”",
        'echo ‘a"b gh pr merge 5 --admin’',
        "echo @“\ngh pr merge 5 --admin\n”@",
        "echo @‘\ngh pr merge 5 --admin\n’@",
        'echo @“\ngh pr merge 5 --admin\n"@',
    ],
)
def test_a_powershell_curly_quoted_string_hides_its_text_from_the_check(gh, command):
    result = run_hook(gh, command, "PowerShell")
    assert (outcome(result), gh.calls) == ("pass", [])


# --- a merge without --admin passes: a repo's own hooks hold its merge rule ---
#
# The hook once asked before one repo's merge whose head `risk-tier` status read final HIGH; that repo now
# carries the ask in a hook of its own. Every scenario below gives the fake gh a
# PR whose `risk-tier` status reads final HIGH, so a hook that still looked the PR up would ask.

MERGE_SPELLINGS = [
    f"gh pr merge 5 --repo {RR}",
    f"gh pr merge 5 -R {RR} --squash",
    f"gh pr merge --repo={RR} 5",
    f"gh pr merge https://github.com/{RR}/pull/5",
    f"GH_REPO={RR} gh pr merge 5",
    f"export GH_REPO={RR}; gh pr merge 5 --squash",
    f"gh -R {RR} pr merge 5",
    f"gh.cmd pr merge 5 --repo {RR}",
    "gh pr merge 5 --repo o/r --squash",
    "gh pr merge 5 --squash",
    "gh pr merge --squash",
    "gh pr merge --squash 2>/dev/null",
    "GH_REPO=$R gh pr merge 5",
]


@pytest.mark.parametrize("command", MERGE_SPELLINGS)
def test_a_merge_without_admin_passes_without_a_lookup(tmp_path, command):
    gh = Gh(tmp_path, rr_scenario("HIGH"))
    result = run_hook(gh, command)
    assert (outcome(result), result.stdout, gh.calls) == ("pass", b"", [])


# A value attached to a short flag is part of the same word: unquoted, `-R$R` splits into `-Ro/r --admin`
# . Every value-taking short flag of `gh pr merge`, before `pr`, between `pr` and `merge`,
# after `merge`, and behind a flag that takes none.
ATTACHED_UNREADABLE = [
    "gh pr merge 5 -R$R",
    "gh -R$R pr merge 5",
    "gh pr -R$R merge 5",
    "gh pr merge 5 -sR$R",
    "gh pr merge 5 -R=$R",
    "gh pr merge 5 -b$B",
    "gh pr merge 5 -t$T",
    "gh pr merge 5 -A$A",
    "gh pr merge 5 -F$F",
]


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge $PR --squash",
        "gh pr merge 5 --repo o/r $FLAGS",
        # a flag's value is an argument too: unquoted, `$R` can split into `o/r --admin`
        "gh pr merge 5 --repo $R",
        "gh pr merge 5 --repo=$R",
        "gh pr merge 5 -R $R",
        "gh pr merge 5 --subject $S",
        "gh -R $R pr merge 5",
        "gh pr -R $R merge 5",
        *ATTACHED_UNREADABLE,
    ],
)
def test_a_merge_argument_the_hook_cannot_read_still_asks(tmp_path, command):
    # it may be --admin
    gh = Gh(tmp_path, rr_scenario("LOW"))
    result = run_hook(gh, command)
    assert outcome(result) == "ask"
    assert reason(result) == (
        "merge-push-guard: a `gh pr merge` argument is an expansion the hook cannot read (it may be --admin); confirm the merge"
    )
    assert gh.calls == []


@pytest.mark.parametrize("command", ATTACHED_UNREADABLE)
@pytest.mark.parametrize("tool", ["PowerShell", "Terminal"])
def test_an_attached_short_flag_value_the_hook_cannot_read_asks_in_powershell_and_the_terminal(
    tmp_path, work, command, tool
):
    # In PowerShell `$R` is a variable as well; the Terminal tool is read as PowerShell and as sh.
    gh = Gh(tmp_path, rr_scenario("LOW"))
    result = (
        run_hook(gh, command, "PowerShell")
        if tool == "PowerShell"
        else run_terminal(gh, work, command=command)
    )
    assert outcome(result) == "ask"
    assert reason(result) == (
        "merge-push-guard: a `gh pr merge` argument is an expansion the hook cannot read (it may be --admin); confirm the merge"
    )
    assert gh.calls == []


@pytest.mark.parametrize(
    "command",
    [
        "gh pr merge 5 --repo o/r --squash",
        "gh -R o/r pr merge 5",
        "gh pr merge 5 -R o/r --subject 'a b'",
        # an attached literal value is read like a separate one
        "gh pr merge 5 -Ro/r --squash",
        "gh -Ro/r pr merge 5",
        "gh pr merge 5 -sRo/r",
        "gh pr merge 5 -bdone",
    ],
)
def test_a_merge_whose_flag_values_are_literal_passes(tmp_path, command):
    gh = Gh(tmp_path, rr_scenario("HIGH"))
    result = run_hook(gh, command)
    assert (outcome(result), gh.calls) == ("pass", [])


def test_the_hook_carries_no_repo_merge_policy_of_its_own():
    text = SCRIPT.read_text(encoding="utf-8")
    for needle in ("risk-tier", "TIER1_PREFIXES", "PROTECTED_PATHS", "protected_files.py"):
        assert needle not in text, needle


# --- rule 2: no push to master/main -------------------------------------------------------------


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        env={**os.environ, **GIT_ISOLATION},
    ).stdout.strip()


@pytest.fixture
def work(tmp_path):
    """`work` is a clone on branch `feature` (upstream origin/feature) of a bare `origin.git` holding master and feature."""
    remote = tmp_path / "origin.git"
    path = tmp_path / "work"
    git(tmp_path, "init", "--bare", "-b", "master", str(remote))
    git(tmp_path, "init", "-b", "master", str(path))
    (path / "a.txt").write_text("a", encoding="utf-8")
    git(path, "add", "a.txt")
    git(path, "commit", "-m", "init")
    git(path, "remote", "add", "origin", str(remote))
    git(path, "push", "-u", "origin", "master")
    git(path, "checkout", "-b", "feature")
    git(path, "push", "-u", "origin", "feature")
    (path / "sub").mkdir()
    return path


DENIED_PUSHES = [
    "git push origin master",
    "git push origin main",
    "git push -u origin master",
    "git push --force origin master",
    "git push --force-with-lease origin master",
    "git push origin HEAD:master",
    "git push origin feature:main",
    "git push origin +feature:master",
    "git push origin +master",
    "git push origin refs/heads/master",
    "git push origin HEAD:refs/heads/main",
    "git push origin :master",
    "git push --delete origin master",
    "git push origin feature master",
    "git push origin 'refs/heads/*:refs/heads/*'",
    "git push --all origin",
    "git push --mirror origin",
    "git push origin feature && git push origin master",
    "git status; git push origin main",
    "git push origin feature\ngit push origin main",
    "git push origin \\\n  master",
    "git push origin \\\n  HEAD:master",
    "C:\\Program Files\\Git\\cmd\\git.exe push origin master",
    ".\\git.exe push origin master",
    "git pu''sh origin master",
    "echo a#b; git push origin master",
    "bash <<'EOF'\ngit push origin master\nEOF",
    "GIT_WORK_TREE=/home/u/git git push origin master",
    "sudo -u git git push origin master",
    "env -C /home/u/git git push origin master",
    'out="$(git push origin master 2>&1)"',
    'echo "x $(git push origin master)"',
    'git commit -m "$(git push origin master)"',
    'echo "x `git push origin master`"',
    'echo "a\\" $(git push origin master)"',
    "echo '\"' $(git push origin master)",
    "git push origin m\\aster",
    "g\\it push origin master",
    "git push origin HEAD:main>log",
    # a substitution or subexpression before the refspec must not cut the command short
    'git push origin "$(echo a)" main',
    "git push origin $(date) main",
    'git push -o "$(echo x)" origin main',
    'git push "$(git remote)" main',
    'git -C "$(pwd)" push origin main',
    'git push origin "$(git branch --show-current):main"',
    "git push origin (git branch --show-current):main",
    # a redirect in the middle of the command is not a command separator
    "git push 2>&1 origin main",
    "git push origin 2>&1 main",
    "git push --force 2>&1 origin HEAD:main",
    # a checkout or switch earlier in the same command moves the branch a bare or HEAD push uses
    "git checkout main && git push",
    "git switch master && git push origin HEAD",
    "git checkout master\ngit merge feature\ngit push",
    "git checkout -B main origin/main && git push origin HEAD",
    "git branch -M main && git push origin HEAD",
    # --track / -t names the new local branch after the remote branch
    "git checkout --track origin/master && git push",
    "git switch --track origin/master && git push",
    "git checkout -t origin/main && git push origin HEAD",
    "git switch -t origin/main && git push",
    "git checkout --track=direct origin/master && git push",
    "git checkout --track origin/master && git commit --allow-empty -m x && git push",
    "git checkout --track origin/master && git merge feature && git push",
    "git checkout --track refs/remotes/origin/master && git push",
    # a refspec that updates the default branch without naming it
    "git push origin :",
    "git push origin +:",
    "git push origin 'refs/*:refs/*'",
    "git push origin 'refs/heads/m*:refs/heads/m*'",
    "git push origin heads/master",
    "git push origin feature:heads/main",
    # a bare `--` after the target ends the options, it does not make the checkout a file restore
    "git checkout main -- && git push -u origin HEAD",
    "git checkout master -- && git push",
    "git checkout -f master -- && git push origin HEAD",
    # an attached -b/-B/-c/-C value names the new branch
    "git checkout -bmain && git push -u origin HEAD",
    "git switch -cmain && git push origin HEAD",
    "git checkout -Bmain && git push",
    "git switch -Cmain && git push",
    # a separate-value global option of git
    "git --attr-source HEAD push origin main",
    # brace expansion makes the refspecs
    "git push origin {main,feature}",
    # a quoted `@'` is not a here-string opener in Bash, so the next line is a command
    "echo 'x @'\ngit push origin main\n'@",
    "echo @'\nx\n'; git push origin main; echo '\n'@",
    # the heredoc delimiter is the whole word with its quotes removed; an arithmetic shift is no heredoc
    'cat <<EO"F"\nx\nEOF\ngit push origin main\nEO',
    "cat <<E'O'F\nx\nEOF\ngit push origin main\nE",
    "echo $((x<<y))\ngit push origin main\ny",
    # a `#` word on a later line of a quoted string is text, not a comment: the push after the string still runs
    'git commit -m "fix: x\n\nCloses #12" && git push origin master',
    'git commit -m "fix: x\n\nCloses #12" && git push origin HEAD:main',
    "git commit -m 'fix: x\n#12 done' && git push origin main",
    'git commit -m "fix: x\n#12 done"; git push origin main',
    # a heredoc marker inside a multi-line quoted string is text
    "echo 'x\ny <<EOF z'\ngit push origin main\nEOF",
    # --branches is an alias of --all
    "git push --branches origin",
    # git accepts any unambiguous prefix of a long option
    "git push --mirr origin",
    "git push --mi origin",
    "git push --al origin",
    "git push --br origin",
    # a backslash at the end of a line continues the command in Bash, a backtick does not
    "echo `date`\ngit push origin main",
    # a comment runs to the end of its line: a trailing backslash or backtick in it continues nothing
    "# then run `git status`\ngit push origin main",
    "# trailing backslash \\\ngit push origin main",
    # a continuation joins a word that it splits; a comment after a command joins nothing
    "git push origin ma\\\nster",
    "echo hi # c \\\ngit push origin master",
    # in plain single quotes a backslash is literal: the quote closes and the push after it runs
    "echo 'a\\' && git push origin master",
    "echo 'a\\'\ngit push origin master",
    # a `#` right after the `))` that closes `$((` is mid-word too
    "echo $((1))#x && git push origin master",
    # `$'...'` lets a backslash escape the quote, so the `#` after it is text and the push after the string runs
    "git commit --allow-empty -m $'fix: don\\'t drop #12' && git push origin main",
    "echo $'it\\'s # x' && git push origin main",
    # a `#` right after the `)` that closes `$(` is mid-word, not a comment
    "echo $(true)#x && git push origin main",
    # a `${...}` holds a space-separated `#` that is no comment
    "echo ${X:-a #b} && git push origin main",
    # `$[...]` is arithmetic, `<<` in it is no heredoc
    "echo $[1<<X]\ngit push origin main\nX]",
    # a cd or -C between a checkout and the push does not undo the checkout
    "git checkout master && cd sub && git push",
    "git checkout master && git -C . push",
    "git checkout master && git -C sub push origin HEAD",
    "git -C . checkout master && git push",
    "git -C . checkout master && git -C . push",
    'git checkout master && cd "$X" && git push',
    # `$'...'` takes `\'` as a literal quote, so the `'` after the push closes nothing
    "echo $'a\\'b'; git push origin master; echo \\'",
    # a `$'...'` or `$"..."` refspec is the plain word, with ANSI-C escapes decoded
    "git push origin $'main'",
    'git push origin $"main"',
    "git push origin $'\\x6dain'",
    "git push origin $'ma\\151n'",
    "git push origin $'m\\u0061in'",
    "git push origin $'main\\x00zz'",
    "git push origin $'main\\0zz'",
    "git push origin $'main\\c@zz'",
    "echo $'x\ngit push origin main",
    # a rebase checks out its branch argument, and symbolic-ref moves HEAD
    "git rebase origin/master master && git push",
    "git rebase feature master && git push",
    "git rebase -i origin/master master && git push",
    "git rebase --onto origin/master feature master && git push origin HEAD",
    "git rebase --root master && git push",
    "git symbolic-ref HEAD refs/heads/master && git push",
    "git symbolic-ref -m x HEAD refs/heads/main && git push origin HEAD",
    # naming HEAD or @ moves nowhere: the branch checked out before is still the one pushed
    "git checkout master && git checkout HEAD && git push",
    "git checkout master && git switch @ && git push",
    "git checkout master && git rebase origin/master HEAD && git push",
]

# PowerShell only: here-strings, backtick escapes, literal backslashes and script-block braces
POWERSHELL_DENIED_PUSHES = [
    # a here-string ends on its own line, and the command goes on after it
    "git push origin @'\nx\n'@ main",
    # a one-line here-string body is the word it holds
    "git push origin @'\nmaster\n'@",
    # text glued to the closing `'@` is a new argument: 5.1 hands git `feature`, `master`
    "git push origin @'\nfeature\n'@master",
    "echo \\' #'; git push origin main",
    'echo "a`" # "; git push origin main',
    # a double-quoted path may end in a backslash: the string closes there, so what follows is still a command
    'Get-ChildItem "C:\\Users\\x\\"; git push origin master; Write-Host "ok"',
    'Copy-Item a.txt "C:\\temp\\"; git push origin main; Copy-Item b.txt "C:\\temp\\"',
    'New-Item -ItemType Directory -Force "$env:TEMP\\scratch\\" | Out-Null; git push origin master; Write-Host "done"',
    "& {git push origin main}",
    "if ($true) { git push origin main}",
    "try{git push origin main}catch{}",
    # a `#` word on a later line of a quoted string is text, not a comment
    'git commit -m "fix: x\n\nCloses #12"; git push origin main',
    # PowerShell resumes after the closing `#>` of a block comment
    "<# note #> git push origin main",
    "<# note\n#> git push origin main",
    "git push <# the remote #> origin main",
    "git push<#c#> origin main",
    "<# c #>git push origin main",
    # a quote opened on the line that closes a here-string stays open on the next line
    "echo @'\nx\n'@ \"a\n#\" ; git push origin main",
    # a `<#` inside quotes opens no comment
    "echo '<# x'; git push origin main",
    'echo "<# x"; git push origin main',
    # a backtick at the end of a line continues the command in PowerShell (in Bash it opens a substitution: a syntax error)
    "git push origin `\n  master",
    # a backslash at the end of a line is a path character in PowerShell: the next line is a command
    "echo C:\\temp\\\ngit push origin main",
    # a comment runs to the end of its line: a trailing backslash or backtick in it continues nothing
    "# path C:\\temp\\\ngit push origin main",
    "# note`\ngit push origin main",
    # the backtick continuation leaves a gap, and a comment after a command joins nothing
    "git push origin`\nmaster",
    "echo hi # c `\ngit push origin master",
    # curly quotes quote in PowerShell
    "git commit -m “fix #12”; git push origin main",
    "echo ‘a # b’; git push origin main",
    # an apostrophe inside curly double quotes is text, and every double quote of the family closes a string
    "git commit -m “it's done”; git push origin main; echo “that's it”",
    'echo ‘a"b’; git push origin main; echo ‘a"b’',
    'echo "a“; git push origin master; echo “b"',
    # a here-string opens and closes on any quote of its family
    'echo @"\nx\n”@\ngit push origin master\n"@"',
    "echo @“\nx\n”@\ngit push origin master\n“@“",
    "echo @‘\nx\n’@\ngit push origin master\n‘@‘",
    # a here-string piped into a shell runs its body; it ends at the first line that opens with a closer of its own family
    "@'\ngit push origin main\n'@ | bash",
    "@‘\ngit push origin main\n’@ | bash",
    '@"\ngit push origin main\n"@ | bash',
    "@'\n\"@\ngit push origin main\n'@ | bash",
    "@'\n$@\ngit push origin main\n'@ | bash",
]


@pytest.mark.parametrize("command", DENIED_PUSHES)
def test_push_to_a_default_branch_is_denied(gh, work, command):
    result = run_hook(gh, command, cwd=str(work))
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(DENY_PREFIX)
    assert "is denied - push a feature branch and open a PR" in result.stderr.decode()


@pytest.mark.parametrize("command", POWERSHELL_DENIED_PUSHES)
def test_a_powershell_push_to_a_default_branch_is_denied(gh, work, command):
    result = run_hook(gh, command, "PowerShell", cwd=str(work))
    assert outcome(result) == "deny"
    assert "is denied - push a feature branch and open a PR" in result.stderr.decode()


def test_a_powershell_push_with_a_second_here_string_on_the_closing_line_asks(gh, work):
    # 5.1 hands git `feature`, `master`; the hook does not read a here-string that chains on
    result = run_hook(
        gh, "git push origin @'\nfeature\n'@ @'\nmaster\n'@", "PowerShell", cwd=str(work)
    )
    assert outcome(result) == "ask"
    assert reason(result) == (
        "merge-push-guard: a `git push` destination is an expansion the hook cannot read; cannot rule out master/main, confirm"
    )


# Windows PowerShell 5.1 drops an empty argument before calling git, as it does for gh
#: `-o '' -o master` reaches git as `-o -o master`, so the second `-o` is the
# first one's value and `master` a refspec. The command is read with and without its empty words.
EMPTY_ARGUMENT_PUSHES = [
    "git push origin -o '' -o master",
    'git push origin -o "" -o master',
    "git push origin --push-option '' --push-option master",
    "git push origin --receive-pack '' --receive-pack main",
    # `git '' push` names no subcommand in a shell that keeps the word; 5.1 hands git `push`
    "git '' push origin master",
    # the empty word decides the branch a later bare push updates: 5.1 hands git `switch master`
    "git switch '' master; git push",
    "git checkout '' master; git push",
]


@pytest.mark.parametrize("command", EMPTY_ARGUMENT_PUSHES)
@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL])
def test_powershell_drops_an_empty_argument_so_the_default_branch_behind_it_is_pushed(
    gh, work, command, tool
):
    result = run_hook(gh, command, tool, cwd=str(work))
    assert outcome(result) == "deny"
    assert "is denied - push a feature branch and open a PR" in result.stderr.decode()


@pytest.mark.parametrize("command", EMPTY_ARGUMENT_PUSHES[:5])
def test_bash_keeps_an_empty_argument_so_the_default_branch_behind_it_stays_a_value(
    gh, work, command
):
    # in Bash `-o '' -o master` is two push options and no refspec: a bare push from `feature`
    assert outcome(run_hook(gh, command, cwd=str(work))) == "pass"


@pytest.mark.parametrize(
    "command",
    [
        "git push origin -o '' feature",
        "git push origin -o '' -o x feature",
        "git -c x.y='' push origin feature",
    ],
)
@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL])
def test_a_powershell_empty_argument_that_frees_no_default_branch_passes(gh, work, command, tool):
    # read with and without the empty word, neither argv pushes master/main: no blanket prompt on `''`
    assert outcome(run_hook(gh, command, tool, cwd=str(work))) == "pass"


CHECKOUT_PUSH_ASK = (
    "cannot tell which branch `git push` updates after a checkout or switch in the same command"
)


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        # `$null` never reaches git: `git switch master`, then a bare push of master
        ("PowerShell", "git switch $null master; git push"),
        (TERMINAL, "git switch $null master; git push"),
        ("PowerShell", "git switch @a master; git push"),  # an empty splat vanishes the same way
        (
            "Bash",
            "git checkout $X master; git push",
        ),  # an unquoted empty `$X` vanishes in a POSIX shell
        ("Bash", "git switch $X master; git push"),
    ],
)
def test_an_unreadable_word_in_a_checkout_before_a_bare_push_asks_since_it_may_vanish(
    gh, work, tool, command
):
    result = run_hook(gh, command, tool, cwd=str(work))
    assert outcome(result) == "ask"
    assert reason(result) == "merge-push-guard: " + CHECKOUT_PUSH_ASK


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_an_unreadable_revision_that_restores_files_before_a_bare_push_passes(gh, work, tool):
    # `<tree> -- <path>` restores a file whatever the revision is: the branch stays `feature`
    assert (
        outcome(run_hook(gh, "git checkout $REV -- f.txt; git push", tool, cwd=str(work))) == "pass"
    )


ARGUMENT_PUSH_ASK = (
    "an argument of this `git push` is an expansion the hook cannot read; empty it vanishes (`-o $X -o master` "
    "reaches git as `-o -o master`), split or as a flag (`--all`) it may push master/main too, confirm"
)


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        # a PowerShell `$null` argument never reaches git, in any version: git gets `-o -o master`
        ("PowerShell", "git push origin -o $null -o master"),
        ("PowerShell", "git push origin --push-option $env:OPT --push-option master"),
        ("PowerShell", "git push @opts origin feature"),
        # an empty variable unquoted vanishes in a shell too, and a split one may bring a refspec or a flag
        ("Bash", "git push origin -o $X -o master"),
        ("Bash", "git push origin -o$X feature"),
        ("Bash", "git push origin --push-option=$X feature"),
        ("Bash", "git push --$X origin feature"),
        ("Bash", "git push origin $SRC:feature"),
        ("Bash", "git push origin --receive-pack `cmd` feature"),
    ],
)
def test_a_push_argument_the_hook_cannot_read_asks_since_it_may_vanish_or_split(
    gh, work, tool, command
):
    result = run_hook(gh, command, tool, cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])
    assert reason(result) == "merge-push-guard: " + ARGUMENT_PUSH_ASK


STOP_PARSING_PUSH_ASK = (
    "after `--%` PowerShell hands git the rest of the line as it is (quotes, `;` and `%VAR%` included), "
    "which the hook cannot read; cannot rule out master/main, confirm"
)
PERCENT_PUSH_ASK = "a `%VAR%` after `--%` is filled in from the environment in PowerShell, so it may name master/main; confirm"


@pytest.mark.parametrize(
    "command",
    [
        "git push --% origin feature",
        "git --% push origin feature",
        # `;` does not end the stop-parsing text: git receives `feature;`, `master`
        "git push --% origin feature; master",
        # single quotes are no quotes to git after `--%`
        "git push --% origin 'feature'",
    ],
)
@pytest.mark.parametrize(
    ("tool", "expected"), [("PowerShell", "ask"), (TERMINAL, "ask"), ("Bash", "pass")]
)
def test_a_powershell_push_with_stop_parsing_asks_since_git_gets_the_text_unparsed(
    gh, work, command, tool, expected
):
    result = run_hook(gh, command, tool, cwd=str(work))
    assert outcome(result) == expected
    if expected == "ask":
        assert reason(result) == "merge-push-guard: " + STOP_PARSING_PUSH_ASK


@pytest.mark.parametrize(
    "command",
    [
        "git push --% origin %X%",
        "git --% push origin %X%",
        # the variable is the value of `-o` to the hook's reading, but a mark is read over the whole tail
        # (the #354 lesson: a parser that stops early must not hide it)
        "git push --% origin -o %X% feature",
        "git push --% -- origin feature %X%",
    ],
)
@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL, "Bash"])
def test_a_percent_variable_after_stop_parsing_in_a_push_asks_in_every_tool(
    gh, work, command, tool
):
    # after `--%` PowerShell fills `%X%` in from the environment: X=master pushes master
    result = run_hook(gh, command, tool, cwd=str(work))
    assert outcome(result) == "ask"
    expected = STOP_PARSING_PUSH_ASK if tool in ("PowerShell", TERMINAL) else PERCENT_PUSH_ASK
    assert expected in reason(result)


@pytest.mark.parametrize(
    "command",
    ["git push --% origin master", "git --% push origin main", "git push --% origin %X% master"],
)
@pytest.mark.parametrize("tool", ["PowerShell", TERMINAL, "Bash"])
def test_a_literal_default_branch_after_stop_parsing_is_still_denied(gh, work, command, tool):
    result = run_hook(gh, command, tool, cwd=str(work))
    assert outcome(result) == "deny"
    assert "is denied - push a feature branch and open a PR" in result.stderr.decode()


def test_the_deny_names_the_branch_and_the_alternative(gh, work):
    result = run_hook(gh, "git push origin HEAD:main", "PowerShell", cwd=str(work))
    assert (
        result.stderr.decode().strip()
        == DENY_PREFIX + "direct push to main is denied - push a feature branch and open a PR"
    )


def test_push_via_git_dash_c_or_cd_is_judged_in_the_target_repo(gh, work, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, f'git -C "{work}" push', cwd=str(elsewhere))) == "deny"
    assert outcome(run_hook(gh, f'cd "{work}" && git push origin', cwd=str(elsewhere))) == "deny"
    git(work, "checkout", "feature")
    assert outcome(run_hook(gh, f'git -C "{work}" push', cwd=str(elsewhere))) == "pass"
    assert outcome(run_hook(gh, f'cd "{work}" && git push origin', cwd=str(elsewhere))) == "pass"


def test_an_unquoted_windows_path_is_a_path_not_an_escape(gh, work, tmp_path):
    # read as shell escapes the backslashes vanish and the directory is unknown: that reading may deny, never ask
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, f"git -C {work} push", cwd=str(elsewhere))) == "deny"
    git(work, "checkout", "feature")
    assert outcome(run_hook(gh, f"git -C {work} push", cwd=str(elsewhere))) == "pass"


@pytest.mark.parametrize(
    "command", ["git push", "git push origin", "git push origin HEAD", "git push -u origin HEAD"]
)
def test_push_with_a_default_branch_checked_out_is_denied(gh, work, command):
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "git push origin 2>/dev/null",
        "git push origin >/dev/null 2>&1",
        "git push origin > /dev/null",
        "git push origin &>/dev/null",
        "git push -u origin 2>err.txt",
        "git push origin 2> err.txt",
        "git push origin >> push.log",
        "git push 2>/dev/null",
        "git push origin 2>&1",
    ],
)
def test_a_redirect_after_the_remote_is_no_refspec_so_the_checked_out_default_branch_is_denied(
    gh, work, command
):
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


@pytest.mark.parametrize(
    "command", ["git push origin 2>$null", "git push origin *> $null", "git push origin > out.txt"]
)
def test_a_powershell_redirect_after_the_remote_is_no_refspec_so_the_checked_out_default_branch_is_denied(
    gh, work, command
):
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, command, "PowerShell", cwd=str(work))) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        'git commit -m "fix: x\n\nCloses #12" && git push',
        'git commit -m "fix: x\n\nCloses #12" && git push origin HEAD',
        "git commit -m 'fix: x\n#12 done' && git push -u origin HEAD",
    ],
)
def test_a_push_after_a_multi_line_commit_message_is_judged_by_the_checked_out_branch(
    gh, work, command
):
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


def test_a_checkout_in_another_repo_does_not_move_the_branch_this_push_uses(gh, work, tmp_path):
    other = tmp_path / "other"
    git(tmp_path, "init", "-b", "master", str(other))
    assert (
        outcome(run_hook(gh, f'git -C "{other}" checkout master && git push', cwd=str(work)))
        == "pass"
    )


def test_a_checkout_in_a_repository_that_cannot_be_read_counts_as_the_push_s(gh, work, tmp_path):
    missing = tmp_path / "missing"
    assert (
        outcome(run_hook(gh, f'git -C "{missing}" checkout main; git push', cwd=str(work)))
        == "deny"
    )


def test_a_checkout_and_a_push_in_a_directory_that_is_no_repository_are_denied(gh, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert outcome(run_hook(gh, "git checkout main; git push", cwd=str(plain))) == "deny"


def test_the_latest_checkout_decides_the_branch_a_bare_push_uses(gh, work):
    assert (
        outcome(
            run_hook(gh, "git checkout main && git checkout feature && git push", cwd=str(work))
        )
        == "pass"
    )
    assert (
        outcome(
            run_hook(gh, "git checkout feature && git checkout main && git push", cwd=str(work))
        )
        == "deny"
    )


def test_a_bare_push_that_the_upstream_config_sends_to_master_is_denied(gh, work):
    git(work, "config", "push.default", "upstream")
    git(work, "branch", "--set-upstream-to=origin/master", "feature")
    assert outcome(run_hook(gh, "git push", cwd=str(work))) == "deny"


@pytest.mark.parametrize(
    "value", ["upstream", "tracking"]
)  # git rejects every other spelling (UPSTREAM), and the push with it
@pytest.mark.parametrize(
    "command",
    ["git push origin feature", "git push -u origin feature", "git push origin refs/heads/feature"],
)
def test_a_named_push_under_push_default_upstream_is_denied_when_the_branch_tracks_master(
    gh, work, value, command
):
    # git maps a refspec that names only the source branch onto that branch's upstream: feature -> origin master
    git(work, "config", "push.default", value)
    git(work, "branch", "--set-upstream-to=origin/master", "feature")
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


def test_an_inline_push_default_upstream_sends_a_named_push_to_master(gh, work):
    git(work, "branch", "--set-upstream-to=origin/master", "feature")
    assert (
        outcome(run_hook(gh, "git -c push.default=upstream push origin feature", cwd=str(work)))
        == "deny"
    )


@pytest.mark.parametrize(
    "command", ["git push origin HEAD", "git push origin +feature", "git push origin v1"]
)
def test_a_push_that_push_default_upstream_does_not_map_passes(gh, work, command):
    # HEAD and a forced `+feature` are not mapped (checked with real git); a tag name has no branch.<name>.merge
    git(work, "config", "push.default", "upstream")
    git(work, "branch", "--set-upstream-to=origin/master", "feature")
    git(work, "tag", "v1")
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "setting", [("config", "push.default", "simple"), ("config", "push.default", "current")]
)
def test_a_named_push_passes_when_push_default_is_not_upstream(gh, work, setting):
    git(work, *setting)
    git(work, "branch", "--set-upstream-to=origin/master", "feature")
    assert (outcome(run_hook(gh, "git push origin feature", cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )


def test_a_named_push_passes_when_the_branch_tracks_another_branch_under_push_default_upstream(
    gh, work
):
    git(work, "config", "push.default", "upstream")
    assert (outcome(run_hook(gh, "git push origin feature", cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )


@pytest.mark.parametrize(
    "command",
    [
        "git checkout -b fix origin/master && git push origin fix",
        "git branch --track fix origin/master && git push origin fix",
    ],
)
def test_a_named_push_of_a_branch_made_in_the_command_asks_under_push_default_upstream(
    gh, work, command
):
    # the branch does not exist yet when the guard looks, so its upstream cannot be read
    git(work, "config", "push.default", "upstream")
    result = run_hook(gh, command, cwd=str(work))
    assert outcome(result) == "ask"
    assert "upstream of a branch created in this command" in reason(result)


def test_a_bare_push_after_a_checkout_reads_the_upstream_of_the_branch_it_moved_to(gh, work):
    git(work, "config", "push.default", "upstream")
    git(work, "branch", "--track", "tracker", "origin/master")
    assert outcome(run_hook(gh, "git checkout tracker && git push", cwd=str(work))) == "deny"
    assert outcome(run_hook(gh, "git checkout feature && git push", cwd=str(work))) == "pass"


@pytest.fixture
def main_repo(tmp_path, work):
    """A second clone of `origin.git` with `master` checked out; `work` stays on `feature`."""
    path = tmp_path / "main_repo"
    git(tmp_path, "clone", str(tmp_path / "origin.git"), str(path))
    assert git(path, "symbolic-ref", "--short", "HEAD") == "master"
    return path


# a `cd` that sits behind a reserved word, `!`, `time`, `builtin` or `command` still moves the directory of the next command
CD_FORMS = [
    '{{ cd "{d}"; {push}; }}',
    '{{ cd "{d}" && {push}; }}',
    'if true; then cd "{d}"; {push}; fi',
    'if cd "{d}"; then {push}; fi',
    'if true; then :; else cd "{d}"; {push}; fi',
    'for i in 1; do cd "{d}"; {push}; done',
    'while true; do cd "{d}"; {push}; break; done',
    'while cd "{d}"; do {push}; break; done',
    'until cd "{d}"; do :; done; {push}',
    'if false; then :; elif cd "{d}"; then {push}; fi',
    '! cd "{d}"; {push}',
    'time cd "{d}" && {push}',
    'time ! cd "{d}" && {push}',
    'time {{ cd "{d}"; }}; {push}',
    'builtin cd "{d}" && {push}',
    'command cd "{d}" && {push}',
    'command -- cd "{d}" && {push}',
    'builtin cd -- "{d}" && {push}',
]


@pytest.mark.parametrize("push", ["git push", "git push origin HEAD"])
@pytest.mark.parametrize("form", CD_FORMS)
def test_a_cd_behind_a_reserved_word_or_prefix_is_followed_to_the_default_branch_repo(
    gh, work, main_repo, form, push
):
    command = form.format(d=main_repo, push=push)
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


@pytest.mark.parametrize("form", CD_FORMS)
def test_a_cd_behind_a_reserved_word_or_prefix_to_a_feature_repo_passes(gh, work, main_repo, form):
    command = form.format(d=work, push="git push")
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        'env -C "{d}" git push origin HEAD',
        'env -C "{d}" git push',
        'env --chdir="{d}" git push',
        'env --chdir "{d}" git push origin HEAD',
        'env -C"{d}" git push',
        'env -i -C "{d}" git push',
        'env -u FOO -C "{d}" git push',
        'env --unset FOO -C "{d}" git push',
        'env.exe -C "{d}" git push',
        'env -C "{d}" FOO=1 git push',
        'env -C "{d}" -- git push',
        'env -C "{d}" git -C . push',
        'env -C "{d}" git -C "{d}" push',
    ],
)
def test_env_chdir_moves_the_directory_of_the_git_command_it_runs(gh, work, main_repo, command):
    assert outcome(run_hook(gh, command.format(d=main_repo), cwd=str(work))) == "deny"


def test_a_checkout_through_env_chdir_is_the_branch_a_later_push_in_that_directory_updates(
    gh, work, main_repo
):
    command = f'env -C "{work}" git checkout master && env -C "{work}" git push'
    assert outcome(run_hook(gh, command, cwd=str(main_repo))) == "deny"
    command = f'env -C "{work}" git checkout other && env -C "{work}" git push'
    assert outcome(run_hook(gh, command, cwd=str(main_repo))) == "pass"


def test_env_chdir_with_a_relative_directory_is_resolved_against_the_session_directory(
    gh, work, main_repo, tmp_path
):
    assert outcome(run_hook(gh, "env -C main_repo git push", cwd=str(tmp_path))) == "deny"
    assert outcome(run_hook(gh, "env --chdir=work git push", cwd=str(tmp_path))) == "pass"


def test_an_env_option_after_the_double_dash_is_the_command_not_a_chdir(gh, work, main_repo):
    # `env -- -C DIR git push` runs a program called `-C`; the directory never changes, so the push is the feature branch's
    command = f'env -- -C "{main_repo}" git push'
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


def test_env_chdir_to_a_feature_repo_passes_and_to_a_computed_directory_asks(gh, work, main_repo):
    assert (outcome(run_hook(gh, f'env -C "{work}" git push', cwd=str(main_repo))), gh.calls) == (
        "pass",
        [],
    )
    result = run_hook(gh, 'env -C "$X" git push', cwd=str(work))
    assert outcome(result) == "ask"
    assert "unknown working directory" in reason(result)


@pytest.mark.parametrize(
    "push",
    [
        "git push origin head",
        "git push origin Head",
        "git push -u origin head",
        "git push origin HEAd",
    ],
)
def test_a_lower_case_head_is_head_so_the_checked_out_default_branch_is_denied(gh, work, push):
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, push, cwd=str(work))) == "deny"
    git(work, "checkout", "feature")
    assert (outcome(run_hook(gh, push, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "git checkout master && git checkout head && git push",
        "git checkout master && git rebase origin/master head && git push",
    ],
)
def test_naming_head_in_lower_case_moves_nowhere(gh, work, command):
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


@pytest.mark.parametrize("option", ["--repo=origin", "--repo origin"])
@pytest.mark.parametrize("positional", ["origin", "origin HEAD"])
def test_a_positional_remote_beats_dash_dash_repo_so_the_checked_out_default_branch_is_denied(
    gh, work, option, positional
):
    # `git push --repo=origin origin` is a push of the current branch to the remote `origin`: git takes the
    # repository from the first positional and uses --repo only when there is none
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, f"git push {option} {positional}", cwd=str(work))) == "deny"
    git(work, "checkout", "feature")
    assert (outcome(run_hook(gh, f"git push {option} {positional}", cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )


@pytest.mark.parametrize(
    "command", ["git push --repo=origin", "git push --repo origin", "git push -u --repo=origin"]
)
def test_dash_dash_repo_alone_names_the_remote_so_the_checked_out_default_branch_is_denied(
    gh, work, command
):
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


@pytest.fixture
def pathremote(work, tmp_path):
    """`feature` tracks `refs/heads/master` of a remote that is a path, so `@{push}` cannot resolve it."""
    remote = (tmp_path / "origin.git").as_posix()
    git(work, "config", "push.default", "upstream")
    git(work, "config", "branch.feature.remote", remote)
    git(work, "config", "branch.feature.merge", "refs/heads/master")
    return remote


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push {r}",
        "git push {r} feature",
        "git push -u {r} feature",
        "git push {r} refs/heads/feature",
    ],
)
def test_a_branch_whose_remote_is_a_path_still_pushes_to_its_upstream_branch(
    gh, work, pathremote, command
):
    assert outcome(run_hook(gh, command.format(r=pathremote), cwd=str(work))) == "deny"


@pytest.mark.parametrize("command", ["git push", "git push {r}", "git push {r} feature"])
def test_a_branch_whose_remote_is_a_path_and_tracks_another_branch_passes(
    gh, work, pathremote, command
):
    git(work, "config", "branch.feature.merge", "refs/heads/other")
    assert (outcome(run_hook(gh, command.format(r=pathremote), cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )


def test_a_path_remote_push_of_head_is_not_mapped_to_the_upstream(gh, work, pathremote):
    assert (outcome(run_hook(gh, f"git push {pathremote} HEAD", cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )


def test_a_merge_by_an_upper_case_url_passes_without_a_lookup(tmp_path):
    gh = Gh(tmp_path, rr_scenario("HIGH"))
    result = run_hook(gh, f"gh pr merge HTTPS://github.com/o/r/pull/5 --repo {RR}")
    assert (outcome(result), gh.calls) == ("pass", [])


def test_a_powershell_comment_without_the_stop_parsing_token_still_cuts_the_rest_of_the_line(gh):
    # `#x --admin` is a comment here: gh sees `pr merge 5 -R o/r --squash` and nothing else
    result = run_hook(gh, "gh pr merge 5 -R o/r --squash #x --admin", "PowerShell")
    assert (outcome(result), gh.calls) == ("pass", [])
    result = run_hook(gh, "gh --% pr merge 5 -R o/r --squash #x --admin", "PowerShell")
    assert outcome(result) == "deny"
    # the token is PowerShell's: Bash passes it on as a word and still cuts the comment
    assert (outcome(run_hook(gh, "gh pr merge 5 -R o/r --squash --% #x --admin")), gh.calls) == (
        "pass",
        [],
    )
    # `--%` is a token only on its own: glued to other characters it is an ordinary word and the comment still cuts
    for glued in ("x--% #y --admin", "--%x #y --admin"):
        result = run_hook(gh, f"gh pr merge 5 -R o/r --squash {glued}", "PowerShell")
        assert (outcome(result), gh.calls) == ("pass", [])


def test_a_placeholder_index_outside_the_extracted_bodies_is_ignored(gh):
    result = run_hook(gh, "gh pr merge 5 --admin \x007\x00")
    assert outcome(result) == "deny"
    assert result.stderr.decode().startswith(ADMIN_DENY)
    assert gh.calls == []


def test_a_bare_push_under_push_default_matching_is_denied(gh, work):
    git(work, "config", "push.default", "matching")
    assert outcome(run_hook(gh, "git push", cwd=str(work))) == "deny"


def test_a_configured_remote_push_refspec_asks(gh, work):
    git(work, "config", "remote.origin.push", "refs/heads/*:refs/heads/*")
    result = run_hook(gh, "git push", cwd=str(work))
    assert outcome(result) == "ask"
    assert "remote.<name>.push refspec" in reason(result)


@pytest.mark.parametrize("command", ["git push origin feature", "git push origin HEAD"])
def test_a_remote_push_refspec_asks_for_a_refspec_without_a_destination_too(gh, work, command):
    # git applies remote.<name>.push to `feature` and `HEAD`: here it updates origin master
    git(work, "config", "remote.origin.push", "refs/heads/feature:refs/heads/master")
    result = run_hook(gh, command, cwd=str(work))
    assert outcome(result) == "ask"
    assert "remote.<name>.push refspec" in reason(result)


def test_a_bare_push_that_the_remote_push_refspec_sends_to_master_is_denied(gh, work):
    # @{push} resolves through remote.origin.push to origin/master, so the guard can tell and does not need to ask
    git(work, "config", "remote.origin.push", "refs/heads/feature:refs/heads/master")
    assert outcome(run_hook(gh, "git push", cwd=str(work))) == "deny"


def test_an_inline_remote_push_refspec_asks_for_a_refspec_without_a_destination(gh, work):
    command = "git -c remote.origin.push=refs/heads/feature:refs/heads/master push origin feature"
    result = run_hook(gh, command, cwd=str(work))
    assert outcome(result) == "ask"
    assert "remote.<name>.push refspec" in reason(result)


@pytest.mark.parametrize("command", ["git push", "git push origin", "git push -u origin"])
def test_a_remote_mirror_setting_turns_a_plain_push_into_a_mirror_push_and_asks(gh, work, command):
    git(work, "config", "remote.origin.mirror", "true")
    result = run_hook(gh, command, cwd=str(work))
    assert outcome(result) == "ask"
    assert "remote.<name>.mirror" in reason(result)


def test_an_inline_remote_mirror_setting_asks(gh, work):
    result = run_hook(gh, "git -c remote.origin.mirror=true push origin", cwd=str(work))
    assert outcome(result) == "ask"
    assert "remote.<name>.mirror" in reason(result)


@pytest.mark.parametrize("command", ["git push origin feature", "git push origin HEAD"])
def test_a_remote_mirror_setting_does_not_matter_for_a_push_with_a_refspec(gh, work, command):
    # git refuses --mirror together with a refspec, so nothing is pushed
    git(work, "config", "remote.origin.mirror", "true")
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


def test_a_remote_mirror_key_without_a_value_is_on_and_asks(gh, work):
    # `[remote "origin"]` + `mirror` alone is a boolean that is on, and `git config --get-regexp` prints it without a value
    with (work / ".git" / "config").open("a", encoding="utf-8") as fh:
        fh.write('[remote "origin"]\n\tmirror\n')
    result = run_hook(gh, "git push", cwd=str(work))
    assert outcome(result) == "ask"
    assert "remote.<name>.mirror" in reason(result)


@pytest.mark.parametrize("value", ["false", "no", "off", "0"])
def test_a_remote_mirror_setting_that_is_off_passes(gh, work, value):
    git(work, "config", "remote.origin.mirror", value)
    assert (outcome(run_hook(gh, "git push", cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize("value", ["true", "yes", "on", "1", "TRUE"])
def test_a_remote_mirror_setting_that_is_on_asks_whatever_it_is_spelled(gh, work, value):
    git(work, "config", "remote.origin.mirror", value)
    assert outcome(run_hook(gh, "git push", cwd=str(work))) == "ask"


def test_a_bare_push_from_a_branch_created_off_master_under_push_default_upstream_asks(gh, work):
    # the new branch tracks origin/master, and push.default=upstream pushes it there; the branch does not exist yet
    # when the guard looks, so its upstream cannot be read
    git(work, "config", "push.default", "upstream")
    result = run_hook(gh, "git checkout -b other origin/master && git push", cwd=str(work))
    assert outcome(result) == "ask"
    assert "upstream" in reason(result)


@pytest.mark.parametrize("value", ["tracking", "UPSTREAM"])
def test_the_older_and_upper_case_spellings_of_push_default_upstream_ask_for_a_branch_created_off_master(
    gh, work, value
):
    git(work, "config", "push.default", value)
    result = run_hook(gh, "git checkout -b other origin/master && git push", cwd=str(work))
    assert outcome(result) == "ask"
    assert "pushes to the upstream of a branch created in this command" in reason(result)


@pytest.mark.parametrize("value", ["upstream", "tracking"])
def test_a_bare_push_of_a_branch_without_an_upstream_passes_under_push_default_upstream(
    gh, work, value
):
    # git itself refuses this push ("no upstream branch"); nothing reaches master
    git(work, "checkout", "-b", "solo")
    git(work, "config", "push.default", value)
    assert (outcome(run_hook(gh, "git push", cwd=str(work))), gh.calls) == ("pass", [])


def test_a_bare_push_from_a_branch_created_in_the_command_passes_under_the_default_push_setting(
    gh, work
):
    assert (
        outcome(run_hook(gh, "git checkout -b other origin/master && git push", cwd=str(work))),
        gh.calls,
    ) == ("pass", [])


CONFIG_CHANGES = [
    "git config remote.origin.push HEAD:refs/heads/master && git push",
    "git config --local remote.origin.push HEAD:refs/heads/master; git push origin HEAD",
    "git config --add remote.origin.push HEAD:refs/heads/master && git push",
    "git config push.default matching && git push",
    "git config branch.feature.merge refs/heads/master && git push",
    "git config branch.feature.remote other && git push",
    "git -C . config remote.origin.push HEAD:refs/heads/master && git push",
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=remote.origin.push GIT_CONFIG_VALUE_0=HEAD:refs/heads/master git push",
    "export GIT_CONFIG_COUNT=1; git push",
    "GIT_CONFIG_PARAMETERS=\"'remote.origin.push=HEAD:refs/heads/master'\" git push",
    "git config set remote.origin.push HEAD:refs/heads/master && git push",
    "git config --unset remote.origin.push && git push",
    "git config --unset-all remote.origin.push && git push",
    "git config --file .git/config remote.origin.push HEAD:refs/heads/master && git push",
    "git config Remote.Origin.Push HEAD:refs/heads/master && git push",
    "git config remote.origin.mirror true && git push",
    # a config file that the command points git at holds the setting
    "git config include.path ../evil.cfg && git push",
    "git config includeIf.gitdir:/x/.path ../evil.cfg && git push",
    "GIT_CONFIG_GLOBAL=../evil.cfg git push",
    "GIT_CONFIG_SYSTEM=../evil.cfg git push",
    "export GIT_CONFIG_GLOBAL=../evil.cfg; git push",
    # a branch's upstream is branch.<name>.merge / .remote
    "git branch --set-upstream-to=origin/master && git push",
    "git branch -u origin/master feature && git push",
    "git branch --unset-upstream && git push",
    # a subshell restores the exported setting when it closes
    "export GIT_CONFIG_COUNT=1; (echo hi); git push",
]


@pytest.mark.parametrize("command", CONFIG_CHANGES)
def test_a_push_config_written_earlier_in_the_command_asks(gh, work, command):
    result = run_hook(gh, command, cwd=str(work))
    assert outcome(result) == "ask"
    assert "changed earlier in this command" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        "git config remote.origin.push HEAD:refs/heads/master; git push",
        "$env:GIT_CONFIG_COUNT = 1; git push",
        "$env:GIT_CONFIG_PARAMETERS = \"'remote.origin.push=HEAD:master'\"; git push",
        "$env:GIT_CONFIG_COUNT = 1; (echo hi); git push",
        "$env:GIT_CONFIG_GLOBAL = '..\\evil.cfg'; git push",
    ],
)
def test_a_push_config_written_earlier_in_a_powershell_command_asks(gh, work, command):
    result = run_hook(gh, command, "PowerShell", cwd=str(work))
    assert outcome(result) == "ask"
    assert "changed earlier in this command" in reason(result)


@pytest.mark.parametrize(
    "command", ["$env:GIT_CONFIG_NOSYSTEM = 1; git push", "$env:GIT_CONFIG = 'x'; git push"]
)
def test_a_powershell_push_config_that_cannot_reach_the_push_passes_silently(gh, work, command):
    result = run_hook(gh, command, "PowerShell", cwd=str(work))
    assert (outcome(result), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "git config user.name x && git push",
        "git config remote.origin.url /x && git push",
        "git config --get remote.origin.push && git push",
        "git config --get-regexp 'push.*' && git push",
        "git config --list && git push",
        # the value of --file is a path, whatever it is called
        "git config --file remote.origin.push user.name x && git push",
        "git config include.x y && git push",
        "git branch other && git push",
        "git branch -d old && git push",
        "git branch --list && git push",
        "GIT_CONFIG_NOSYSTEM=1 git push",
        "export GIT_CONFIG_NOSYSTEM=1; git push",
        "export GIT_CONFIG=x; git push",
        "git config remote.origin.push HEAD:refs/heads/master",
        "git push; git config remote.origin.push HEAD:refs/heads/master",
    ],
)
def test_a_push_config_that_cannot_reach_the_push_passes_silently(gh, work, command):
    result = run_hook(gh, command, cwd=str(work))
    assert (outcome(result), gh.calls) == ("pass", [])


def test_a_push_to_master_after_a_push_config_change_is_denied_not_asked(gh, work):
    result = run_hook(
        gh,
        "git config remote.origin.push HEAD:refs/heads/master && git push origin master",
        cwd=str(work),
    )
    assert outcome(result) == "deny"


def test_a_remote_push_refspec_does_not_matter_for_a_refspec_with_a_destination(gh, work):
    git(work, "config", "remote.origin.push", "refs/heads/feature:refs/heads/master")
    assert (outcome(run_hook(gh, "git push origin feature:feature2", cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )


@pytest.mark.parametrize(
    "command",
    [
        "GIT_DIR={git_dir} git push",
        "GIT_DIR={git_dir} GIT_WORK_TREE={work} git push origin",
        "export GIT_DIR={git_dir}; git push",
    ],
)
def test_a_git_dir_in_the_environment_selects_the_repo_the_push_is_judged_in(
    gh, work, tmp_path, command
):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    command = command.format(git_dir=(work / ".git").as_posix(), work=work.as_posix())
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, command, cwd=str(elsewhere))) == "deny"
    git(work, "checkout", "feature")
    assert outcome(run_hook(gh, command, cwd=str(elsewhere))) == "pass"


@pytest.mark.parametrize(
    "command",
    [
        'cd "$X" && GIT_WORK_TREE={work} git push',
        'cd "$X" && export GIT_WORK_TREE={work}; git push',
    ],
)
def test_a_work_tree_in_the_environment_is_an_absolute_path_that_replaces_an_unknown_directory(
    gh, work, command
):
    # without it the `cd "$X"` leaves the push's directory unknown, and the guard asks
    command = command.format(work=work.as_posix())
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"
    assert outcome(run_hook(gh, 'cd "$X" && git push', cwd=str(work))) == "ask"


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", 'git push -u origin "$(git branch --show-current)"'),
        ("PowerShell", "git push origin (git branch --show-current)"),
    ],
)
def test_a_refspec_that_is_one_substitution_is_a_push_of_the_checked_out_branch(
    gh, work, tool, command
):
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, command, tool, cwd=str(work))) == "deny"
    git(work, "checkout", "feature")
    assert outcome(run_hook(gh, command, tool, cwd=str(work))) == "pass"


@pytest.mark.parametrize(
    "command",
    [
        "git push",
        "git push origin",
        "git push origin feature",
        "git push -u origin feature",
        "git push origin HEAD",
        "git push origin feature:feature2",
        "git push origin refs/heads/feature",
        "git push origin feature-master mastering",
        "git push -o master origin feature",
        "git push origin -o master feature",
        "git push origin -omaster feature",
        "git push origin --push-option master feature",
        "git push --push-option=master origin feature",
        "git push --force-with-lease origin feature",
        "git push origin --tags",
        "git push --delete origin feature2",
        "git status",
        "git pull origin master",
        "git fetch origin master:master",
        "git merge master",
        "git log master..main",
        'git commit -m "git push origin master"',
        "echo 'git push origin master'",
        "git push origin feature # push main later",
        "git push origin feature  # git push origin master",
        "git push --repo origin feature",
        "git commit -F - <<'EOF'\ngit push origin master\nEOF",
        "git commit -m \"$(cat <<'EOF'\nnever git push origin master\nEOF\n)\"",
        "git push origin feature \\\n  --force-with-lease",
        "git push origin main\\\n#x",
        "echo 'a\\' # git push origin master",
        'git commit -m "$(date) git push origin master"',
        "echo '$(git push origin master)'",
        "echo '\"$(git push origin master)\"'",
        "git push origin feature>log",
        "git push origin feature 2>&1",
        # a redirect target is a file, whatever it is called
        "git push origin feature 2>/dev/null",
        "git push origin feature > /dev/null",
        "git push origin feature &>/dev/null",
        "git push origin feature > master",
        "git push origin feature 2> main",
        "git push origin feature >> main.log 2>&1",
        # a `#` after the `)` of a plain subshell starts a comment
        "(true)#x && git push origin main",
        'out="$(git push origin feature 2>&1)"',
        "git push origin feature # --repo x/gh",
        "GIT_WORK_TREE=/home/u/git git push origin feature",
        "sudo -u git git push origin feature",
        'git commit -m "$(date)" && git push origin feature',
        "echo $(date) && git push origin feature",
        "git commit -m \"$(cat <<'EOF'\nmsg\nEOF\n)\" && git push origin feature",
        "git push 2>&1 origin feature",
        "git checkout -b other && git push -u origin HEAD",
        "git switch -c other && git push origin HEAD",
        "git checkout -- a.txt && git push origin feature",
        "git checkout . && git push",
        "git checkout main -- a.txt && git push",
        "git push origin gh pr merge 5 --admin",
        "git checkout feature -- && git push",
        "git checkout -- main && git push",
        "git checkout -bother && git push -u origin HEAD",
        "git switch -cother && git push origin HEAD",
        "git checkout -bother main && git push origin HEAD",
        "git --attr-source HEAD push origin feature",
        "git push origin {feature,feature2}",
        "git checkout --track origin/feature && git push",
        "git switch -t origin/feature && git push",
        "git checkout --track -b other origin/master && git push",
        "git push origin 'refs/tags/*:refs/tags/*'",
        "git push origin 'refs/heads/f*:refs/heads/f*'",
        'git commit -m "fix: x\n\nCloses #12" && git push -u origin HEAD',
        "git commit -m 'fix: x\n#12 done' && git push",
        'echo "a\nb" # git push origin main',
        "git checkout feature && cd sub && git push",
        "git checkout -b other && git -C . push -u origin HEAD",
        "git push origin $'feature'",
        # an escaped quote in `$'...'` is a character of the word, so this is not the branch `main`
        "git push origin $'ma\\'in'",
        "git push origin $'ma\\x27in'",
        'git push origin $"feature"',
        "echo $'it\\'s' && git push origin feature",
        "git commit -m $'a\\'b #x' && git push origin feature",
        # a rebase onto a branch keeps the branch it runs on, and a symbolic-ref read moves nothing
        "git rebase origin/master && git push",
        "git rebase origin/master feature && git push",
        "git rebase --onto origin/master feature feature && git push",
        "git symbolic-ref HEAD refs/heads/feature && git push",
        "git symbolic-ref HEAD && git push",
        "git symbolic-ref --short HEAD && git push",
        # a rebase of the current branch names no other branch to check out
        "git rebase master && git push",
        "git rebase --onto feature master && git push",
        "git rebase --root && git push",
        # only HEAD can be pointed at a branch by symbolic-ref
        "git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/master && git push",
        "git symbolic-ref OTHER refs/heads/master && git push",
        # a comment after a continuation: whitespace before the backslash makes the next line's `#` a comment
        "git push origin feature \\\n# master",
        "git push origin feature \\\n  # master",
    ],
)
def test_pushes_that_leave_default_branches_alone_pass_silently(gh, work, command):
    result = run_hook(gh, command, cwd=str(work))
    assert (outcome(result), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m @'\ngit push origin master\n'@",
        "git push origin @'\nx\n'@ feature",
        "git commit -m @'\nx\n'@; git commit -m \"a\ngit push origin master\nb\"",
        "if ($true) { git push origin feature }",
        "git push origin feature 2>$null",
        "git push origin feature *> $null",
        "git push origin feature > main",
        "git commit -m “it's done”; git push origin feature; echo “that's it”",
        "git commit -m @“\ngit push origin master\n”@",
        "git commit -m @‘\ngit push origin master\n’@",
        'git commit -m @“\ngit push origin master\n"@',
        # a line that opens with a closer of another family does not end the here-string
        "git commit -m @'\n\"@\ngit push origin master\n'@",
        "git commit -m @“\n'@\ngit push origin master\n”@",
        "git push origin feature `\n# master",
        # a double-quoted path may end in a backslash: the string closes there, so the push after it is quoted text
        'echo "C:\\temp\\"; echo "git push origin main"',
    ],
)
def test_powershell_pushes_that_leave_default_branches_alone_pass_silently(gh, work, command):
    result = run_hook(gh, command, "PowerShell", cwd=str(work))
    assert (outcome(result), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "git checkout - && git push",
        'git checkout "$B" && git push origin HEAD',
        "git switch $B && git push",
        "git checkout --detach && git push",
        "git switch --detach && git push",
        "git checkout -d main && git push",
        "git switch -d main && git push origin HEAD",
        "git checkout -fd main && git push",
        "git rebase origin/master $B && git push",
        "git rebase origin/master @{-1} && git push",
        "git symbolic-ref HEAD refs/remotes/origin/master && git push",
        "git symbolic-ref HEAD $REF && git push",
    ],
)
def test_a_push_after_a_checkout_of_an_unknown_branch_asks(gh, work, command):
    result = run_hook(gh, command, cwd=str(work))
    assert outcome(result) == "ask"
    assert "after a checkout or switch" in reason(result)


@pytest.mark.parametrize("command", ["git push origin ma`in", "git push origin `main"])
def test_a_powershell_backtick_in_a_refspec_is_an_escape(gh, work, command):
    assert outcome(run_hook(gh, command, "PowerShell", cwd=str(work))) == "deny"
    assert outcome(run_hook(gh, "git push origin feat`ure", "PowerShell", cwd=str(work))) == "pass"


def test_a_git_bash_drive_path_is_mapped_to_a_windows_path():
    guard = load_guard()
    assert guard.native_path("/c/Users/x/repo", windows=True) == "C:/Users/x/repo"
    assert guard.native_path("/c/Users/x/repo", windows=False) == "/c/Users/x/repo"
    assert guard.native_path("/cc/x", windows=True) == "/cc/x"


@pytest.mark.skipif(os.name != "nt", reason="Git Bash drive paths (/c/...) exist only on Windows")
def test_a_cd_to_a_git_bash_drive_path_is_followed(gh, work, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    posix = "/" + work.drive[0].lower() + work.as_posix()[2:]
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, f"cd {posix} && git push origin", cwd=str(elsewhere))) == "deny"
    git(work, "checkout", "feature")
    assert outcome(run_hook(gh, f"cd {posix} && git push origin", cwd=str(elsewhere))) == "pass"


def test_a_git_dash_c_drive_path_is_mapped_to_a_windows_path():
    guard = load_guard()
    assert guard.native_opts(["-c", "a=/c/b", "-C", "/c/Users/x", "-C", "rel"], windows=True) == [
        "-c",
        "a=/c/b",
        "-C",
        "C:/Users/x",
        "-C",
        "rel",
    ]
    assert guard.native_opts(["-C", "/c/Users/x"], windows=False) == ["-C", "/c/Users/x"]


def test_a_git_call_for_a_push_gets_the_mapped_drive_path(monkeypatch):
    # runs on every platform: only the Windows switch is faked, so CI covers the wiring of native_opts into git_out
    guard = load_guard()
    calls = []
    monkeypatch.setattr(guard, "WINDOWS", True)
    monkeypatch.setattr(guard.shutil, "which", lambda name: "/usr/bin/git")
    monkeypatch.setattr(
        guard, "run", lambda args, cwd, env=None: calls.append((args, cwd)) or "out\n"
    )
    assert (
        guard.git_out(["-c", "a=/c/b", "-C", "/c/Users/x"], ["symbolic-ref", "HEAD"], None) == "out"
    )
    assert calls == [
        (["/usr/bin/git", "-c", "a=/c/b", "-C", "C:/Users/x", "symbolic-ref", "HEAD"], None)
    ]


@pytest.mark.skipif(os.name != "nt", reason="Git Bash drive paths (/c/...) exist only on Windows")
@pytest.mark.parametrize(
    "push",
    ["git -C {path} push", "git -C {path} push origin HEAD", 'cd "$X" && git -C {path} push'],
)
def test_a_git_dash_c_to_a_git_bash_drive_path_is_judged_in_that_repo(gh, work, tmp_path, push):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    posix = "/" + work.drive[0].lower() + work.as_posix()[2:]
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, push.format(path=posix), cwd=str(elsewhere))) == "deny"
    git(work, "checkout", "feature")
    assert outcome(run_hook(gh, push.format(path=posix), cwd=str(elsewhere))) == "pass"


def test_a_cd_inside_parentheses_is_followed_and_ends_with_them(gh, work, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    git(work, "checkout", "master")
    assert outcome(run_hook(gh, f'(cd "{work}" && git push origin)', cwd=str(elsewhere))) == "deny"
    git(work, "checkout", "feature")
    assert outcome(run_hook(gh, f'(cd "{work}" && git push origin)', cwd=str(elsewhere))) == "pass"
    # the same cd without parentheses stays in force for the later push: elsewhere is no repo
    assert outcome(run_hook(gh, f'cd "{elsewhere}"; git push origin', cwd=str(work))) == "ask"
    # a cd inside parentheses or backticks does not
    for command in (
        f'(cd "{elsewhere}"); git push origin',
        f'x=$(cd "{elsewhere}"); git push origin',
        f'x=`cd "{elsewhere}"`; git push origin',
    ):
        assert outcome(run_hook(gh, command, cwd=str(work))) == "pass", command


def test_a_cd_into_a_computed_directory_asks_instead_of_guessing(gh, work, tmp_path):
    result = run_hook(gh, 'cd "$(git rev-parse --show-toplevel)" && git push origin', cwd=str(work))
    assert outcome(result) == "ask"
    assert "unknown working directory" in reason(result)
    # a directory that literally exists under the unexpanded name is not what the shell would enter
    (tmp_path / "$X").mkdir()
    result = run_hook(gh, 'cd "$X" && git push origin', cwd=str(tmp_path))
    assert outcome(result) == "ask"
    assert "unknown working directory" in reason(result)


def test_a_nul_byte_in_the_command_asks_instead_of_crashing(tmp_path, work):
    gh = Gh(tmp_path, {})
    assert outcome(run_hook(gh, "git -C x\x00y push origin", cwd=str(work))) == "ask"


def test_a_nul_byte_in_a_merge_without_admin_passes_without_a_lookup(tmp_path, work):
    gh = Gh(tmp_path, {})
    assert (outcome(run_hook(gh, "gh pr merge 5\x00 --repo " + RR, cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )


def load_guard():
    spec = importlib.util.spec_from_file_location("merge_push_guard", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def feed(monkeypatch, command: str) -> None:
    monkeypatch.setattr(sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(payload(command))))


def test_an_unexpected_error_in_the_analysis_asks_instead_of_failing_open(monkeypatch, capsys):
    guard = load_guard()

    def boom(command, base_cwd, env, verdict):
        raise RuntimeError("boom")

    monkeypatch.setattr(guard, "analyze_shell", boom)
    feed(monkeypatch, "git status")
    assert guard.main() == 0
    decision = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
    assert decision["permissionDecision"] == "ask"
    assert (
        decision["permissionDecisionReason"]
        == "merge-push-guard: unexpected error (RuntimeError: boom); confirm this command."
    )


def test_an_unexpected_error_after_a_deny_still_denies(monkeypatch, capsys):
    guard = load_guard()

    def deny_then_boom(command, base_cwd, env, verdict):
        verdict.add(verdict.deny, "certain")
        raise RuntimeError("boom")

    monkeypatch.setattr(guard, "analyze_shell", deny_then_boom)
    feed(monkeypatch, "git status")
    assert guard.main() == 2
    assert capsys.readouterr().err == DENY_PREFIX + "certain\n"


def test_brace_expansion_is_capped_so_one_word_cannot_blow_up():
    guard = load_guard()
    assert guard.expand_braces("--{admin,squash}") == ["--admin", "--squash"]
    assert len(guard.expand_braces("{a,b}" * 6)) == 64
    assert guard.expand_braces("{a,b}" * 7) == ["{a,b}" * 7]


def test_a_vanished_working_directory_does_not_crash_the_hook(monkeypatch, capsys):
    guard = load_guard()

    def gone():
        raise FileNotFoundError("cwd removed")

    monkeypatch.setattr(guard.os, "getcwd", gone)
    feed(monkeypatch, "gh pr merge 5 --admin")
    assert guard.main() == 2
    assert capsys.readouterr().err.startswith(ADMIN_DENY)
    feed(monkeypatch, "git status")
    assert guard.main() == 0


def test_a_push_from_detached_head_asks(gh, work):
    git(work, "checkout", "--detach")
    result = run_hook(gh, "git push", cwd=str(work))
    assert outcome(result) == "ask"
    assert "cannot tell which branch `git push` updates" in reason(result)


# --- one command, several rules: the strongest outcome wins, and a deny needs no lookup -----------


def test_a_deny_anywhere_in_the_command_beats_an_ask_and_skips_the_lookup(tmp_path, work):
    gh = Gh(tmp_path, rr_scenario("HIGH"))
    result = run_hook(gh, f"gh pr merge 5 --repo {RR} && git push origin master", cwd=str(work))
    assert outcome(result) == "deny"
    assert gh.calls == []


def test_a_bare_push_denied_by_the_checked_out_branch_also_skips_the_lookup(tmp_path, work):
    git(work, "checkout", "master")
    gh = Gh(tmp_path, rr_scenario("HIGH"))
    result = run_hook(gh, f"gh pr merge 5 --repo {RR} && git push", cwd=str(work))
    assert outcome(result) == "deny"
    assert gh.calls == []


def test_unreadable_hook_input_is_denied_not_allowed(gh):
    result = subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=b"gh pr merge 5 --admin",
        capture_output=True,
        env=gh.env(),
        timeout=60,
    )
    assert result.returncode == 2
    assert result.stderr.decode().startswith(DENY_PREFIX + "unreadable hook input")


# --- registration: the real hooks/hooks.json command, run through bash ----------------------------

needs_bash = pytest.mark.skipif(BASH is None, reason="hook commands run under bash")


def registered() -> list[tuple[str, str]]:
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    return [
        (e["matcher"], h["command"])
        for e in entries
        for h in e["hooks"]
        if "merge-push-guard.py" in h["command"]
    ]


def test_registered_once_for_the_shell_tools_and_not_the_mcp_merge_tool():
    # The guard reads a command; the MCP merge tool has none, and the guard passed it whatever its input, so
    # the matcher was dead and no longer names it. The matcher is an unanchored regex
    # (hooks.md § Matcher patterns), so search.
    ((matcher, _),) = registered()
    tools = (
        "Bash",
        "PowerShell",
        "mcp__terminal__run_in_terminal",
        "mcp__github__merge_pull_request",
        "mcp__github__create_pull_request",
        "Edit",
    )
    assert [bool(re.search(matcher, t)) for t in tools] == [True, True, True, False, False, False]


def run_registered(
    gh: Gh, home: Path, stdin: bytes, plugin_root: Path = REPO_ROOT, path_first: Path | None = None
):
    ((_, hook_command),) = registered()
    env = gh.env(HOME=str(home), USERPROFILE=str(home), CLAUDE_PLUGIN_ROOT=plugin_root.as_posix())
    if path_first is not None:
        env["PATH"] = str(path_first) + os.pathsep + env["PATH"]
    return subprocess.run(
        [BASH, "-c", hook_command], input=stdin, capture_output=True, env=env, timeout=60
    )


@needs_bash
def test_registered_command_runs_the_plugin_guard(tmp_path, work):
    gh = Gh(tmp_path, rr_scenario("HIGH"))
    admin = run_registered(gh, tmp_path, payload("gh pr merge 5 --admin"))
    assert outcome(admin) == "deny"
    assert admin.stderr.decode().startswith(ADMIN_DENY)
    asked = run_registered(gh, tmp_path, payload("gh pr merge $PR --squash"))
    assert outcome(asked) == "ask"
    assert outcome(run_registered(gh, tmp_path, payload(f"gh pr merge 5 --repo {RR}"))) == "pass"
    pushed = run_registered(gh, tmp_path, payload("git push origin master", cwd=str(work)))
    assert outcome(pushed) == "deny"
    # words split by empty quotes never contain "merge" or "push" in the raw hook input
    assert outcome(run_registered(gh, tmp_path, payload("gh pr mer''ge 5 --admin"))) == "deny"
    assert (
        outcome(run_registered(gh, tmp_path, payload("git pu''sh origin master", cwd=str(work))))
        == "deny"
    )
    mcp = run_registered(gh, tmp_path, mcp_payload(owner="acme", repo="widgets", pullNumber=5))
    assert outcome(mcp) == "pass"
    assert outcome(run_registered(gh, tmp_path, payload("ls -la"))) == "pass"


@needs_bash
@pytest.mark.parametrize(
    ("stdin", "expected"),
    [
        (payload("gh pr merge 5 --admin"), "deny"),
        (payload("gh pr merge 5 --squash"), "ask"),
        # a root flag between gh and pr is still a merge
        (payload("gh -R o/r pr merge 5 --admin"), "deny"),
        (payload("gh -R o/r pr merge 5 --squash"), "ask"),
        (payload("git push origin master"), "ask"),
        (payload("git status"), "pass"),
        (payload("ls -la"), "pass"),
    ],
)
def test_missing_guard_script_denies_admin_asks_on_other_merges_and_pushes(
    gh, tmp_path, stdin, expected
):
    result = run_registered(gh, tmp_path, stdin, plugin_root=tmp_path)
    assert outcome(result) == expected
    if expected == "deny":
        assert result.stderr.decode().startswith(DENY_PREFIX + "guard script not found")


@needs_bash
@pytest.mark.parametrize(
    ("stdin", "expected"),
    [
        (payload("gh pr merge 5 --admin"), "deny"),
        (payload("gh pr merge 5 --squash"), "ask"),
        (payload("git push origin master"), "ask"),
        (payload("ls -la"), "pass"),
    ],
)
def test_a_python_that_fails_to_run_the_guard_falls_back_instead_of_allowing(
    gh, tmp_path, stdin, expected
):
    broken = tmp_path / "broken"
    broken.mkdir()
    stub = broken / "python"
    stub.write_text("#!/bin/sh\nexit 9\n", encoding="utf-8")
    stub.chmod(0o755)
    result = run_registered(gh, tmp_path, stdin, path_first=broken)
    assert outcome(result) == expected


# --- review round 11: a cd or checkout that may not happen, aliases, words the guard cannot read ---------


def at(command: str, **paths) -> str:
    for key, value in paths.items():
        command = command.replace(f"<{key}>", str(value))
    return command


@pytest.mark.parametrize(
    "command",
    [
        'false && cd "<W>"; git push origin HEAD',
        'if false; then cd "<W>"; fi; git push origin HEAD',
        'cd "<W>" | true; git push origin HEAD',
        'cd "<W>" & wait; git push',
        '{ false && cd "<W>"; }; git push origin HEAD',
        "false && git checkout -q feature; git push origin HEAD",
        "git checkout -q no-such-branch; git push origin HEAD",
    ],
)
def test_a_cd_or_checkout_that_may_not_happen_leaves_the_push_in_the_default_branch_repo(
    gh, work, main_repo, command
):
    assert outcome(run_hook(gh, at(command, W=work), cwd=str(main_repo))) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "git checkout -q -b x; git push -u origin HEAD",
        "git switch -q -c x; git push -u origin HEAD",
    ],
)
def test_a_branch_creating_checkout_of_an_existing_name_fails_and_leaves_the_push_on_the_default_branch(
    gh, main_repo, command
):
    git(main_repo, "branch", "x")
    assert outcome(run_hook(gh, command, cwd=str(main_repo))) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        'cd "<W>" && git push origin HEAD',
        'true && cd "<W>" && git push origin HEAD',
        'cd "<W>"; git push origin HEAD',
        'cd "<W>" || exit 1; git push origin HEAD',
        'cd "<W>" || return; git push origin HEAD',
        "git checkout -q -b x; git push -u origin HEAD",
        "git checkout -q -b x && git push -u origin HEAD",
        "git switch -q -c x && git push -u origin HEAD",
        "git checkout -q feature; git push origin HEAD",
        "git checkout -q feature && git push origin HEAD",
    ],
)
def test_a_cd_or_checkout_that_certainly_happens_or_cannot_fail_keeps_the_push_on_the_feature_branch(
    gh, work, main_repo, command
):
    assert (outcome(run_hook(gh, at(command, W=work), cwd=str(main_repo))), gh.calls) == (
        "pass",
        [],
    )


@pytest.mark.parametrize(
    "command",
    [
        "git -c alias.p=push p origin HEAD:master",
        'git -c alias.p="push origin HEAD:master" p',
        "git config alias.p push && git p origin HEAD:master",
        "git config --local alias.p push; git p origin HEAD:master",
    ],
)
def test_a_git_alias_defined_in_the_command_is_the_push_it_names(gh, work, command):
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


@pytest.mark.parametrize(
    ("alias", "command", "expected"),
    [
        ("push origin HEAD:master", "git pm", "deny"),
        ("push origin HEAD:master", "git pm --force", "deny"),
        ("push origin feature", "git pm", "pass"),
        ("status", "git pm", "pass"),
        ("!git push origin HEAD:master", "git pm", "ask"),
    ],
)
def test_a_git_alias_in_the_repository_config_is_resolved(gh, work, alias, command, expected):
    git(work, "config", "alias.pm", alias)
    assert outcome(run_hook(gh, command, cwd=str(work))) == expected


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("git -c alias.p=status p", "pass"),
        ("git -c 'alias.p=!git push origin HEAD:master' p", "ask"),
        ('git config alias.p "!git push origin HEAD:master" && git p', "ask"),
    ],
)
def test_a_git_alias_that_is_not_a_push_passes_and_a_shell_alias_asks(gh, work, command, expected):
    assert outcome(run_hook(gh, command, cwd=str(work))) == expected


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", "B=master; git push origin HEAD:$B"),
        ("Bash", 'B=HEAD:master; git push origin "$B"'),
        ("Bash", "git push origin $(echo HEAD:master)"),
        ("Bash", 'git push origin "$(echo HEAD:master)"'),
        ("Bash", "git push origin HEAD:$(echo master)"),
        ("Bash", "git push origin HEAD:${B:-master}"),
        ("Bash", 'git push origin "$(echo feature)"'),
        ("Bash", "git push origin `echo HEAD:master`"),
        ("Bash", 'f() { git push origin "$1"; }; f HEAD:master'),
        ("PowerShell", "$b='master'; git push origin HEAD:$b"),
        ("PowerShell", "git push origin HEAD:$('ma'+'in')"),
        ("PowerShell", "git push origin HEAD:$env:BR"),
    ],
)
def test_a_refspec_the_guard_cannot_read_asks(gh, work, tool, command):
    assert outcome(run_hook(gh, command, tool, cwd=str(work))) == "ask"


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", "A=--admin; gh pr merge 5 -R other/x $A"),
        ("Bash", 'gh pr merge 5 -R other/x "$(echo --admin)"'),
        ("Bash", "echo --admin | xargs gh pr merge 5 -R other/x"),
        ("Bash", 'set -- --admin; gh pr merge 5 -R other/x "$@"'),
        ("Bash", "$(command -v gh) pr merge 5 -R other/x --admin"),
        ("Bash", "G=gh; $G pr merge 5 -R other/x --admin"),
        ("Bash", 'm() { gh pr merge "$@"; }; m 5 -R other/x --admin'),
        ("Bash", "G=git; $G push origin HEAD:master"),
        ("Bash", "$GH pr merge 5 -R other/x --admin"),
        ("Bash", "$G push origin HEAD:master"),
        ("PowerShell", "$a='--admin'; gh pr merge 5 -R other/x $a"),
        ("PowerShell", "$a=@('pr','merge','5','-R','other/x','--admin'); gh @a"),
        ("PowerShell", "& (Get-Command gh) pr merge 5 -R other/x --admin"),
        (
            "PowerShell",
            "Start-Process -NoNewWindow -Wait gh -ArgumentList 'pr merge 5 -R other/x --admin'",
        ),
        (
            "PowerShell",
            "Start-Process -NoNewWindow -Wait git -ArgumentList 'push origin HEAD:master'",
        ),
    ],
)
def test_an_admin_merge_or_default_branch_push_behind_an_expansion_or_a_computed_command_is_denied(
    gh, work, tool, command
):
    assert (outcome(run_hook(gh, command, tool, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", "gh pr merge 5 -R other/x --$(echo admin)"),
        ("Bash", "gh pr merge 5 -R other/x $FLAGS"),
        ("Bash", "echo 5 | xargs gh pr merge -R other/x --squash"),
        ("Bash", "echo 5 | parallel gh pr merge -R other/x --squash"),
        ("Bash", "echo HEAD:master | xargs git push origin"),
        ("Bash", "echo HEAD:master | xargs -I{} git push origin {}"),
        ("PowerShell", "gh pr merge 5 -R other/x --ad$('min')"),
    ],
)
def test_a_merge_argument_or_xargs_command_the_guard_cannot_read_asks_without_a_lookup(
    gh, work, tool, command
):
    assert (outcome(run_hook(gh, command, tool, cwd=str(work))), gh.calls) == ("ask", [])


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", "G=gh; $G pr merge 5 -R other/x --squash"),
        ("Bash", "$EDITOR notes.md"),
        ("Bash", "G=git; $G status"),
        ("PowerShell", "Start-Process notepad"),
        ("PowerShell", "Start-Process -FilePath git -ArgumentList 'status'"),
    ],
)
def test_a_computed_command_word_that_is_no_merge_or_push_passes(gh, work, tool, command):
    assert (outcome(run_hook(gh, command, tool, cwd=str(work))), gh.calls) == ("pass", [])


def alias_gh(tmp_path, **extra) -> Gh:
    return Gh(tmp_path, {"aliases": {"m": "pr merge", "sh": "!echo hi"}, **extra})


@pytest.mark.parametrize(
    ("command", "expected", "calls"),
    [
        ("gh m 5 -R other/x --admin", "deny", [["alias", "list"]]),
        ("gh m 5 -R other/x --squash", "pass", [["alias", "list"]]),
        ("gh sh", "ask", [["alias", "list"]]),
        ('gh alias set m "pr merge"', "ask", []),
        ("gh alias import aliases.yml", "ask", []),
        ("gh pr view 5", "pass", []),
        ("gh alias list", "pass", []),
        ("gh pr checkout 5", "pass", []),
    ],
)
def test_a_gh_alias_is_resolved_before_the_merge_rules_apply(tmp_path, command, expected, calls):
    gh = alias_gh(tmp_path)
    assert (outcome(run_hook(gh, command)), gh.calls) == (expected, calls)


@pytest.mark.parametrize(
    "command", ["echo --admin | xargs gh pr merge", "echo --admin | xargs gh m"]
)
def test_a_merge_with_no_arguments_of_its_own_is_still_read_as_a_merge(tmp_path, command):
    # no arguments after `merge` is still a merge, so the `--admin` xargs feeds it is still seen
    gh = alias_gh(tmp_path)
    assert outcome(run_hook(gh, command)) == "deny"


def test_a_merge_with_an_ssh_url_repo_flag_passes_without_a_lookup(tmp_path):
    gh = Gh(tmp_path, {})
    assert (
        outcome(run_hook(gh, "gh pr merge 5 -R git@github.com:other/x.git --squash")),
        gh.calls,
    ) == ("pass", [])


def test_all_lookups_share_one_deadline(monkeypatch):
    guard = load_guard()
    clock = [100.0]
    monkeypatch.setattr(guard, "time", types.SimpleNamespace(monotonic=lambda: clock[0]))
    seen = []

    def stuck(args, **kwargs):
        seen.append(kwargs["timeout"])
        clock[0] += kwargs["timeout"]
        raise subprocess.TimeoutExpired(args, kwargs["timeout"])

    monkeypatch.setattr(guard.subprocess, "run", stuck)
    for _ in range(5):
        with pytest.raises(guard.LookupFailed):
            guard.run(["git", "status"], None)
    assert seen == [20, 10]


# --- review round 12: the analyzer follows every state the shell can be in --------------------------------


@pytest.mark.parametrize(
    "command",
    [
        "cd /no/such/dir || git push origin HEAD",
        'cd "$TARGET" || git push origin HEAD',
        'cd "$TARGET"; git push origin HEAD',
        "cd; git push origin HEAD",
    ],
)
def test_shell_state_a_cd_to_a_directory_the_guard_cannot_resolve_may_fail_and_leave_the_push_in_place(
    gh, main_repo, command
):
    assert outcome(run_hook(gh, command, cwd=str(main_repo))) == "deny"


def test_shell_state_the_or_branch_of_a_cd_to_an_existing_directory_is_read_in_an_unknown_directory(
    gh, work, main_repo
):
    command = at('cd "<W>" || git push origin HEAD', W=work)
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("ask", [])


@pytest.mark.parametrize(
    "command",
    [
        'while false; do cd "<W>"; done; git push origin HEAD',
        'for f in a b; do cd "<W>"; done; git push origin HEAD',
        'until true; do cd "<W>"; done; git push origin HEAD',
        'if false; then cd "<W>"; fi; git push origin HEAD',
        "(cd /; git status); git push origin HEAD",
    ],
)
def test_shell_state_a_construct_that_may_run_zero_times_keeps_the_original_directory(
    gh, work, main_repo, command
):
    assert outcome(run_hook(gh, at(command, W=work), cwd=str(main_repo))) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        'if cd "<W>"; then git push origin HEAD; fi',
        'if cd "<W>" && false; then true; else git push origin HEAD; fi',
        'cd "<W>" && true || git push origin HEAD',
        '{ cd "<W>"; }; git push origin HEAD',
    ],
)
def test_shell_state_a_condition_or_group_that_changes_directory_moves_the_push_with_it(
    gh, work, main_repo, command
):
    assert (outcome(run_hook(gh, at(command, W=work), cwd=str(main_repo))), gh.calls) == (
        "pass",
        [],
    )


@pytest.mark.parametrize(
    "command",
    [
        "if true; then git checkout -q master; fi; git push origin HEAD",
        "if false; then git checkout -q master; elif false; then true; fi; git push origin HEAD",
        "git checkout -q feature && git checkout -q master || true; git push origin HEAD",
        "git checkout -q main && git push origin HEAD",
    ],
)
def test_shell_state_every_branch_of_an_if_keeps_the_states_it_can_leave(gh, work, command):
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "exit; git push origin HEAD",
        "git checkout -q no-such-branch || exit 1; git push origin HEAD",
    ],
)
def test_shell_state_a_push_behind_an_exit_is_read_in_an_unknown_directory_and_asks(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("ask", [])


@pytest.mark.parametrize(
    "command",
    [
        "if false; then true; else git push origin HEAD; fi",
        'if test -f no-such-file; then cd "<W>"; else git push origin HEAD; fi',
    ],
)
def test_shell_state_the_else_branch_starts_from_the_worlds_where_the_condition_failed(
    gh, work, main_repo, command
):
    assert outcome(run_hook(gh, at(command, W=work), cwd=str(main_repo))) == "deny"


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (
            '! cd "<M>" && git push origin HEAD',
            "ask",
        ),  # the cd cannot fail, so the push is read in an unknown directory
        ('! cd "<M>" || git push origin HEAD', "deny"),
    ],
)
def test_shell_state_a_negated_pipeline_swaps_the_worlds_of_success_and_failure(
    gh, work, main_repo, command, expected
):
    assert outcome(run_hook(gh, at(command, M=main_repo), cwd=str(work))) == expected


def test_shell_state_the_failure_of_a_later_and_command_reaches_the_or_branch(gh, work, main_repo):
    command = at('cd "<M>" && cd /no/such/dir || git push origin HEAD', M=main_repo)
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


@pytest.mark.parametrize(
    ("tool", "command", "expected"),
    [
        ("PowerShell", 'cd "<M>" | Out-Null; git push origin HEAD', "deny"),
        ("Bash", 'cd "<M>" | cat; git push origin HEAD', "pass"),
        ("Bash", '(cd "<M>"); git push origin HEAD', "pass"),
        ("Bash", '(cd "<M>" && git push origin HEAD)', "deny"),
    ],
)
def test_shell_state_only_powershell_keeps_the_directory_changed_in_a_pipeline_element(
    gh, work, main_repo, tool, command, expected
):
    assert outcome(run_hook(gh, at(command, M=main_repo), tool, cwd=str(work))) == expected


def test_shell_state_a_subshell_group_leaves_no_trace_in_the_main_shell(gh, work, main_repo):
    command = at('(cd "<W>"); git push origin HEAD', W=work)
    assert outcome(run_hook(gh, command, cwd=str(main_repo))) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "git checkout -q -B x; git push -u origin HEAD",
        "git switch -q -C x; git push -u origin HEAD",
        "git checkout -q --orphan x; git push -u origin HEAD",
    ],
)
def test_shell_state_a_forced_or_orphan_checkout_always_succeeds_and_moves_the_push_off_the_default_branch(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("pass", [])


def test_shell_state_a_checkout_of_a_branch_the_guard_cannot_name_asks_and_cannot_be_assumed_to_fail(
    gh, main_repo
):
    result = run_hook(gh, 'git checkout -q "$B"; git push origin HEAD', cwd=str(main_repo))
    assert (outcome(result), gh.calls) == ("ask", [])


@pytest.fixture
def ghost(work):
    """`push.default=upstream` and a branch `ghost` tracking origin/master, so a push from it would update master."""
    git(work, "config", "push.default", "upstream")
    git(work, "config", "branch.ghost.remote", "origin")
    git(work, "config", "branch.ghost.merge", "refs/heads/master")
    return work


@pytest.mark.parametrize(
    "command", ["git checkout -q ghost && git push", "git switch -q ghost && git push"]
)
def test_shell_state_a_checkout_of_a_branch_that_does_not_exist_fails_so_the_push_behind_it_is_not_the_ghost_push(
    gh, ghost, command
):
    assert (outcome(run_hook(gh, command, cwd=str(ghost))), gh.calls) == ("ask", [])


def test_shell_state_a_branch_creating_checkout_of_an_existing_name_fails_so_the_push_behind_it_is_not_the_ghost_push(
    gh, ghost
):
    git(ghost, "branch", "ghost")
    assert (
        outcome(run_hook(gh, "git checkout -q -b ghost && git push", cwd=str(ghost))),
        gh.calls,
    ) == ("ask", [])


@pytest.mark.parametrize(
    "command", ["git checkout -q -b ghost && git push", "git checkout -q ghost; git push"]
)
def test_shell_state_a_checkout_that_works_moves_the_push_to_that_branchs_upstream(
    gh, ghost, command
):
    git(
        ghost, "branch", "other"
    )  # `checkout ghost` needs a ref to start from: origin/ghost does not exist
    if "ghost;" in command:
        git(ghost, "branch", "ghost")
    assert outcome(run_hook(gh, command, cwd=str(ghost))) == "deny"


def test_shell_state_more_than_sixteen_directories_give_up_on_the_directory_and_ask(
    gh, main_repo, tmp_path
):
    dirs = [tmp_path / f"d{i}" for i in range(17)]
    for d in dirs:
        d.mkdir()
    command = "; ".join(f'if false; then cd "{d}"; fi' for d in dirs) + "; git push origin HEAD"
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("ask", [])


def test_shell_state_up_to_sixteen_directories_are_all_followed_and_the_original_one_denies(
    gh, main_repo, tmp_path
):
    dirs = [tmp_path / f"d{i}" for i in range(14)]
    for d in dirs:
        d.mkdir()
    command = "; ".join(f'if false; then cd "{d}"; fi' for d in dirs) + "; git push origin HEAD"
    assert outcome(run_hook(gh, command, cwd=str(main_repo))) == "deny"


def test_shell_state_a_push_setting_changed_before_the_directory_is_given_up_still_makes_the_push_ask(
    gh, work, tmp_path
):
    dirs = [tmp_path / f"d{i}" for i in range(17)]
    for d in dirs:
        d.mkdir()
    ifs = "; ".join(f'if false; then cd "{d}"; fi' for d in dirs)
    result = run_hook(
        gh, f"git config push.default simple; {ifs}; git push origin feature", cwd=str(work)
    )
    assert outcome(result) == "ask"
    assert (
        "a setting that decides what `git push` updates was changed earlier in this command"
        in reason(result)
    )


@pytest.mark.parametrize("default", ["upstream", "tracking"])
def test_a_bare_push_follows_the_upstream_branch_under_push_default_upstream_and_its_tracking_synonym(
    gh, work, pathremote, default
):
    git(work, "config", "push.default", default)
    assert outcome(run_hook(gh, "git push", cwd=str(work))) == "deny"


@pytest.fixture
def alias_chain(work):
    for name, value in [
        ("a", "b"),
        ("b", "c"),
        ("c", "d"),
        ("d", "push origin HEAD:master"),
        ("loop", "loop"),
        ("push-as-status", "status"),
    ]:
        git(work, "config", f"alias.{name}", value)
    return work


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("git a", "deny"),
        ("git loop origin HEAD:master", "pass"),
        ("git -c alias.push-as-status='push origin HEAD:master' push-as-status", "deny"),
        ("git -c alias.push=status push origin HEAD:master", "deny"),
    ],
)
def test_a_git_alias_chain_is_followed_a_dash_c_alias_beats_the_config_and_a_builtin_cannot_be_shadowed(
    gh, alias_chain, command, expected
):
    assert outcome(run_hook(gh, command, cwd=str(alias_chain))) == expected


def test_a_git_alias_given_with_dash_c_beats_one_defined_earlier_in_the_same_command(gh, work):
    command = "git config alias.p status; git -c alias.p='push origin HEAD:master' p"
    assert outcome(run_hook(gh, command, cwd=str(work))) == "deny"


def test_a_gh_alias_the_hook_cannot_read_asks_instead_of_assuming_it_is_no_merge(tmp_path):
    gh = Gh(tmp_path, {"mode": "fail", "aliases": {"m": "pr merge"}})
    result = run_hook(gh, "gh m 5 -R other/x --squash")
    assert outcome(result) == "ask"
    assert "cannot read the gh aliases" in reason(result)


# --- review round 13: nothing after a construct, an exit or a return is left unread -----------------------


@pytest.mark.parametrize(
    "command",
    [
        "if true; then true; fi && git push origin HEAD:master",
        "if true; then true; fi || git push origin HEAD:master",
        "if true; then true; fi | git push origin HEAD:master",
        "for f in a; do true; done && git push origin HEAD:master",
        "while false; do true; done || git push origin HEAD:master",
        "until true; do true; done | git push origin HEAD:master",
        "if true; then true; fi && gh pr merge 5 --admin",
        "if false; then true; fi || gh pr merge 5 --admin",
        "for f in a; do true; done && gh pr merge 5 --admin",
        "while false; do true; done || gh pr merge 5 --admin",
        "until true; do true; done | gh pr merge 5 --admin",
    ],
)
def test_what_follows_the_end_of_an_if_or_a_loop_with_and_or_or_a_pipe_is_still_read(
    gh, work, command
):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "if true; then true; fi && git push origin HEAD",
        "for f in a; do true; done || git push origin HEAD",
        "while false; do true; done | git push origin HEAD",
    ],
)
def test_the_directory_of_the_worlds_reaches_what_follows_the_end_of_an_if_or_a_loop(
    gh, main_repo, command
):
    assert outcome(run_hook(gh, command, cwd=str(main_repo))) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "if true; then true; fi && git push origin HEAD",
        "for f in a; do true; done || git status",
    ],
)
def test_what_follows_the_end_of_an_if_or_a_loop_on_a_feature_branch_passes(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize(
    "command",
    [
        "return; git push origin HEAD:master",
        "return 1; git push origin HEAD:master",
        "return; gh pr merge 5 --admin",
        "return 0 && gh pr merge 5 --admin",
    ],
)
def test_a_top_level_return_ends_nothing_so_what_follows_it_is_read(gh, work, tool, command):
    assert (outcome(run_hook(gh, command, tool, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_a_top_level_return_keeps_the_directory_of_the_push_behind_it(gh, main_repo, tool):
    assert outcome(run_hook(gh, "return; git push origin HEAD", tool, cwd=str(main_repo))) == "deny"


@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", "{ exit; } | cat; git push origin HEAD:master"),
        ("Bash", "{ exit; } & git push origin HEAD:master"),
        ("Bash", "{ exit 1; } | cat; gh pr merge 5 --admin"),
        ("Bash", "{ exit 1; } & gh pr merge 5 --admin"),
        ("Bash", "{ true; exit; } | cat; git push origin HEAD:master"),
        ("PowerShell", "& { return }; git push origin HEAD:master"),
        ("PowerShell", "1 | % { return }; git push origin HEAD:master"),
        ("PowerShell", "& { return }; gh pr merge 5 --admin"),
        ("PowerShell", "1 | % { return }; gh pr merge 5 --admin"),
    ],
)
def test_an_exit_or_return_inside_a_brace_group_may_end_only_a_pipeline_element_so_what_follows_is_read(
    gh, work, tool, command
):
    assert (outcome(run_hook(gh, command, tool, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "exit; git push origin HEAD:master",
        "exit 1; gh pr merge 5 --admin",
        "git checkout -q no-such-branch || exit 1; gh pr merge 5 --admin",
        "{ exit; }; git push origin HEAD:master",
    ],
)
def test_a_command_behind_an_exit_that_ends_the_shell_is_still_denied_when_it_names_the_default_branch_or_admin(
    gh, work, command
):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "exit; git push origin HEAD",
        "exit; git push",
        "exit 1; git push -u origin HEAD",
    ],
)
def test_a_push_the_guard_cannot_place_behind_an_exit_asks_instead_of_passing(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("ask", [])


@pytest.mark.parametrize(
    "command",
    [
        "git checkout a.txt && git push origin HEAD",
        "git checkout -- a.txt && git push origin HEAD",
        "git checkout . && git push origin HEAD",
        "git checkout feature a.txt && git push origin HEAD",
        "git checkout origin/feature -- a.txt && git push origin HEAD",
        "git checkout feature a.txt; git push origin HEAD",
    ],
)
def test_a_checkout_that_restores_files_stays_on_the_branch_so_the_push_behind_it_is_the_default_branch_push(
    gh, main_repo, command
):
    assert outcome(run_hook(gh, command, cwd=str(main_repo))) == "deny"


@pytest.mark.parametrize(
    "command",
    [
        "git checkout a.txt && git push origin HEAD:master",
        "git checkout feature a.txt && git push origin HEAD:master",
    ],
)
def test_a_file_restoring_checkout_does_not_hide_an_explicit_default_branch_push(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


def test_a_checkout_of_an_existing_other_branch_moves_the_bare_push_off_the_default_branch(
    gh, main_repo
):
    git(main_repo, "branch", "other-branch")
    assert (
        outcome(run_hook(gh, "git checkout other-branch && git push", cwd=str(main_repo))),
        gh.calls,
    ) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "git checkout -q feature && git push origin HEAD",
        "git checkout -q -b x && git push -u origin HEAD",
    ],
)
def test_a_branch_switching_checkout_still_moves_the_push_off_the_default_branch(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "cd sub x || gh pr merge 5 --admin",
        "cd -x sub || gh pr merge 5 --admin",
        "cd sub >/nonexistent/f || gh pr merge 5 --admin",
        "cd sub x || git push origin HEAD:master",
        "cd -x sub || git push origin HEAD:master",
        "cd sub >/nonexistent/f || git push origin HEAD:master",
    ],
)
def test_a_cd_that_may_fail_for_a_reason_the_guard_does_not_model_still_denies_the_explicit_command_behind_it(
    gh, work, command
):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "cd sub x || git push origin HEAD",
        "cd -x sub || git push",
        "cd sub >/nonexistent/f || git push origin HEAD",
    ],
)
def test_a_cd_that_may_fail_for_a_reason_the_guard_does_not_model_makes_the_implicit_push_behind_it_ask(
    gh, work, command
):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("ask", [])


@pytest.mark.parametrize(
    ("directories", "expected"),
    [
        (14, "deny"),  # 15 worlds
        (15, "deny"),  # 16 worlds: the limit itself is still followed
        (16, "ask"),  # 17 worlds: one past the limit gives up on the directory
    ],
)
def test_the_directory_is_given_up_on_only_past_sixteen_worlds(
    gh, main_repo, tmp_path, directories, expected
):
    dirs = [tmp_path / f"d{i}" for i in range(directories)]
    for d in dirs:
        d.mkdir()
    command = "; ".join(f'if false; then cd "{d}"; fi' for d in dirs) + "; git push origin HEAD"
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == (expected, [])


@pytest.mark.parametrize(
    "command",
    [
        "{ exit; } | cat; git push origin HEAD",
        "{ exit; } & git push origin HEAD",
        "{ true; exit; } | cat; git push origin HEAD",
        "{ exit 1; } | cat; git push origin HEAD",
    ],
)
def test_an_exit_inside_a_brace_group_keeps_the_directory_of_the_push_behind_it(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "{ true; }; exit; git push origin HEAD",
        "{ true; } | cat; exit 1; git push -u origin HEAD",
    ],
)
def test_an_exit_after_the_end_of_a_brace_group_ends_the_shell_again(gh, main_repo, command):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("ask", [])


def test_a_branch_creating_checkout_of_a_name_that_is_also_a_file_moves_the_push_off_the_default_branch(
    gh, main_repo
):
    assert (
        outcome(
            run_hook(gh, "git checkout -b a.txt && git push -u origin HEAD", cwd=str(main_repo))
        ),
        gh.calls,
    ) == ("pass", [])


def test_a_switch_to_a_name_that_is_only_a_file_fails_so_the_push_behind_it_is_read_in_an_unknown_directory(
    gh, main_repo
):
    assert (
        outcome(run_hook(gh, "git switch a.txt && git push origin HEAD", cwd=str(main_repo))),
        gh.calls,
    ) == ("ask", [])


# --- review round 14: a subshell compound drops its `cd`, a PowerShell block may not run, xargs fills in the subcommand, tag pushes, Start-Process directory ---

# compounds that a shell runs in a subshell (backgrounded, piped out of, piped into): their `cd` is gone when they end
SUBSHELL_FORMS = [
    '{{ cd "{d}"; }} & {push}',
    '{{ cd "{d}"; }} | cat; {push}',
    'if cd "{d}"; then :; fi | cat; {push}',
    'if true; then cd "{d}"; fi & {push}',
    'for i in 1; do cd "{d}"; done | cat; {push}',
    'while true; do cd "{d}"; break; done & {push}',
    'until cd "{d}"; do :; done | cat; {push}',
    'echo x | {{ cd "{d}"; }}; {push}',
    'echo x | while read l; do cd "{d}"; done; {push}',
    'echo x | if true; then cd "{d}"; fi; {push}',
    'echo x | for i in 1; do cd "{d}"; done; {push}',
    'echo x | until false; do cd "{d}"; break; done; {push}',
    'echo x | select i in a; do cd "{d}"; break; done; {push}',
]


@pytest.mark.parametrize("push", ["git push", "git push origin HEAD"])
@pytest.mark.parametrize("form", SUBSHELL_FORMS)
def test_a_cd_inside_a_backgrounded_or_piped_compound_is_gone_when_it_ends_so_the_push_behind_it_is_the_default_branch_push(
    gh, work, main_repo, form, push
):
    command = form.format(d=work, push=push)
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("deny", [])


# compounds that run in the current shell keep their `cd`
CURRENT_SHELL_FORMS = [
    '{{ cd "{d}"; }}; {push}',
    '{{ cd "{d}"; }} && {push}',
    'if cd "{d}"; then :; fi; {push}',
    'if cd "{d}"; then :; fi && {push}',
    'while cd "{d}"; do break; done; {push}',
    '{{ cd "{d}"; {push}; }} &',
    'echo x | {{ cd "{d}"; {push}; }}',
    'cd "{d}" && echo x | {{ true; }}; {push}',
    'cd "{d}" && echo x | while read l; do true; done; {push}',
    'cd "{d}" && {{ true; }}; {push}',
    'cd "{d}" && if true; then :; fi; {push}',
]


@pytest.mark.parametrize("form", CURRENT_SHELL_FORMS)
def test_a_compound_run_by_the_current_shell_keeps_its_cd_so_a_push_from_a_feature_checkout_passes(
    gh, work, main_repo, form
):
    command = form.format(d=work, push="git push origin HEAD")
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "{ git push origin HEAD:master; } | cat",
        "{ git push origin HEAD:master; } &",
        "echo x | { git push origin HEAD:master; }",
        "echo x | while read l; do git push origin HEAD:master; done",
        "if true; then gh pr merge 5 --admin; fi | cat",
        "{ gh pr merge 5 --admin; } &",
    ],
)
def test_a_command_inside_a_backgrounded_or_piped_compound_is_still_read(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize("form", SUBSHELL_FORMS)
def test_a_cd_to_the_default_branch_inside_a_subshell_compound_does_not_move_the_push_behind_it(
    gh, work, main_repo, form
):
    command = form.format(d=main_repo, push="git push origin HEAD")
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


def test_a_lead_that_may_fail_keeps_the_old_directory_possible_when_a_pipe_into_a_compound_follows(
    gh, work, main_repo
):
    command = f'test -d nope && cd "{work}" && echo x | {{ true; }}; git push origin HEAD'
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "git push origin HEAD:master | { cat; }",
        "git push origin HEAD:master | if true; then :; fi",
        "gh pr merge 5 --admin | while read l; do :; done",
    ],
)
def test_a_command_ahead_of_a_pipe_into_a_compound_is_still_read(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


def test_an_exit_inside_a_brace_group_does_not_end_the_shell_so_the_push_behind_it_is_the_default_branch_push(
    gh, main_repo
):
    assert (
        outcome(run_hook(gh, "{ exit 0; }; git push origin HEAD", cwd=str(main_repo))),
        gh.calls,
    ) == ("deny", [])


# a PowerShell script block may not run: a `cd` in it leaves both directories possible
PS_BLOCK_FORMS = [
    'function f {{ Set-Location "{d}" }}; {push}',
    '$sb = {{ Set-Location "{d}" }}; {push}',
    'if ($false) {{ Set-Location "{d}" }}; {push}',
    'if (Test-Path nonexistent) {{ cd "{d}" }}\n{push}',
    'Start-Job {{ Set-Location "{d}" }} | Out-Null; {push}',
    'foreach ($i in @()) {{ Set-Location "{d}" }}; {push}',
    'if ($false) {{ Set-Location "{d}" }} else {{ Write-Output no }}; {push}',
]


@pytest.mark.parametrize("push", ["git push", "git push origin HEAD"])
@pytest.mark.parametrize("form", PS_BLOCK_FORMS)
def test_a_set_location_inside_a_powershell_block_may_not_happen_so_the_push_behind_it_is_the_default_branch_push(
    gh, work, main_repo, form, push
):
    command = form.format(d=work, push=push)
    assert (outcome(run_hook(gh, command, "PowerShell", cwd=str(main_repo))), gh.calls) == (
        "deny",
        [],
    )


@pytest.mark.parametrize("form", PS_BLOCK_FORMS)
def test_a_set_location_inside_a_powershell_block_may_happen_so_the_push_behind_it_is_judged_in_both_directories(
    gh, work, main_repo, form
):
    command = form.format(d=main_repo, push="git push origin HEAD")
    assert (outcome(run_hook(gh, command, "PowerShell", cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        'if ($true) {{ Set-Location "{d}"; git push origin HEAD }}',
        'Set-Location "{d}"; git push origin HEAD',
        '& {{ Set-Location "{d}"; git push origin HEAD }}',
    ],
)
def test_a_powershell_push_inside_the_block_that_moves_to_a_feature_checkout_passes(
    gh, work, main_repo, command
):
    assert (
        outcome(run_hook(gh, command.format(d=work), "PowerShell", cwd=str(main_repo))),
        gh.calls,
    ) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "& { git push origin HEAD:master }",
        "if ($true) { git push origin HEAD:master }",
        "function f { gh pr merge 5 --admin }",
        "$sb = { git push origin HEAD:master }",
    ],
)
def test_a_command_inside_a_powershell_block_is_still_read(gh, work, command):
    assert (outcome(run_hook(gh, command, "PowerShell", cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "if ($env:NOPE) { exit 1 }; git push origin HEAD",
        "function Exit-Early { exit }; git push origin HEAD",
        "$sb = { exit }; git push origin HEAD",
    ],
)
def test_an_exit_inside_a_powershell_block_does_not_end_the_shell_so_the_push_behind_it_is_the_default_branch_push(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, "PowerShell", cwd=str(main_repo))), gh.calls) == (
        "deny",
        [],
    )


def test_an_exit_inside_a_powershell_block_leaves_a_feature_checkout_push_a_pass(gh, work):
    assert (
        outcome(
            run_hook(
                gh, "if ($env:NOPE) { exit 1 }; git push origin HEAD", "PowerShell", cwd=str(work)
            )
        ),
        gh.calls,
    ) == ("pass", [])


def test_an_exit_outside_a_powershell_block_still_ends_the_shell(gh, main_repo):
    assert (
        outcome(
            run_hook(
                gh,
                "if ($true) { Write-Output a }; exit 1; git push origin HEAD",
                "PowerShell",
                cwd=str(main_repo),
            )
        ),
        gh.calls,
    ) == ("ask", [])


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize(
    "command",
    [
        "echo push | xargs git",
        "echo push origin master | xargs git",
        "printf 'push\\n' | xargs -n1 git",
        "echo push | xargs git -C .",
    ],
)
def test_xargs_that_gets_the_git_subcommand_from_stdin_asks(gh, work, tool, command):
    result = run_hook(gh, command, tool, cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])
    assert "xargs" in reason(result)


@pytest.mark.parametrize(
    "command",
    [
        "echo pr merge 5 --admin | xargs gh",
        "echo pr merge 5 --admin | xargs -n1 gh",
        "echo pr merge 5 --admin | xargs gh -R x/y",
        "echo merge 5 --admin | xargs gh pr",
        "echo pr merge 5 --admin | parallel gh",
    ],
)
def test_xargs_that_gets_the_gh_subcommand_from_stdin_denies_an_admin_merge(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


def test_xargs_that_gets_the_gh_subcommand_from_stdin_asks_for_a_merge_it_cannot_read(gh, work):
    assert (outcome(run_hook(gh, "echo pr merge 5 | xargs gh", cwd=str(work))), gh.calls) == (
        "ask",
        [],
    )


@pytest.mark.parametrize(
    "command",
    [
        "echo 5 | xargs gh pr view",
        "echo 5 | xargs -n1 gh pr close",
        "git ls-files | xargs git add",
        "git ls-files | xargs git status",
        "echo x | xargs echo git",
        "echo x | xargs echo gh",
        "echo x | xargs echo gh pr",
    ],
)
def test_xargs_whose_subcommand_is_on_its_own_command_line_passes(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize("command", ["gh", "gh pr", "gh --help", "git", "git --version"])
def test_a_gh_or_git_with_no_subcommand_and_no_xargs_in_front_of_it_passes(gh, work, command):
    assert outcome(run_hook(gh, command, cwd=str(work))) == "pass"


@pytest.mark.parametrize(
    "command",
    [
        "git push --tags",
        "git push origin --tags",
        "git push --tags origin",
        "git push -u --tags origin",
        "git tag v1.2 && git push origin --tags",
        "git push --tag origin",
        "git push --ta origin",
    ],
)
def test_a_tags_only_push_updates_no_branch_so_it_passes_on_the_default_branch(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("pass", [])


def test_a_push_option_git_rejects_as_ambiguous_is_not_taken_for_tags_and_is_denied(gh, main_repo):
    # git: `error: ambiguous option: t (could be --tags or --thin)`; the guard stays on the safe side
    assert (outcome(run_hook(gh, "git push --t origin", cwd=str(main_repo))), gh.calls) == (
        "deny",
        [],
    )


@pytest.mark.parametrize(
    "command",
    [
        "git push --tags origin HEAD",
        "git push origin --tags master",
        "git push --tags origin HEAD:master",
        "git push --tags --all",
        "git push --tags --mirror",
        "git push --follow-tags",
        "git push --follow-tags origin",
    ],
)
def test_a_push_with_tags_and_something_that_updates_the_default_branch_is_still_denied(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "Start-Process git -ArgumentList 'push' -WorkingDirectory \"{d}\" -NoNewWindow -Wait",
        "Start-Process git -ArgumentList 'push origin HEAD' -WorkingDirectory \"{d}\" -NoNewWindow -Wait",
        "Start-Process -FilePath git -ArgumentList 'push origin HEAD' -WorkingDirectory \"{d}\"",
    ],
)
def test_start_process_with_a_working_directory_pushes_from_that_directory(
    gh, work, main_repo, command
):
    assert (
        outcome(run_hook(gh, command.format(d=main_repo), "PowerShell", cwd=str(work))),
        gh.calls,
    ) == ("deny", [])


def test_start_process_with_a_working_directory_on_a_feature_branch_passes(gh, work, main_repo):
    command = (
        f"Start-Process git -ArgumentList 'push origin HEAD' -WorkingDirectory \"{work}\" -Wait"
    )
    assert (outcome(run_hook(gh, command, "PowerShell", cwd=str(main_repo))), gh.calls) == (
        "pass",
        [],
    )


def test_start_process_with_a_computed_working_directory_asks(gh, work):
    result = run_hook(
        gh,
        "Start-Process git -ArgumentList 'push origin HEAD' -WorkingDirectory $dir -Wait",
        "PowerShell",
        cwd=str(work),
    )
    assert (outcome(result), gh.calls) == ("ask", [])
    assert "unknown working directory" in reason(result)


# --- review round 15: computed subcommands, --no-tags, the world cap, eval ---------------------------

COMPUTED_GH_SUBCOMMANDS = [
    ("Bash", "gh pr $(printf merge) 5{admin}"),
    ("Bash", "gh pr $S 5{admin}"),
    ("Bash", 'gh pr "$S" 5{admin}'),
    ("Bash", "gh $(printf pr) merge 5{admin}"),
    ("Bash", "gh $G merge 5{admin}"),
    ("Bash", "gh -R x/y pr $S 5{admin}"),
    ("Bash", "GH_TOKEN=$T gh pr $S 5{admin}"),
    ("PowerShell", "gh pr $env:S 5{admin}"),
    ("PowerShell", "gh pr (Write-Output merge) 5{admin}"),
    ("PowerShell", "gh $x merge 5{admin}"),
]


@pytest.mark.parametrize(("tool", "command"), COMPUTED_GH_SUBCOMMANDS)
def test_a_gh_subcommand_the_hook_cannot_read_with_admin_in_the_arguments_is_denied(
    gh, work, tool, command
):
    result = run_hook(gh, command.format(admin=" --admin"), tool, cwd=str(work))
    assert (outcome(result), gh.calls) == ("deny", [])
    assert result.stderr.decode().startswith(ADMIN_DENY)


@pytest.mark.parametrize(("tool", "command"), COMPUTED_GH_SUBCOMMANDS)
def test_a_gh_subcommand_the_hook_cannot_read_asks_without_a_lookup(gh, work, tool, command):
    result = run_hook(gh, command.format(admin=""), tool, cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])
    assert "subcommand" in reason(result)


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize(
    "command",
    [
        "gh issue view $N",
        "gh pr view $N",
        "gh pr list --search $Q",
        "gh pr checkout $N",
        "gh pr create --title $T --body-file $F",
        "gh api repos/$R/pulls",
        "gh -R $REPO pr view 5",
        "gh pr view 5 --repo $REPO",
        "GH_TOKEN=$T gh issue list",
    ],
)
def test_a_gh_command_whose_subcommand_is_readable_passes_with_expansions_among_its_arguments(
    gh, work, tool, command
):
    assert (outcome(run_hook(gh, command, tool, cwd=str(work))), gh.calls) == ("pass", [])


COMPUTED_GIT_SUBCOMMANDS = [
    ("Bash", "git $P origin main"),
    ("Bash", "git $(printf push) origin main"),
    ("Bash", 'git "$CMD" origin main'),
    ("Bash", 'a=(push origin main); git "${{a[@]}}"'),
    ("Bash", "git -C {main} $(printf push)"),
    ("Bash", "git -c push.default=current $P"),
    ("PowerShell", "git $p origin main"),
    ("PowerShell", "$a = 'push','origin','main'; git @a"),
    ("PowerShell", "git (Write-Output push) origin main"),
]


@pytest.mark.parametrize(("tool", "command"), COMPUTED_GIT_SUBCOMMANDS)
def test_a_git_subcommand_the_hook_cannot_read_asks(gh, work, main_repo, tool, command):
    result = run_hook(gh, command.format(main=main_repo), tool, cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])
    assert "subcommand" in reason(result)


@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
@pytest.mark.parametrize(
    "command",
    [
        "git status",
        "git log $REF",
        "git diff $A $B",
        "git commit -m $MSG",
        "git -C $DIR status",
        "git checkout $BRANCH",
        "git -c user.name=$NAME commit -m x",
    ],
)
def test_a_git_command_whose_subcommand_is_readable_passes_with_expansions_among_its_arguments(
    gh, work, tool, command
):
    assert (outcome(run_hook(gh, command, tool, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "git push --tags --no-tags",
        "git push --tags --no-tags origin",
        "git push origin --tags --no-tag",
        "git push --tags --no-t origin",  # git itself rejects `--no-t` as ambiguous; the hook does not take it for tags-only
    ],
)
def test_no_tags_after_tags_makes_the_push_a_plain_one_so_the_default_branch_is_denied(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "git push --no-tags --tags",
        "git push --tags --no-verify origin",
        "git push --tags --no-v origin",
    ],
)
def test_tags_after_no_tags_or_next_to_another_no_option_is_still_tags_only_and_passes(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(("repeats", "expected"), [(4, "deny"), (5, "ask")])
@pytest.mark.parametrize(
    "push",
    ['cd "{work}" && git push', 'git -C "{work}" push', 'cd "{work}" && git push origin HEAD'],
)
def test_a_checkout_of_master_stays_known_when_the_worlds_are_given_up_on_so_a_push_behind_it_asks(
    gh, work, repeats, expected, push
):
    # each `if` doubles the worlds (a variable that is set or not): 16 are kept, 32 are given up on
    command = (
        "git checkout master; "
        + "".join(f"if true; then V{i}=1; fi; " for i in range(repeats))
        + push.format(work=work)
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == (expected, [])


def test_giving_the_worlds_up_without_any_checkout_adds_no_prompt_for_a_push_that_names_a_feature_branch(
    gh, work, tmp_path
):
    dirs = [tmp_path / f"d{i}" for i in range(17)]
    for d in dirs:
        d.mkdir()
    command = (
        "; ".join(f'if false; then cd "{d}"; fi' for d in dirs)
        + f'; git -C "{work}" push origin feature'
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "eval cd {main}; git push",
        "eval cd {main} && git push",
        "builtin eval cd {main}; git push origin HEAD",
    ],
)
def test_an_unquoted_eval_runs_its_words_as_a_command_so_its_cd_moves_the_directory(
    gh, work, main_repo, command
):
    assert (outcome(run_hook(gh, command.format(main=main_repo), cwd=str(work))), gh.calls) == (
        "deny",
        [],
    )


def test_an_unquoted_eval_of_a_cd_to_a_feature_checkout_passes(gh, work, main_repo):
    assert (
        outcome(run_hook(gh, f'eval cd "{work}"; git push origin HEAD', cwd=str(main_repo))),
        gh.calls,
    ) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "echo gh $S merge 5",
        "echo gh pr $S 5",
        "GH_CONFIG_DIR=/home/u/.config/gh $HOME/bin/tool run",
    ],
)
def test_a_computed_word_that_is_no_subcommand_of_a_gh_command_passes(gh, main_repo, command):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("pass", [])


def test_a_function_that_merges_through_a_computed_gh_subcommand_is_checked_for_admin_at_its_call(
    gh, main_repo
):
    assert (
        outcome(run_hook(gh, 'f() { gh $S merge "$@"; }; f 5 --admin', cwd=str(main_repo)))
        == "deny"
    )


@pytest.mark.parametrize("command", ["gh $S git push origin main", "git $P git push origin main"])
def test_a_push_to_master_later_in_a_command_with_a_computed_subcommand_is_still_denied(
    gh, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(main_repo))), gh.calls) == ("deny", [])


def test_a_computed_word_after_echo_git_is_no_subcommand(gh, main_repo):
    assert (outcome(run_hook(gh, "echo git $P origin main", cwd=str(main_repo))), gh.calls) == (
        "pass",
        [],
    )


@pytest.mark.parametrize("option", ["--n", "--no"])
def test_a_word_git_rejects_as_an_option_is_not_taken_for_no_tags(gh, main_repo, option):
    assert (outcome(run_hook(gh, f"git push --tags {option}", cwd=str(main_repo))), gh.calls) == (
        "pass",
        [],
    )


def test_giving_the_worlds_up_without_any_checkout_adds_no_prompt_for_a_bare_push_from_a_feature_checkout(
    gh, work
):
    command = "".join(f"if true; then V{i}=1; fi; " for i in range(5)) + f'git -C "{work}" push'
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


# --- review round 16: env option clusters, the world cap's session, mirror + --tags, `command -v`, an unreadable remote ---


@pytest.mark.parametrize(
    "command",
    [
        'env -vC "{d}" git push',
        'env -iC "{d}" git push origin HEAD',
        'env -ivC "{d}" /usr/bin/git push',
        'env -v -C"{d}" git push',
        'env --chd="{d}" git push',
        'env --ch "{d}" git push',
        'env --chdir "{d}" -- git push',
        'nice -n5 env -vC "{d}" git push',
        'env -u FOO -vC "{d}" git push',
        'env -uFOO -C "{d}" git push',
    ],
)
def test_env_option_clusters_and_long_option_prefixes_move_the_directory_like_dash_c(
    gh, work, main_repo, command
):
    assert (outcome(run_hook(gh, command.format(d=main_repo), cwd=str(work))), gh.calls) == (
        "deny",
        [],
    )


@pytest.mark.parametrize(
    "command",
    ['env -vC "{d}" git push', 'env --chd="{d}" git push', 'env -iC "{d}" git push origin HEAD'],
)
def test_env_option_clusters_to_a_feature_repo_pass(gh, work, main_repo, command):
    assert (outcome(run_hook(gh, command.format(d=work), cwd=str(main_repo))), gh.calls) == (
        "pass",
        [],
    )


def test_an_env_cluster_whose_letter_takes_a_value_does_not_make_the_next_word_a_directory(
    gh, work, main_repo
):
    # `-uC` unsets the variable C; the directory stays the session's, here the feature checkout
    assert (outcome(run_hook(gh, "env -uC git push origin HEAD", cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )
    assert (outcome(run_hook(gh, f'env -uC "{work}" git push', cwd=str(main_repo))), gh.calls) == (
        "deny",
        [],
    )


@pytest.mark.parametrize("repeats", [3, 5])
def test_a_git_dir_exported_in_one_world_still_counts_when_the_worlds_are_given_up_on(
    gh, work, main_repo, repeats
):
    # 3 `if` blocks leave 2 * 8 = 16 worlds (kept: the exported GIT_DIR denies); 5 leave 64 (given up on: the push asks)
    command = (
        f'if [ -f nofile ]; then :; else export GIT_DIR="{(main_repo / ".git").as_posix()}"; fi; '
        + "".join(f"if true; then V{i}=1; fi; " for i in range(repeats))
        + f'cd "{work}" && git push'
    )
    expected = "deny" if repeats == 3 else "ask"
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == (expected, [])


@pytest.mark.parametrize("repeats", [3, 5])
def test_a_git_alias_written_in_one_world_still_counts_when_the_worlds_are_given_up_on(
    gh, work, repeats
):
    command = (
        'if [ -f nofile ]; then :; else git config alias.p "push origin master"; fi; '
        + "".join(f"if true; then V{i}=1; fi; " for i in range(repeats))
        + f'cd "{work}" && git p'
    )
    expected = "deny" if repeats == 3 else "ask"
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == (expected, [])


def test_giving_the_worlds_up_asks_nothing_for_a_push_that_names_a_feature_branch_when_the_worlds_differ_in_a_session_variable(
    gh, work, main_repo
):
    command = (
        f'if [ -f nofile ]; then :; else export GIT_DIR="{(main_repo / ".git").as_posix()}"; fi; '
        + "".join(f"if true; then V{i}=1; fi; " for i in range(5))
        + f'cd "{work}" && git push origin feature:other'
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "git push --tags",
        "git push --tags origin",
        "git push origin --tags",
        "git push --no-tags --tags",
    ],
)
def test_a_tags_push_with_a_remote_mirror_setting_asks_because_git_mirrors_every_ref(
    gh, main_repo, command
):
    # git 2.44: `git push --tags origin` with remote.origin.mirror=true prunes the remote's branches, master/main included
    git(main_repo, "config", "remote.origin.mirror", "true")
    result = run_hook(gh, command, cwd=str(main_repo))
    assert (outcome(result), gh.calls) == ("ask", [])
    assert "remote.<name>.mirror" in reason(result)


def test_a_tags_push_with_a_remote_mirror_setting_that_is_off_passes(gh, main_repo):
    git(main_repo, "config", "remote.origin.mirror", "false")
    assert (outcome(run_hook(gh, "git push --tags origin", cwd=str(main_repo))), gh.calls) == (
        "pass",
        [],
    )


def test_a_tags_push_with_a_refspec_and_a_remote_mirror_setting_is_not_a_mirror_push(gh, work):
    # git refuses --mirror together with a refspec, so nothing is pushed
    git(work, "config", "remote.origin.mirror", "true")
    assert (outcome(run_hook(gh, "git push --tags origin feature", cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )


@pytest.mark.parametrize("flag", ["-v", "-V", "-pv"])
def test_command_v_looks_a_word_up_and_does_not_run_cd(gh, work, main_repo, flag):
    assert (
        outcome(run_hook(gh, f"command {flag} cd; git push", cwd=str(main_repo))),
        gh.calls,
    ) == ("deny", [])
    assert (outcome(run_hook(gh, f"command {flag} cd && git push", cwd=str(work))), gh.calls) == (
        "pass",
        [],
    )


@pytest.mark.parametrize("unset", ["--unset FOO", "--uns FOO", "--unset=FOO"])
def test_an_env_long_unset_takes_its_value_so_a_later_chdir_still_moves_the_directory(
    gh, work, main_repo, unset
):
    assert (
        outcome(run_hook(gh, f'env {unset} --chdir "{main_repo}" git push', cwd=str(work))),
        gh.calls,
    ) == ("deny", [])


def test_a_lone_dash_ends_the_env_options_so_the_words_after_it_are_the_command(
    gh, work, main_repo
):
    # env reads `-` as -i and takes the next word as the command: `-C` here is not a chdir, the directory stays the session's
    assert (outcome(run_hook(gh, f'env - -C "{work}" git push', cwd=str(main_repo))), gh.calls) == (
        "deny",
        [],
    )


def test_a_time_option_that_looks_like_command_v_is_skipped_not_taken_for_a_lookup(
    gh, work, main_repo
):
    assert (
        outcome(run_hook(gh, f'time -v cd "{main_repo}"; git push', cwd=str(work))),
        gh.calls,
    ) == ("deny", [])


def test_command_p_still_runs_the_cd_it_names(gh, work, main_repo):
    assert (
        outcome(run_hook(gh, f'command -p cd "{main_repo}"; git push', cwd=str(work))),
        gh.calls,
    ) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "git push origin${IFS}master",
        'R="origin master"; git push $R',
        'set -- origin master; git push "$@"',
        'git push "$REMOTE"',
        "git push $(git remote)",
    ],
)
def test_a_push_whose_remote_word_is_an_expansion_asks_because_it_may_hold_the_refspec_too(
    gh, work, command
):
    result = run_hook(gh, command, cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])
    assert "remote" in reason(result)


def test_a_push_whose_remote_is_a_backtick_substitution_asks(gh, work):
    result = run_hook(gh, "git push `git remote` feature", cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])
    assert "remote of this" in reason(result)


def test_an_expansion_after_the_remote_is_a_destination_not_a_remote_ask(gh, work):
    result = run_hook(gh, 'git push origin "$BRANCH"', cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])
    assert "destination" in reason(result) and "remote of this" not in reason(result)


def test_an_expansion_remote_asks_even_with_a_literal_word_after_it(gh, work):
    result = run_hook(gh, "git push $REMOTE feature", cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])
    assert "remote of this" in reason(result)


def test_a_powershell_push_whose_remote_is_a_variable_asks(gh, work):
    assert (outcome(run_hook(gh, "git push $remote", "PowerShell", cwd=str(work))), gh.calls) == (
        "ask",
        [],
    )


@pytest.mark.parametrize(
    "command",
    [
        "git push origin feature",
        "git push -u origin HEAD",
        "git push --force-with-lease origin feature",
        "git push --tags origin",
    ],
)
def test_a_push_with_a_literal_remote_passes_from_a_feature_checkout(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


def capped(diff: str, repeats: int = 5) -> str:
    """`diff` (a statement that sets state in some branch of a command) followed by enough `if`s to pass the world cap."""
    return diff + " " + "".join(f"if true; then V{i}=1; fi; " for i in range(repeats))


@pytest.mark.parametrize("repeats", [1, 5])
def test_a_tags_push_asks_only_when_the_worlds_were_given_up_on(gh, work, repeats):
    # past the cap the working directory is unknown, and a mirror remote there could not be ruled out
    result = run_hook(
        gh,
        capped("if [ -f nofile ]; then :; else :; fi;", repeats) + "git push --tags origin",
        cwd=str(work),
    )
    assert (outcome(result), gh.calls) == (("ask", []) if repeats == 5 else ("pass", []))
    if repeats == 5:
        assert "mirror" in reason(result)


@pytest.mark.parametrize(
    "diff",
    [
        "if [ -f nofile ]; then A=--admin; else A=--squash; fi;",
        "if [ -f nofile ]; then A=--squash; else A=--admin; fi;",
    ],
)
def test_a_variable_the_given_up_worlds_disagree_on_reads_as_unknown(gh, work, diff):
    result = run_hook(gh, capped(diff) + "gh -R Osasuwu/jarvis pr merge 7 $A", cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])


@pytest.mark.parametrize(
    "diff",
    [
        "if [ -f nofile ]; then set -- 7 --admin; else set -- 7 --squash; fi;",
        "if [ -f nofile ]; then set -- 7 --squash; else set -- 7 --admin; fi;",
    ],
)
def test_positional_parameters_the_given_up_worlds_disagree_on_read_as_unknown(gh, work, diff):
    result = run_hook(gh, capped(diff) + 'gh -R Osasuwu/jarvis pr merge "$@"', cwd=str(work))
    assert (outcome(result), gh.calls) == ("ask", [])


@pytest.mark.parametrize(
    "command",
    [
        "if [ -f nofile ]; then export GH_REPO=Osasuwu/jarvis; else export GH_REPO=acme/widgets; fi; gh pr merge 7",
        "export GH_REPO=$TARGET; gh pr merge 7",
    ],
)
def test_a_merge_without_admin_passes_whatever_gh_repo_holds(gh, work, command):
    # GH_REPO picks the repo, and no merge rule reads the repo any more
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


def test_a_merge_with_a_literal_repo_flag_passes_whatever_gh_repo_holds(gh, work):
    assert (
        outcome(
            run_hook(
                gh, "export GH_REPO=$TARGET; gh pr merge 7 --repo Osasuwu/jarvis", cwd=str(work)
            )
        ),
        gh.calls,
    ) == ("pass", [])


def test_a_merge_after_a_literal_gh_repo_export_passes_without_a_lookup(gh, work):
    assert (
        outcome(run_hook(gh, "export GH_REPO=Osasuwu/jarvis; gh pr merge 7", cwd=str(work))),
        gh.calls,
    ) == ("pass", [])


def test_a_shell_variable_one_given_up_world_set_and_a_later_export_publishes_reads_as_unknown(
    gh, work, main_repo
):
    # GIT_DIR assigned (not exported) in the second world only, `export GIT_DIR` after the cap: which value is exported is unknown
    command = (
        capped(f'if [ -f nofile ]; then :; else GIT_DIR="{(main_repo / ".git").as_posix()}"; fi;')
        + f'export GIT_DIR; cd "{work}" && git push'
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("ask", [])


def test_a_git_config_export_in_one_given_up_world_still_counts(gh, work):
    command = (
        capped("if [ -f nofile ]; then :; else export GIT_CONFIG_COUNT=1; fi;")
        + f'cd "{work}" && git push origin feature'
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("ask", [])


def test_a_merge_function_one_given_up_world_defined_still_denies_an_admin_call(gh, work):
    command = (
        capped('if [ -f nofile ]; then :; else f() { gh pr merge "$@"; }; fi;') + "f 7 --admin"
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


def test_git_aliases_the_given_up_worlds_agree_on_still_apply(gh, work):
    command = capped('git config alias.p "push origin master";') + f'cd "{work}" && git p'
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


# round 17: a variable as the command word past the world cap, `declare -x` / `set -a`, nested `env`, `--config-env`, function merge flags, `env -S`


@pytest.mark.parametrize("word", ["$G", '"$G"', "${G}"])
@pytest.mark.parametrize("order", ["git-first", "echo-first"])
def test_a_command_word_variable_the_given_up_worlds_disagree_on_is_read_as_git(
    gh, work, word, order
):
    first, second = ("git", "echo") if order == "git-first" else ("echo", "git")
    command = (
        capped(f"if [ -f nofile ]; then G={first}; else G={second}; fi;")
        + f"{word} push origin master"
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


def test_a_command_word_variable_the_given_up_worlds_disagree_on_is_read_as_gh(gh, work):
    command = capped("if [ -f nofile ]; then G=gh; else G=echo; fi;") + "$G pr merge 5 --admin"
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


def test_a_command_word_variable_the_given_up_worlds_disagree_on_still_passes_a_feature_push(
    gh, work
):
    command = capped("if [ -f nofile ]; then G=git; else G=echo; fi;") + "$G push origin feature"
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "template",
    [
        'declare -x GIT_DIR="{g}"; git push',
        'typeset -x GIT_DIR="{g}"; git push',
        'declare -rx GIT_DIR="{g}"; git push',
        'declare -xr GIT_DIR="{g}"; git push',
        'GIT_DIR="{g}"; declare -x GIT_DIR; git push',
        'declare -x GIT_DIR; GIT_DIR="{g}"; git push',
        'declare GIT_DIR="{g}"; export GIT_DIR; git push',
        'set -a; GIT_DIR="{g}"; git push',
        'set -o allexport; GIT_DIR="{g}"; git push',
        'set -ea; GIT_DIR="{g}"; git push',
        'f() {{ local -x GIT_DIR="{g}"; git push; }}; f',
        'if [ -f nofile ]; then set -a; fi; GIT_DIR="{g}"; git push',
        'if [ -f nofile ]; then :; else set -a; fi; GIT_DIR="{g}"; git push',
        'set -o errexit -a; GIT_DIR="{g}"; git push',
    ],
)
def test_a_git_dir_made_exported_by_declare_or_set_a_points_the_push_at_that_checkout(
    gh, work, main_repo, template
):
    command = template.format(g=(main_repo / ".git").as_posix())
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "template",
    [
        'declare GIT_DIR="{g}"; git push',
        'declare -r GIT_DIR="{g}"; git push',
        'set -a; set +a; GIT_DIR="{g}"; git push',
        'set -a; set +o allexport; GIT_DIR="{g}"; git push',
        'set -e; GIT_DIR="{g}"; git push',
        'set ab; GIT_DIR="{g}"; git push',
        'set x -a; GIT_DIR="{g}"; git push',
        'set -o errexit; GIT_DIR="{g}"; git push',
        'declare +x GIT_DIR="{g}"; git push',
    ],
)
def test_a_git_dir_that_is_not_exported_does_not_move_the_push(gh, work, main_repo, template):
    command = template.format(g=(main_repo / ".git").as_posix())
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "env env -C main_repo git push",
        "env -i env -C main_repo git push",
        "env FOO=1 env -C main_repo git push",
        "env -C work env -C ../main_repo git push",
        "env -C work env -C ../main_repo env git push",
        "env env env -C main_repo git push",
        "env -u X env -C main_repo git push",
        "env -C main_repo env git push",
    ],
)
def test_a_nested_env_moves_the_directory_the_push_runs_in(gh, tmp_path, work, main_repo, command):
    assert (outcome(run_hook(gh, command, cwd=str(tmp_path))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "env -C main_repo env -C ../work git push",
        "env env -C main_repo env -C ../work git push",
    ],
)
def test_a_nested_env_whose_last_directory_is_the_feature_checkout_passes(
    gh, tmp_path, work, main_repo, command
):
    assert (outcome(run_hook(gh, command, cwd=str(tmp_path))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "X=push git --config-env=alias.p=X p origin master",
        "X=push git --config-env alias.p=X p origin master",
        "X='push origin master' git --config-env=alias.p=X p",
        "X=push; export X; git --config-env=alias.p=X p origin master",
    ],
)
def test_a_git_alias_read_from_the_environment_is_the_push_it_names(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "X=status git --config-env=alias.p=X p",
        "X=push git --config-env=alias.p=X p origin feature",
    ],
)
def test_a_git_alias_read_from_the_environment_that_is_not_a_default_branch_push_passes(
    gh, work, command
):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "X=refs/heads/feature:refs/heads/master git --config-env=remote.origin.push=X push origin feature",
        "X=refs/heads/feature:refs/heads/master git --config-env remote.origin.push=X push origin feature",
    ],
)
def test_a_remote_push_refspec_read_from_the_environment_asks_like_the_dash_c_form(
    gh, work, command
):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("ask", [])


def test_a_config_env_for_an_unrelated_key_passes(gh, work):
    assert (
        outcome(
            run_hook(gh, "X=Jarvis git --config-env=user.name=X push origin feature", cwd=str(work))
        ),
        gh.calls,
    ) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        'if [ -f nofile ]; then f() {{ echo; }}; else f() {{ gh pr merge "$@"; }}; fi; f 5 --admin',
        'if [ -f nofile ]; then f() {{ gh pr merge "$@"; }}; else f() {{ echo; }}; fi; f 5 --admin',
    ],
)
def test_a_merge_function_defined_in_one_of_two_worlds_denies_an_admin_call_in_either_order(
    gh, work, command
):
    assert (outcome(run_hook(gh, command.format(), cwd=str(work))), gh.calls) == ("deny", [])


def test_a_function_that_merges_in_no_world_does_not_deny_a_call_with_an_admin_argument(gh, work):
    command = "if [ -f nofile ]; then f() { echo; }; else f() { echo other; }; fi; f 5 --admin"
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "template",
    [
        "env -S'-C {d}' git push",
        "env -S '-C {d}' git push",
        "env --split-string='-C {d}' git push",
        "env --split-string '-C {d}' git push",
        "env -S'-i -C {d}' git push",
        "env --sp='-C {d}' git push",
        "env -S'-i' -C {d} git push",
        "env -C {d} -S'-i' git push",
        "env -S'-C' {d} git push",
        'env -S"-C {d}" git push',
    ],
)
def test_an_env_split_string_that_changes_directory_moves_the_push(gh, work, main_repo, template):
    command = template.format(d=main_repo.as_posix())
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command", ["env -S'-i' git push", "env -S'FOO=1' git push", "env -S'-u X' git push"]
)
def test_an_env_split_string_without_a_directory_leaves_the_push_where_it_is(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


def test_an_env_split_string_that_is_an_expansion_asks(gh, work):
    assert (outcome(run_hook(gh, 'env -S "$X" git push', cwd=str(work))), gh.calls) == ("ask", [])


def test_an_env_split_string_that_does_not_parse_asks(gh, work):
    assert (outcome(run_hook(gh, "env -S '-C \"x' git push", cwd=str(work))), gh.calls) == (
        "ask",
        [],
    )


def test_a_git_config_variable_assigned_under_set_a_asks(gh, work):
    assert (
        outcome(run_hook(gh, "set -a; GIT_CONFIG_COUNT=1; git push", cwd=str(work))),
        gh.calls,
    ) == ("ask", [])


def test_set_a_in_one_of_the_given_up_worlds_still_exports_the_git_dir(gh, work, main_repo):
    command = (
        capped("if [ -f nofile ]; then set -a; fi;")
        + f'GIT_DIR="{(main_repo / ".git").as_posix()}"; git push'
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize("order", ["merging-first", "merging-second"])
def test_a_merge_function_defined_in_one_of_the_given_up_worlds_denies_an_admin_call(
    gh, work, order
):
    merging, other = 'f() { gh pr merge "$@"; }', "f() { echo; }"
    first, second = (merging, other) if order == "merging-first" else (other, merging)
    command = capped(f"if [ -f nofile ]; then {first}; else {second}; fi;") + "f 5 --admin"
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


def test_a_config_env_variable_from_the_hooks_own_environment_is_read(gh, work):
    result = run_hook(
        gh,
        "git --config-env=alias.p=ALIAS_FROM_HOOK p origin master",
        cwd=str(work),
        env=gh.env(ALIAS_FROM_HOOK="push"),
    )
    assert (outcome(result), gh.calls) == ("deny", [])


def test_a_config_env_variable_that_is_not_set_anywhere_passes(gh, work):
    result = run_hook(
        gh, "git --config-env=alias.p=ALIAS_NOT_SET_ANYWHERE p origin master", cwd=str(work)
    )
    assert (outcome(result), gh.calls) == ("pass", [])


def test_set_a_in_the_second_of_the_given_up_worlds_still_exports_the_git_dir(gh, work, main_repo):
    command = (
        capped("if [ -f nofile ]; then :; else set -a; fi;")
        + f'GIT_DIR="{(main_repo / ".git").as_posix()}"; git push'
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


def test_a_function_that_merges_in_no_given_up_world_does_not_deny_a_call_with_an_admin_argument(
    gh, work
):
    command = (
        capped("if [ -f nofile ]; then f() { echo; }; else f() { echo other; }; fi;")
        + "f 5 --admin"
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


def test_exports_of_names_the_guard_does_not_watch_do_not_multiply_the_worlds(gh, work, main_repo):
    # GIT_DIR is exported in one of two worlds; five splits on unwatched names must not pass the cap and blur it into "unknown" (ask)
    command = (
        f'if [ -f nofile ]; then export GIT_DIR="{(main_repo / ".git").as_posix()}"; fi; '
        + "".join(f"if [ -f nofile ]; then export UNWATCHED{i}; fi; " for i in range(5))
        + "git push"
    )
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


# review round 18 residuals (#2119): loop fixpoint, trap, env -S


@pytest.mark.parametrize(
    "command",
    [
        "for i in 1 2; do git push; git checkout master; done",
        "while true; do git push; git checkout master; done",
        "until false; do git push; git checkout master; done",
        "for i in 1 2; do git push; if true; then git checkout master; fi; done",
        "for i in 1 2; do for j in 1 2; do git push; done; git checkout master; done",
    ],
)
def test_a_push_in_a_loop_body_sees_the_checkout_a_later_statement_of_the_body_made(
    gh, work, command
):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "for i in 1 2; do git push; git checkout master; git checkout feature; done",
        "while true; do git push; git checkout master; git checkout feature; done",
    ],
)
def test_a_loop_that_returns_to_the_feature_branch_before_the_next_push_passes(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "foreach ($i in 1, 2) { git push; git checkout master }",
        "1, 2 | ForEach-Object { git push; git checkout master }",
        "1, 2 | % { git push; git checkout master }",
        "while ($true) { git push; git checkout master }",
        "do { git push; git checkout master } while ($true)",
        "do { git push; git checkout master } until ($false)",
        "foreach ($i in 1, 2) { git push; if ($true) { git checkout master } }",
    ],
)
def test_a_push_in_a_powershell_loop_body_sees_the_checkout_a_later_statement_of_the_body_made(
    gh, work, command
):
    assert (outcome(run_hook(gh, command, "PowerShell", cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command",
    [
        "foreach ($i in 1, 2) { git push; git checkout master; git checkout feature }",
        "1, 2 | ForEach-Object { git push; git checkout master; git checkout feature }",
        "while ($true) { git push; git checkout master; git checkout feature }",
    ],
)
def test_a_powershell_loop_that_returns_to_the_feature_branch_before_the_next_push_passes(
    gh, work, command
):
    assert (outcome(run_hook(gh, command, "PowerShell", cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "trap 'git push origin master' EXIT",
        'trap "git push origin master" EXIT',
        "trap 'git push origin master' INT TERM",
        "git checkout master; trap 'git push' EXIT",
        "trap 'git push' EXIT; git checkout master",
        "trap 'gh pr merge 5 --admin' EXIT",
        "trap 'trap \"git push origin master\" INT' EXIT",
        "trap -- 'git push origin master' EXIT",
    ],
)
def test_a_trap_action_is_scanned_for_a_push_to_master_or_an_admin_merge(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


def test_a_trap_action_that_pushes_the_feature_branch_passes(gh, work):
    assert (outcome(run_hook(gh, "trap 'git push' EXIT", cwd=str(work))), gh.calls) == ("pass", [])


@pytest.mark.parametrize(
    "command",
    [
        "env -S 'git push' origin master",
        "env -S 'git push origin' master",
        "env -S'git push' origin master",
        "env --split-string='git push' origin master",
        "env -i -S 'git push' origin master",
        "env env -S 'git push' origin master",
        "env -S 'gh pr merge' 5 --admin",
    ],
)
def test_the_words_after_an_env_split_string_are_joined_to_it(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "template",
    [
        "for i in 1 2; do {body} git push; done",
        "while true; do {body} git push; done",
        "for i in 1 2; do git push; {body} done",
    ],
)
def test_a_loop_body_that_changes_state_past_the_world_cap_asks_at_its_push(gh, work, template):
    body = capped("if [ -f nofile ]; then git checkout master; fi;")
    assert (outcome(run_hook(gh, template.format(body=body), cwd=str(work))), gh.calls) == (
        "ask",
        [],
    )


@pytest.mark.parametrize(
    "command", ["for i in 1 2; do git push; cd d; done", "while true; do cd d; git push; done"]
)
def test_a_loop_body_that_never_settles_on_a_set_of_worlds_asks_at_its_push(
    gh, work, tmp_path, command
):
    # every re-run of the body starts one `d` deeper; a clone on master sits at the 8th, past the re-runs the guard makes
    deep = work.joinpath(*["d"] * 8)
    deep.mkdir(parents=True)
    git(tmp_path, "clone", str(tmp_path / "origin.git"), str(deep))
    assert git(deep, "symbolic-ref", "--short", "HEAD") == "master"
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("ask", [])


def test_a_loop_body_that_stays_inside_the_world_cap_does_not_ask(gh, work):
    body = capped("if [ -f nofile ]; then git checkout master; fi;", repeats=1)
    command = f"for i in 1 2; do {body} git push; done"
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("deny", [])


@pytest.mark.parametrize(
    "command", ["env -S 'git push' origin feature", "env -S 'git push origin' feature"]
)
def test_an_env_split_string_command_pushing_a_feature_branch_passes(gh, work, command):
    assert (outcome(run_hook(gh, command, cwd=str(work))), gh.calls) == ("pass", [])


# --- a merge through `gh api` ------------------------------------------------
# A raw merge skips gh's client-side merge-state check, as `--admin` does, so it is denied like `--admin`;
# API auto-merge waits for the requirements, like `gh pr merge --auto`, so it passes.

API_MERGES = [
    "gh api -X PUT repos/o/r/pulls/5/merge -f merge_method=squash",
    "gh api --method PUT repos/o/r/pulls/5/merge",
    "gh api --method=put /repos/o/r/pulls/5/merge",
    "gh api -XPUT repos/o/r/pulls/5/merge",
    "gh api repos/o/r/pulls/5/merge -f merge_method=squash",  # a body with no method is a POST
    "gh api repos/{owner}/{repo}/pulls/5/merge --input body.json",
    "cd x && gh api -X PUT repos/o/r/pulls/5/merge",
    "gh api -X PUT https://api.github.com/repos/o/r/pulls/5/merge",
    "gh api graphql -f query='mutation { mergePullRequest(input: {pullRequestId: \"X\"}) { clientMutationId } }'",
]
API_NOT_MERGES = [
    "gh api repos/o/r/pulls/5/merge",  # GET: is it merged?
    "gh api -X GET repos/o/r/pulls/5/merge",
    "gh api -X PUT repos/o/r/pulls/5/ccr/auto_merge -f merge_method=squash",
    "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) { clientMutationId } }'",
    "gh api -X PATCH repos/o/r/pulls/5 -f title=merge",
    "gh pr merge 5 --squash",
]


@pytest.mark.parametrize("command", API_MERGES)
def test_a_merge_through_gh_api_is_denied_without_a_lookup(gh, command):
    r = run_hook(gh, command)
    assert outcome(r) == "deny"
    assert "a merge through `gh api` is denied" in r.stderr.decode()
    assert gh.calls == []


@pytest.mark.parametrize("command", API_NOT_MERGES)
def test_api_calls_that_do_not_merge_pass(gh, command):
    assert outcome(run_hook(gh, command)) == "pass"


# --- an approving review (a PR on a human path is released by the user's approval) ---

APPROVALS = [
    "gh pr review 5 --approve",
    "gh pr review --approve=true 5 -R o/r",
    "gh -R o/r pr review 5 -a -b ok",
    "gh pr review 5 -ab ok",
    "cd x && gh pr review 5 --approve",
    "gh api repos/o/r/pulls/5/reviews -f event=APPROVE",
    "gh api -X POST repos/o/r/pulls/5/reviews --raw-field=event=APPROVE",
    "gh api repos/o/r/pulls/5/reviews/77/events -fevent=APPROVE",
    "gh api graphql -f query='mutation { addPullRequestReview(input: {event: APPROVE}) { clientMutationId } }'",
]
NOT_APPROVALS = [
    "gh pr review 5 --comment -b 'I would approve this'",
    "gh pr review 5 -r -b no",
    "gh api repos/o/r/pulls/5/reviews",
    "gh api repos/o/r/pulls/5/reviews -f event=COMMENT -f body='event: APPROVE is his'",
    "gh pr view 5 --json reviewDecision",
]


@pytest.mark.parametrize("command", APPROVALS)
def test_an_approving_review_is_denied(gh, command):
    r = run_hook(gh, command)
    assert outcome(r) == "deny"
    assert "an approving review is denied" in r.stderr.decode()


@pytest.mark.parametrize("command", NOT_APPROVALS)
def test_other_reviews_pass(gh, command):
    assert outcome(run_hook(gh, command)) == "pass"
