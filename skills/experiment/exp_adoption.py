"""The adoption count: how many closed experiment issues link a judged record, over every listed repo.

The share of closed `experiment` issues that link a record with a non-timeout verdict says whether
the experiment layer is used or bypassed. One GitHub search under one owner or
without the scope for a private repo leaves repos out of the share silently, so this script reads an
explicit list (`adoption.toml` beside it, or `--config FILE`), asks each repo in turn, prints the
configured list and names every repo it could not read.

The list is yours, so a fresh install has none: copy `adoption.toml.example` to `adoption.toml` and
name your repos. Without the file nothing is counted, and the script says so and exits 2.

    python exp_adoption.py [--config FILE]

Per repo: `gh api repos/<o>/<r>` (a failure makes the repo `unreadable`), its `experiment` label
(a 404 makes it `no-label`, counted with 0 issues), its closed issues with that label, page by page
(pull requests dropped), and per issue its body, comments and the bodies of the PRs that closed it.
An issue closed with any `state_reason` but "completed" (not planned, duplicate, any other, or none
given) is apart: printed with its reason and counted beside the share, never read further. An issue
is judged when a run id named there (exp_closure.RUN_ID) has a record, read from the repo's default
branch at `<runs_dir>/<id>/record.json`, whose closure state is "verdict" (a timeout is not a
verdict, D1). A named record that is not on the default branch (a 404: a repo that keeps its
records out of git) or whose record.json parses to something other than a JSON object is not read.
Not judged, an issue is `unverifiable` when a closing PR could not be read (any gh failure on it,
with the reason) or when no named record was read; `unjudged` when at least one named record was
read, or it names no run. Unverifiable issues stay out of the share and are counted beside it. Any
other gh failure (the repo, its issue listing, an issue, a record read other than a 404) or an
answer of an unexpected JSON shape there makes the whole repo `unreadable`, so a failed read never
shrinks the share silently.

The first line (`repos configured:`) lists every repo in the list; each repo's own line says whether
it was counted, has no label (counted, 0 issues) or was unreadable, and the last line's "K repos
counted" counts the first two.

Exit 0 when every repo was read; 1 when any repo is unreadable (the share is a partial count, not
the share); 2 on a config error or when gh is not on PATH.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

from exp_closure import EXPERIMENT_LABEL, GH_TIMEOUT, RUN_ID, one_line, state

CONFIG = Path(__file__).resolve().parent / "adoption.toml"
REPO_NAME = re.compile(r"^[\w.-]+/[\w.-]+$")
NOT_FOUND = "HTTP 404"
ISSUE_FIELDS = "body,comments,closedByPullRequestsReferences"
PER_PAGE = 100
MAX_PAGES = 100  # 10 000 closed experiment issues in one repo; past that the read fails rather than stop short


class ConfigError(Exception):
    pass


class GhFailed(Exception):
    def __init__(self, what: str, stderr: str):
        self.not_found = NOT_FOUND in stderr
        super().__init__(
            f"{what}: {NOT_FOUND}" if self.not_found else f"{what}: {one_line(stderr)[:200]}"
        )


@dataclass(frozen=True)
class Repo:
    name: str
    runs_dir: str


@dataclass
class Count:
    repo: Repo
    status: str = "counted"
    closed: int = 0
    judged: int = 0
    unverifiable: int = 0
    not_completed: int = 0
    notes: list[str] = field(default_factory=list)  # the lines printed under the repo's line

    @property
    def unjudged(self) -> int:
        return self.closed - self.judged - self.unverifiable - self.not_completed


def load_config(path: Path) -> list[Repo]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(
            f"no repo list at {path}, so nothing was counted: copy {CONFIG.name}.example to it and name your repos"
        ) from None
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc
    entries = data.get("repo")
    if not isinstance(entries, list) or not entries:
        raise ConfigError(f"{path}: no [[repo]] entries")
    repos = []
    for number, entry in enumerate(entries, 1):
        if not isinstance(entry, dict):
            raise ConfigError(f"{path}: repo entry {number} is not a table")
        name, runs_dir = entry.get("name"), entry.get("runs_dir")
        if not isinstance(name, str) or not REPO_NAME.match(name):
            raise ConfigError(f"{path}: repo entry {number}: name must be owner/repo, got {name!r}")
        if not isinstance(runs_dir, str) or not runs_dir.strip("/"):
            raise ConfigError(f"{path}: repo entry {number} ({name}): runs_dir is missing")
        repos.append(Repo(name, runs_dir.strip("/")))
    names = [repo.name.lower() for repo in repos]
    if len(set(names)) != len(names):
        raise ConfigError(f"{path}: a repo is listed twice")
    return repos


def gh_text(gh: list[str], args: list[str]) -> str:
    what = "gh " + " ".join(args[:3])
    try:
        done = subprocess.run(
            [*gh, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=GH_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GhFailed(what, str(exc)) from exc
    if done.returncode != 0:
        raise GhFailed(what, done.stderr or f"exited {done.returncode}")
    return done.stdout


def gh_json(gh: list[str], args: list[str]):
    text = gh_text(gh, args)
    try:
        return json.loads(text)
    except ValueError:
        raise GhFailed("gh " + " ".join(args[:3]), f"printed no JSON: {text[:80]}") from None


def gh_object(gh: list[str], args: list[str]) -> dict:
    """A gh answer that must be one JSON object; any other JSON value is a failed read."""
    value = gh_json(gh, args)
    if not isinstance(value, dict):
        raise GhFailed(
            "gh " + " ".join(args[:3]), f"printed a JSON {type(value).__name__}, not an object"
        )
    return value


def gh_pages(gh: list[str], endpoint: str) -> list:
    """Every item of a paged list, asked for page by page (`&page=N`) until a page comes back short.

    Not `gh api --paginate`, which can stop after page one."""
    items: list = []
    for number in range(1, MAX_PAGES + 1):
        args = ["api", f"{endpoint}&per_page={PER_PAGE}&page={number}"]
        page = gh_json(gh, args)
        if not isinstance(page, list):
            raise GhFailed(
                "gh " + " ".join(args[:3]), f"printed a JSON {type(page).__name__}, not a page"
            )
        items.extend(page)
        if len(page) < PER_PAGE:
            return items
    raise GhFailed(f"gh api {endpoint}", f"more than {MAX_PAGES} pages of {PER_PAGE}")


def texts_of(gh: list[str], repo: Repo, number: int) -> tuple[list[str], list[str]]:
    """The issue's body, its comments and the bodies of the PRs that closed it, and a note for each
    closing PR gh could not read (the issue cannot be judged without it; the repo is still read)."""
    issue = gh_object(
        gh, ["issue", "view", str(number), "--repo", repo.name, "--json", ISSUE_FIELDS]
    )
    texts = [str(issue.get("body") or "")]
    texts += [
        str(comment.get("body") or "")
        for comment in issue.get("comments") or []
        if isinstance(comment, dict)
    ]
    unread = []
    for ref in issue.get("closedByPullRequestsReferences") or []:
        if not isinstance(ref, dict) or ref.get("number") is None:
            continue
        repository = ref.get("repository") or {}
        owner, name = (repository.get("owner") or {}).get("login"), repository.get("name")
        pr_repo = f"{owner}/{name}" if owner and name else repo.name
        try:
            pr = gh_object(
                gh, ["pr", "view", str(ref["number"]), "--repo", pr_repo, "--json", "body"]
            )
        except GhFailed as exc:
            unread.append(f"closing PR {pr_repo}#{ref['number']} could not be read ({exc})")
            continue
        texts.append(str(pr.get("body") or ""))
    return texts, unread


def judge(
    gh: list[str], repo: Repo, branch: str, run_ids: list[str], unread_prs: list[str]
) -> tuple[str, str]:
    """("judged" | "unjudged" | "unverifiable", why) for an issue naming these runs.

    Judged when a record read has a verdict. Otherwise unverifiable when a closing PR was not read
    (it may name a judged run); unjudged when at least one named record was read, or none is named;
    unverifiable when every named record is missing from the branch or is not a JSON object."""
    notes, read = list(unread_prs), False
    for run_id in run_ids:
        path = f"{repo.runs_dir}/{run_id}/record.json"
        endpoint = f"repos/{repo.name}/contents/{quote(path)}?ref={quote(branch, safe='')}"
        try:
            record = gh_json(gh, ["api", endpoint, "-H", "Accept: application/vnd.github.raw+json"])
        except GhFailed as exc:
            if not exc.not_found:
                raise  # gh could not answer: the repo's count is partial, not one issue fewer in the share
            notes.append(f"run {run_id}: no record at {path} on {branch} ({NOT_FOUND})")
            continue
        if not isinstance(record, dict):
            notes.append(f"run {run_id}: the record at {path} on {branch} is not a JSON object")
            continue
        read = True
        closure = state(record)
        if closure == "verdict":
            return "judged", ""
        if closure == "timeout":
            notes.append(f"run {run_id} has a timeout only (a status, not a verdict)")
        else:
            notes.append(f"run {run_id} has no verdict")
    if not run_ids:
        notes.append("no run id named in the issue, its comments or its closing PRs")
    if unread_prs or (run_ids and not read):
        return "unverifiable", "; ".join(notes)
    return "unjudged", "; ".join(notes)


def count_repo(gh: list[str], repo: Repo) -> Count:
    count = Count(repo)
    try:
        meta = gh_object(gh, ["api", f"repos/{repo.name}"])
        branch = str(meta.get("default_branch") or "")
        if not branch:
            raise GhFailed(f"gh api repos/{repo.name}", "no default_branch in the answer")
        try:
            gh_json(gh, ["api", f"repos/{repo.name}/labels/{EXPERIMENT_LABEL}"])
        except GhFailed as exc:
            if not exc.not_found:
                raise
            count.status = "no-label"
            return count
        items = gh_pages(gh, f"repos/{repo.name}/issues?labels={EXPERIMENT_LABEL}&state=closed")
        issues = sorted(
            (item for item in items if isinstance(item, dict) and "pull_request" not in item),
            key=lambda item: int(item["number"]),
        )
        for issue in issues:
            number = int(issue["number"])
            count.closed += 1
            reason = issue.get("state_reason")
            if (
                reason != "completed"
            ):  # not_planned, duplicate, any other, or none given: out of the share
                count.not_completed += 1
                how = f"closed as {reason}" if reason else "closed with no state_reason"
                count.notes.append(f"  {repo.name}#{number}: {how}")
                continue
            texts, unread_prs = texts_of(gh, repo, number)
            run_ids = list(dict.fromkeys(RUN_ID.findall("\n".join(texts))))
            outcome, why = judge(gh, repo, branch, run_ids, unread_prs)
            if outcome == "judged":
                count.judged += 1
                continue
            if outcome == "unverifiable":
                count.unverifiable += 1
            count.notes.append(f"  {repo.name}#{number}: {outcome}: {why}")
    except (GhFailed, AttributeError, KeyError, TypeError, ValueError) as exc:
        # a field of the wrong JSON type deep in an answer (a string where an object belongs) lands here:
        # the repo is unreadable and the others are still counted
        reason = (
            str(exc)
            if isinstance(exc, GhFailed)
            else f"unexpected answer from gh ({type(exc).__name__}: {exc})"
        )
        if (
            isinstance(exc, GhFailed)
            and exc.not_found
            and str(exc).startswith(f"gh api repos/{repo.name}:")
        ):
            reason += " (missing, or no access with this gh login)"
        return Count(repo, status="unreadable", notes=[f"  {repo.name}: {reason}"])
    return count


def report(counts: list[Count]) -> list[str]:
    lines = ["exp adoption: repos configured: " + ", ".join(count.repo.name for count in counts)]
    for count in counts:
        lines.append(
            f"{count.repo.name}: {count.status} closed={count.closed} judged={count.judged}"
            f" unverifiable={count.unverifiable} not_completed={count.not_completed}"
        )
        lines += count.notes
    read = [count for count in counts if count.status != "unreadable"]
    judged = sum(count.judged for count in read)
    share_of = sum(count.judged + count.unjudged for count in read)
    lines.append(
        f"exp adoption: {judged}/{share_of} closed experiment issues link a judged record"
        f" ({sum(c.unverifiable for c in read)} unverifiable, {sum(c.not_completed for c in read)} not completed,"
        f" {len(read)} repos counted, {len(counts) - len(read)} unreadable)"
    )
    return lines


def main(argv: list[str] | None = None, gh: list[str] | None = None) -> int:
    """`gh` is the command that stands for gh, for a caller that runs a stand-in through its own
    interpreter (a `.cmd` launcher on Windows would split an endpoint's query string at `&`);
    left out, it is the `gh` on PATH."""
    parser = argparse.ArgumentParser(prog="exp_adoption.py", description=__doc__.split("\n", 1)[0])
    parser.add_argument(
        "--config",
        type=Path,
        default=CONFIG,
        help="the repo list (default: adoption.toml beside this script)",
    )
    args = parser.parse_args(argv)
    try:
        repos = load_config(args.config)
    except ConfigError as exc:
        print(f"exp adoption: config error: {exc}", file=sys.stderr)
        return 2
    if gh is None:
        found = shutil.which("gh")
        if found is None:
            print("exp adoption: gh is not on PATH", file=sys.stderr)
            return 2
        gh = [found]
    counts = [count_repo(gh, repo) for repo in repos]
    print("\n".join(report(counts)))
    return 1 if any(count.status == "unreadable" for count in counts) else 0


if __name__ == "__main__":
    sys.exit(main())
