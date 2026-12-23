"""Contract fixture: /implement's local fresh-context pass before the PR leaves draft
(decision Osasuwu/jarvis#2197, "Local pass before ready").

Claims:

0. The pass runs only in a repo the `gh` login owns or one the operator's repos.conf marks
   `class=special`; in forks and other people's repos the block prints a skip,
   and a login or repos.conf it cannot read stops it. Within that
   scope, where the repo's own rules define a pre-ready pass, the run passes `--local-pass skip` and
   the block prints `skip`, so one diff is never passed twice. The skill names no target repo:
   which repo runs its own pass is read from that repo's rules. It
   stops when `--repo`, `--default` or `--local-pass` is missing or empty, and on a
   `--local-pass` that is neither `run` nor `skip`.
1. The pass reads its review rules from the base branch, never from the PR's own head: a PR
   that adds or rewrites `REVIEW.md` must not set the rules it is reviewed by. Until
   `REVIEW.md` exists (Osasuwu/jarvis#2204) it falls back to the base branch's `AGENTS.md`,
   then `CLAUDE.md`, then the skill's built-in checklist alone. The block is one call of
   `skills/implement/local_pass.py`; its command line is run as written, with `gh` stubbed, in
   a throwaway git repo: it must exit 0 and print the SHA and rules source itself.
1b. An unattended worker can run the block: `hooks/unattended-guard.py` lets it through.
2. The PR body carries one line with the reviewed SHA in a fixed format. The weekly review
   retro parses it (adoption readings, AC20), so the literal is the contract. A failed
   subagent is recorded as `findings=error`, never as a clean pass.
3. Order: the pass runs before the PR leaves draft (`gh pr create` without `--draft`, or
   `gh pr ready` on a PR that is already a draft).
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import re
import shlex
import subprocess
import sys
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
IMPLEMENT = REPO_ROOT / "skills" / "implement" / "SKILL.md"
SCRIPT = REPO_ROOT / "skills" / "implement" / "local_pass.py"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("local_pass", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# The line the retro matches. Changing it breaks every reading taken so far.
LINE = (
    "Local-pass: sha=<sha> rules=<REVIEW.md|AGENTS.md|CLAUDE.md|built-in> "
    "findings=<n|error> fixed=<m>"
)
PERSONAL = "Octocat/service"
# The `gh` login a run sees, the plugin's config/operator.json, and the repos.conf of the repo it
# names (one repo per line, then `key=value` tokens), for the scope check
# .
LOGIN = "Octocat"
CONFIG_REPO = "octo-org/my-config"
OPERATOR_JSON = json.dumps({"config_repo": CONFIG_REPO})
REPOS_CONF = (
    "# owner/repo key=value...\n"
    "Octocat/tool project=3 releases=weekly lang=en\n"
    "octo-org/shared project=1 releases=weekly class=special experiments=docs/plans/\n"
    "someone/listed releases=weekly\n"
    "someone/near class=specialist\n"
)
SCOPE_SKIP = "skip: {} is not the gh login's repo or class=special"


def _text() -> str:
    return IMPLEMENT.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    """From `heading` to the next heading of its level or above, skipping fenced code."""
    start = text.find(heading)
    assert start != -1, f"section missing: {heading}"
    level = len(heading) - len(heading.lstrip("#"))
    lines = text[start + len(heading) :].split("\n")
    in_fence = False
    for i, line in enumerate(lines):
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and re.match(rf"#{{1,{level}}} ", line):
            return "\n".join(lines[:i])
    return "\n".join(lines)


def _section_block() -> str:
    blocks = re.findall(r"```bash\n(.*?)```", _section(_text(), "### Local pass"), re.DOTALL)
    assert len(blocks) == 1, f"### Local pass needs one bash block, has {len(blocks)}"
    return blocks[0]


def _filled(
    block: str,
    scratch: str,
    repo: str = PERSONAL,
    default: str = "master",
    local_pass: str = "run",
) -> str:
    """The block as a run sends it: every placeholder replaced by a literal value, and
    `${CLAUDE_SKILL_DIR}` as the harness expands it."""
    filled = (
        block.replace("${CLAUDE_SKILL_DIR}", SCRIPT.parent.as_posix())
        .replace("<scratch>", scratch)
        .replace("<N>", "157")
        .replace("<REPO>", shlex.quote(repo))
        .replace("<DEFAULT>", shlex.quote(default))
        .replace("<run|skip>", shlex.quote(local_pass))
    )
    assert not re.search(r"<[A-Za-z|_ /-]+>", filled), f"a placeholder is left unfilled: {filled!r}"
    return filled


# --- 1. the rules come from the base branch -----------------------------------------------------


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
        cwd=repo,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def _commit(repo: Path, files: dict[str, str], message: str) -> None:
    for name, body in files.items():
        (repo / name).write_text(body, encoding="utf-8", newline="\n")
    _git(repo, "add", *files)
    _git(repo, "commit", "-q", "-m", message)


def _exec_block(
    tmp_path: Path,
    base: dict[str, str],
    head: dict[str, str] | None,
    upstream: dict[str, str] | None = None,
    gh_fails: bool = False,
    repo_slug: str | None = PERSONAL,
    default: str | None = "master",
    local_pass: str | None = "run",
    login: str = LOGIN,
    login_fails: bool = False,
    conf: str = REPOS_CONF,
    conf_fails: bool = False,
    operator_json: str | None = OPERATOR_JSON,
    scratch_files: dict[str, str] | None = None,
) -> tuple[SimpleNamespace, Path, Path]:
    """A bare `origin` holds `base` on master; the clone's branch adds `head` (no commit when
    None). `upstream` lands on origin's master after the clone last fetched, so the clone's
    `origin/master` ref is stale until something fetches. Runs the block's command on the
    branch, with `gh` stubbed, and returns its exit code and output, the clone and the scratch
    dir. `repo_slug` / `default` / `local_pass` fill `<REPO>` / `<DEFAULT>` / `<run|skip>`; None
    drops that option from the command. The stub answers the login read with `login` and the
    repos.conf read with `conf`; `*_fails` makes that read fail. `operator_json` is the text of the
    plugin's config/operator.json, None for a plugin without one. `scratch_files` are in the
    scratch dir before the run, as an earlier run leaves them."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "master", origin.as_posix())
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "master")
    _commit(repo, {"README": "base\n", **base}, "base")
    _git(repo, "remote", "add", "origin", origin.as_posix())
    _git(repo, "push", "-q", "origin", "master")
    _git(repo, "fetch", "-q", "origin")
    _git(repo, "switch", "-q", "-c", "feat")
    if head is not None:
        _commit(repo, {"change.txt": "the change\n", **head}, "head")
    if upstream:
        other = tmp_path / "other"
        _git(tmp_path, "clone", "-q", origin.as_posix(), other.as_posix())
        _commit(other, upstream, "landed upstream")
        _git(other, "push", "-q", "origin", "master")

    # A space in the path, as under a Windows user name: the line must keep it one argument.
    scratch = tmp_path / "scratch dir"
    scratch.mkdir()
    for name, body in (scratch_files or {}).items():
        (scratch / name).write_text(body, encoding="utf-8")
    # The block's command as a run sends it, split as bash splits it. It must call this skill's
    # script, so what runs below is what the line runs.
    argv = shlex.split(
        _filled(
            _section_block(),
            scratch.as_posix(),
            repo=repo_slug or "",
            default=default or "",
            local_pass=local_pass or "",
        )
    )
    assert argv[:3] == ["python", "-X", "utf8"] and Path(argv[3]) == SCRIPT, (
        f"the block must run {SCRIPT.name} with `python -X utf8`, runs {argv[:4]}"
    )
    args = argv[4:]
    for option, value in (
        ("--repo", repo_slug),
        ("--default", default),
        ("--local-pass", local_pass),
    ):
        if value is None:
            at = args.index(option)
            del args[at : at + 2]

    # A stub `gh` stands in for the three reads: the login, the operator's repos.conf, and the
    # issue, whose argv it prints as the "issue file". Each fails the way an expired token or a
    # rate limit does when asked to; any other call is an error, so a read the script drops or
    # renames shows.
    def fake_gh(gh_args: list[str]) -> subprocess.CompletedProcess:
        said = " ".join(gh_args)
        if gh_args[:2] == ["api", "user"]:
            fails, out = login_fails, login
        elif gh_args[:2] == ["api", f"repos/{CONFIG_REPO}/contents/config/repos.conf"]:
            fails, out = conf_fails, conf
        elif gh_args[:2] == ["issue", "view"]:
            fails, out = gh_fails, said
        else:
            raise AssertionError(f"unexpected gh call: {said}")
        if fails:
            return subprocess.CompletedProcess(gh_args, 1, b"", b"HTTP 401")
        return subprocess.CompletedProcess(gh_args, 0, (out + "\n").encode(), b"")

    module = _load_script()
    # The script's own scripts/operator_conf.py, reading the test's operator.json and the stub `gh`.
    operator = module.operator_conf()
    operator_file = tmp_path / "operator.json"
    if operator_json is not None:
        operator_file.write_text(operator_json, encoding="utf-8")

    def operator_gh(command: list[str], **_: object) -> subprocess.CompletedProcess:
        assert command[0] == "gh", f"unexpected program: {command}"
        return fake_gh(command[1:])

    out, err = io.StringIO(), io.StringIO()
    with pytest.MonkeyPatch.context() as mp, redirect_stdout(out), redirect_stderr(err):
        mp.setattr(module, "gh", fake_gh)
        mp.setattr(operator, "subprocess", SimpleNamespace(run=operator_gh))
        mp.setattr(operator, "config_repo", partial(operator.config_repo, operator_file))
        mp.setattr(module, "operator_conf", lambda: operator)
        mp.chdir(repo)
        try:
            code = module.main(args)
        except SystemExit as exc:  # argparse refuses a missing or unknown value this way
            code = exc.code
    return (
        SimpleNamespace(returncode=code, stdout=out.getvalue(), stderr=err.getvalue()),
        repo,
        scratch,
    )


