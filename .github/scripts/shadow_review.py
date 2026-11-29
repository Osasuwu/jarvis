#!/usr/bin/env python3
"""Helper for the shadow review (#2233): a claims-check review that runs after
code-gate on the same head and decides nothing.

`.github/workflows/shadow-review.yml` calls it; it never feeds code-gate's
verdict (which reads only runs of `.github/workflows/code-review.yml`). Stdlib
only, run as `python -I`. Each subcommand is a pure function plus a thin CLI:

- `target`   bind the triggering Code Review run to `{pr, head_sha, base_sha}`
             and check code-gate actually reviewed that head;
- `cap`      AutoCraft's rate cap: at most 3 Opus legs per PR per UTC day and
             120 minutes between them, read from this workflow's own runs;
- `stamp`    validate a leg's reply and stamp it with its PR, SHAs, model and cost;
- `record`   pair code-gate's findings and cost with each leg's result.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = 1
PROMPT_VERSION = "claims-v1"
MODELS = ("opus", "sonnet")
VERDICTS = ("take", "take-fix", "hold", "close")
CLAIM_STATUSES = ("verified", "contradicted", "unverified")
IMPACTS = ("code-wrong", "description-only", "unknown")
EVIDENCE = re.compile(r"[\w./-]+:\d+")
SHA = re.compile(r"[0-9a-f]{40}")
WORKFLOW_FILE = "shadow-review.yml"
TITLE = re.compile(r"Shadow review PR #(\d+) @ [0-9a-f]{40}")
CAPPED_JOB = "review (opus)"
REVIEW_STEP = "Run shadow review"
LEG_ARTIFACT = re.compile(r"shadow-review-pr(\d+)-(\w+)-(\d+)")
DAILY_CAP = 3
MIN_GAP = timedelta(minutes=120)
DECISIONS_PREFIX = "docs/decisions/"
COST_KEYS = ("total_cost_usd", "num_turns", "duration_ms", "usage")


# --- validate ---------------------------------------------------------------------


def _headings(path):
    return {
        line[4:].strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.startswith("### ")
    }


def _conflict_exists(conflict_id, decisions_root):
    """Does `<file under docs/decisions>#<### heading>` name a real decision?"""
    if not isinstance(conflict_id, str) or "#" not in conflict_id:
        return False
    rel, heading = conflict_id.split("#", 1)
    rel = rel.removeprefix(DECISIONS_PREFIX)
    root = Path(decisions_root).resolve()
    path = (root / rel).resolve()
    if root not in path.parents or path.suffix != ".md" or not path.is_file():
        return False
    return heading.strip() in _headings(path)


def _claim(claim):
    if not isinstance(claim, dict):
        return {"claim": str(claim), "status": "unverified", "impact": "unknown"}
    claim = dict(claim)
    status = claim.get("status")
    if not EVIDENCE.search(str(claim.get("evidence") or "")) or status not in CLAIM_STATUSES:
        claim["status"] = "unverified"
        claim["impact"] = "unknown"
    elif status != "verified" and claim.get("impact") not in IMPACTS:
        claim["impact"] = "unknown"
    return claim


def validate(reply, decisions_root):
    """`(errors, review)`: the schema errors, and the review with its evidence rules
    applied (claims without `path:line` evidence become unverified/unknown, conflicts
    that name no real decision heading are dropped). `review` is None on any error."""
    if not isinstance(reply, dict):
        return ["the reply is not one JSON object"], None
    errors = []
    if reply.get("verdict") not in VERDICTS:
        errors.append(f"verdict must be one of {', '.join(VERDICTS)}")
    if not isinstance(reply.get("sure"), bool):
        errors.append("sure must be true or false")
    fixes = reply.get("fixes", [])
    if not isinstance(fixes, list):
        errors.append("fixes must be a list")
        fixes = []
    if reply.get("verdict") == "take-fix" and not fixes:
        errors.append("a take-fix verdict needs at least one fix")
    for i, fix in enumerate(fixes, 1):
        line = fix.get("line") if isinstance(fix, dict) else None
        if (
            not isinstance(fix, dict)
            or not isinstance(fix.get("file"), str)
            or not isinstance(line, int)
            or isinstance(line, bool)
        ):
            errors.append(f"fix {i} needs a file and an integer line")
    for key in ("claims", "conflicts", "risks"):
        if not isinstance(reply.get(key, []), list):
            errors.append(f"{key} must be a list")
    if errors:
        return errors, None
    review = dict(reply)
    review["fixes"] = fixes
    review["claims"] = [_claim(c) for c in reply.get("claims", [])]
    conflicts = reply.get("conflicts", [])
    kept = [
        c
        for c in conflicts
        if isinstance(c, dict) and _conflict_exists(c.get("id"), decisions_root)
    ]
    review["conflicts"] = kept
    review["dropped_conflicts"] = len(conflicts) - len(kept)
    return [], review


# --- cost -------------------------------------------------------------------------


def cost(execution_file):
    """Cost fields of the last `result` message of a claude-code-action execution
    log; every field null when the log or its result message is missing."""
    empty = dict.fromkeys(COST_KEYS)
    try:
        messages = json.loads(Path(execution_file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    if not isinstance(messages, list):
        return empty
    results = [m for m in messages if isinstance(m, dict) and m.get("type") == "result"]
    if not results:
        return empty
    return {key: results[-1].get(key) for key in COST_KEYS}


# --- target -----------------------------------------------------------------------


def pick_target(targets, pull_requests, title_pr=None):
    """`(pr, head_sha, base_sha)` for code-gate's resolved target, base from the
    triggering run's `pull_requests[]`; None unless both SHAs are full and, when
    `title_pr` is given, the run-name names the same PR (the cap counts by it)."""
    if len(targets) != 1:
        return None
    pr, head = targets[0].get("pr_number"), targets[0].get("head_sha")
    if title_pr is not None and str(pr) != str(title_pr):
        return None
    for entry in pull_requests:
        if entry.get("number") == pr:
            base = (entry.get("base") or {}).get("sha")
            if isinstance(head, str) and isinstance(base, str):
                if SHA.fullmatch(head) and SHA.fullmatch(base):
                    return pr, head, base
    return None


def evidence_reason(path, head_sha):
    """Why this head is not shadowed ('' = shadow it): only a head code-gate
    reviewed is compared, so a skipped or missing review has nothing to pair."""
    try:
        evidence = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "code-gate left no evidence"
    if not isinstance(evidence, dict):
        return "code-gate left no evidence"
    if evidence.get("status") != "reviewed":
        return f"code-gate skipped this head ({evidence.get('reason', 'no reason')})"
    if evidence.get("sha") != head_sha:
        return "code-gate's evidence is for another head"
    return ""


# --- cap --------------------------------------------------------------------------


def _parse_time(value):
    if not value:
        return None
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def prior_runs(runs, pr, current_run_id):
    """This PR's earlier shadow runs, recognised by the run-name."""
    kept = []
    for run in runs:
        match = TITLE.fullmatch(run.get("display_title") or "")
        if match and int(match.group(1)) == pr and run.get("id") != current_run_id:
            kept.append(run)
    return kept


