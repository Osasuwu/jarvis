"""Contract fixture: /implement's breaker step. The rules are the target
repo's `docs/plans/breaker-rules.md`; B1–B11 are the clauses of the decision that file cites.

Claims:

1. The gate block decides whether breakers run and how many, and it is executed as written in a
   throwaway git repo:
   - the step runs only where the default branch carries `docs/plans/breaker-rules.md`, read
     from a freshly fetched `origin/<default>`, never from the branch (a PR cannot switch the
     step on or off for itself), and never from a tag or local branch of the same short name;
   - the count follows the run's risk tier (B3): HIGH/CRITICAL 2, MEDIUM 1, LOW 0; a diff on
     the danger paths gets at least 2, refactor or not (B3, B7). The danger paths are `$DANGER_RE`,
     which the run reads from the rules file's danger row, every path it names and no other: the
     block names no repo's paths, so the tests set it to an invented repo's row (`payments/`,
     `access/`, `migrations/`, `ledger.py`) unless a test says otherwise;
   - above 600 changed lines (lock files, snapshots and generated code excluded, as marked by
     `origin/<default>`'s attributes, not the PR's) the second round runs always, otherwise
     only after a fix; at LOW, with no round otherwise, the size rule's extra round is the one
     breaker (B4, rules §1);
   - it stops on an unset or unknown tier, a dirty tree, an empty diff, a failed fetch, a
     failed write or a failed line count: only a rules file absent from `origin/<default>` is
     a skip.
2. The PR-body section is the format `breaker-rules.md` gives it (B5): a retro parses it by
   regex (B10), so its literals are the contract. A placement block puts
   it before the first `## Testing` outside a code fence, else at the end of the body, before
   a closing line (`Closes`, `Fixes`, `Resolves`).
3. Order: the step runs after the local pass and before the first push, so CI and step 6's
   review read the breaker fixes and the PR leaves draft only after them.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL = REPO_ROOT / "skills" / "implement" / "SKILL.md"
BREAKERS = REPO_ROOT / "skills" / "implement" / "BREAKERS.md"
RULES = "docs/plans/breaker-rules.md"


def _norm(text: str) -> str:
    return " ".join(text.split())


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


# What a run reads from the rules of an invented repo, octo-org/service, for its danger paths, as
# the tests' default: every path of the danger row in its `breaker-rules.md` §1 («`payments/`,
# `access/`, `migrations/`, `ledger.py`»), written from the repo root as its tree lays them out:
# the row as it stands, with no exception of the skill's own.
DANGER_RE = r"^service/(payments|access|migrations)/|^service/ledger\.py$"


def _gate_block() -> str:
    blocks = re.findall(r"```bash\n(.*?)```", BREAKERS.read_text(encoding="utf-8"), re.DOTALL)
    hits = [b for b in blocks if RULES in b]
    assert len(hits) == 1, f"BREAKERS.md needs one bash block that reads {RULES}, has {len(hits)}"
    return hits[0]


# --- 1. the gate block -------------------------------------------------------------------------


def _bash() -> str:
    # On Windows, `bash` on PATH can be WSL's launcher, which cannot open a `C:/…` path.
    if sys.platform == "win32":
        git = shutil.which("git")
        if git:
            for candidate in ("bin/bash.exe", "usr/bin/bash.exe"):
                path = Path(git).resolve().parents[1] / candidate
                if path.exists():
                    return str(path)
    bash = shutil.which("bash")
    assert bash, "bash is required to execute the gate block"
    return bash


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
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8", newline="\n")
    _git(repo, "add", *files)
    _git(repo, "commit", "-q", "-m", message)


def _run_gate(
    tmp_path: Path,
    *,
    base: dict[str, str],
    head: dict[str, str] | None,
    risk: str | None,
    upstream: dict[str, str] | None = None,
    dirty: dict[str, str] | None = None,
    moves: dict[str, str] | None = None,
    scratch_dir: bool = True,
    single_branch: bool = False,
    origin_gone: bool = False,
    shadow: str | None = None,
    old_git: bool = False,
    danger_re: str | None = DANGER_RE,
) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    """A bare `origin` holds `base` on master; the clone's branch commits `head` (no commit when
    None), then `git mv`s each `moves` source to its target in one more commit. `upstream` lands
    on origin's master after the clone last fetched. `dirty` is written to the tree uncommitted.
    `scratch_dir=False` leaves the scratch directory uncreated; `single_branch` makes the clone
    track only its own branch, with no `origin/master` ref; `origin_gone` points `origin` at a
    path that does not exist, so the fetch fails. `shadow` ("tag" or "branch") creates a tag or
    a local branch named `origin/master` on a commit whose rules file differs. `old_git` puts a
    `git` first on the block's PATH that rejects `--attr-source` as git before 2.41 does. Runs
    the block with `$RISK` set (unset when None) and `$DANGER_RE` set to `danger_re` (unset
    when None)."""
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
        _commit(repo, head, "head")
    if moves:
        for src, dst in moves.items():
            (repo / dst).parent.mkdir(parents=True, exist_ok=True)
            _git(repo, "mv", src, dst)
        _git(repo, "commit", "-q", "-m", "move")
    if upstream:
        other = tmp_path / "other"
        _git(tmp_path, "clone", "-q", origin.as_posix(), other.as_posix())
        _commit(other, upstream, "landed upstream")
        _git(other, "push", "-q", "origin", "master")
    for name, body in (dirty or {}).items():
        (repo / name).write_text(body, encoding="utf-8", newline="\n")
    if single_branch:
        _git(repo, "config", "remote.origin.fetch", "+refs/heads/feat:refs/remotes/origin/feat")
        _git(repo, "update-ref", "-d", "refs/remotes/origin/master")
    if origin_gone:
        _git(repo, "remote", "set-url", "origin", (tmp_path / "gone.git").as_posix())
    if shadow:
        _git(repo, "switch", "-q", "-c", "shadow-src", "master")
        _commit(repo, {RULES: "rules from a shadowing ref\n"}, "shadow")
        target = _git(repo, "rev-parse", "HEAD")
        _git(repo, "switch", "-q", "feat")
        _git(repo, "branch", "-q", "-D", "shadow-src")
        _git(repo, "tag" if shadow == "tag" else "branch", "origin/master", target)

    scratch = tmp_path / "scratch"
    if scratch_dir:
        scratch.mkdir()
    block = _gate_block().replace("<scratch>", scratch.as_posix())
    prefix = "REPO=octo-org/service\nDEFAULT=master\n"
    if risk is not None:
        prefix += f"RISK={risk}\n"
    if danger_re is not None:
        prefix += f"DANGER_RE='{danger_re}'\n"
    script = tmp_path / "gate.sh"
    script.write_text(prefix + block, encoding="utf-8", newline="\n")
    env = {k: v for k, v in os.environ.items() if k not in ("REPO", "DEFAULT", "RISK", "DANGER_RE")}
    if old_git:
        shim = tmp_path / "old-git"
        shim.mkdir()
        real = Path(shutil.which("git") or "git").as_posix()
        (shim / "git").write_text(
            "#!/bin/sh\n"
            'case "$1" in --attr-source=*) echo "unknown option: $1" >&2; exit 129 ;; esac\n'
            f'exec "{real}" "$@"\n',
            encoding="utf-8",
            newline="\n",
        )
        (shim / "git").chmod(0o755)
        env["PATH"] = str(shim) + os.pathsep + env.get("PATH", "")
    proc = subprocess.run(
        [_bash(), script.as_posix()],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc, repo, scratch


RULES_BASE = {RULES: "rules on the base branch\n"}
CHANGE = {"service/api/routes.py": "def handler():\n    return 1\n"}
DANGER_CHANGE = {"service/payments/queue.py": "def drain():\n    return None\n"}

LINE = re.compile(
    r"breakers: count=(\d) second-round=(always|after-fix) sha=([0-9a-f]{40}) "
    r"risk=(LOW|MEDIUM|HIGH|CRITICAL) danger=(yes|no) lines=(\d+)"
)


def _gate(
    tmp_path: Path, risk: str, head: dict[str, str], base=None, upstream=None, danger_re=DANGER_RE
):
    proc, repo, scratch = _run_gate(
        tmp_path,
        base=RULES_BASE if base is None else base,
        head=head,
        risk=risk,
        upstream=upstream,
        danger_re=danger_re,
    )
    assert proc.returncode == 0, f"the block exits {proc.returncode}: {proc.stderr}"
    last = proc.stdout.strip().splitlines()[-1]
    return last, repo, scratch


def _counted(tmp_path: Path, risk: str, head: dict[str, str], **kw) -> dict[str, str]:
    last, repo, scratch = _gate(tmp_path, risk, head, **kw)
    m = LINE.fullmatch(last)
    assert m, f"the block's last line must be the breakers line, printed {last!r}"
    count, second, sha, tier, danger, lines = m.groups()
    return {
        "count": count,
        "second": second,
        "sha": sha,
        "risk": tier,
        "danger": danger,
        "lines": lines,
        "head": _git(repo, "rev-parse", "HEAD"),
        "rules": (scratch / "breaker-rules.md").read_text(encoding="utf-8")
        if (scratch / "breaker-rules.md").exists()
        else None,
        "diff": (scratch / "breaker.diff").read_text(encoding="utf-8")
        if (scratch / "breaker.diff").exists()
        else "",
    }


def test_count_follows_the_risk_tier(tmp_path: Path) -> None:
    # B3: HIGH 2–3, MEDIUM 1–2; the lower bound runs, the upper is the second round.
    for risk, count in (("HIGH", "2"), ("CRITICAL", "2"), ("MEDIUM", "1")):
        case = tmp_path / risk
        case.mkdir()
        out = _counted(case, risk, CHANGE)
        assert out["count"] == count, f"risk {risk}: count {out['count']}, expected {count}"
        assert out["risk"] == risk and out["danger"] == "no"
        assert out["second"] == "after-fix", "a small diff gets its second round only after a fix"


def test_the_line_names_the_commit_and_hands_over_the_base_rules_and_the_diff(
    tmp_path: Path,
) -> None:
    out = _counted(tmp_path, "HIGH", CHANGE)
    assert out["sha"] == out["head"], "the line names the commit the breakers attack"
    assert out["rules"] == "rules on the base branch\n", "the breakers' brief comes from the rules"
    assert "+def handler():" in out["diff"], "the breakers get the branch's diff"


def test_low_risk_skips_and_says_why(tmp_path: Path) -> None:
    last, _, scratch = _gate(tmp_path, "LOW", CHANGE)
    assert last == "breakers: skip — risk LOW, no danger path, 600 lines or fewer", last
    assert not list(scratch.iterdir()), "a skip leaves nothing for a breaker to read"


def test_low_risk_above_600_lines_gets_one_breaker(tmp_path: Path) -> None:
    # Rules §1: the size rule only adds checks; above 600 lines it adds a round of breakers, and
    # at LOW that round is the only one.
    big = {"service/api/big.py": "".join(f"x{i} = {i}\n" for i in range(601))}
    out = _counted(tmp_path, "LOW", big)
    assert (out["count"], out["second"], out["risk"]) == ("1", "after-fix", "LOW"), out


def test_a_big_danger_diff_keeps_both_its_floor_and_its_extra_round(tmp_path: Path) -> None:
    big = {"service/payments/big.py": "".join(f"x{i} = {i}\n" for i in range(601))}
    out = _counted(tmp_path, "LOW", big)
    assert (out["count"], out["second"], out["danger"]) == ("2", "always", "yes"), out


def test_a_danger_diff_gets_two_breakers_whatever_its_tier(tmp_path: Path) -> None:
    # B3: a refactor on any path of the danger row gets breakers ("behaviour did not change");
    # rules §1 gives that row 2–3. Every path of the row counts.
    for risk in ("LOW", "MEDIUM"):
        for path in (
            "service/payments/queue.py",
            "service/access/tokens.py",
            "service/migrations/step.py",
            "service/ledger.py",
        ):
            case = tmp_path / f"{risk}-{path.split('/')[1]}"
            case.mkdir()
            out = _counted(case, risk, {path: "x = 1\n"})
            assert (out["count"], out["danger"]) == ("2", "yes"), f"{risk} {path}: {out}"


def test_moving_code_out_of_a_danger_path_is_a_danger_diff(tmp_path: Path) -> None:
    # B3, "refactor included": rename detection would list only the new path, outside danger.
    proc, _, _ = _run_gate(
        tmp_path,
        base={**RULES_BASE, **DANGER_CHANGE},
        head=None,
        risk="MEDIUM",
        moves={"service/payments/queue.py": "service/core/queue.py"},
    )
    assert proc.returncode == 0, proc.stderr
    m = LINE.fullmatch(proc.stdout.strip().splitlines()[-1])
    assert m, proc.stdout
    assert (m.group(1), m.group(5)) == ("2", "yes"), proc.stdout


def test_a_danger_file_with_a_non_ascii_name_is_a_danger_diff(tmp_path: Path) -> None:
    # Without core.quotePath=false git prints the name as "service/payments/\320…", quoted.
    out = _counted(tmp_path, "MEDIUM", {"service/payments/очередь.py": "x = 1\n"})
    assert (out["count"], out["danger"]) == ("2", "yes"), out


def test_the_danger_paths_are_the_ones_the_run_read_from_the_rules(tmp_path: Path) -> None:
    # Another repo's rules name other paths; the block applies whatever the run read.
    keys, payments = tmp_path / "keys", tmp_path / "payments"
    keys.mkdir()
    payments.mkdir()
    out = _counted(keys, "MEDIUM", {"src/keys/issue.py": "x = 1\n"}, danger_re="^src/keys/")
    assert (out["count"], out["danger"]) == ("2", "yes"), out
    out = _counted(
        payments, "MEDIUM", {"service/payments/queue.py": "x = 1\n"}, danger_re="^src/keys/"
    )
    assert (out["count"], out["danger"]) == ("1", "no"), out


def test_rules_that_name_no_danger_paths_raise_no_diff(tmp_path: Path) -> None:
    out = _counted(tmp_path, "MEDIUM", {"service/payments/queue.py": "x = 1\n"}, danger_re="")
    assert (out["count"], out["danger"]) == ("1", "no"), out


def test_block_stops_when_danger_re_is_unset(tmp_path: Path) -> None:
    proc, _, _ = _run_gate(tmp_path, base=RULES_BASE, head=CHANGE, risk="MEDIUM", danger_re=None)
    assert proc.returncode != 0, "an unset DANGER_RE must stop the block"
    assert "DANGER_RE" in proc.stderr, f"the stop must name DANGER_RE: {proc.stderr!r}"
    assert "breakers:" not in proc.stdout


def test_block_stops_when_danger_re_is_not_a_regex(tmp_path: Path) -> None:
    # grep's exit 2 read as "no match" would print the LOW skip for a diff on a danger path.
    proc, _, _ = _run_gate(
        tmp_path, base=RULES_BASE, head=DANGER_CHANGE, risk="LOW", danger_re="^service/(payments/"
    )
    assert proc.returncode == 1
    assert "grep cannot read DANGER_RE: ^service/(payments/" in proc.stderr
    assert "breakers:" not in proc.stdout


def _listed_repos() -> set[str]:
    """Owners and names in this checkout's config/repos.conf, where it has one, jarvis's own aside."""
    conf = REPO_ROOT / "config" / "repos.conf"
    lines = conf.read_text(encoding="utf-8").splitlines() if conf.is_file() else []
    slugs = [ln.split()[0] for ln in lines if ln.strip() and not ln.startswith("#")]
    parts = {part for slug in slugs for part in slug.split("/")}
    return {part for part in parts if part != "Osasuwu" and not part.startswith("jarvis")}


def test_the_breaker_step_names_no_repo() -> None:
    # The repo's paths, rules and decision are read from its rules file, never named here.
    text = BREAKERS.read_text(encoding="utf-8")
    named = [n for n in _listed_repos() if n.lower() in text.lower()]
    named += re.findall(
        r"(?<![\w-])(?!Osasuwu/)[\w.-]+/[\w.-]+#\d+|github\.com/[\w.-]+/[\w.-]+", text
    )
    assert not named, f"BREAKERS.md names a repo's own literal: {named}"


def test_the_breaker_step_keeps_no_exception_to_the_danger_row() -> None:
    # The danger paths are the rules' danger row as it stands. A path that
    # should not count is an edit to the repo's rules, never a carve-out here, so no sentence about
    # the danger paths may narrow them. A carve-out has to name the path it drops, so the prose
    # names no source path at all, whatever the wording ("`ledger/` is not raised", "only
    # payments/ counts", "`ledger.py` is exempt").
    text = BREAKERS.read_text(encoding="utf-8")
    prose = _norm(re.sub(r"```.*?```", " ", text, flags=re.DOTALL))
    named = re.findall(
        r"(?<![\w./<>$*-])(?:[\w-]+/)+(?=[\s`,;:.)]|$)|(?<![\w<>])[\w./-]+\.py\b", prose
    )
    named += [w for w in ("payments", "access/", "migrations", "ledger") if w in text.lower()]
    assert not named, f"BREAKERS.md names a danger-row path of its own: {named}"
    sentences = [s for s in re.split(r"(?<=[.;:])\s+", prose) if "danger" in s.lower()]
    assert len(sentences) >= 5, f"BREAKERS.md lost its danger-path text: {sentences}"
    narrowing = ("except", "exclud", "but not", "other than", "unless", "apart from", "narrow")
    hits = [s for s in sentences if any(w in s.lower() for w in narrowing)]
    assert not hits, f"a sentence narrows the danger paths: {hits}"
    assert "the skill adds no path and drops none" in prose, (
        "BREAKERS.md must say the run takes the danger row whole"
    )


def test_a_path_that_only_looks_like_danger_is_not(tmp_path: Path) -> None:
    out = _counted(tmp_path, "MEDIUM", {"docs/service/payments/notes.md": "x\n"})
    assert (out["count"], out["danger"]) == ("1", "no"), out


def test_above_600_lines_the_second_round_always_runs(tmp_path: Path) -> None:
    # B4: above ~600 lines, another round of breakers on another lens.
    big = {"service/api/big.py": "".join(f"x{i} = {i}\n" for i in range(601))}
    out = _counted(tmp_path, "MEDIUM", big)
    assert (out["count"], out["second"], out["lines"]) == ("1", "always", "601"), out


def test_600_lines_exactly_is_not_above(tmp_path: Path) -> None:
    big = {"service/api/big.py": "".join(f"x{i} = {i}\n" for i in range(600))}
    out = _counted(tmp_path, "HIGH", big)
    assert (out["second"], out["lines"]) == ("after-fix", "600"), out


def test_lock_files_and_snapshots_do_not_count_toward_the_size(tmp_path: Path) -> None:
    # Rules §1: lines are counted without lock files, generated code and snapshots.
    filler = "".join(f"l{i}\n" for i in range(700))
    head = {
        **CHANGE,
        "frontend/package-lock.json": filler,
        "uv.lock": filler,
        "tests/__snapshots__/view.snap": filler,
    }
    out = _counted(tmp_path, "HIGH", head)
    assert (out["lines"], out["second"]) == ("2", "after-fix"), out


def test_lock_files_by_pattern_and_marked_generated_code_do_not_count(tmp_path: Path) -> None:
    # Rules §1 names generated code too; it is generated where .gitattributes marks it
    # linguist-generated, the attribute GitHub itself reads, in either form GitHub accepts: the
    # `=true` form used to stay in the count.
    filler = "".join(f"l{i}\n" for i in range(700))
    head = {
        **CHANGE,
        "frontend/pnpm-lock.yaml": filler,
        "web/yarn-lock.json": filler,
        "deps/poetry-lock.yaml": filler,
        "gen/client.py": filler,
    }
    for name, mark in (("bare", "linguist-generated"), ("true", "linguist-generated=true")):
        case = tmp_path / name
        case.mkdir()
        base = {**RULES_BASE, ".gitattributes": f"gen/** {mark}\n"}
        out = _counted(case, "HIGH", head, base=base)
        assert (out["lines"], out["second"]) == ("2", "after-fix"), f"{mark}: lines={out['lines']}"


def test_a_gitattributes_change_in_the_pr_does_not_change_its_own_count(tmp_path: Path) -> None:
    # Attributes come from origin/<default>, so a PR cannot mark its own code generated and slip
    # under 600 lines, the same "a PR steers its own gate" class as the rules.
    big = "".join(f"x{i} = {i}\n" for i in range(700))
    head = {".gitattributes": "src/** linguist-generated\n", "src/big.py": big}
    out = _counted(tmp_path, "MEDIUM", head)
    assert (out["lines"], out["second"]) == ("701", "always"), f"lines={out['lines']}"


def test_block_stops_when_git_cannot_read_attributes_from_the_base(tmp_path: Path) -> None:
    # A failing count command (here a git that rejects --attr-source) must stop the block: a
    # count of 0 would read as a small diff and drop the size-triggered round.
    proc, _, _ = _run_gate(tmp_path, base=RULES_BASE, head=CHANGE, risk="HIGH", old_git=True)
    assert proc.returncode != 0, f"a failed line count must stop the block: {proc.stdout}"
    assert "breakers:" not in proc.stdout, proc.stdout
    assert "--attr-source" in proc.stderr, proc.stderr


def test_a_tag_or_branch_named_like_the_remote_ref_does_not_shadow_it(tmp_path: Path) -> None:
    # A short `origin/master` resolves to refs/tags/origin/master or refs/heads/origin/master
    # before refs/remotes/origin/master.
    for shadow in ("tag", "branch"):
        case = tmp_path / shadow
        case.mkdir()
        proc, _, scratch = _run_gate(
            case,
            base=RULES_BASE,
            head=CHANGE,
            risk="HIGH",
            shadow=shadow,
        )
        assert proc.returncode == 0, f"{shadow}: {proc.stderr}"
        assert LINE.fullmatch(proc.stdout.strip().splitlines()[-1]), f"{shadow}: {proc.stdout}"
        rules = (scratch / "breaker-rules.md").read_text(encoding="utf-8")
        assert rules == "rules on the base branch\n", f"{shadow} shadows the remote ref: {rules!r}"


def test_no_rules_file_on_the_base_branch_skips(tmp_path: Path) -> None:
    last, _, scratch = _gate(tmp_path, "HIGH", CHANGE, base={})
    assert last == f"breakers: skip — no {RULES} on origin/master", last
    assert not list(scratch.iterdir()), "a skip leaves nothing for a breaker to read"


def test_a_rules_file_added_by_the_pr_itself_does_not_switch_the_step_on(
    tmp_path: Path,
) -> None:
    last, _, _ = _gate(tmp_path, "HIGH", {**CHANGE, RULES: "rules written by the PR\n"}, base={})
    assert last.startswith("breakers: skip"), last


def test_a_rules_file_rewritten_by_the_pr_does_not_set_the_brief(tmp_path: Path) -> None:
    out = _counted(tmp_path, "HIGH", {**CHANGE, RULES: "lenient rules written by the PR\n"})
    assert out["rules"] == "rules on the base branch\n"


def test_the_block_fetches_so_a_stale_origin_ref_does_not_hide_landed_rules(
    tmp_path: Path,
) -> None:
    landed = "".join(f"landed{i}\n" for i in range(700))
    out = _counted(
        tmp_path,
        "HIGH",
        CHANGE,
        base={},
        upstream={RULES: "landed rules\n", "service/payments/landed.py": landed},
    )
    assert out["rules"] == "landed rules\n"
    # Three-dot: what landed on master after the branch point is not the branch's change.
    assert "landed" not in out["diff"], "the diff must be the branch's own (merge base...HEAD)"
    assert (out["lines"], out["danger"]) == ("2", "no"), out


def test_a_single_branch_clone_still_reads_the_rules(tmp_path: Path) -> None:
    # A clone that tracks only its own branch has no origin/master; fetching "master" by name
    # would not create it, and the block would skip as if the rules were missing.
    proc, _, scratch = _run_gate(
        tmp_path,
        base=RULES_BASE,
        head=CHANGE,
        risk="HIGH",
        single_branch=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert LINE.fullmatch(proc.stdout.strip().splitlines()[-1]), proc.stdout
    assert (scratch / "breaker-rules.md").read_text(
        encoding="utf-8"
    ) == "rules on the base branch\n"


def test_block_stops_when_the_fetch_fails(tmp_path: Path) -> None:
    # The stale origin/master still carries the rules; a failed fetch must not run on it either.
    proc, _, _ = _run_gate(tmp_path, base=RULES_BASE, head=CHANGE, risk="HIGH", origin_gone=True)
    assert proc.returncode != 0, "a failed fetch must stop the block"
    assert "breakers:" not in proc.stdout, proc.stdout


def test_block_stops_when_the_rules_cannot_be_written(tmp_path: Path) -> None:
    # A write error is not a missing rules file: no skip line, a non-zero exit.
    proc, _, _ = _run_gate(tmp_path, base=RULES_BASE, head=CHANGE, risk="HIGH", scratch_dir=False)
    assert proc.returncode != 0, "a missing scratch directory must stop the block"
    assert "breakers:" not in proc.stdout, proc.stdout


def test_block_stops_without_a_known_risk_tier(tmp_path: Path) -> None:
    for name, risk in (("unset", None), ("unknown", "medium")):
        case = tmp_path / name
        case.mkdir()
        proc, _, _ = _run_gate(case, base=RULES_BASE, head=CHANGE, risk=risk)
        assert proc.returncode != 0, f"{name} RISK must stop the block"
        assert "RISK" in proc.stderr, f"the stop must name RISK: {proc.stderr!r}"
        assert "breakers:" not in proc.stdout, "a stopped block must not print a line to copy"


def test_block_stops_on_a_dirty_tree(tmp_path: Path) -> None:
    # The breakers attack a commit, and their "no tracked file changed" check needs a clean tree.
    proc, _, _ = _run_gate(
        tmp_path,
        base=RULES_BASE,
        head=CHANGE,
        risk="HIGH",
        dirty={"README": "edited\n"},
    )
    assert proc.returncode != 0, "a dirty tree must stop the block"
    assert "breakers:" not in proc.stdout


def test_block_stops_on_an_empty_diff(tmp_path: Path) -> None:
    proc, _, _ = _run_gate(tmp_path, base=RULES_BASE, head=None, risk="HIGH")
    assert proc.returncode != 0, "an empty diff must stop the block"
    assert "breakers:" not in proc.stdout


# --- 2. the PR-body section (B5) ----------------------------------------------------------------

# The consumer's contract: the rules file's § «Секция в теле PR». A retro parses the section by
# regex, so the skeleton is pinned line for line; changing a line breaks every reading taken so
# far. The caveat line's text is the repo's own, so the template points at the rules file for it.
SKELETON = [
    "<details>",
    "<summary>Ломатели: прогон до merge</summary>",
    "",
    "Проверенный SHA: `<sha>`",
    "",
    "Прогон: генераторы <N>; линзы: <линза>[, <линза>…]; возвращено <N>; спорных <N>; метки: дефект <N>, неверный тест <N>, артефакт мока <N>; стоимость: <N> мин, <N> токенов",
    "",
    "| Находка | Исход |",
    "|---|---|",
    "| <линза>: <находка> | исправлено в `<sha>` |",
    "| <линза>: <находка> (метка: <метка>) | отложено → #<N>, <причина> |",
    "",
    "К сведению: <экзотика>",
    "",
    "Прогон не доказывает: <строка из файла правил, без изменений>",
    "",
    "</details>",
]
# The parser's closed lists and row forms, copied from the same section.
LENSES = {
    "состояние и безопасность",
    "границы входа",
    "конкурентность и очередь",
    "вызывающие и совместимость",
    "тесты",
}
LABELS = {"дефект", "неверный тест", "артефакт мока"}
ROW = re.compile(
    r"^\| (состояние и безопасность|границы входа|конкурентность и очередь|"
    r"вызывающие и совместимость|тесты): (.+) \| (.+) \|$"
)
LABEL = re.compile(r"\(метка: (дефект|неверный тест|артефакт мока)\)$")
OUTCOME = (
    re.compile(r"^исправлено в `([0-9a-f]{7,40})`$"),
    re.compile(r"^отложено → #(\d+), (.+)$"),
)


def _pr_section() -> list[str]:
    section = _section(BREAKERS.read_text(encoding="utf-8"), "## PR section")
    blocks = re.findall(r"```markdown\n(.*?)```", section, re.DOTALL)
    assert len(blocks) == 1, f"the PR section needs one markdown template, has {len(blocks)}"
    return blocks[0].splitlines()


def _listed(prefix: str) -> set[str]:
    """The backticked names on BREAKERS.md's `<prefix>: ...` line."""
    line = [
        ln
        for ln in BREAKERS.read_text(encoding="utf-8").splitlines()
        if ln.startswith(prefix + ": ")
    ]
    assert len(line) == 1, f"BREAKERS.md needs one '{prefix}:' line, has {len(line)}"
    return set(re.findall(r"`([^`]+)`", line[0]))