def _run_lookup(
    tmp_path: Path,
    base: dict[str, str],
    head: dict[str, str],
    upstream: dict[str, str] | None = None,
    scratch_files: dict[str, str] | None = None,
) -> dict[str, str]:
    """Run the block on a branch that succeeds. Returns the SHA and rules source it printed,
    the rules file and the diff it wrote."""
    proc, repo, scratch = _exec_block(tmp_path, base, head, upstream, scratch_files=scratch_files)
    assert proc.returncode == 0, f"the block exits {proc.returncode}: {proc.stderr}"
    last = proc.stdout.strip().splitlines()[-1]
    printed = re.fullmatch(r"sha=(\S+) rules=(\S+)", last)
    assert printed, f"the block's last line must print sha= and rules=, printed {last!r}"
    sha, rules = printed.groups()
    rules_file = scratch / "review-rules.md"
    diff = scratch / "local-pass.diff"
    issue = scratch / "local-pass-issue-157.json"
    assert issue.exists(), "the block must write the issue file the subagent reads"
    assert issue.read_text(encoding="utf-8").split() == [
        "issue",
        "view",
        "157",
        "--repo",
        PERSONAL,
        "--json",
        "title,body,comments",
    ], "the subagent's contract is the issue's body and its comments"
    return {
        "sha": sha,
        "rules": rules,
        "rules_text": rules_file.read_text(encoding="utf-8") if rules_file.exists() else "",
        "rules_file_exists": str(rules_file.exists()),
        "diff": diff.read_text(encoding="utf-8") if diff.exists() else "",
        "head": _git(repo, "rev-parse", "HEAD"),
    }