def cap_decision(runs, jobs, *, pr, now, current_run_id):
    """Why this run skips under the cap ('' = it may run). A prior run counts when
    the reviewer step of its `review (opus)` job started and was not skipped: a leg
    that stopped in `prepare` (the head moved) spent nothing and takes no slot."""
    starts = []
    for run in prior_runs(runs, pr, current_run_id):
        for job in jobs.get(run["id"], []):
            if job.get("name") != CAPPED_JOB:
                continue
            for step in job.get("steps") or []:
                started = _parse_time(step.get("started_at"))
                if (
                    step.get("name") == REVIEW_STEP
                    and started
                    and step.get("conclusion") != "skipped"
                ):
                    starts.append(started)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    today = [s for s in starts if s >= midnight]
    if len(today) >= DAILY_CAP:
        return f"{len(today)} shadow reviews of PR #{pr} already ran today (UTC)"
    if starts:
        gap = now - max(starts)
        if gap < MIN_GAP:
            minutes = int(gap.total_seconds() // 60)
            return (
                f"the last shadow review of PR #{pr} started {minutes} minutes ago"
                f" (< {int(MIN_GAP.total_seconds() // 60)})"
            )
    return ""


def cap_since(now):
    """The first UTC date whose runs the cap must list: the gap may reach back
    across midnight into yesterday."""
    return (now - MIN_GAP).strftime("%Y-%m-%d")


# --- stamp and record ---------------------------------------------------------------


def stamp(reply, decisions_root, *, pr, head_sha, base_sha, model, cost, tree_clean=True):
    """The leg's artifact. A reply written beside other workspace changes is not
    trusted as the reviewer's own and is recorded invalid, with its cost."""
    errors, review = validate(reply, decisions_root)
    if not tree_clean:
        errors.append("the workspace changed during the review")
        review = None
    return {
        "schema": SCHEMA,
        "pr": pr,
        "head_sha": head_sha,
        "base_sha": base_sha,
        "model": model,
        "prompt": PROMPT_VERSION,
        "status": "invalid" if errors else "reviewed",
        "errors": errors,
        "review": review,
        "cost": cost,
    }


def _usd(value):
    return "-" if value is None else format(value, "g")


def record(*, pr, head_sha, run_id, attempt, evidence, gate_cost, legs):
    """The per-PR record pairing code-gate with each leg, and its summary table."""
    rec = {
        "schema": SCHEMA,
        "pr": pr,
        "head_sha": head_sha,
        "code_gate": {
            "run_id": run_id,
            "attempt": attempt,
            "blocking": evidence.get("blocking"),
            "findings": evidence.get("findings", []),
            "cost": gate_cost,
        },
        "legs": {leg["model"]: leg for leg in legs},
    }
    if evidence.get("status") == "reviewed":
        gate_verdict = "blocking" if evidence.get("blocking") else "passing"
        gate_findings = f"{len(rec['code_gate']['findings'])} finding(s)"
    else:
        gate_verdict, gate_findings = "missing", "-"
    rows = [
        "| variant | verdict | findings | claims | conflicts | cost USD |",
        "|---|---|---|---|---|---|",
        f"| code-gate | {gate_verdict} | {gate_findings}"
        f" | - | - | {_usd((gate_cost or {}).get('total_cost_usd'))} |",
    ]
    for leg in legs:
        leg_cost = _usd((leg.get("cost") or {}).get("total_cost_usd"))
        review = leg.get("review")
        if leg.get("status") != "reviewed" or not review:
            rows.append(
                f"| {leg['model']} | {leg.get('status', 'missing')} | - | - | - | {leg_cost} |"
            )
            continue
        claims = review.get("claims", [])
        contradicted = sum(1 for c in claims if c.get("status") == "contradicted")
        rows.append(
            f"| {leg['model']} | {review['verdict']} | - | {contradicted} contradicted / {len(claims)}"
            f" | {len(review.get('conflicts', []))} | {leg_cost} |"
        )
    return rec, "\n".join(rows) + "\n"


def latest_legs(legs_dir, *, pr):
    """Each model's leg from its newest attempt. "Re-run failed jobs" leaves a leg
    that passed under its attempt-1 artifact while the re-run leg uploads anew."""
    newest = {}
    for path in Path(legs_dir).glob("*/shadow-*.json"):
        match = LEG_ARTIFACT.fullmatch(path.parent.name)
        if not match or int(match.group(1)) != pr:
            continue
        model, attempt = match.group(2), int(match.group(3))
        if model in MODELS and attempt > newest.get(model, (0, None))[0]:
            newest[model] = (attempt, path)
    legs = {}
    for model in MODELS:
        leg = _read_json(newest[model][1]) if model in newest else None
        legs[model] = leg if isinstance(leg, dict) else {"model": model, "status": "missing"}
    return legs


# --- CLI ----------------------------------------------------------------------------


def _output(name, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as out:
            out.write(f"{name}={value}\n")
    print(f"{name}={value}")


def _summary(text):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as out:
            out.write(text)
    print(text)


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _github_client():
    """The shared client `github_client.py` beside this script, loaded by path."""
    name = "_jarvis_github_client"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).resolve().with_name("github_client.py")
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def cmd_target(args):
    targets = json.loads(os.environ.get("TARGETS") or "[]")
    pull_requests = json.loads(os.environ.get("RUN_PULL_REQUESTS") or "[]")
    bound = pick_target(targets, pull_requests, os.environ.get("TITLE_PR", ""))
    if bound is None:
        _output("skip_reason", "the Code Review run is not bound to one PR with full SHAs")
        return 0
    pr, head, base = bound
    reason = evidence_reason(args.evidence, head)
    _output("pr", str(pr))
    _output("head_sha", head)
    _output("base_sha", base)
    _output("skip_reason", reason)
    return 0


def cmd_cap(args):
    gh = _github_client()
    api = gh.Client(os.environ["GH_TOKEN"], user_agent="shadow-review")
    repo = os.environ["GITHUB_REPOSITORY"]
    now = datetime.now(timezone.utc)
    query = urllib.parse.quote(f">={cap_since(now)}")
    runs = gh.paged(
        api, f"repos/{repo}/actions/workflows/{WORKFLOW_FILE}/runs?created={query}", "workflow_runs"
    )
    current = int(os.environ["GITHUB_RUN_ID"])
    jobs = {
        run["id"]: gh.paged(api, f"repos/{repo}/actions/runs/{run['id']}/jobs", "jobs")
        for run in prior_runs(runs, args.pr, current)
    }
    _output("skip_reason", cap_decision(runs, jobs, pr=args.pr, now=now, current_run_id=current))
    return 0


def cmd_stamp(args):
    raw = _read_json(args.reply)
    out = stamp(
        raw if raw is not None else "unreadable",
        args.decisions,
        pr=args.pr,
        head_sha=args.head_sha,
        base_sha=args.base_sha,
        model=args.model,
        cost=cost(args.execution_file) if args.execution_file else cost(""),
        tree_clean=not args.tree_dirty,
    )
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for error in out["errors"]:
        print(f"- {error}")
    _output("status", out["status"])
    return 0


def cmd_record(args):
    legs = list(latest_legs(args.legs_dir, pr=args.pr).values())
    evidence = _read_json(args.evidence) or {}
    gate_logs = sorted(Path(args.gate_log_dir).glob("**/*.json")) if args.gate_log_dir else []
    rec, table = record(
        pr=args.pr,
        head_sha=args.head_sha,
        run_id=args.run_id,
        attempt=args.attempt,
        evidence=evidence,
        gate_cost=cost(gate_logs[0]) if gate_logs else cost(""),
        legs=legs,
    )
    Path(args.out).write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    _summary(f"### Shadow review of PR #{args.pr} @ {args.head_sha}\n\n{table}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("target")
    p.add_argument("--evidence", required=True)
    p.set_defaults(func=cmd_target)

    p = sub.add_parser("cap")
    p.add_argument("--pr", type=int, required=True)
    p.set_defaults(func=cmd_cap)

    p = sub.add_parser("stamp")
    p.add_argument("--reply", required=True)
    p.add_argument("--decisions", required=True)
    p.add_argument("--execution-file", default="")
    p.add_argument("--pr", type=int, required=True)
    p.add_argument("--head-sha", required=True)
    p.add_argument("--base-sha", required=True)
    p.add_argument("--model", choices=MODELS, required=True)
    p.add_argument("--tree-dirty", action="store_true")
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_stamp)

    p = sub.add_parser("record")
    p.add_argument("--legs-dir", required=True)
    p.add_argument("--evidence", required=True)
    p.add_argument("--gate-log-dir", default="")
    p.add_argument("--pr", type=int, required=True)
    p.add_argument("--head-sha", required=True)
    p.add_argument("--run-id", type=int, required=True)
    p.add_argument("--attempt", type=int, required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_record)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