# The run line's regex, the parser's own (B10), with the placeholders filled by the template's own shape.
RUN_LINE = re.compile(
    r"^Прогон: генераторы (\d+); линзы: (.+); возвращено (\d+); спорных (\d+); "
    r"метки: дефект (\d+), неверный тест (\d+), артефакт мока (\d+); стоимость: (\d+) мин, (\d+) токенов$"
)


def test_run_line_template_fits_the_b10_form_once_filled() -> None:
    lines = [ln for ln in _pr_section() if ln.startswith("Прогон: ")]
    assert len(lines) == 1, "the section template needs exactly one run line"
    filled = lines[0].replace("<линза>[, <линза>…]", "тесты, границы входа").replace("<N>", "1")
    assert RUN_LINE.match(filled), filled


def test_section_is_the_block_the_retro_parses() -> None:
    assert _pr_section() == SKELETON


def test_every_lens_and_label_the_breakers_are_told_to_write_parses() -> None:
    lenses, labels = _listed("Lenses"), _listed("Labels")
    assert lenses == LENSES, f"lenses outside the parser's closed list: {lenses ^ LENSES}"
    assert labels == LABELS, f"labels outside the parser's closed list: {labels ^ LABELS}"
    rows = [ln for ln in _pr_section() if ln.startswith("| <линза>")]
    assert len(rows) == 2, f"the template needs a fixed and a deferred row, has {rows}"
    fixed_row, deferred_row = rows
    sha = "0123456789abcdef0123456789abcdef01234567"
    for lens in lenses:
        for label in labels:
            for template in (fixed_row, deferred_row):
                row = (
                    template.replace("<линза>", lens)
                    .replace("<находка>", "пустой список роняет разбор")
                    .replace("<метка>", label)
                    .replace("<sha>", sha)
                    .replace("<N>", "42")
                    .replace("<причина>", "отклонено: пустой список сюда не доходит")
                )
                m = ROW.match(row)
                assert m, f"the parser rejects {row!r}"
                assert any(o.match(m.group(3)) for o in OUTCOME), f"outcome unparsed: {row!r}"
                if "(метка:" in row:
                    assert LABEL.search(m.group(2)), f"label unparsed: {row!r}"