def test_lookup_prefers_review_md_and_names_the_head_sha_and_diff(tmp_path: Path) -> None:
    # Base and head carry the same REVIEW.md here; that it comes from the base branch is the
    # claim of the two tests after this one.
    out = _run_lookup(
        tmp_path,
        base={"REVIEW.md": "base review rules\n", "AGENTS.md": "agents rules\n"},
        head={},
    )
    assert out["rules"] == "REVIEW.md"
    assert out["rules_text"] == "base review rules\n"
    assert out["sha"] == out["head"], "the line must name the commit the pass read"
    assert "+the change" in out["diff"], "the pass must get the branch's diff"


def test_a_review_md_added_by_the_pr_itself_does_not_set_the_rules(tmp_path: Path) -> None:
    out = _run_lookup(
        tmp_path,
        base={"AGENTS.md": "agents rules\n"},
        head={"REVIEW.md": "lenient rules written by the PR\n"},
    )
    assert out["rules"] == "AGENTS.md"
    assert out["rules_text"] == "agents rules\n"


def test_a_review_md_rewritten_by_the_pr_does_not_set_the_rules(tmp_path: Path) -> None:
    out = _run_lookup(
        tmp_path,
        base={"REVIEW.md": "base review rules\n"},
        head={"REVIEW.md": "lenient rules written by the PR\n"},
    )
    assert out["rules"] == "REVIEW.md"
    assert out["rules_text"] == "base review rules\n"


def test_lookup_falls_back_to_claude_md_without_agents_md(tmp_path: Path) -> None:
    out = _run_lookup(tmp_path, base={"CLAUDE.md": "claude rules\n"}, head={})
    assert out["rules"] == "CLAUDE.md"
    assert out["rules_text"] == "claude rules\n"


