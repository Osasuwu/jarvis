"""The `code-gate` verdict: green only on review evidence bound to the evaluated commit.

Runs from `.github/workflows/code-gate-verdict.yml` (the base-pinned verdict) and,
for its review-side subcommands, from `.github/workflows/code-review.yml` (the
evidence producer). Issue #1964.

The rule ("Review evidence"). `code-gate` is green iff
  (a) at least one successful `code-review.yml` run bound to the evaluated head
      SHA carries a valid, non-blocking `review-evidence.json` artifact, no
      artifact of any bound run or attempt is blocking, none could not be
      downloaded, and no bound run is unfinished. Blocking is sticky for the
      SHA: once read, it is recorded in the ledger this App keeps in its own
      check run, so neither a re-run, a later clean run, nor the artifact being
      deleted or expiring lifts it; only a new commit does. An attempt that
      succeeded (so uploaded evidence) but whose artifact was gone before any
      verdict read it is sticky red too, as `evidence-unobserved` (see the
      ledger section, #2062); an expired, missing, malformed or mismatched
      artifact is red only until a clean run for the SHA supersedes it
      (`status: skipped` artifacts are ignored), or
  (b) every changed file is cosmetic (see `is_cosmetic`) and, under (a)'s other
      conditions, a successful bound run carries the review job's own cosmetic
      marker for this SHA in place of reviewed evidence (`_is_cosmetic_marker`):
      no marker is red, since a review that never ran is not a result (#2223).
The gate never reads the PR comment, a timestamp, a heading or a lineage: the
comment is for humans, the artifact is the machine-readable verdict. A blocking
`code-gate` check lists what blocked in its own summary, for whoever fixes the
PR (`verdict_summary`); nothing reads that text back.

Run provenance. A `pull_request` run counts only when `run.pull_requests[]`
contains the PR and that PR's base is the default branch (a fork's run carries
an empty list). A `workflow_dispatch` run counts only when it ran from the
default branch and its `display_title` — the workflow's own `run-name`, which
embeds `pr_number` and the `head_sha` input — names this PR and this SHA. The
artifact's own `sha` and `base_ref` must equal the evaluated SHA and the PR's
base: a mismatch is red.

Gate machinery. A PR touching the review workflow, the verdict workflow, this
script, its GitHub client, a local action, the protected-path list or its reader
is always red: its own review cannot be trusted, since it is the thing under change. The set
is the `gate` bucket of the base repo's entry in `config/protected-paths.json`, matched by
`agents/path_policy.py` (#2067); both are read from this script's own checkout. The sanctioned
unblock is a review-blind admin-merge by a holder of the admin role, outside any agent session
(`~/.claude/plugins/marketplaces/jarvis-private/reference/merge-gates.md`), backed by a
fresh-session `/code-review` posted with the final SHA.

Every decision below is a pure function over plain dicts and lists; the API
access (`gather_entries`, `post_check`) is a thin wrapper around them, over the
shared client `github_client.py` beside this script (#2068).
Stdlib only: the jobs need no dependency install. `prepare`, `verdict` and the
scheduled `resolve` (#2079) load `github_client.py`, and `verdict` also
`agents/path_policy.py` (stdlib too), by file path from this script's checkout;
every other subcommand, and `resolve` on an event, runs from the script alone.
"""

import argparse
import base64
import datetime
import hashlib
import http.client
import io
import json
import os
import importlib.util
import re
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import zipfile
import zlib
from pathlib import Path
from typing import NamedTuple

REVIEW_WORKFLOW = ".github/workflows/code-review.yml"
CHECK_NAME = "code-gate"
EVIDENCE_ARTIFACT = "review-evidence"
# One evidence artifact per run attempt (`review-evidence-<run_attempt>`, never
# overwritten). A re-run still deletes the earlier attempts' artifacts, and every
# artifact expires: what keeps a blocking verdict in force is the ledger (#2062).
EVIDENCE_ARTIFACT_NAME = re.compile(rf"{EVIDENCE_ARTIFACT}-([1-9][0-9]*)")
EVIDENCE_FILE = "review-evidence.json"
EVIDENCE_SCHEMA = 1
# The review rules (#2204): read from the base checkout, their blob SHA stamped into the
# evidence. An additive field, so `schema` stays 1 and the verdict does not read it.
RULES_FILE = "REVIEW.md"
BLOB_SHA = re.compile(r"[0-9a-f]{40}")
MAX_EVIDENCE_BYTES = 1 << 20
MAX_ARTIFACT_BYTES = MAX_EVIDENCE_BYTES * 8
DEPENDABOT = "dependabot[bot]"
# A PR whose file list is complete and empty: red in the verdict, a failed review job.
FILES_EMPTY = "files-empty"

FINDING_CLASSES = (
    "regression",
    "exception-handling",
    "intent-vs-logic",
    "breaking-contract",
    "concurrency",
    "requirement-semantics",
    "design-modularity",
    "performance",
)

# The reviewer's optional tier raise (#2202): `"raise": {"tier": ..., "reason": ...}` in the
# findings file, carried into the evidence for the `risk-tier` check, which takes
# max(declared, computed, raise). CRITICAL is not offered: it is leaving the grammar (#2198).
RAISE_TIERS = ("LOW", "MEDIUM", "HIGH")
MAX_RAISE_REASON = 300

# `run-name` of code-review.yml: `Code review PR #<n> @ <40-hex head sha>`.
RUN_TITLE = re.compile(r"^Code review PR #(\d+) @ ([0-9a-f]{40})$")

_IMAGE_EXT = (".png", ".jpg", ".gif", ".webp")
_DOC_EXT = (".md",) + _IMAGE_EXT
_ROOT_COSMETIC = frozenset({"README.md", "SECURITY.md", "THIRD_PARTY_LICENSES"})

# Runs that finished without producing a verdict: no evidence either way.
_IGNORED_CONCLUSIONS = frozenset(
    {"failure", "cancelled", "timed_out", "skipped", "neutral", "stale", "startup_failure"}
)

# A listing that reaches its cap is red, never read as whole (`paged`, #2076).
MAX_RUN_PAGES = 10  # the runs API serves at most 1000 results to a filtered query
MAX_PR_PAGES = 10
# The scheduled sweep runs one verdict job per open PR, and a matrix holds at
# most 256 jobs: past that it fails rather than re-decide only some (#2079).
MAX_SWEEP_TARGETS = 256
MAX_CHECK_PAGES = 10
# A dispatch for a PR can only produce evidence once the PR exists (`prepare`
# fetches it), and a workflow run lives at most 35 days, approval wait included;
# so dispatch runs created before the PR, less that, are never read (#2076).
DISPATCH_LOOKBACK_DAYS = 35
MAX_FILE_PAGES = 30  # the PR files API serves at most 3000 files
MAX_HEAD_FILES = 200
MAX_HEAD_FILE_BYTES = 1 << 20
MAX_HEAD_TOTAL_BYTES = 20 << 20
# Coverage: the changed paths the reviewer could not read, and why (#2300).
#   no-patch     not in changes.diff: the files API gave no patch for a change with content
#   file-limit   not staged: past MAX_HEAD_FILES
#   no-blob      not staged: the files API named no blob
#   size-limit   not staged: over MAX_HEAD_FILE_BYTES, or past MAX_HEAD_TOTAL_BYTES in total
#   image        not staged by design; alone it does not make coverage incomplete
#   unsafe-path  not staged: the path cannot be written under the data directory
COVERAGE_FILE = "coverage.json"
COVERAGE_REASONS = ("no-patch", "file-limit", "no-blob", "size-limit", "image", "unsafe-path")
# 500 entries of a path at most 1024 bytes long once JSON-escaped (the evidence is
# written with `ensure_ascii`, where one non-ASCII character takes 6 or 12 bytes)
# bound the coverage record's share of the evidence near 600 KB, inside
# MAX_EVIDENCE_BYTES; the `review` and `findings` fields are bounded elsewhere or not.
MAX_COVERAGE_ENTRIES = 500
MAX_COVERAGE_PATH = 1024


def _escaped_len(path):
    """The length of `path` as the evidence writes it, JSON-escaped, quotes excluded."""
    return len(json.dumps(path)) - 2


def _cap_path(path):
    """`path` cut to at most MAX_COVERAGE_PATH escaped bytes."""
    size = 0
    for i, ch in enumerate(path[:MAX_COVERAGE_PATH]):
        size += _escaped_len(ch)
        if size > MAX_COVERAGE_PATH:
            return path[:i]
    return path[:MAX_COVERAGE_PATH]


class Verdict(NamedTuple):
    green: bool
    code: str
    message: str


class Observation(NamedTuple):
    """What one evaluation read, for the ledger and the summary (see `observe`)."""

    seen: frozenset
    unseen: frozenset
    blocking: bool
    # (run id, attempt, run html_url or None, artifact) per blocking attempt read.
    blocked_by: tuple = ()


# --- classification -------------------------------------------------------


def is_cosmetic(path):
    """One path against the allow-list. Anything not listed is code."""
    if path.startswith("/") or "\\" in path or ".." in path.split("/"):
        return False
    if path.endswith(_IMAGE_EXT):
        return True
    if "/" not in path:
        return path in _ROOT_COSMETIC or path.startswith("LICENSE")
    if path.startswith("docs/") and not path.startswith("docs/reference/"):
        return path.endswith(_DOC_EXT)
    return False


def classify_paths(paths):
    """Split paths into `code` and `cosmetic`, each in input order."""
    out = {"code": [], "cosmetic": []}
    for path in paths:
        out["cosmetic" if is_cosmetic(path) else "code"].append(path)
    return out


def changed_paths(files):
    """Every path a PR-files payload touches: a rename or move counts on both sides."""
    paths = []
    for f in files:
        for key in ("filename", "previous_filename"):
            name = f.get(key)
            if name and name not in paths:
                paths.append(name)
    return paths