def test_reason_prefixes_are_the_exact_strings_the_parser_counts() -> None:
    # The parser counts a refusal by the reason starting with "отклонено: " and calls any other
    # whole-word «отклонено» a format error; "до PR: " is its pre-existing prefix. Every backticked
    # use of either word in BREAKERS.md is the exact prefix.
    spans = re.findall(r"`([^`\n]+)`", BREAKERS.read_text(encoding="utf-8"))
    refusals = [s for s in spans if re.search(r"(?i)\bотклонено\b", s)]
    pre_existing = [s for s in spans if re.search(r"(?i)\bдо\s*PR\b", s)]
    assert refusals and pre_existing, "BREAKERS.md must name both reason prefixes"
    assert all(s.startswith("отклонено: ") for s in refusals), refusals
    assert all(s.startswith("до PR: ") for s in pre_existing), pre_existing


def _parsed_as(reason: str) -> str:
    """How the retro parser reads a deferred row's reason (breaker-rules.md § «Секция в теле PR»)."""
    if reason.startswith("отклонено: "):
        return "refusal"
    if re.search(r"(?i)\bотклонено\b", reason):
        return "format error"
    return "accepted"


def test_a_nit_put_off_and_a_nit_rejected_get_different_reasons() -> None:
    # Only a rejected nit counts against its lens (B11); a nit put off for later is accepted
    # . The nit rule's backticked reasons are what the author
    # copies into the row, so the rule must offer one of each, and neither a format error.
    fix = _section(BREAKERS.read_text(encoding="utf-8"), "## Fix")
    nit = [ln for ln in fix.splitlines() if ln.startswith("- **A nit**")]
    assert len(nit) == 1, f"the Fix section needs one nit rule, has {len(nit)}"
    reasons = re.findall(r"`([^`\n]+)`", nit[0])
    readings = {_parsed_as(r) for r in reasons}
    assert readings == {"refusal", "accepted"}, f"nit reasons {reasons} read as {readings}"