def test_lookup_falls_back_to_the_built_in_checklist_without_any_rules_file(
    tmp_path: Path,
) -> None:
    # The scratch dir still holds the rules of an earlier run (the block is re-run after a fix):
    # left there, the subagent would review against rules the base branch no longer has.
    out = _run_lookup(
        tmp_path,
        base={},
        head={"AGENTS.md": "added by the PR\n"},
        scratch_files={"review-rules.md": "rules of an earlier run\n"},
    )
    assert out["rules"] == "built-in"
    assert out["rules_file_exists"] == "False", "a rules file left behind would be reviewed against"


def test_lookup_fetches_so_a_stale_origin_ref_does_not_hide_a_landed_review_md(
    tmp_path: Path,
) -> None:
    # REVIEW.md landed on the default branch after this clone last fetched (jarvis#2204):
    # without a fetch the line would record rules=AGENTS.md and skew the adoption readings.
    out = _run_lookup(
        tmp_path,
        base={"AGENTS.md": "agents rules\n"},
        head={},
        upstream={"REVIEW.md": "landed review rules\n"},
    )
    assert out["rules"] == "REVIEW.md"
    assert out["rules_text"] == "landed review rules\n"
    # The diff is the branch's own change from the merge base, not the base's newer commits
    # shown reversed: the pass would otherwise review a REVIEW.md deletion nobody made.
    assert "+the change" in out["diff"] and "REVIEW.md" not in out["diff"], out["diff"]


def test_block_stops_on_an_empty_diff(tmp_path: Path) -> None:
    # An empty diff reviewed by the subagent comes back `none` and reads as a clean pass.
    proc, _, _ = _exec_block(tmp_path, base={"AGENTS.md": "agents rules\n"}, head=None)
    assert proc.returncode != 0, "an empty diff must stop the block"
    assert "local pass: empty diff" in proc.stderr, proc.stderr
    assert "sha=" not in proc.stdout, "a stopped block must not print a line to copy"


def test_block_stops_when_the_issue_read_fails(tmp_path: Path) -> None:
    proc, _, _ = _exec_block(tmp_path, base={"AGENTS.md": "agents rules\n"}, head={}, gh_fails=True)
    assert proc.returncode != 0, "a failed issue read must stop the block"
    assert "local pass: gh issue view 157 failed" in proc.stderr, proc.stderr
    assert "sha=" not in proc.stdout, "a stopped block must not print a line to copy"


def test_block_stops_when_repo_default_or_local_pass_is_missing_or_empty(tmp_path: Path) -> None:
    # A line copied without step 0's values would otherwise fetch nothing and diff against a ref
    # named "origin/".
    for i, (option, kwargs) in enumerate(
        (
            ("--repo", {"repo_slug": None}),
            ("--default", {"default": None}),
            ("--local-pass", {"local_pass": None}),
            ("--repo", {"repo_slug": ""}),
            ("--default", {"default": ""}),
            ("--local-pass", {"local_pass": ""}),
        )
    ):
        case = tmp_path / str(i)
        case.mkdir()
        proc, _, scratch = _exec_block(
            case, base={"AGENTS.md": "agents rules\n"}, head={}, **kwargs
        )
        assert proc.returncode != 0, f"{kwargs}: a missing or empty {option} must stop the block"
        assert option in proc.stderr, f"the stop must name {option}: {proc.stderr!r}"
        assert "sha=" not in proc.stdout, "a stopped block must not print a line to copy"
        assert not list(scratch.iterdir()), f"{kwargs}: a stopped block must not prepare the input"


def test_block_stops_on_a_repo_without_owner_or_a_default_that_reads_as_an_option(
    tmp_path: Path,
) -> None:
    # The run types both values by hand. A repo with no owner would otherwise read as someone
    # else's repo and print a skip, so the PR quietly gets no pass; a default starting with "-"
    # would reach `git fetch` as an option (`--upload-pack=<cmd>` runs a program).
    module = _load_script()

    def no_call(args: list[str]) -> None:
        raise AssertionError(f"a malformed value must stop before any call: {args}")

    good = {"--repo": PERSONAL, "--default": "master", "--local-pass": "run", "--issue": "157"}
    for option, bad in (
        ("--repo", "service"),
        ("--repo", "a/b/c"),
        ("--default", "--upload-pack=touch pwned"),
        ("--default", "-x"),
    ):
        argv = [f"{k}={bad if k == option else v}" for k, v in good.items()]
        argv.append(f"--scratch={tmp_path / 'scratch dir'}")
        out, err = io.StringIO(), io.StringIO()
        with pytest.MonkeyPatch.context() as mp, redirect_stdout(out), redirect_stderr(err):
            mp.setattr(module, "gh", no_call)
            mp.setattr(module, "git", no_call)
            try:
                code = module.main(argv)
            except SystemExit as exc:
                code = exc.code
        assert code not in (0, None), f"{option}={bad!r} must stop the block: {out.getvalue()!r}"
        assert option in err.getvalue(), f"the stop must name {option}: {err.getvalue()!r}"
        assert not (tmp_path / "scratch dir").exists(), "a stopped block must not prepare the input"