def is_gate_machinery(paths, repo):
    """Whether ``paths`` touch the change set the gate itself is made of: the
    ``gate`` bucket of ``repo``'s protected list. A PR touching any of it merges only
    through the review-blind admin-merge (module docstring), never on its own review.

    The list and its reader come from the checkout this script runs from, loaded by
    file path (no `sys.path` change, no `agents` package import), so `python -I`
    still holds. A list that cannot name the set raises; `cmd_verdict` posts that as
    a `verdict-error` red, never as a pass.
    """
    root = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location(
        "_gate_path_policy", root / "agents" / "path_policy.py"
    )
    path_policy = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = path_policy  # its dataclasses resolve their module here
    spec.loader.exec_module(path_policy)
    buckets = path_policy.load_policy(root / "config" / "protected-paths.json").buckets(repo)
    if "gate" not in buckets:
        raise ValueError(f"config/protected-paths.json has no gate bucket for {repo}")
    return path_policy.classify_buckets(paths, buckets).gate


def is_untrusted_author(pr):
    """A fork head or Dependabot: a `pull_request` run gets no secrets, so no review."""
    head_repo = (pr.get("head") or {}).get("repo") or {}
    base_repo = (pr.get("base") or {}).get("repo") or {}
    if not head_repo.get("full_name") or head_repo.get("full_name") != base_repo.get("full_name"):
        return True
    return (pr.get("user") or {}).get("login") == DEPENDABOT


def is_draft(pr):
    return pr.get("draft") is True


# --- review-side helpers --------------------------------------------------


def validate_findings(obj):
    """Problems with a findings object; empty list means valid."""
    if not isinstance(obj, dict):
        return ["findings file is not a JSON object"]
    errors = []
    blocking = obj.get("blocking")
    findings = obj.get("findings")
    if not isinstance(blocking, bool):
        errors.append("`blocking` must be a boolean")
    if not isinstance(findings, list):
        errors.append("`findings` must be a list")
        return errors
    for i, f in enumerate(findings):
        if not isinstance(f, dict):
            errors.append(f"findings[{i}] is not an object")
            continue
        if f.get("class") not in FINDING_CLASSES:
            errors.append(f"findings[{i}].class {f.get('class')!r} is not one of the 8 classes")
        if not isinstance(f.get("file"), str) or not f.get("file"):
            errors.append(f"findings[{i}].file must be a non-empty string")
    if isinstance(blocking, bool) and blocking != bool(findings):
        errors.append("`blocking` must be true exactly when `findings` is non-empty")
    if "raise" in obj:
        errors.extend(validate_raise(obj["raise"]))
    return errors


def validate_raise(value):
    """Problems with a `raise` value; empty list means valid (#2202).

    Present means exactly `{"tier", "reason"}`; no raise is the key left out. Anything
    else is invalid, never read as "no raise": invalid findings get the reviewer's
    retry and then fail the review run, so the gate fails closed."""
    if not isinstance(value, dict) or set(value) != {"tier", "reason"}:
        return ['`raise` must be an object with exactly the keys "tier" and "reason"']
    errors = []
    if value["tier"] not in RAISE_TIERS:
        errors.append(f"raise.tier {value['tier']!r} is not one of {', '.join(RAISE_TIERS)}")
    reason = value["reason"]
    if not isinstance(reason, str) or not reason.strip() or len(reason) > MAX_RAISE_REASON:
        errors.append(
            f"raise.reason must be a non-empty string of at most {MAX_RAISE_REASON} characters"
        )
    return errors


_COVERAGE_KEYS = frozenset(
    {"complete", "changed", "additions", "deletions", "unreviewed", "truncated"}
)


def _count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def validate_coverage(cov):
    """Whether `cov` is a coverage record `coverage_record` could have written (#2300):
    the keys, their types, reasons from COVERAGE_REASONS in their fixed order, the caps,
    and `complete` agreeing with the entries."""
    if not isinstance(cov, dict) or set(cov) != _COVERAGE_KEYS:
        return False
    if not all(_count(cov[k]) for k in ("changed", "additions", "deletions", "truncated")):
        return False
    entries = cov["unreviewed"]
    if not isinstance(entries, list) or len(entries) > MAX_COVERAGE_ENTRIES:
        return False
    if len(entries) + cov["truncated"] > cov["changed"]:
        return False
    for e in entries:
        if not isinstance(e, dict) or set(e) != {"path", "reasons"}:
            return False
        path, reasons = e["path"], e["reasons"]
        if not isinstance(path, str) or not path or _escaped_len(path) > MAX_COVERAGE_PATH:
            return False
        if not isinstance(reasons, list) or not reasons:
            return False
        if not all(isinstance(r, str) and r in COVERAGE_REASONS for r in reasons):
            return False
        if reasons != sorted(set(reasons), key=COVERAGE_REASONS.index):
            return False
    complete = cov["truncated"] == 0 and all(e["reasons"] == ["image"] for e in entries)
    return cov["complete"] is complete


# --- the claims-check reply (#2297) ---------------------------------------
#
# The reviewer writes a claims-check reply (lifted from the shadow review's prompt, #2233,
# not imported: this script stays one of the three files a host diffs). `validate_reply`
# checks and normalises it; `derive_blocking` and `derive_findings` turn it into the
# `blocking`/`findings` pair the evidence has always carried, so the verdict and a host's
# older copy of it read the evidence unchanged. Rule text: REVIEW.md "What blocks".

VERDICTS = ("take", "take-fix", "hold", "close")
BLOCKING_VERDICTS = frozenset({"take-fix", "hold", "close"})
CLAIM_STATUSES = ("verified", "contradicted", "unverified")
IMPACTS = ("code-wrong", "description-only", "unknown")
CLAIM_EVIDENCE = re.compile(r"([\w./-]+):\d+")
DECISIONS_DIR = "docs/decisions"
REVIEW_PROMPT = "claims-v1"
MODEL_NAME = re.compile(r"[A-Za-z0-9._-]+")


def _decision_headings(path):
    """The `## ` and `### ` headings of a journal file: older entries are `### ` topics under a
    session heading, entries since 2026-12-01 are `## <date> — ...` with none under them."""
    return {
        line.split(" ", 1)[1].strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith(("## ", "### "))
    }


def _conflict_exists(conflict_id, decisions_root):
    """Does `<journal file in docs/decisions>#<## or ### heading>` name a recorded decision?
    Only the journal files at the top of the directory count: grill/ holds transcripts."""
    if not isinstance(conflict_id, str) or "#" not in conflict_id:
        return False
    rel, heading = conflict_id.split("#", 1)
    rel = rel.removeprefix(DECISIONS_DIR + "/")
    root = Path(decisions_root).resolve()
    path = (root / rel).resolve()
    if path.parent != root or path.suffix != ".md" or not path.is_file():
        return False
    return heading.strip() in _decision_headings(path)


def _normalised_claim(claim):
    """A claim without `path:line` evidence is unverified. `validate_reply` has already
    rejected an unknown status, and an unknown impact on a contradicted claim."""
    if not isinstance(claim, dict):
        return {"claim": str(claim), "status": "unverified", "impact": "unknown"}
    claim = dict(claim)
    status = claim.get("status")
    if not CLAIM_EVIDENCE.search(str(claim.get("evidence") or "")) or status not in CLAIM_STATUSES:
        claim["status"] = "unverified"
        claim["impact"] = "unknown"
    elif status != "verified" and claim.get("impact") not in IMPACTS:
        claim["impact"] = "unknown"
    return claim


def _is_code_wrong(claim):
    return claim["status"] == "contradicted" and claim.get("impact") == "code-wrong"


def derive_blocking(review):
    """The reply blocks iff its verdict is take-fix, hold or close, a claim is contradicted
    with code-wrong impact (whatever the verdict), or a conflict survived validation."""
    return (
        review["verdict"] in BLOCKING_VERDICTS
        or any(_is_code_wrong(c) for c in review["claims"])
        or bool(review["conflicts"])
    )


def derive_findings(review):
    """The evidence `findings` of a validated reply: [] when it does not block, else the
    de-duplicated union of its fixes, code-wrong claims, conflicts and own findings."""
    if not derive_blocking(review):
        return []
    pairs = [(f["class"], f["file"]) for f in review["fixes"]]
    pairs += [
        ("intent-vs-logic", CLAIM_EVIDENCE.search(c["evidence"]).group(1))
        for c in review["claims"]
        if _is_code_wrong(c)
    ]
    pairs += [
        (
            "requirement-semantics",
            f"{DECISIONS_DIR}/{c['id'].split('#', 1)[0].removeprefix(DECISIONS_DIR + '/')}",
        )
        for c in review["conflicts"]
    ]
    pairs += [(f["class"], f["file"]) for f in review["findings"]]
    return [{"class": k, "file": f} for k, f in dict.fromkeys(pairs)]


def _finding_errors(findings, label):
    errors = []
    for i, f in enumerate(findings):
        if not isinstance(f, dict):
            errors.append(f"{label}[{i}] is not an object")
            continue
        if f.get("class") not in FINDING_CLASSES:
            errors.append(f"{label}[{i}].class {f.get('class')!r} is not one of the 8 classes")
        if not isinstance(f.get("file"), str) or not f.get("file"):
            errors.append(f"{label}[{i}].file must be a non-empty string")
    return errors


