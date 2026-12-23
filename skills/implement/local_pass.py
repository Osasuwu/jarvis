"""Prepare the inputs of `/implement`'s local pass (SKILL.md step 5, *Local pass*).

One call with literal arguments, so an unattended run can make it: a guard on such a run
(`hooks/unattended-guard.py`, where the plugin has it) judges every program a block names, and one
plain command is the least it can misread:

    python -X utf8 local_pass.py --repo OWNER/REPO --default BRANCH --local-pass run|skip --issue N --scratch DIR

1. `--local-pass skip` (the repo's rules define a pass of their own) prints
   `skip: <repo> runs its own local pass` and exits 0.
2. Scope: a repo the `gh` login owns runs the pass; any other runs it
   only when its line in `config/repos.conf` of the config repo carries `class=special`, else
   `skip: <repo> is not the gh login's repo or class=special`, exit 0. The config repo is the one
   the plugin's `scripts/operator_conf.py` names; with none named no other
   repo is in scope. A login, operator.json or repos.conf that cannot be read exits 1: an unread
   scope is neither a run nor a skip.
3. Fetches `origin/<default>`, writes `local-pass.diff` (`git diff origin/<default>...HEAD`), stops
   on an empty diff, writes `local-pass-issue-<N>.json` (the issue's title, body and comments).
4. Writes `review-rules.md` from the first of REVIEW.md, AGENTS.md, CLAUDE.md on the freshly fetched
   `origin/<default>` (never the branch: a PR does not set its own rules); none → no file, rules
   `built-in`.
5. Last line: `sha=<HEAD> rules=<REVIEW.md|AGENTS.md|CLAUDE.md|built-in>`.

Any failed read exits non-zero with stderr naming it and prints no `sha=` line, since a review of
empty input records a clean pass. Stdlib only.
"""

from __future__ import annotations

import argparse
import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType

RULES_SOURCES = ("REVIEW.md", "AGENTS.md", "CLAUDE.md")
OPERATOR_CONF = Path(__file__).resolve().parents[2] / "scripts" / "operator_conf.py"


class Stop(Exception):
    """The block cannot go on; the message says why."""


def gh(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], capture_output=True)


def git(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True)


def _out(proc: subprocess.CompletedProcess, what: str) -> bytes:
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip() if proc.stderr else ""
        raise Stop(f"{what} failed (exit {proc.returncode}): {err}")
    return proc.stdout


def operator_conf() -> ModuleType:
    """The plugin's `scripts/operator_conf.py`, loaded by path: the working directory is another repo."""
    spec = importlib.util.spec_from_file_location("operator_conf", OPERATOR_CONF)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def repos_conf() -> str:
    """The config repo's repos.conf; empty when no config repo is named."""
    conf = operator_conf()
    try:
        named = conf.config_repo()
        return "" if named is None else conf.repos_conf(named)
    except (conf.ConfError, UnicodeDecodeError) as exc:
        raise Stop(f"reading the config repo's repos.conf failed: {exc}") from exc


def in_scope(repo: str) -> bool:
    """Whether the pass runs in `repo`: the login owns it, or repos.conf marks it `class=special`."""
    login = (
        _out(gh(["api", "user", "--jq", ".login"]), "reading the gh login").decode("utf-8").strip()
    )
    if not login:
        raise Stop("reading the gh login gave nothing")
    if repo.split("/", 1)[0].lower() == login.lower():
        return True
    for line in repos_conf().splitlines():
        words = line.strip().split()
        if words and words[0].lower() == repo.lower() and "class=special" in words[1:]:
            return True
    return False


def prepare(repo: str, default: str, local_pass: str, issue: str, scratch: Path) -> str:
    """The skip line, or the `sha=… rules=…` line once the inputs are written."""
    if local_pass == "skip":
        return f"skip: {repo} runs its own local pass"
    if not in_scope(repo):
        return f"skip: {repo} is not the gh login's repo or class=special"
    scratch.mkdir(parents=True, exist_ok=True)
    _out(git(["fetch", "-q", "origin", "--", default]), f"git fetch origin {default}")
    sha = _out(git(["rev-parse", "HEAD"]), "git rev-parse HEAD").decode("utf-8").strip()
    diff = _out(git(["diff", f"origin/{default}...HEAD"]), f"git diff origin/{default}...HEAD")
    if not diff.strip():
        raise Stop(f"empty diff against origin/{default}")
    (scratch / "local-pass.diff").write_bytes(diff)
    body = _out(
        gh(["issue", "view", issue, "--repo", repo, "--json", "title,body,comments"]),
        f"gh issue view {issue}",
    )
    (scratch / f"local-pass-issue-{issue}.json").write_bytes(body)
    rules_file = scratch / "review-rules.md"
    for source in RULES_SOURCES:
        shown = git(["show", f"origin/{default}:{source}"])
        if shown.returncode == 0:
            rules_file.write_bytes(shown.stdout)
            return f"sha={sha} rules={source}"
    rules_file.unlink(missing_ok=True)
    return f"sha={sha} rules=built-in"


def _nonempty(value: str) -> str:
    if not value.strip():
        raise argparse.ArgumentTypeError("must not be empty")
    return value


def _repo(value: str) -> str:
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", value):
        raise argparse.ArgumentTypeError(f"must be OWNER/REPO, is {value!r}")
    return value


def _branch(value: str) -> str:
    _nonempty(value)
    if value.startswith("-"):
        raise argparse.ArgumentTypeError(f"must be a branch name, not an option: {value!r}")
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--repo",
        required=True,
        type=_repo,
        help="OWNER/REPO, as `gh repo view --json nameWithOwner` gives it",
    )
    parser.add_argument(
        "--default",
        required=True,
        type=_branch,
        help="the default branch, as `gh repo view --json defaultBranchRef` gives it",
    )
    parser.add_argument(
        "--local-pass",
        required=True,
        choices=("run", "skip"),
        help="skip when the repo's own rules define a pass before the PR leaves draft",
    )
    parser.add_argument("--issue", required=True, type=_nonempty, help="the issue number")
    parser.add_argument("--scratch", required=True, type=Path, help="the run's scratch directory")
    args = parser.parse_args(argv)
    try:
        print(prepare(args.repo, args.default, args.local_pass, args.issue, args.scratch))
    except (Stop, OSError) as exc:
        print(f"local pass: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