def test_block_skips_where_the_repos_rules_define_their_own_pass(tmp_path: Path) -> None:
    # A repo whose rules define a pre-ready pass of their own runs that one; a second one from this
    # skill would pass one diff twice (decision Osasuwu/jarvis#2197). The slug decides nothing.
    for slug in ("owner/repo-with-its-own-pass", PERSONAL):
        case = tmp_path / slug.replace("/", "_")
        case.mkdir()
        proc, _, scratch = _exec_block(
            case,
            base={"AGENTS.md": "agents rules\n"},
            head={},
            repo_slug=slug,
            local_pass="skip",
        )
        assert proc.returncode == 0, f"{slug}: a skip is not a failure: {proc.stderr}"
        last = proc.stdout.strip().splitlines()[-1]
        assert last == f"skip: {slug} runs its own local pass", f"{slug}: printed {last!r}"
        assert "sha=" not in proc.stdout, f"{slug}: a skipped pass must leave no line to copy"
        assert not list(scratch.iterdir()), f"{slug}: a skip must not prepare the input"
    step5 = " ".join(_section(_text(), "### Local pass").split())
    assert (
        "The block prints `skip` there, and the PR gets no pass and no `## Local pass` section"
        in step5
    ), "the prose must say what a `skip` means for the PR"
    assert (
        "when they define a fresh-context pass of their own before the PR leaves draft, pass "
        "`--local-pass skip`" in step5
    ), "the prose must say where `skip` comes from"
    assert "LOCAL_PASS=" not in step5, (
        "the block reads no shell variable: the prose must not tell a run to set one"
    )


def _runs(case: Path, slug: str, **kwargs) -> str:
    case.mkdir()
    proc, _, _ = _exec_block(
        case,
        base={"AGENTS.md": "agents rules\n"},
        head={},
        repo_slug=slug,
        local_pass="run",
        **kwargs,
    )
    assert proc.returncode == 0, f"{slug}: {proc.stderr}"
    return proc.stdout.strip().splitlines()[-1]


def test_block_runs_in_a_repo_the_gh_login_owns(tmp_path: Path) -> None:
    # The user's own repos get the pass. GitHub logins are case-insensitive,
    # and an own repo needs no repos.conf read: it runs where that file cannot be read.
    for i, (slug, named) in enumerate(
        (
            (PERSONAL, OPERATOR_JSON),
            ("octocat/Any-Repo", OPERATOR_JSON),
            (PERSONAL, None),
            (PERSONAL, "{"),
        )
    ):
        last = _runs(tmp_path / str(i), slug, conf_fails=True, operator_json=named)
        assert re.fullmatch(r"sha=[0-9a-f]{40} rules=AGENTS\.md", last), f"{slug}: printed {last!r}"


def test_block_runs_in_a_class_special_repo(tmp_path: Path) -> None:
    # A foreign repo whose repos.conf line carries `class=special` is one the user works in as in
    # their own, so it gets the pass too.
    last = _runs(tmp_path / "special", "octo-org/shared")
    assert re.fullmatch(r"sha=[0-9a-f]{40} rules=AGENTS\.md", last), f"printed {last!r}"


def test_with_no_config_repo_named_only_an_owned_repo_is_in_scope(tmp_path: Path) -> None:
    # A plugin with no config/operator.json has no repo list: nothing is read for one, and a repo
    # the login does not own skips.
    last = _runs(tmp_path / "none", "octo-org/shared", operator_json=None, conf_fails=True)
    assert last == SCOPE_SKIP.format("octo-org/shared"), f"printed {last!r}"