def validate_reply(reply, decisions_root):
    """`(errors, review)`: the reply's problems, and the reply with its evidence rules
    applied (claims without `path:line` evidence become unverified/unknown; conflicts that
    name no `## `/`### ` heading in a journal file at the top of `decisions_root` are dropped
    and counted). `review` is
    None on any error; an invalid reply is never stamped, so the gate fails closed."""
    if not isinstance(reply, dict):
        return ["the reply is not one JSON object"], None
    errors = []
    if reply.get("verdict") not in VERDICTS:
        errors.append(f"verdict must be one of {', '.join(VERDICTS)}")
    if not isinstance(reply.get("sure"), bool):
        errors.append("sure must be true or false")
    if not isinstance(reply.get("reason", ""), str):
        errors.append("reason must be a string")
    for key in ("fixes", "claims", "conflicts", "risks", "findings"):
        if not isinstance(reply.get(key, []), list):
            errors.append(f"{key} must be a list")
    fixes = reply.get("fixes", []) if isinstance(reply.get("fixes", []), list) else []
    if reply.get("verdict") == "take-fix" and not fixes:
        errors.append("a take-fix verdict needs at least one fix")
    for i, fix in enumerate(fixes, 1):
        line = fix.get("line") if isinstance(fix, dict) else None
        if (
            not isinstance(fix, dict)
            or not isinstance(fix.get("file"), str)
            or not fix.get("file")
            or not isinstance(line, int)
            or isinstance(line, bool)
            or fix.get("class") not in FINDING_CLASSES
        ):
            errors.append(f"fix {i} needs a file, an integer line and one of the 8 classes")
    if isinstance(reply.get("findings", []), list):
        errors.extend(_finding_errors(reply.get("findings", []), "findings"))
    if isinstance(reply.get("claims", []), list):
        for i, claim in enumerate(reply.get("claims", [])):
            if not isinstance(claim, dict):
                continue
            if not isinstance(claim.get("evidence", ""), str):
                errors.append(f"claims[{i}].evidence must be a string")
            # Rejected, not normalised: a misspelt `contradicted` or `code-wrong` would
            # otherwise turn a blocking claim into a pass.
            if claim.get("status") not in CLAIM_STATUSES:
                errors.append(
                    f"claims[{i}].status {claim.get('status')!r} is not one of "
                    + ", ".join(CLAIM_STATUSES)
                )
            # Impact is checked where it can block, on a contradicted claim only: the schema
            # carries the key on every claim, and a verified one may leave it null or empty.
            if claim.get("status") == "contradicted" and claim.get("impact") not in IMPACTS:
                errors.append(
                    f"claims[{i}].impact {claim.get('impact')!r} is not one of "
                    + ", ".join(IMPACTS)
                )
    if "raise" in reply:
        errors.extend(validate_raise(reply["raise"]))
    if errors:
        return errors, None
    conflicts = reply.get("conflicts", [])
    kept = [
        c
        for c in conflicts
        if isinstance(c, dict) and _conflict_exists(c.get("id"), decisions_root)
    ]
    review = {
        "verdict": reply["verdict"],
        "sure": reply["sure"],
        "reason": reply.get("reason", ""),
        "fixes": fixes,
        "risks": reply.get("risks", []),
        "claims": [_normalised_claim(c) for c in reply.get("claims", [])],
        "conflicts": kept,
        "dropped_conflicts": len(conflicts) - len(kept),
        "findings": reply.get("findings", []),
    } | ({"raise": reply["raise"]} if "raise" in reply else {})
    if derive_blocking(review) and not derive_findings(review):
        return ["a blocking reply must name at least one finding"], None
    return [], review


def check_clean_tree(porcelain, findings_path):
    """Paths dirty in `git status --porcelain` output, apart from the findings file."""
    dirty = []
    for line in porcelain.splitlines():
        if len(line) < 4:
            continue
        path = line[3:].strip().strip('"')
        if path != findings_path:
            dirty.append(path)
    return dirty