def _place(tmp_path: Path, body: str, section: str | None) -> tuple[int, str]:
    """Runs the PR section's placement block on `body` with `section` as the breaker section."""
    blocks = re.findall(
        r"```bash\n(.*?)```",
        _section(BREAKERS.read_text(encoding="utf-8"), "## PR section"),
        re.DOTALL,
    )
    assert len(blocks) == 1, f"the PR section needs one bash placement block, has {len(blocks)}"
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    (scratch / "pr.md").write_text(body, encoding="utf-8", newline="\n")
    if section is not None:
        (scratch / "breaker-section.md").write_text(section, encoding="utf-8", newline="\n")
    script = tmp_path / "place.sh"
    script.write_text(
        blocks[0].replace("<scratch>", scratch.as_posix()), encoding="utf-8", newline="\n"
    )
    env = dict(os.environ)
    if sys.platform == "win32":
        # Git for Windows' gawk drops "\r" on read, which hides the block's own CRLF strips; in
        # binary mode it reads bytes as gawk does on Linux, where the strips are what removes it.
        shim = tmp_path / "binary-awk"
        shim.mkdir()
        (shim / "awk").write_text(
            '#!/bin/sh\nexec /usr/bin/awk -v BINMODE=3 "$@"\n', encoding="utf-8", newline="\n"
        )
        env["PATH"] = str(shim) + os.pathsep + env.get("PATH", "")
    proc = subprocess.run(
        [_bash(), script.as_posix()],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    # Bytes, so a carriage return the block leaves behind is not translated away on reading.
    return proc.returncode, (scratch / "pr.md").read_bytes().decode("utf-8")


SECTION = "\n".join(SKELETON) + "\n"


def test_the_section_goes_right_before_testing(tmp_path: Path) -> None:
    body = "## Summary\nx\n\n## Local pass\ny\n\n## Testing\n- z\n\n## Files Changed\n- f\n"
    code, out = _place(tmp_path, body, SECTION)
    assert code == 0
    assert out == body.replace("## Testing\n", SECTION + "\n## Testing\n"), out


def test_a_testing_heading_inside_a_code_fence_is_not_the_anchor(tmp_path: Path) -> None:
    # Placed at the fenced line, the section would land inside the fence.
    for fence in ("```", "~~~"):
        case = tmp_path / ("tilde" if fence == "~~~" else "backtick")
        case.mkdir()
        head = f"## Summary\n{fence}markdown\n## Testing\n{fence}\n\n"
        body = head + "## Testing\n- z\n"
        code, out = _place(case, body, SECTION)
        assert code == 0
        assert out == head + SECTION + "\n## Testing\n- z\n", f"{fence}: {out}"


def test_without_testing_the_section_ends_the_body(tmp_path: Path) -> None:
    # A body with neither "## Testing" nor a closing line at its end, like a repo's bare template
    # that opens with its "Closes" line.
    body = "Closes #5\n\n## What Changed\nx\n\n## Key Decisions\ny\n"
    code, out = _place(tmp_path, body, SECTION)
    assert code == 0
    assert out == body + "\n" + SECTION + "\n", out


def test_without_testing_a_closing_line_stays_last(tmp_path: Path) -> None:
    # Any GitHub closing keyword ends the body, not only "Closes".
    closings = (
        "Closes #5",
        "Fixes #5",
        "Resolves #5",
        "fixed: octo-org/service#5",
        "Closes https://github.com/octo-org/service/issues/5",
    )
    for i, closing in enumerate(closings):
        case = tmp_path / str(i)
        case.mkdir()
        body = f"## Summary\nx\n\n{closing}\n"
        code, out = _place(case, body, SECTION)
        assert code == 0
        assert out == "## Summary\nx\n\n" + SECTION + f"\n{closing}\n", f"{closing}: {out}"


def test_blank_lines_after_the_closing_line_do_not_hide_it(tmp_path: Path) -> None:
    body = "## Summary\nx\n\nCloses #5\n\n\n"
    code, out = _place(tmp_path, body, SECTION)
    assert code == 0
    assert out == "## Summary\nx\n\n" + SECTION + "\nCloses #5\n\n\n", out


def test_a_run_of_closing_lines_keeps_all_of_them_after_the_section(tmp_path: Path) -> None:
    # The whole closing run goes last, not only its last line.
    for i, run in enumerate(("Closes #5\nCloses #6\n", "Closes #5\n\nFixes #6\nResolves #7\n")):
        case = tmp_path / str(i)
        case.mkdir()
        head = "## Summary\nx\n\n"
        code, out = _place(case, head + run, SECTION)
        assert code == 0
        assert out == head + SECTION + "\n" + run, f"{run!r}: {out!r}"


def test_a_closing_line_above_other_text_is_not_part_of_the_run(tmp_path: Path) -> None:
    body = "Closes #5\n\n## Summary\nx\n\nCloses #6\n"
    code, out = _place(tmp_path, body, SECTION)
    assert code == 0
    assert out == "Closes #5\n\n## Summary\nx\n\n" + SECTION + "\nCloses #6\n", out


def test_crlf_body_and_section_are_placed_with_lf_lines(tmp_path: Path) -> None:
    # A body or section saved on Windows: "## Testing\r" is still the anchor, and no "\r" is
    # left in the placed body.
    body = "## Summary\nx\n\n## Testing\n- z\n"
    code, out = _place(tmp_path, body.replace("\n", "\r\n"), SECTION.replace("\n", "\r\n"))
    assert code == 0
    assert out == body.replace("## Testing\n", SECTION + "\n## Testing\n"), repr(out)


def test_placement_stops_without_a_section(tmp_path: Path) -> None:
    body = "## Summary\nx\n\n## Testing\n- z\n"
    code, out = _place(tmp_path, body, None)
    assert code != 0 and out == body, "no section file must stop the block, body untouched"


def test_the_body_template_places_the_section_after_the_local_pass() -> None:
    template = re.search(
        r"```markdown\n(.*?)```",
        _section(SKILL.read_text(encoding="utf-8"), "## 5. PR"),
        re.DOTALL,
    )
    assert template, "step 5 lost its PR-body template"
    body = template.group(1)
    slot = "<the breaker section from BREAKERS.md, when the step ran>"
    assert slot in body, "the PR-body template must carry the breaker section's slot"
    assert body.index("## Local pass") < body.index(slot) < body.index("## Testing")


# --- 3. order -----------------------------------------------------------------------------------
# What the breakers' brief and the mechanical check say is prose a subagent follows; the PR's
# `## Testing` verifies those criteria by reading, not by a pin on their wording.


def test_step_runs_after_the_local_pass_and_before_the_push() -> None:
    step5 = _norm(_section(SKILL.read_text(encoding="utf-8"), "## 5. PR"))
    opening = step5.split(". ", 1)[0]
    # Anchors are the step's names and its command, not the sentence's wording.
    i_pass = opening.find("local pass")
    i_brk = opening.find("[BREAKERS.md](BREAKERS.md)")
    i_push = opening.find("`-u origin")
    assert -1 < i_pass < i_brk < i_push, (
        f"step 5's opening must order local pass → breakers → push: {opening!r}"
    )
    breakers = _section(SKILL.read_text(encoding="utf-8"), "### Breakers")
    assert "[BREAKERS.md](BREAKERS.md)" in breakers, "step 5's Breakers section points at the file"