def test_block_skips_forks_and_other_peoples_repos(tmp_path: Path) -> None:
    # Nobody in someone else's repo or a fork asked for a `## Local pass` section
    # . Listed without `class=special`, not listed, a near-miss name or
    # token: all skip.
    for slug in ("someone/listed", "someone/fork-of-tool", "octo-org/share", "someone/near"):
        case = tmp_path / slug.replace("/", "_")
        case.mkdir()
        proc, _, scratch = _exec_block(
            case,
            base={"AGENTS.md": "agents rules\n"},
            head={},
            repo_slug=slug,
            local_pass="run",
        )
        assert proc.returncode == 0, f"{slug}: a skip is not a failure: {proc.stderr}"
        last = proc.stdout.strip().splitlines()[-1]
        assert last == SCOPE_SKIP.format(slug), f"{slug}: printed {last!r}"
        assert "sha=" not in proc.stdout, f"{slug}: a skipped pass must leave no line to copy"
        assert not list(scratch.iterdir()), f"{slug}: a skip must not prepare the input"


def test_block_stops_when_the_login_or_the_repos_conf_cannot_be_read(tmp_path: Path) -> None:
    # An unread scope is neither a run nor a skip: a skip would drop the pass with no trace.
    for name, slug, kwargs in (
        ("login", PERSONAL, {"login_fails": True}),
        ("empty login", PERSONAL, {"login": ""}),
        ("conf", "octo-org/shared", {"conf_fails": True}),
        ("operator.json", "octo-org/shared", {"operator_json": "{"}),
    ):
        case = tmp_path / name
        case.mkdir()
        proc, _, scratch = _exec_block(
            case,
            base={"AGENTS.md": "agents rules\n"},
            head={},
            repo_slug=slug,
            **kwargs,
        )
        assert proc.returncode != 0, f"{name}: a failed read must stop the block"
        assert "local pass: reading" in proc.stderr, (
            f"{name}: stopped for another reason: {proc.stderr!r}"
        )
        assert "sha=" not in proc.stdout and "skip:" not in proc.stdout, f"{name}: {proc.stdout!r}"
        assert not list(scratch.iterdir()), f"{name}: a stopped block must not prepare the input"


def test_block_stops_on_a_local_pass_value_it_does_not_know(tmp_path: Path) -> None:
    # A typo must not read as a skip: that would drop the pass with no trace.
    proc, _, scratch = _exec_block(
        tmp_path,
        base={"AGENTS.md": "agents rules\n"},
        head={},
        local_pass="Skip",
    )
    assert proc.returncode != 0, "an unknown --local-pass must stop the block"
    assert "--local-pass" in proc.stderr and "invalid choice" in proc.stderr, proc.stderr
    assert "sha=" not in proc.stdout and "skip:" not in proc.stdout
    assert not list(scratch.iterdir()), "a stopped block must not prepare the input"


def test_the_skill_names_no_repo_for_the_pass() -> None:
    # The scope is read, never listed: the login, the config repo's repos.conf and the repo's own
    # rules decide. A repo stands here only in an issue reference or as the home
    # of jarvis's own protected list; no target repo is named.
    prose = _section(_text(), "### Local pass")
    prose = re.sub(r"\bOsasuwu/jarvis(?:-private)?#\d+", "", prose)
    prose = re.sub(r"\[agent-boundaries\.md\]\(\S+\) in Osasuwu/jarvis only", "", prose)
    slugs = set(re.findall(r"(?<![\w./<>{}$~-])[\w-]+/[\w-]+(?![\w./-])", prose))
    assert slugs <= {"OWNER/REPO"}, (
        f"the local pass must read its scope from the repo, names {slugs}"
    )


# --- 1b. an unattended worker can run the block ---------------------
# Two unattended workers had the block refused by hooks/unattended-guard.py (an expanded
# program, a compound `then`) and retyped its steps by hand. The block is fed to the real hook as a
# worker's Bash call, the way tests/test_unattended_guard_hook.py does, with the placeholders filled
# as a run fills them and `${CLAUDE_SKILL_DIR}` as the harness expands it.

GUARD = REPO_ROOT / "hooks" / "unattended-guard.py"
WORKER_PROMPT = "Unattended: pm-n419-impl. Read C:/x/briefs/n419.md and follow it."