def review_rules_blob():
    """Blob SHA of `REVIEW.md` in the commit checked out in the cwd, or None.

    The review job's workspace is the base commit, so this names the rules the reviewer
    reads there, never the PR's edit to them (staged inert under `.pr-head/`). Read by
    `prepare`, before the reviewer runs; `check-tree` later proves the file unchanged.
    """
    out = subprocess.run(
        ["git", "ls-tree", "HEAD", "--", RULES_FILE],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    m = re.fullmatch(rf"[0-7]{{6}} blob ([0-9a-f]{{40}})\t{re.escape(RULES_FILE)}\n", out)
    return m.group(1) if m else None


def build_evidence(findings, sha, base_ref, rules_blob):
    return {
        "schema": EVIDENCE_SCHEMA,
        "status": "reviewed",
        "sha": sha,
        "base_ref": base_ref,
        "rules": {"path": RULES_FILE, "blob": rules_blob},
        "blocking": findings["blocking"],
        "findings": findings["findings"],
    } | ({"raise": findings["raise"]} if "raise" in findings else {})


def build_skipped_evidence(sha, base_ref, reason):
    return {
        "schema": EVIDENCE_SCHEMA,
        "status": "skipped",
        "sha": sha,
        "base_ref": base_ref,
        "reason": reason,
    }


def review_skip_reason(pr, files, event_name):
    """Why the review job runs no reviewer for this PR ('' = review it).

    `files-empty` is the one reason `prepare` does not record as a skip: it fails the
    job, since a PR that changes nothing is not "every file cosmetic" (#2222)."""
    if is_draft(pr):
        return "draft"
    if len(files) != pr.get("changed_files"):
        return "files-incomplete"
    if not files:
        return FILES_EMPTY
    if not classify_paths(changed_paths(files))["code"]:
        return "cosmetic"
    if event_name == "pull_request" and is_untrusted_author(pr):
        return "untrusted"
    return ""


def resolve_run_target(event, display_title, head_sha, pull_requests, default_branch):
    """(pr_number, head_sha) a completed review run was for, or None.

    A `pull_request` run resolves to the PR it lists into the default branch: the
    list holds every open PR on the run's head, in no promised order, and only a
    PR into the default branch has a `code-gate` to decide (#2024).
    """
    if event == "workflow_dispatch":
        m = RUN_TITLE.match(display_title or "")
        return (int(m.group(1)), m.group(2)) if m else None
    if event == "pull_request":
        for p in pull_requests or []:
            if (p.get("base") or {}).get("ref") == default_branch:
                return (p["number"], head_sha)
    return None


# --- run provenance and evidence ------------------------------------------


# Set on a dispatch run by `gather_entries` (never taken from the API payload):
# is the run's head commit the default branch's tip or one of its ancestors?
IN_DEFAULT_HISTORY = "_in_default_history"


def run_provenance(run, pr_number, head_sha, default_branch):
    """How this run binds to this PR at this SHA, through something it cannot forge.

    'bound': it is evidence. 'foreign-base': a `pull_request` run that lists this
    PR and also a PR into another base, so it may have run that base's copy of the
    workflow; it is evidence for no PR. '': it is not about this PR at this SHA.
    """
    if (run.get("path") or "").split("@")[0] != REVIEW_WORKFLOW:
        return ""
    event = run.get("event")
    if event == "pull_request":
        listed = run.get("pull_requests") or []
        if run.get("head_sha") != head_sha or not any(p.get("number") == pr_number for p in listed):
            return ""
        if any((p.get("base") or {}).get("ref") != default_branch for p in listed):
            return "foreign-base"
        return "bound"
    if event == "workflow_dispatch":
        m = RUN_TITLE.match(run.get("display_title") or "")
        if not m or int(m.group(1)) != pr_number or m.group(2) != head_sha:
            return ""
        return "bound" if run.get(IN_DEFAULT_HISTORY) is True else ""
    return ""


_WORST_FIRST = (
    "evidence-foreign-base",
    "evidence-sha-mismatch",
    "evidence-base-mismatch",
    "evidence-invalid",
    "evidence-blocking",
    "evidence-expired",
    "evidence-missing",
)

_EVIDENCE_MESSAGES = {
    "evidence-foreign-base": "A review run for this commit also lists an open PR into another base branch, so it may have run that branch's copy of the review workflow; it is evidence for no PR. Close or retarget that PR, or have a maintainer re-dispatch the review.",
    "evidence-pending": "A bound review run is not finished (or awaits approval). Wait for it, or approve/cancel it.",
    "evidence-sha-mismatch": "A review artifact is stamped for a different commit than the one evaluated. Re-dispatch the review.",
    "evidence-base-mismatch": "A review artifact was produced against a different base branch. Re-dispatch the review.",
    "evidence-invalid": "A review artifact is malformed. Re-dispatch the review.",
    "evidence-blocking": "A review run reported blocking findings for this commit; that stays in force for the SHA, across re-runs and after its artifact is gone. Fix them and push a new commit.",
    "evidence-unobserved": "A review attempt for this commit succeeded, but its evidence was deleted (a re-run) or expired before the gate read it, so it may have been blocking (or the gate's record for this commit is unreadable). This stays in force for the SHA; push a new commit.",
    "evidence-unreadable": "A review artifact could not be downloaded, so it may hide a blocking verdict. Re-run the verdict job.",
    "evidence-expired": "A review artifact has expired (90-day retention). Re-dispatch the review.",
    "evidence-missing": "A successful review run has no review-evidence-<attempt> artifact. Re-dispatch the review.",
    "evidence-none": (
        "No successful review run is bound to this commit. Push to trigger one, or "
        "re-dispatch the review. A push that lands while a review runs leaves that run "
        "superseded: wait for the run on the new head, or dispatch again with the new head_sha. "
        "Dispatch after the final push, with that push's head_sha; evidence for an "
        "earlier commit does not carry forward."
    ),
    "evidence-clean": "A bound review run carries clean evidence for this commit.",
    "evidence-partial": (
        "A bound review run carries clean evidence for this commit, but it did not read "
        "every changed file. Not reviewed:"
    ),
    "evidence-unreviewed": (
        "Nothing in this change could be read by the reviewer: no changed file's change "
        "is in the diff it reads (a binary, an image, or a diff too large to serve), so "
        "its clean result reviewed nothing. Split the PR or shrink the unreadable files, "
        "then push. Not reviewed:"
    ),
    "cosmetic": (
        "Every changed file is cosmetic, and a bound review run recorded that for this "
        "commit; no review needed."
    ),
}

# The codes a positive result from a bound review run earns. `evidence-partial` is a
# clean review that did not read every changed file: green, its summary names what
# was not read (#2300).
_GREEN_CODES = frozenset({"evidence-clean", "evidence-partial", "cosmetic"})

NO_COVERAGE_NOTE = "This review run recorded no coverage, so what it did not read is unknown."
MAX_SUMMARY_PATHS = 50
MAX_SUMMARY_PATH_CHARS = 200
_UNSAFE_IN_SPAN = re.compile(r"[\x00-\x1f\x7f]")


def _verdict(code):
    return Verdict(code in _GREEN_CODES, code, _EVIDENCE_MESSAGES[code])


def _span(path):
    """`path` as one Markdown code span: a backtick or a control character in it
    could close the span or start a new line of the summary."""
    shown = _UNSAFE_IN_SPAN.sub("?", path.replace("`", "'"))
    if len(shown) > MAX_SUMMARY_PATH_CHARS:
        shown = shown[:MAX_SUMMARY_PATH_CHARS] + "…"
    return f"`{shown}`"


def _read_nothing(cov):
    """Whether an incomplete record shows a change of which nothing was read: every
    changed path is stored as `no-patch` or `image`, so none of the change is in
    `changes.diff`. The other reasons mean only that no staged copy exists; the hunk
    is still in the diff, so such a path was read. Paths past the stored entries keep
    no reasons and count as read, and so does a path with nothing to read (an empty
    file, a pure rename): where the record cannot tell, the floor errs toward a
    green partial. A red here has no admin-merge case; its cure is a readable
    change in the same PR."""
    unread = sum(1 for e in cov["unreviewed"] if {"no-patch", "image"} & set(e["reasons"]))
    return cov["changed"] - unread <= 0


def _clean_verdict(records):
    """The verdict for clean evidence, given the coverage record of each clean
    artifact counted (None for one stamped before #2300)."""
    stored = [c for c in records if c is not None]
    incomplete = [c for c in stored if not c["complete"]]
    if not incomplete:
        if len(stored) < len(records):
            code = "evidence-clean"
            return Verdict(True, code, f"{_EVIDENCE_MESSAGES[code]} {NO_COVERAGE_NOTE}")
        return _verdict("evidence-clean")
    code = (
        "evidence-unreviewed" if any(_read_nothing(c) for c in incomplete) else "evidence-partial"
    )
    unread = {}
    for c in incomplete:
        for e in c["unreviewed"]:
            unread.setdefault(e["path"], e["reasons"])
    lines = [_EVIDENCE_MESSAGES[code]]
    lines += [
        f"- {_span(path)} — {', '.join(reasons)}"
        for path, reasons in list(unread.items())[:MAX_SUMMARY_PATHS]
    ]
    more = max(0, len(unread) - MAX_SUMMARY_PATHS) + max(c["truncated"] for c in incomplete)
    if more:
        lines.append(
            f"… and {more} more; the full list is in the review-evidence-<attempt> artifact."
        )
    return Verdict(code in _GREEN_CODES, code, "\n".join(lines))


def _judge_artifact(art, head_sha, base_ref):
    """'skipped', 'clean', or the red code for one artifact."""
    if not isinstance(art, dict):
        return "evidence-invalid"
    if art.get("status") == "skipped":
        return "skipped"
    if art.get("schema") != EVIDENCE_SCHEMA or art.get("status") != "reviewed":
        return "evidence-invalid"
    if validate_findings(art):
        return "evidence-invalid"
    if art.get("sha") != head_sha:
        return "evidence-sha-mismatch"
    if art.get("base_ref") != base_ref:
        return "evidence-base-mismatch"
    if art["blocking"]:
        return "evidence-blocking"
    # Checked only on a clean artifact: a bad record must not turn a sticky
    # blocking verdict into a supersedable `evidence-invalid` one.
    if "coverage" in art and not validate_coverage(art["coverage"]):
        return "evidence-invalid"
    return "clean"


def _is_cosmetic_marker(art, head_sha, base_ref):
    """Whether one artifact is the review run's nothing-to-review result for this
    commit: what `skip --reason cosmetic` uploads, stamped for this SHA and base (#2223).
    Any other skip, or one stamped for another commit, is no result at all."""
    return (
        isinstance(art, dict)
        and art.get("schema") == EVIDENCE_SCHEMA
        and art.get("status") == "skipped"
        and art.get("reason") == "cosmetic"
        and art.get("sha") == head_sha
        and art.get("base_ref") == base_ref
    )


def evaluate_evidence(entries, pr_number, head_sha, base_ref, default_branch, cosmetic=False):
    """The evidence half of the rule. `entries`: {run, artifact, state}, one per
    evidence artifact of a candidate run (see `load_entries`).

    `cosmetic`: the verdict's own classification found every changed file cosmetic.
    Only then does a bound run's cosmetic marker count, as the positive result a clean
    review is for code; it supersedes the same reds a clean run does and lifts neither
    a blocking nor an unreadable one. On a PR with code it is ignored like any skip."""
    reds = set()
    clean = []  # the coverage record of each clean artifact, None where it has none
    marked = 0
    for e in entries:
        run = e["run"]
        provenance = run_provenance(run, pr_number, head_sha, default_branch)
        if not provenance:
            continue
        if run.get("status") != "completed" or run.get("conclusion") == "action_required":
            return _verdict("evidence-pending")
        state = e.get("state")
        if state == "unreadable":
            reds.add("evidence-unreadable")
            continue
        if state == "expired":
            result = "evidence-expired"
        elif state != "ok" or e.get("artifact") is None:
            result = "evidence-missing"
        else:
            result = _judge_artifact(e["artifact"], head_sha, base_ref)
        if provenance == "foreign-base":
            # Its evidence cannot clear this PR; a blocking verdict it carries can
            # only be stricter, so that one still sticks.
            reds.add(
                "evidence-blocking" if result == "evidence-blocking" else "evidence-foreign-base"
            )
            continue
        if run.get("conclusion") != "success":
            # The run's latest attempt failed or was cancelled. Blocking evidence an
            # earlier attempt left still counts; nothing else from the run does.
            if result == "evidence-blocking":
                reds.add(result)
            continue
        if result == "clean":
            clean.append(e["artifact"].get("coverage"))
        elif result == "skipped":
            if cosmetic and _is_cosmetic_marker(e["artifact"], head_sha, base_ref):
                marked += 1
        else:
            reds.add(result)
    # Blocking is the one sticky red: a later clean run or attempt for the same SHA
    # cannot lift it, the fix is a new commit. An artifact that could not be read
    # might be a blocking one, so a clean run does not lift that either. Every other
    # red is a failure to produce evidence, not a verdict on the code, so a clean
    # run for the SHA supersedes it — that is what "re-dispatch the review" in its
    # message relies on.
    if "evidence-blocking" in reds:
        return _verdict("evidence-blocking")
    if "evidence-unreadable" in reds:
        return _verdict("evidence-unreadable")
    if clean:
        return _clean_verdict(clean)
    if marked:
        return _verdict("cosmetic")
    for code in _WORST_FIRST:
        if code in reds:
            return _verdict(code)
    return _verdict("evidence-none")


# --- the ledger: stickiness that outlives the artifact (#2062) ------------
#
# An artifact does not last: a re-run deletes the earlier attempts' artifacts and
# every artifact expires after 90 days. So the gate keeps its own record of what it
# has read for a SHA, in the `code-gate` check run it posts for that SHA (the
# hidden block below, in `output.text`). Only this App can write that check run,
# nobody can delete a check run, and a check run does not expire; a new commit gets
# a new check run, hence an empty ledger. The ledger holds the attempts already read
# (`<run id>:<attempt>`) and a sticky red, once one is due:
#   evidence-blocking    a blocking artifact was read for the SHA;
#   evidence-unobserved  an attempt succeeded, so it uploaded evidence, but the
#                        artifact was gone (deleted or expired) before any verdict
#                        read it: it may have been blocking.
# A sticky red overrides every other verdict for the SHA, verdict-error included.
# Ported from Osasuwu/like-current-song#250 (lcs#236).

LEDGER_VERSION = 1
LEDGER_MARKER = "<!-- code-gate-ledger "
LEDGER_RE = re.compile(r"<!-- code-gate-ledger (.*?) -->", re.S)
_STICKY_RANK = {None: 0, "evidence-unobserved": 1, "evidence-blocking": 2}


def empty_ledger():
    return {"v": LEDGER_VERSION, "sticky": None, "observed": []}


def observe(entries, pr_number, head_sha, base_ref, default_branch):
    """What these entries tell the ledger: the attempts read now (`seen`), the
    attempts whose evidence is gone (`unseen`), and whether any read is blocking;
    and, for the summary, each blocking attempt's artifact, in attempt order."""
    seen, unseen, blocking, found = set(), set(), False, []
    for e in entries:
        key = e.get("key")
        if not key or not run_provenance(e["run"], pr_number, head_sha, default_branch):
            continue
        state = e.get("state")
        if state == "ok":
            seen.add(key)
            if _judge_artifact(e["artifact"], head_sha, base_ref) == "evidence-blocking":
                blocking = True
                run_id, _, attempt = key.rpartition(":")
                if run_id.isdigit() and attempt.isdigit():  # display only: never raise here
                    found.append(
                        (int(run_id), int(attempt), e["run"].get("html_url"), e["artifact"])
                    )
        elif state in ("missing", "expired"):
            unseen.add(key)
    found.sort(key=lambda group: group[:2])
    return Observation(frozenset(seen), frozenset(unseen), blocking, tuple(found))


def parse_ledger(check):
    """The ledger carried by one of this App's check runs.

    No block: a check posted before the ledger existed; its title is the only
    record, and a blocking one stays sticky. A block that does not parse fails
    closed, as sticky `evidence-unobserved`.
    """
    output = check.get("output") or {}
    text = output.get("text") or ""
    if LEDGER_MARKER not in text:
        ledger = empty_ledger()
        if output.get("title") == f"{CHECK_NAME}: evidence-blocking":
            ledger["sticky"] = "evidence-blocking"
        return ledger
    m = LEDGER_RE.search(text)
    try:
        data = json.loads(m.group(1)) if m else None
    except ValueError:
        data = None
    if (
        not isinstance(data, dict)
        or data.get("v") != LEDGER_VERSION
        or data.get("sticky") not in _STICKY_RANK
        or not isinstance(data.get("observed"), list)
        or not all(isinstance(k, str) for k in data["observed"])
    ):
        return dict(empty_ledger(), sticky="evidence-unobserved")
    return {
        "v": LEDGER_VERSION,
        "sticky": data["sticky"],
        "observed": sorted(set(data["observed"])),
    }


def merge_ledgers(ledgers):
    """The strictest sticky and every attempt read, across this App's check runs."""
    merged = empty_ledger()
    observed = set()
    for ledger in ledgers:
        observed.update(ledger["observed"])
        if _STICKY_RANK[ledger["sticky"]] > _STICKY_RANK[merged["sticky"]]:
            merged["sticky"] = ledger["sticky"]
    merged["observed"] = sorted(observed)
    return merged


def apply_ledger(verdict, ledger, observation):
    """(the verdict to post, the ledger to write) after this evaluation."""
    observed = set(ledger["observed"]) | observation.seen
    sticky = ledger["sticky"]
    if observation.blocking:
        sticky = "evidence-blocking"
    elif sticky is None and observation.unseen - observed:
        sticky = "evidence-unobserved"
    new = {"v": LEDGER_VERSION, "sticky": sticky, "observed": sorted(observed)}
    return (_verdict(sticky) if sticky else verdict), new


def ledger_text(ledger):
    body = json.dumps(ledger, sort_keys=True, separators=(",", ":"))
    return f"<!-- code-gate-ledger {body} -->"


# --- the summary a blocked author reads ------------------------------------
#
# The check-run summary is the one copy of what blocked that whoever fixes the PR
# can always read through the API: a cloud agent session cannot download an
# artifact (its zip redirects to a blob-storage host the session's network
# refuses), and a job's step summary has no API. Ported from
# Osasuwu/like-current-song#261 and fitted to this repo's reply: the verdict and
# its reason, each fix, each code-wrong claim, each decision conflict, then any
# finding none of them names. Every string here was written by a reviewer that
# read untrusted PR content, so all of it is made inert and capped.

# GitHub rejects a check-run summary over 65535 characters. The budget is kept in
# UTF-8 bytes, never fewer than characters, with room left for the footer.
MAX_SUMMARY_BYTES = 60000
MAX_DESCRIPTION_CHARS = 500
MAX_FILE_CHARS = 300
_MD_PUNCT = re.compile(r"([!-/:-@\[-`{-~])")  # every ASCII punctuation character
_RUN_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/actions/runs/[0-9]+")
_NO_FINDINGS = (
    "What blocked is in no artifact this verdict could read (a re-run deleted it,"
    " or it expired); the ledger keeps the verdict in force for this commit."
)
_FULL_LIST = (
    "The full reply is in the `review-evidence-<attempt>` artifact of each Code review"
    " run for this commit."
)


def _bytes(text):
    return len(text.encode("utf-8"))


def _inert(text, limit):
    """(markdown-inert one-line text, whether it was cut): whitespace collapses,
    control and format characters (bidi overrides included) go, and every ASCII
    punctuation character is backslash-escaped, so no link, image, HTML, heading or
    code span survives."""
    text = " ".join(str(text).split())
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf"))
    cut = len(text) > limit
    if cut:
        text = text[: limit - 1] + "\u2026"
    text = _MD_PUNCT.sub(r"\\\1", text)
    # GitHub links @mentions and #refs after markdown is parsed, so an escape
    # does not stop them; a word joiner after the sign does.
    return text.replace("\\@", "\\@\u2060").replace("\\#", "\\#\u2060"), cut


def _class(value):
    return value if value in FINDING_CLASSES else "unknown"


def _blocking_lines(art):
    """[(line, cut)] for one blocking artifact. Display only: any shape is shown, never raised on."""
    review = art.get("review") if isinstance(art.get("review"), dict) else {}
    out, named = [], set()
    verdict = review.get("verdict")
    if verdict in VERDICTS:
        reason, cut = _inert(review.get("reason") or "", MAX_DESCRIPTION_CHARS)
        out.append((f"- verdict `{verdict}`: {reason or '(no reason given)'}", cut))
    for fix in review.get("fixes") or []:
        if not isinstance(fix, dict):
            continue
        file, c1 = _inert(fix.get("file"), MAX_FILE_CHARS)
        line = fix.get("line")
        where = f"{file}:{line}" if type(line) is int else file
        change, c2 = _inert(fix.get("change") or "", MAX_DESCRIPTION_CHARS)
        out.append(
            (
                f"- fix `{_class(fix.get('class'))}` \u00b7 {where} \u2014 {change or '(no change given)'}",
                c1 or c2,
            )
        )
        named.add((fix.get("class"), fix.get("file")))
    for claim in review.get("claims") or []:
        if not (isinstance(claim, dict) and claim.get("status") == "contradicted"):
            continue
        if claim.get("impact") != "code-wrong":
            continue
        said, c1 = _inert(claim.get("claim") or "", MAX_DESCRIPTION_CHARS)
        evidence, c2 = _inert(claim.get("evidence") or "", MAX_DESCRIPTION_CHARS)
        out.append((f"- contradicted claim `intent-vs-logic`: {said} \u2014 {evidence}", c1 or c2))
        m = CLAIM_EVIDENCE.search(str(claim.get("evidence") or ""))
        if m:
            named.add(("intent-vs-logic", m.group(1)))
    for conflict in review.get("conflicts") or []:
        if not isinstance(conflict, dict) or not isinstance(conflict.get("id"), str):
            continue
        cid, c1 = _inert(conflict["id"], MAX_FILE_CHARS)
        reason, c2 = _inert(conflict.get("reason") or "", MAX_DESCRIPTION_CHARS)
        out.append(
            (f"- decision conflict `requirement-semantics`: {cid} \u2014 {reason}", c1 or c2)
        )
        name = conflict["id"].split("#", 1)[0].removeprefix(DECISIONS_DIR + "/")
        named.add(("requirement-semantics", f"{DECISIONS_DIR}/{name}"))
    for finding in art.get("findings") or []:
        if not isinstance(finding, dict) or (finding.get("class"), finding.get("file")) in named:
            continue
        file, cut = _inert(finding.get("file"), MAX_FILE_CHARS)
        out.append((f"- `{_class(finding.get('class'))}` \u00b7 {file}", cut))
    return out


def _attempt_header(run_id, attempt, url):
    where = f"Review run {run_id}, attempt {attempt}"
    if isinstance(url, str) and _RUN_URL.fullmatch(url):
        where += f" ([log]({url}/attempts/{attempt}))"
    return f"{where}, artifact `{EVIDENCE_ARTIFACT}-{attempt}`:"


_UNLISTED = (
    "What blocked could not be listed here: the review record has a shape this"
    " summary does not render."
)


def verdict_summary(verdict, observation=None):
    """The check-run summary; never raises. It is built before the check run is
    written, so a raise would leave an earlier green standing for the SHA."""
    try:
        return _verdict_summary(verdict, observation)
    except Exception:  # display only: the verdict is already decided
        return f"{verdict.message}\n\n{_UNLISTED} {_FULL_LIST}"


def _verdict_summary(verdict, observation=None):
    """The check-run summary: the verdict's message, and for `evidence-blocking`
    what each blocking attempt found, within `MAX_SUMMARY_BYTES`; what is cut or
    left out is counted and the artifact named."""
    if verdict.code != "evidence-blocking":
        return verdict.message
    groups = observation.blocked_by if observation else ()
    if not groups:
        return f"{verdict.message}\n\n{_NO_FINDINGS}"
    lines = [verdict.message, "", "#### What blocked"]
    used = _bytes("\n".join(lines))
    budget = MAX_SUMMARY_BYTES - 1000  # the footer's room
    shown = total = 0
    cut = full = False
    for run_id, attempt, url, art in groups:
        header = ["", _attempt_header(run_id, attempt, url)]
        for line, short in _blocking_lines(art):
            total += 1
            if full:
                continue
            add = header + [line]
            cost = sum(_bytes(x) + 1 for x in add)
            if used + cost > budget:
                full = True
                continue
            lines += add
            used += cost
            header = []
            shown += 1
            cut = cut or short
    notes = []
    if cut:
        notes.append("Some lines above are cut short.")
    if total > shown:
        notes.append(f"{total - shown} more lines are not shown.")
    if notes:
        lines += ["", " ".join(notes + [_FULL_LIST])]
    return "\n".join(lines)


def evaluate_pr(pr, files, entries, default_branch):
    """The whole rule for one PR at its current head."""
    if is_draft(pr):
        return Verdict(False, "draft", "draft")
    if len(files) != pr.get("changed_files"):
        return Verdict(
            False,
            "files-incomplete",
            "The changed-file list is incomplete (the API serves at most 3000 files); "
            "the PR cannot be classified.",
        )
    if not files:
        return Verdict(False, FILES_EMPTY, "The PR changes no files.")
    paths = changed_paths(files)
    if is_gate_machinery(paths, pr["base"]["repo"]["full_name"]):
        return Verdict(
            False,
            "gate-machinery",
            "This PR changes the gate itself, so its own review cannot be trusted. "
            "A holder of the admin role merges it by review-blind admin-merge, outside any "
            "agent session, backed by a fresh-session /code-review posted with the final SHA.",
        )
    # An all-cosmetic PR is not green on that alone: it needs the bound review run's
    # own cosmetic marker for this SHA, so a review that never ran reads red (#2223).
    result = evaluate_evidence(
        entries,
        pr_number=pr["number"],
        head_sha=pr["head"]["sha"],
        base_ref=pr["base"]["ref"],
        default_branch=default_branch,
        cosmetic=not classify_paths(paths)["code"],
    )
    if result.code == "evidence-none" and is_untrusted_author(pr):
        return Verdict(
            False,
            "untrusted-needs-dispatch",
            "Fork and Dependabot PRs get no automatic review. A maintainer runs the "
            f"`{REVIEW_WORKFLOW}` workflow_dispatch with this `pr_number` and `head_sha` "
            "(environment `untrusted-review`). Dispatch after the final push: a later push "
            "supersedes the review, and the head_sha must be the one pushed last.",
        )
    return result


# --- GitHub API wrapper ---------------------------------------------------


def _github_client():
    """The shared client module, `github_client.py` beside this script.

    Loaded by file path on first use, from the API code paths only, so the
    subcommands that make no API call (`validate`, `check-tree`, `stamp`, `skip`,
    and `resolve` on an event; the scheduled sweep lists PRs) still run from this
    script alone under `python -I`."""
    name = "_jarvis_github_client"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).resolve().with_name("github_client.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(name, None)  # a half-built module must not be handed out next time
        raise
    return module


def _make_client(token):
    return _github_client().Client(token, user_agent="code-gate-verdict")


def sweep_targets(api, repo):
    """Every open PR into the default branch, at its head: what a schedule re-decides.

    Review evidence expires and its expiry fires no event, so a green resting on it
    would stand until the next push; the daily sweep re-decides it red (#2079). A
    listing that hits its page cap raises `ListingTruncated` and more PRs than one
    matrix holds raise RuntimeError: either way the sweep fails and sweeps none."""
    default_branch = api("GET", f"repos/{repo}")["default_branch"]
    open_prs = _github_client().paged(
        api,
        f"repos/{repo}/pulls?state=open&base={urllib.parse.quote(default_branch)}",
        max_pages=MAX_PR_PAGES,
    )
    if len(open_prs) > MAX_SWEEP_TARGETS:
        raise RuntimeError(
            f"{len(open_prs)} open PRs into {default_branch}: one sweep runs at most "
            f"{MAX_SWEEP_TARGETS} verdict jobs"
        )
    return sorted(
        ({"pr_number": p["number"], "head_sha": p["head"]["sha"]} for p in open_prs),
        key=lambda t: t["pr_number"],
    )


class UnreadableArtifact(Exception):
    """The artifact bytes are not the whole zip upload-artifact wrote: its verdict is unknown."""


def read_capped(resp, limit=MAX_ARTIFACT_BYTES):
    """The whole body, or raise. `HTTPResponse.read(amt)` returns a short body
    silently when the connection closes early, and a cut-off zip must not read as
    a merely malformed artifact (which a clean run lifts)."""
    body = resp.read(limit + 1)
    if len(body) > limit:
        raise UnreadableArtifact(f"artifact is over {limit} bytes")
    expected = (resp.headers.get("Content-Length") or "").strip()
    if expected.isdigit() and int(expected) != len(body):
        raise UnreadableArtifact(f"artifact body is {len(body)} of {expected} bytes")
    return body


def truncated_verdict(exc):
    return Verdict(
        False,
        "listing-truncated",
        f"A listing the verdict depends on is longer than it reads ({exc}). What it "
        "left unread could hold blocking evidence or a sticky red, so the verdict is "
        "red rather than decided on part of the list. See `listing-truncated` in "
        "docs/reference/github-repo-setup.md.",
    )


def dispatch_window_start(pr_created_at):
    """The earliest creation time a dispatch run carrying this PR's evidence can have."""
    created = datetime.datetime.strptime(pr_created_at, "%Y-%m-%dT%H:%M:%SZ")
    start = created - datetime.timedelta(days=DISPATCH_LOOKBACK_DAYS)
    return start.strftime("%Y-%m-%dT%H:%M:%SZ")


class HeadMovedError(RuntimeError):
    """The PR head changed while its snapshot was being read."""


def fetch_pr_snapshot(api, repo, number, before=None):
    """(pr, files) with a head check: a push landing mid-read is an error, not a mixed snapshot.

    `before` is a PR response the caller already holds; it saves one GET.
    """
    if before is None:
        before = api("GET", f"repos/{repo}/pulls/{number}")
    files = _github_client().paged(
        api, f"repos/{repo}/pulls/{number}/files", max_pages=MAX_FILE_PAGES
    )
    after = api("GET", f"repos/{repo}/pulls/{number}")
    if before["head"]["sha"] != after["head"]["sha"]:
        raise HeadMovedError("PR head moved while its files were being read")
    return after, files


class DispatchTargetError(Exception):
    """The review run was pointed at a PR or head that cannot be reviewed; the message names why."""


def _head_moved_message(pr, number, event_name, detail):
    # A pull_request run is superseded by the synchronize run on the new head, except for an
    # untrusted author: that run skips the review, so only a dispatch ever reviews it.
    if event_name == "workflow_dispatch":
        return f"PR #{number} {detail}: the head moved, dispatch again with the new head_sha"
    if is_untrusted_author(pr):
        return (
            f"PR #{number} {detail}: the head moved; a fork or Dependabot PR is reviewed only "
            "by a maintainer dispatch with the new head_sha"
        )
    return f"PR #{number} {detail}: the head moved, the run on the new head reviews it"


def _refuse_closed_target(pr, number):
    if pr.get("merged"):
        raise DispatchTargetError(f"PR #{number} is merged; there is nothing to review")
    if pr.get("state") != "open":
        raise DispatchTargetError(f"PR #{number} is closed; reopen it before dispatching a review")


def snapshot_review_target(api, repo, number, expected_head_sha, event_name):
    """fetch_pr_snapshot, with every way a review run can be mis-aimed turned into a named error.

    The PR itself is read first so a missing or moved target is refused before the file
    list is paged. A dispatch also refuses a closed or merged PR, on that first read and again
    on the final one, so a merge landing mid-read is not reviewed.
    """
    try:
        pr = api("GET", f"repos/{repo}/pulls/{number}")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise DispatchTargetError(
                f"PR #{number} was not found in {repo}: no such pull request "
                "(an issue number is not one), or the token cannot see it"
            ) from exc
        raise
    dispatch = event_name == "workflow_dispatch"
    if dispatch:
        _refuse_closed_target(pr, number)
    head_sha = pr["head"]["sha"]
    if expected_head_sha and expected_head_sha != head_sha:
        raise DispatchTargetError(
            _head_moved_message(
                pr, number, event_name, f"head is {head_sha}, this run was for {expected_head_sha}"
            )
        )
    try:
        after, files = fetch_pr_snapshot(api, repo, number, before=pr)
    except HeadMovedError as exc:
        raise DispatchTargetError(
            _head_moved_message(pr, number, event_name, "changed while its files were being read")
        ) from exc
    if dispatch:
        _refuse_closed_target(after, number)
    return after, files


def read_evidence_zip(blob):
    """The artifact object inside the downloaded zip.

    Bytes that are not a readable zip raise `UnreadableArtifact`: upload-artifact
    never writes one, so a cut-off or corrupt download is the cause, and its
    verdict is unknown. A readable zip whose evidence file is absent, oversized or
    not JSON becomes a malformed stub.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            try:
                info = z.getinfo(EVIDENCE_FILE)
            except KeyError:
                return {"status": "malformed"}
            if info.file_size > MAX_EVIDENCE_BYTES:
                return {"status": "malformed"}
            raw = z.read(info)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as exc:
        raise UnreadableArtifact(f"artifact zip is unreadable: {exc}") from exc
    try:
        return json.loads(raw)
    except ValueError:
        return {"status": "malformed"}


def load_entries(api, repo, run):
    """A candidate run's entries: one per attempt that left evidence, keyed
    `<run id>:<attempt>` for the ledger.

    State per entry: ok / unreadable (the download failed) for a live artifact;
    expired when the attempt's artifact is listed but expired; missing when it is
    not listed at all although the attempt succeeded. The upload is the review
    job's last step, so an attempt that succeeded uploaded evidence, and a re-run
    deletes it (mim#251); an attempt that did not succeed left none and has no
    entry. A completed run is read whatever its conclusion: an earlier attempt's
    blocking artifact outlives a failed or cancelled re-run. A completed run with
    no entry at all yields one bare missing entry, as an unfinished run does.
    """
    bare = {"run": run, "artifact": None, "state": "missing"}
    if run.get("status") != "completed" or run.get("conclusion") == "action_required":
        return [bare]
    by_attempt = {}
    listing = f"repos/{repo}/actions/runs/{run['id']}/artifacts"
    for a in _github_client().paged(api, listing, key="artifacts"):
        m = EVIDENCE_ARTIFACT_NAME.fullmatch(a.get("name") or "")
        if m:
            by_attempt.setdefault(int(m.group(1)), []).append(a)
    latest = max([run.get("run_attempt") or 1, *by_attempt])
    entries = []
    for attempt in range(1, latest + 1):
        keyed = dict(bare, key=f"{run['id']}:{attempt}")
        arts = by_attempt.get(attempt, [])
        live = [a for a in arts if not a.get("expired")]
        if arts and not live:
            entries.append(dict(keyed, state="expired"))
            continue
        if not arts:
            if attempt == latest:
                concluded = run.get("conclusion")
            else:
                concluded = api(
                    "GET", f"repos/{repo}/actions/runs/{run['id']}/attempts/{attempt}"
                ).get("conclusion")
            if concluded == "success":
                entries.append(keyed)
            continue
        for a in live:
            try:
                artifact = read_evidence_zip(
                    api.download(f"repos/{repo}/actions/artifacts/{a['id']}/zip", read_capped)
                )
            except (OSError, http.client.HTTPException, UnreadableArtifact):
                # URLError/HTTPError, a timeout, a reset, a cut-off or corrupt body:
                # whatever the artifact said is unknown, so it must not read as
                # "missing" or "malformed", both of which a clean run lifts.
                entries.append(dict(keyed, state="unreadable"))
                continue
            entries.append(dict(keyed, artifact=artifact, state="ok"))
    return entries or [bare]


def gather_entries(api, repo, pr_number, head_sha, default_branch, pr_created_at):
    """Candidate runs for this PR/SHA, loaded only when they pass provenance."""
    base = f"repos/{repo}/actions/workflows/{REVIEW_WORKFLOW.rsplit('/', 1)[1]}/runs"
    # A malformed `created` filter returns 0 runs rather than a 422, so a format bug here
    # fails open silently; only the exact-string test pins it.
    since = urllib.parse.quote(">=" + dispatch_window_start(pr_created_at), safe="")
    queries = (
        f"head_sha={head_sha}",
        f"event=workflow_dispatch&branch={urllib.parse.quote(default_branch)}&created={since}",
    )
    seen = {}
    for q in queries:
        runs = _github_client().paged(
            api, f"{base}?{q}", key="workflow_runs", max_pages=MAX_RUN_PAGES
        )
        for run in runs:
            seen[run["id"]] = run
    entries = []
    for run in seen.values():
        # The history fact is always the compare's, whatever the payload carried: a
        # dispatch run that would be bound if in history gets it set here, and any
        # other run is never bound through it.
        if (
            run.get("event") == "workflow_dispatch"
            and run_provenance(
                {**run, IN_DEFAULT_HISTORY: True}, pr_number, head_sha, default_branch
            )
            == "bound"
        ):
            run[IN_DEFAULT_HISTORY] = in_default_history(
                api, repo, default_branch, run.get("head_sha") or ""
            )
        # A foreign-base run is loaded too: a blocking artifact it carries still sticks.
        if run_provenance(run, pr_number, head_sha, default_branch):
            entries.extend(load_entries(api, repo, run))
    return entries


def in_default_history(api, repo, default_branch, sha):
    """Is `sha` the default branch's tip or one of its ancestors? Holds after the
    branch moves on; false for a tag or any ref off that history."""
    try:
        cmp = api(
            "GET",
            f"repos/{repo}/compare/{urllib.parse.quote(default_branch)}...{sha}?per_page=1",
        )
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 422):  # unknown commit, or no common history
            return False
        raise
    return cmp.get("status") in ("behind", "identical")


def shared_head_verdict(pr, open_prs):
    """Red when another open PR into the same base has the same head SHA, else None.

    The check attaches to the commit, so two such PRs would overwrite each other's
    verdict and either could show the other's green (#2024). The conservative
    combination: the commit is red until one PR moves or closes.
    """
    others = sorted(
        p["number"]
        for p in open_prs
        if p["number"] != pr["number"]
        and p["head"]["sha"] == pr["head"]["sha"]
        and p["base"]["ref"] == pr["base"]["ref"]
    )
    if not others:
        return None
    listed = ", ".join(f"#{n}" for n in others)
    return Verdict(
        False,
        "shared-head",
        f"Open PR(s) {listed} into the same base have this same head commit, and the "
        "check belongs to the commit, so it cannot carry one verdict per PR. Close all "
        "but one, or push a distinct commit to each.",
    )


def _read_own_checks(api, repo, head_sha, app_id):
    """(this App's `code-gate` check runs for the SHA, their merged ledger, the
    `ListingTruncated` that cut the listing short or None)."""
    listing_truncated = _github_client().ListingTruncated  # bound before `try`: see cmd_verdict
    truncated = None
    try:
        existing = _github_client().paged(
            api,
            f"repos/{repo}/commits/{head_sha}/check-runs?check_name={CHECK_NAME}&filter=all",
            key="check_runs",
            max_pages=MAX_CHECK_PAGES,
        )
    except listing_truncated as exc:
        # A check of ours (and its sticky red) could sit past the cap: what was
        # read goes red, and a new red check is posted by the caller.
        existing, truncated = exc.items, exc
    # Only this App's check runs: another app's same-named check can neither lift
    # nor plant a sticky red.
    mine = [c for c in existing if str((c.get("app") or {}).get("id")) == str(app_id)]
    # The ledger merge stays inside this guarded read: a check of ours with a
    # malformed body is an unreadable listing, not an unguarded crash (#2085).
    return mine, merge_ledgers(parse_ledger(c) for c in mine), truncated


def _post_unreadable_listing(api, repo, head_sha, verdict, observation, exc):
    """POST a new red `verdict-error` check when this App's own check runs could
    not be read (#2081): unread, an earlier green one cannot be patched and would
    stay the latest. The ledger keeps only what this run saw: an attempt unseen
    now may be observed in a ledger that could not be read, and the next run that
    reads them works `evidence-unobserved` out. A failing POST is reported, not
    raised, so the listing's error stays the one the job fails with."""
    obs = observation or Observation(frozenset(), frozenset(), False)
    _, ledger = apply_ledger(
        verdict, empty_ledger(), Observation(obs.seen, frozenset(), obs.blocking)
    )
    output = {
        "title": f"{CHECK_NAME}: verdict-error",
        "summary": (
            f"The verdict could not read this SHA's `{CHECK_NAME}` check runs "
            f"({type(exc).__name__}: {str(exc)[:200]}), so it posted this new red check "
            "instead of updating them. Re-run the verdict job.\n\n"
            f"The verdict it had computed: `{verdict.code}` — {verdict.message}"
        ),
        "text": ledger_text(ledger),
    }
    _post_red(api, repo, head_sha, output)


def _post_red(api, repo, head_sha, output):
    """POST a new red `code-gate` check with `output`. A failing POST is reported
    as `::error::`, not raised, so the caller's error stays the one the job fails
    with."""
    try:
        api(
            "POST",
            f"repos/{repo}/check-runs",
            {
                "name": CHECK_NAME,
                "head_sha": head_sha,
                "status": "completed",
                "conclusion": "failure",
                "output": output,
            },
        )
    except Exception as post_exc:
        print(
            f"::error::the red {CHECK_NAME} check could not be posted "
            f"({type(post_exc).__name__}: {str(post_exc)[:200]}); an earlier "
            f"{CHECK_NAME} check may still stand for {head_sha}",
            file=sys.stderr,
        )


def post_check(api, repo, head_sha, verdict, app_id, observation=None):
    """PATCH this App's `code-gate` check runs for the SHA; create one only if
    none exists. The ledger they carry is merged, updated with `observation` and
    written back, and a sticky red it holds is what gets posted. A listing that
    cannot be read posts a new red check, then raises its error. A PATCH that
    fails on a red verdict posts a new red check carrying the merged ledger, then
    raises its error (an earlier green would otherwise stay the latest, #2085);
    on a green verdict it raises with nothing new posted. A red POST that fails
    is reported as `::error::` (an earlier check may still stand) and the
    original error is raised.

    Returns (how, the verdict posted)."""
    try:
        mine, merged, truncated = _read_own_checks(api, repo, head_sha, app_id)
    except Exception as exc:
        _post_unreadable_listing(api, repo, head_sha, verdict, observation, exc)
        raise
    verdict, ledger = apply_ledger(
        verdict,
        merged,
        observation or Observation(frozenset(), frozenset(), False),
    )
    if truncated is not None:
        verdict = truncated_verdict(truncated)
    output = {
        "title": f"{CHECK_NAME}: {verdict.code}",
        "summary": verdict_summary(verdict, observation),
        "text": ledger_text(ledger),
    }
    conclusion = "success" if verdict.green else "failure"
    try:
        for c in mine:
            api(
                "PATCH",
                f"repos/{repo}/check-runs/{c['id']}",
                {"status": "completed", "conclusion": conclusion, "output": output},
            )
    except Exception:
        if not verdict.green:
            _post_red(api, repo, head_sha, output)
        raise
    if mine and truncated is None:
        return "patched", verdict
    api(
        "POST",
        f"repos/{repo}/check-runs",
        {
            "name": CHECK_NAME,
            "head_sha": head_sha,
            "status": "completed",
            "conclusion": conclusion,
            "output": output,
        },
    )
    return "created", verdict


# --- head content for the reviewer ----------------------------------------


def safe_relpath(path):
    """A repo-relative path safe to join under a data directory, or None."""
    if not path or path.startswith("/") or "\\" in path or ":" in path.split("/")[0]:
        return None
    if any(part in ("", ".", "..") for part in path.split("/")):
        return None
    return path


def build_diff(files):
    """A unified diff assembled from the files API's per-file patches."""
    chunks = []
    for f in files:
        patch = f.get("patch")
        if not patch:
            continue
        new, old = f["filename"], f.get("previous_filename") or f["filename"]
        status = f.get("status")
        old_hdr = "/dev/null" if status == "added" else f"a/{old}"
        new_hdr = "/dev/null" if status == "removed" else f"b/{new}"
        chunks.append(f"diff --git a/{old} b/{new}\n--- {old_hdr}\n+++ {new_hdr}\n{patch}\n")
    return "".join(chunks)


def _missing_patch(f, staged_size):
    """Whether a file's change has content that `changes.diff` leaves out.

    The files API gives no patch for a binary file (and reports `changes: 0` for it),
    for an empty file, for a pure rename or mode change, and for a diff too large to
    serve. Only the first and the last hide content: an empty staged blob or a change
    of name or mode alone has nothing to read, and a removed file with no line count
    removed nothing anyone reads."""
    if f.get("patch"):
        return False
    status = f.get("status")
    changes = f.get("changes") or 0
    if status in ("renamed", "copied", "changed") and changes == 0:
        return False
    if status == "removed":
        return changes != 0
    return staged_size != 0


def coverage_record(files, unread):
    """The coverage record of one review input: `unread` is [(path, reasons)] in file
    order. Complete when no path is unread for a reason other than `image`."""
    stored = [
        {"path": _cap_path(path), "reasons": reasons}
        for path, reasons in unread[:MAX_COVERAGE_ENTRIES]
    ]
    truncated = len(unread) - len(stored)
    return {
        "complete": truncated == 0 and all(e["reasons"] == ["image"] for e in stored),
        "changed": len(files),
        "additions": sum(f.get("additions") or 0 for f in files),
        "deletions": sum(f.get("deletions") or 0 for f in files),
        "unreviewed": stored,
        "truncated": truncated,
    }


def write_head_data(api, head_repo, files, out_dir):
    """Head-side content into `out_dir/<path>.pr` plus `changes.diff`, `changes.txt` and
    the coverage record `coverage.json`; returns the sha256 hex of `coverage.json`.

    Nothing is written under a name the harness would treat as config (`.claude/...`):
    the `.pr` suffix and the foreign root keep PR-controlled files inert.
    """
    os.makedirs(out_dir, exist_ok=True)
    manifest = []
    unread = []
    total = 0
    fetched = 0
    for f in files:
        name = f["filename"]
        status = f.get("status")
        note = status
        rel = safe_relpath(name)
        staged = None  # the staged blob's size, when one was staged
        reason = None  # why the head content was not staged
        if status == "removed":
            pass
        elif rel is None:
            note = f"{status} (unsafe path, not fetched)"
            reason = "unsafe-path"
        elif name.endswith(_IMAGE_EXT):
            note = f"{status} (image, not fetched)"
            reason = "image"
        elif fetched >= MAX_HEAD_FILES or not f.get("sha"):
            note = f"{status} (not fetched: limit)"
            reason = "file-limit" if fetched >= MAX_HEAD_FILES else "no-blob"
        else:
            blob = api("GET", f"repos/{head_repo}/git/blobs/{f['sha']}")
            size = blob.get("size", 0)
            if size > MAX_HEAD_FILE_BYTES or total + size > MAX_HEAD_TOTAL_BYTES:
                note = f"{status} (not fetched: {size} bytes)"
                reason = "size-limit"
            else:
                target = os.path.join(out_dir, *rel.split("/")) + ".pr"
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with open(target, "wb") as fh:
                    fh.write(base64.b64decode(blob["content"]))
                total += size
                fetched += 1
                staged = size
        reasons = []
        if reason != "image" and _missing_patch(f, staged):
            note = f"{note} (not in diff)"
            reasons.append("no-patch")
        if reason:
            reasons.append(reason)
        if reasons:
            unread.append((name, reasons))
        prev = f.get("previous_filename")
        manifest.append(f"{note}\t{name}" + (f"\t(was {prev})" if prev else ""))
    with open(os.path.join(out_dir, "changes.diff"), "w", encoding="utf-8") as fh:
        fh.write(build_diff(files))
    with open(os.path.join(out_dir, "changes.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(manifest) + "\n")
    data = (json.dumps(coverage_record(files, unread), indent=2) + "\n").encode("utf-8")
    with open(os.path.join(out_dir, COVERAGE_FILE), "wb") as fh:
        fh.write(data)
    return hashlib.sha256(data).hexdigest()


# --- CLI -------------------------------------------------------------------


def _output(name, value):
    value = str(value).replace("\r", " ").replace("\n", " ")
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")
    print(f"{name}={value}")


def _summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def cmd_prepare(args):
    """Review job: snapshot the PR, decide skip/review, stage head content."""
    repo = os.environ["GITHUB_REPOSITORY"]
    api = args.make_client(os.environ["GH_TOKEN"])
    try:
        pr, files = snapshot_review_target(
            api,
            repo,
            int(os.environ["PR_NUMBER"]),
            os.environ.get("EXPECTED_HEAD_SHA", ""),
            os.environ["EVENT_NAME"],
        )
    except DispatchTargetError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        _summary(f"**Review not run:** {exc}")
        return 1
    head_sha = pr["head"]["sha"]
    reason = review_skip_reason(pr, files, os.environ["EVENT_NAME"])
    if reason == FILES_EMPTY:
        # A skip is a green run with nothing checked; the verdict is red on it already
        # (`evaluate_pr`), and the review run says so too (#2222, failure-class row 5).
        message = (
            "the PR changes no files, so there is nothing to review; an empty input is not a pass"
        )
        print(f"::error::{message}", file=sys.stderr)
        _summary(f"**Review not run:** {message}")
        return 1
    rules_blob = None
    if not reason:
        rules_blob = review_rules_blob()
        if rules_blob is None:
            message = f"the base commit has no {RULES_FILE}, so there are no review rules to run"
            print(f"::error::{message}", file=sys.stderr)
            _summary(f"**Review not run:** {message}")
            return 1
    _output("head_sha", head_sha)
    _output("base_ref", pr["base"]["ref"])
    _output("skip_reason", reason)
    if not reason:
        _output("rules_blob", rules_blob)
        _output(
            "coverage_sha256",
            write_head_data(api, pr["head"]["repo"]["full_name"], files, args.head_dir),
        )
    return 0


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def cmd_validate(args):
    errors, _ = validate_reply(_read_json(args.findings), args.decisions)
    for e in errors:
        print(f"invalid reply: {e}", file=sys.stderr)
    return 1 if errors else 0


def cmd_check_tree(args):
    out = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    dirty = check_clean_tree(out, args.findings)
    for path in dirty:
        print(f"workspace modified during review: {path}", file=sys.stderr)
    return 1 if dirty else 0


def _write_evidence(obj, out):
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=2)
        fh.write("\n")


def cmd_stamp(args):
    errors, review = validate_reply(_read_json(args.findings), args.decisions)
    if errors:
        print("refusing to stamp an invalid reply", file=sys.stderr)
        return 1
    rules_blob = os.environ.get("RULES_BLOB", "")
    if not BLOB_SHA.fullmatch(rules_blob):
        print(f"refusing to stamp: RULES_BLOB {rules_blob!r} is not a blob SHA", file=sys.stderr)
        return 1
    model = os.environ.get("MODEL", "")
    if not MODEL_NAME.fullmatch(model):
        print(f"refusing to stamp: MODEL {model!r} is not a model name", file=sys.stderr)
        return 1
    coverage = _read_coverage(args.coverage, os.environ.get("COVERAGE_SHA256", ""))
    if coverage is None:
        return 1
    findings = {"blocking": derive_blocking(review), "findings": derive_findings(review)}
    if "raise" in review:
        findings["raise"] = review["raise"]
    record = {"prompt": REVIEW_PROMPT, "model": model} | {
        k: review[k]
        for k in (
            "verdict",
            "sure",
            "reason",
            "fixes",
            "risks",
            "claims",
            "conflicts",
            "dropped_conflicts",
            "findings",  # the reply's own, kept even when they do not block
        )
    }
    evidence = build_evidence(findings, os.environ["HEAD_SHA"], os.environ["BASE_REF"], rules_blob)
    _write_evidence(evidence | {"review": record, "coverage": coverage}, args.out)
    return 0


def _read_coverage(path, digest):
    """The coverage record `prepare` wrote, or None (with the reason on stderr) when it
    is missing, malformed, or not the file whose digest `prepare` fixed before the
    reviewer ran: the reviewer can write `.pr-head/`, so the digest is the trust anchor."""
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        print(f"refusing to stamp: COVERAGE_SHA256 {digest!r} is not a sha256", file=sys.stderr)
        return None
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        print(f"refusing to stamp: no coverage record ({exc})", file=sys.stderr)
        return None
    if hashlib.sha256(data).hexdigest() != digest:
        print("refusing to stamp: the coverage record changed after prepare", file=sys.stderr)
        return None
    try:
        cov = json.loads(data)
    except ValueError:
        cov = None
    if not validate_coverage(cov):
        print("refusing to stamp: the coverage record is malformed", file=sys.stderr)
        return None
    return cov


def cmd_skip(args):
    _write_evidence(
        build_skipped_evidence(os.environ["HEAD_SHA"], os.environ["BASE_REF"], args.reason),
        args.out,
    )
    return 0


def cmd_resolve(args):
    """Verdict workflow: which PRs and SHAs does this event concern?

    One `targets` output, a JSON list of `{pr_number, head_sha}` the verdict job
    runs once per entry of."""
    event = os.environ["EVENT_NAME"]
    if event == "schedule":
        targets = sweep_targets(
            args.make_client(os.environ["GH_TOKEN"]), os.environ["GITHUB_REPOSITORY"]
        )
        print(f"sweeping {len(targets)} open PR(s)")
        _output("targets", json.dumps(targets, separators=(",", ":")))
        return 0
    if event == "pull_request_target":
        target = (int(os.environ["PR_NUMBER"]), os.environ["HEAD_SHA"])
    else:
        target = resolve_run_target(
            os.environ["RUN_EVENT"],
            os.environ.get("RUN_TITLE", ""),
            os.environ.get("RUN_HEAD_SHA", ""),
            json.loads(os.environ.get("RUN_PULL_REQUESTS") or "[]"),
            os.environ["DEFAULT_BRANCH"],
        )
    if target is None:
        print("event is not bound to a PR; nothing to evaluate")
        targets = []
    else:
        targets = [{"pr_number": target[0], "head_sha": target[1]}]
    _output("targets", json.dumps(targets, separators=(",", ":")))
    return 0


def cmd_verdict(args):
    repo = os.environ["GITHUB_REPOSITORY"]
    head_sha = os.environ["HEAD_SHA"]
    read = args.make_client(os.environ["GH_TOKEN"])
    number = int(os.environ["PR_NUMBER"])
    failure = None
    observation = None
    # Bound before `try`: a loader evaluated inside an `except` expression would,
    # on failing, replace the exception being matched and skip `except Exception`.
    listing_truncated = _github_client().ListingTruncated
    try:
        pr, files = fetch_pr_snapshot(read, repo, number)
        if pr["head"]["sha"] != head_sha:
            print("PR head moved past the event's SHA; the newer SHA has its own evaluation")
            return 0
        default_branch = read("GET", f"repos/{repo}")["default_branch"]
        if pr["base"]["ref"] != default_branch:
            # The check belongs to the commit: a verdict for this PR would land on a
            # PR into the default branch that shares the head (#2024).
            print(f"PR is into {pr['base']['ref']}, not {default_branch}; no verdict to post")
            return 0
        open_prs = _github_client().paged(
            read,
            f"repos/{repo}/pulls?state=open&base={urllib.parse.quote(default_branch)}",
            max_pages=MAX_PR_PAGES,
        )
        verdict = shared_head_verdict(pr, open_prs)
        if verdict is None:
            entries = gather_entries(read, repo, number, head_sha, default_branch, pr["created_at"])
            observation = observe(entries, number, head_sha, pr["base"]["ref"], default_branch)
            verdict = evaluate_pr(pr, files, entries, default_branch)
    except HeadMovedError:
        print("PR head moved while its files were being read; the newer SHA has its own evaluation")
        return 0
    except listing_truncated as exc:
        failure = exc
        verdict = truncated_verdict(exc)
    except Exception as exc:
        # Fail closed: a crash must not leave an earlier green check standing for
        # this SHA (attempt 1 clean, the re-run blocking, its listing reset).
        failure = exc
        verdict = Verdict(
            False,
            "verdict-error",
            f"The verdict could not be computed ({type(exc).__name__}: {str(exc)[:200]}). "
            "Re-run the verdict job.",
        )
    # The ledger (see `apply_ledger`) is read and written even on a crash: a
    # verdict-error must not erase a sticky red.
    try:
        how, verdict = post_check(
            args.make_client(os.environ["GATE_TOKEN"]),
            repo,
            head_sha,
            verdict,
            os.environ["GATE_APP_ID"],
            observation,
        )
    except Exception as exc:
        if failure is None:
            raise
        # The check write failed too: the job's error keeps the crash it was posting.
        raise exc from failure
    _summary(
        f"### {CHECK_NAME}: {'green' if verdict.green else 'red'} — `{verdict.code}`\n\n"
        + verdict_summary(verdict, observation)
    )
    print(f"{CHECK_NAME} {how}: green={verdict.green} code={verdict.code}")
    if failure is not None:
        raise failure
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--head-dir", default=".pr-head")
    p.set_defaults(fn=cmd_prepare)
    p = sub.add_parser("validate")
    p.add_argument("--findings", required=True)
    p.add_argument("--decisions", default=DECISIONS_DIR)
    p.set_defaults(fn=cmd_validate)
    p = sub.add_parser("check-tree")
    p.add_argument("--findings", required=True)
    p.set_defaults(fn=cmd_check_tree)
    p = sub.add_parser("stamp")
    p.add_argument("--findings", required=True)
    p.add_argument("--decisions", default=DECISIONS_DIR)
    p.add_argument("--out", default=EVIDENCE_FILE)
    p.add_argument("--coverage", default=f".pr-head/{COVERAGE_FILE}")
    p.set_defaults(fn=cmd_stamp)
    p = sub.add_parser("skip")
    p.add_argument("--reason", required=True)
    p.add_argument("--out", default=EVIDENCE_FILE)
    p.set_defaults(fn=cmd_skip)
    sub.add_parser("resolve").set_defaults(fn=cmd_resolve)
    sub.add_parser("verdict").set_defaults(fn=cmd_verdict)
    parser.set_defaults(make_client=_make_client)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