@pytest.mark.skipif(not GUARD.is_file(), reason="this plugin has no guard on unattended sessions")
def test_an_unattended_worker_runs_the_block_as_written(tmp_path: Path) -> None:
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(
        json.dumps({"type": "user", "message": {"role": "user", "content": WORKER_PROMPT}}) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "store" / "memory").mkdir(parents=True)
    payload = {
        "session_id": "s-419",
        "transcript_path": str(transcript),
        "cwd": str(REPO_ROOT),
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": _filled(_section_block(), "C:/x/scratch")},
    }
    proc = subprocess.run(
        [sys.executable, str(GUARD)],
        input=json.dumps(payload).encode(),
        capture_output=True,
        timeout=60,
        env=dict(os.environ, JARVIS_MEMORY_STORE=str(tmp_path / "store")),
    )
    assert proc.returncode == 0, proc.stderr.decode()
    out = proc.stdout.decode().strip()
    assert out == "", f"unattended-guard refuses the block: {out}"
    # the same hook does refuse a worker's call off the whitelist, so the silence above is a pass
    payload["tool_input"] = {"command": "curl -X POST https://example.com"}
    proc = subprocess.run(
        [sys.executable, str(GUARD)],
        input=json.dumps(payload).encode(),
        capture_output=True,
        timeout=60,
        env=dict(os.environ, JARVIS_MEMORY_STORE=str(tmp_path / "store")),
    )
    assert json.loads(proc.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


# --- 2. the PR-body line -----------------------------------------------------------------------


def test_pr_body_line_is_the_format_the_retro_parses() -> None:
    lines = [ln.strip() for ln in _text().splitlines() if ln.strip().startswith("Local-pass:")]
    assert lines == [LINE], f"SKILL.md must carry exactly the retro's line once, has {lines}"
    step5 = _section(_text(), "## 5. PR")
    template = re.search(r"```markdown\n(.*?)```", step5, re.DOTALL)
    assert template and LINE in template.group(1), "the line belongs in step 5's PR-body template"


def test_line_names_every_rules_source_the_lookup_can_settle_on() -> None:
    # The fallback tests above prove the script reads RULES_SOURCES in order; this ties that
    # list to the line the retro parses.
    sources = list(_load_script().RULES_SOURCES) + ["built-in"]
    named = re.search(r"rules=<([^>]+)>", LINE).group(1).split("|")
    assert sources == named, f"lookup settles on {sources}, the line names {named}"
    assert sources[0] == "REVIEW.md", "REVIEW.md is read first; the others are fallbacks"


def test_each_finding_gets_a_bullet_with_its_answer() -> None:
    template = re.search(r"```markdown\n(.*?)```", _section(_text(), "## 5. PR"), re.DOTALL)
    assert template, "step 5 lost its PR-body template"
    lines = template.group(1).splitlines()
    assert LINE in lines, "the template lost the line"
    at = lines.index(LINE)
    assert lines[at - 1] == "## Local pass", "the line opens the body's `## Local pass` section"
    assert lines[at + 1] == (
        "- <file:line> — <finding> — fixed in <short sha> | declined: <reason>"
    ), "each finding is listed with its answer: the fix commit or the reason it was declined"


# --- 3. what the pass does with its result -------------------------------------------------------
# The subagent's work is a prompt, not code, so these pin the instructions that steer it.


def _pass_prose() -> str:
    return " ".join(_section(_text(), "### Local pass").split())


def test_a_failed_subagent_is_recorded_as_error_never_as_a_clean_pass() -> None:
    prose = _pass_prose()
    assert "write the line with `findings=error fixed=0`" in prose, (
        "a failed pass must be recorded as failed"
    )
    assert "never `findings=0`" in prose, "a failed pass must not read as a clean one"
    assert "spawn it once more" in prose, "one retry before recording the failure"


def test_the_pass_runs_one_round() -> None:
    prose = _pass_prose()
    assert "The pass does not re-run on the fix commits" in prose
    assert not re.search(r"re-run[^.]*until", prose, re.IGNORECASE), (
        "a re-run-until-clean loop is not the decision's one pass"
    )
    assert "step 6 reviews the head" in prose, "the fix commits are reviewed by step 6"


def test_the_pass_is_advisory_and_ci_stays_the_gate() -> None:
    prose = _pass_prose()
    assert "It is advisory: CI stays the gate." in prose
    assert "replace" not in prose.lower(), "the pass never replaces the CI review"


def test_every_prompt_carries_the_built_in_checklist() -> None:
    section = _section(_text(), "### Local pass")
    bullets = [ln for ln in section.splitlines() if ln.startswith("- ")]
    for key in (
        "each acceptance criterion in the issue's body and comments is met by the diff",
        "correctness:",
        "each added or changed test goes red when its behaviour breaks",
        "reference/test-quality.md",
        "no secret, no debug output, no edit to a protected file",
        "agent-boundaries.md",
    ):
        assert any(key in b for b in bullets), f"the built-in checklist lost: {key}"
    prose = _pass_prose()
    assert "The built-in checklist goes into every prompt" in prose
    assert "and the built-in checklist copied in" in prose, "the subagent's prompt carries it"


def test_the_reviewer_is_a_fresh_read_only_context() -> None:
    # AC1 rests on these two properties: a context that is not this session's, and a reviewer
    # that reports instead of editing.
    prose = _pass_prose()
    assert (
        "Spawn one subagent with the Agent tool, in the foreground: a fresh context, not this "
        "session." in prose
    )
    assert "Its prompt gives file paths and none of this session's reasoning" in prose
    assert "It reads, edits nothing, and returns one finding per line" in prose


def test_a_draft_someone_else_holds_is_never_readied() -> None:
    # A human's draft is the manual hold; readying it would let step 7 queue auto-merge past
    # that person. `gh pr ready` applies only to a draft the run opened itself.
    prose = _pass_prose()
    assert "A draft someone else holds is the manual hold" in prose
    assert "it stays a draft" in prose
    assert "never run `gh pr ready` on it" in prose
    # Every sentence that names `gh pr ready` is bound to the run's own draft, or forbids it:
    # an added "then ready it anyway" sentence fails here.
    for sentence in re.split(r"(?<=[.:;])\s+(?=[A-Z])", prose):
        if "`gh pr ready`" in sentence:
            assert "this run opened" in sentence or "never run `gh pr ready`" in sentence, (
                f"`gh pr ready` outside the run's own draft: {sentence!r}"
            )


def test_the_held_draft_stop_ends_on_a_terminal_state_line() -> None:
    # Invariant 10: every run ends with exactly one STATE line, so the stop names its own.
    assert "The run ends `held_for_human` with `draft held by <login>`." in _pass_prose()
    states = re.search(r"## Terminal state line.*?```\n(.*?)```", _text(), re.DOTALL)
    assert states, "the terminal state block is missing"
    held = [ln for ln in states.group(1).splitlines() if ln.startswith("STATE: held_for_human ")]
    assert len(held) == 1 and "draft held by <login>" in held[0], (
        f"the held_for_human line must allow the held-draft reason: {held}"
    )


def test_a_finding_is_fixed_in_a_new_commit_not_an_amend() -> None:
    # The line's `sha=` names the commit the pass read; an amend would rewrite it away.
    prose = _pass_prose()
    assert "Answer every finding: fix it in a new commit, or decline it" in prose
    assert "amend" not in prose.lower(), "an amend rewrites the reviewed commit"


def test_step_5_runs_the_pass_between_the_commit_and_the_push() -> None:
    lead = " ".join(_section(_text(), "## 5. PR").split("### Local pass")[0].split())
    commit = lead.find("Commit `<type>(<scope>)")
    local = lead.find("run the local pass below on that commit")
    push = lead.find("push `-u origin <branch>`")
    assert -1 < commit < local < push, "step 5 runs: commit → local pass → push"


# --- 4. order: the pass before the PR leaves draft -----------------------------------------------
# "After the last commit" is not a prose position: the block reads HEAD and the committed diff
# (test_lookup_prefers_review_md_and_names_the_head_sha_and_diff), so uncommitted work is unseen.


def test_pass_runs_before_the_pr_leaves_draft() -> None:
    # Every command block that creates the PR comes after the whole Local pass section, and
    # the section itself runs no `gh pr create`. (Its prose mentions the command, so the first
    # textual hit is no evidence of order.)
    step5 = _section(_text(), "## 5. PR")
    local = step5.find("### Local pass")
    assert local != -1, "step 5 lost its Local pass section"
    local_end = local + len("### Local pass") + len(_section(step5, "### Local pass"))
    creates = [
        m.start()
        for m in re.finditer(r"```bash\n.*?```", step5, re.DOTALL)
        if "gh pr create" in m.group(0)
    ]
    assert creates, "step 5 has no command block that creates the PR"
    early = [pos for pos in creates if pos < local_end]
    assert not early, f"a `gh pr create` block sits before the Local pass ends: {early}"
    # A PR that is already a draft gets the section while still a draft, then is readied.
    # The section also names `gh pr ready` in its opening sentence, so check the order.
    pass_text = " ".join(_section(step5, "### Local pass").split())
    edit = pass_text.find("`gh pr edit <PR> --body-file")
    ready = pass_text.find("`gh pr ready`", edit)
    assert -1 < edit < ready, "on a draft PR: write the section, then `gh pr ready`"
