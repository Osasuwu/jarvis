"""`exp_judge`: the `experiment` skill's judgement on the record.

    python exp_judge.py key KEY [--add --question TEXT]
    python exp_judge.py threshold RULE [--p P] [--sigma S] [--delta D] [--paired] [--p1 P1 --p2 P2]
    python exp_judge.py judge RUN_ID FILE
    python exp_judge.py press RUN_ID --result {found,none-found} --outcome TEXT

The skill (`SKILL.md` beside this file) says when to call each command. The run itself, its
record and the schema checks are `exp.py`, `exp_record.py` and `exp_check.py`.

A question key's earlier runs are listed by `exp.py lookup KEY` (D9), which reads the index
through `exp_record.prior_runs`, the reader the rerun check below uses too. Lookup shows aborted
runs apart; the rerun check still counts them, so a run after an aborted one needs a reason.
`key` checks a key against the per-repo registry, `keys.json` beside the index folder
(`experiments/keys.json` by default), so a repo that keeps its index out of git keeps its keys out too, and `--add` refuses
a registry git would see there; a key not in it gets the nearest existing keys listed, and is added only with `--add` (D9). `threshold` computes a
sample threshold by a rule of the skill's table. `judge` writes the judgement into a
finished run's record, under the key `judgement` (D7):

    axes          {fixed: [str], varied: [str]}
    cost          {robot: bool, compute_hours: number, usd: number, external_action: bool};
                  robot: the run moves real hardware; external_action: it acts in an external account
    threshold     {rule: RULES, inputs: {...}, n: int >= 1}
    rerun_reason  null | {kind: RERUN_KINDS, text: str}
    unexplained   str, "" allowed
    press         absent | {result: found | none-found, outcome: str, at}   (written by `press`)
    at            when `judge` wrote it

`findings` is what `exp check` adds for a record (exp_check.py calls it): the class floor (D10),
a malformed judgement, a re-run with no reason (D9), and a missing press outcome (D7). The checks
of the judgement run only on a record that has one; the wall-clock part of the floor runs on all.
"""

from __future__ import annotations

import argparse
import difflib
import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import exp_record as rec  # noqa: E402
import exp_store  # noqa: E402

# Exit codes: 0 done; 1 `key` found no registered key and --add was not given; 2 a usage or input
# error; 4 (PRESS) `judge` wrote the judgement and the fresh-context press is owed.

REGISTRY_NAME = "keys.json"  # beside the index folder: it is private where the index is
NEAREST = 5  # how many existing keys a new key is shown against

# The cheap limit (D14): ≤ 1 h compute, ≤ $5 tokens, no robot, no action in external accounts.
CHEAP_HOURS = 1
CHEAP_USD = 5
RULES = ("existence", "zero-failure", "two-sample-16", "two-proportion-16", "unknown-inputs")
RERUN_KINDS = ("confirm-exploratory", "physics-change", "instrument-defect", "other")
PRESS_RESULTS = ("found", "none-found")
PRESS = 4  # exit code of `judge` when the fresh-context press is required
CASES = ("smoke-above-floor", "invalid-judgement", "rerun-without-reason", "press-outcome-missing")
# An "unexplained" field that says nothing, once lower-cased and stripped of punctuation.
BOILERPLATE = {
    "",
    "none",
    "na",
    "n a",
    "no",
    "nil",
    "null",
    "nothing",
    "tbd",
    "todo",
    "nothing unexplained",
    "none observed",
    "nothing to report",
    "nothing unusual",
    "no surprises",
    "all explained",
    "everything explained",
    "as expected",
    "all as expected",
    "everything as expected",
}


# --- the key registry (D9) -----------------------------------------------------------------------


def registry_path(settings: rec.Settings) -> Path:
    """Beside the index folder, so an index kept outside the checkout takes the registry with it."""
    return settings.index_dir.parent / REGISTRY_NAME


def load_registry(path: Path, name: str) -> dict:
    if not path.is_file():
        return {"schema_version": 1, "keys": {}}
    try:
        data = rec.read_json(path)
    except json.JSONDecodeError as exc:
        raise rec.ExpError(f"{name}: {exc}") from exc
    data.setdefault("keys", {})
    return data


def similarity(a: str, b: str) -> float:
    """The closer of two readings: characters in order, and shared words of the key."""
    words_a, words_b = set(re.split(r"[-_.\s]+", a)), set(re.split(r"[-_.\s]+", b))
    shared = len(words_a & words_b) / len(words_a | words_b)
    return max(difflib.SequenceMatcher(None, a, b).ratio(), shared)


def nearest_keys(key: str, registry: dict, settings: rec.Settings) -> list[str]:
    """Up to NEAREST lines, closest first: registered keys and keys runs used without registering."""
    run_counts: dict[str, int] = {}
    for e in rec.index_entries(settings):
        k = e.get("question_key")
        if k:
            run_counts[k] = run_counts.get(k, 0) + 1
    candidates = (set(registry["keys"]) | set(run_counts)) - {key}
    ranked = sorted(candidates, key=lambda c: (-similarity(key, c), c))[:NEAREST]
    lines = []
    for c in ranked:
        runs = run_counts.get(c, 0)
        if c in registry["keys"]:
            lines.append(f"{c}  {runs} run(s)  {registry['keys'][c].get('question', '')}")
        else:
            lines.append(f"{c}  (unregistered; {runs} run(s))")
    return lines


def cmd_key(args: argparse.Namespace) -> int:
    root = rec.repo_root(Path.cwd())
    settings = rec.load_settings(root)
    path = registry_path(settings)
    name = rec.rel(path, root)
    registry = load_registry(path, name)
    known = registry["keys"].get(args.key)
    if known:
        print(f"exp_judge key: {args.key} is registered: {known.get('question', '')}")
        return 0
    nearest = nearest_keys(args.key, registry, settings)
    print(f"exp_judge key: {args.key} is not in the registry; nearest existing keys:")
    for line in nearest or ["(none: the registry is empty and no run has a key)"]:
        print(line)
    if not args.add:
        print("Reuse one of them, or register the new key: key KEY --add --question TEXT")
        return 1
    if not (args.question or "").strip():
        raise rec.ExpError("--add needs --question: the question the key stands for")
    registry["keys"][args.key] = {"question": args.question.strip(), "added": rec.now()[:10]}
    registry["keys"] = dict(sorted(registry["keys"].items()))
    exp_store.require_ignored(settings, path)
    rec.write_json(path, registry)
    print(f"exp_judge key: added {args.key} to {name}")
    return 0


# --- the threshold table ------------------------------------------------------------------


def ceil(x: float) -> int:
    """Round up, without float noise turning an exact 84 into 85."""
    return math.ceil(round(x, 9))


def compute_threshold(args: argparse.Namespace) -> tuple[dict, list[str]]:
    """({rule, inputs, n}, notes) for one rule of the skill's table."""

    def need(*names: str) -> None:
        for name in names:
            if getattr(args, name) is None:
                raise rec.ExpError(f"{args.rule} needs --{name}")

    def positive(name: str, what: str) -> None:
        if not getattr(args, name) > 0:
            raise rec.ExpError(f"--{name} is {what} above 0")

    notes: list[str] = []
    rule = args.rule
    if rule == "existence":  # R1
        inputs, n = {}, 1
    elif rule == "zero-failure":  # R2
        need("p")
        if not 0 < args.p < 1:
            raise rec.ExpError("--p is a failure rate between 0 and 1")
        inputs, n = {"p": args.p}, ceil(math.log(0.05) / math.log(1 - args.p))
        notes.append("n counts independently drawn tasks; one failure voids the plan")
    elif rule == "two-sample-16":  # R3
        need("sigma", "delta")
        positive("sigma", "a spread")
        positive("delta", "a difference")
        ratio = args.sigma**2 / args.delta**2
        inputs = {"sigma": args.sigma, "delta": args.delta, "paired": args.paired}
        # The floor is on the rule's own value, before the added runs (R3).
        base = ceil(8 * ratio) if args.paired else ceil(16 * ratio)
        n = base + 2 if args.paired else base + 1
        if base < (7 if args.paired else 6):
            notes.append(
                f"the rule gives fewer than {'7 pairs' if args.paired else '6 per arm'}: compute exactly"
            )
    elif rule == "two-proportion-16":  # R4
        need("p1", "p2")
        if not (0 <= args.p1 <= 1 and 0 <= args.p2 <= 1):
            raise rec.ExpError("--p1 and --p2 are pass rates between 0 and 1")
        mean, delta = (args.p1 + args.p2) / 2, abs(args.p1 - args.p2)
        if delta == 0:
            raise rec.ExpError("--p1 and --p2 are equal: there is no difference to detect")
        inputs, n = {"p1": args.p1, "p2": args.p2}, ceil(16 * mean * (1 - mean) / delta**2)
        if not 10 <= n <= 100:
            notes.append("outside 10–100 per arm: compute exactly")
    else:  # R5, pass/fail with unknown rates: plan at p̄ = 0.5
        need("delta")
        positive("delta", "a difference")
        inputs, n = {"delta": args.delta}, ceil(4 / args.delta**2)
        notes.append(
            "numeric results: an exploratory pilot of at least 12 per arm instead, then the main n inflated by "
            "the 80% upper-confidence-limit factor for the pilot size, or an internal pilot (the pilot's size is an open question)"
        )
    return {"rule": rule, "inputs": inputs, "n": n}, notes


def cmd_threshold(args: argparse.Namespace) -> int:
    result, notes = compute_threshold(args)
    for note in notes:
        print(f"note: {note}")
    print(json.dumps(result))
    return 0


# --- the judgement and its checks (D7, D9, D10) --------------------------------------------------


def problems(judgement) -> list[str]:
    """What is wrong with a judgement's shape; [] when it is well-formed."""
    if not isinstance(judgement, dict):
        return ["the judgement is not an object"]
    out = []
    for name in ("axes", "cost", "threshold", "rerun_reason", "unexplained"):
        if name not in judgement:
            out.append(f"{name} is missing")
    extra = set(judgement) - {
        "axes",
        "cost",
        "threshold",
        "rerun_reason",
        "unexplained",
        "press",
        "at",
    }
    out.extend(f"{name} is not a judgement field" for name in sorted(extra))
    axes = judgement.get("axes")
    if "axes" in judgement and not (
        isinstance(axes, dict)
        and all(
            isinstance(axes.get(k), list) and all(isinstance(a, str) and a.strip() for a in axes[k])
            for k in ("fixed", "varied")
        )
    ):
        out.append("axes needs fixed and varied, each a list of axis names")
    cost = judgement.get("cost")
    if "cost" in judgement:
        if not isinstance(cost, dict):
            out.append("cost is not an object")
        else:
            for k in ("robot", "external_action"):
                if not isinstance(cost.get(k), bool):
                    out.append(f"cost.{k} is not true or false")
            for k in ("compute_hours", "usd"):
                v = cost.get(k)
                if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                    out.append(f"cost.{k} is not a number >= 0")
    threshold = judgement.get("threshold")
    if "threshold" in judgement:
        if not isinstance(threshold, dict):
            out.append("threshold is not an object")
        else:
            if threshold.get("rule") not in RULES:
                out.append(
                    f"threshold.rule {threshold.get('rule')} is not one of {', '.join(RULES)}"
                )
            if not isinstance(threshold.get("inputs"), dict):
                out.append("threshold.inputs is not an object")
            n = threshold.get("n")
            if isinstance(n, bool) or not isinstance(n, int) or n < 1:
                out.append("threshold.n is not a whole number >= 1")
    reason = judgement.get("rerun_reason")
    if reason is not None and not (
        isinstance(reason, dict)
        and reason.get("kind") in RERUN_KINDS
        and str(reason.get("text") or "").strip()
    ):
        out.append(f"rerun_reason needs kind ({', '.join(RERUN_KINDS)}) and text")
    if "unexplained" in judgement and not isinstance(judgement["unexplained"], str):
        out.append("unexplained is not text")
    press = judgement.get("press")
    if press is not None and not (
        isinstance(press, dict)
        and press.get("result") in PRESS_RESULTS
        and str(press.get("outcome") or "").strip()
    ):
        out.append(f"press needs result ({', '.join(PRESS_RESULTS)}) and outcome")
    return out


def is_boilerplate(text: str) -> bool:
    return " ".join(re.sub(r"[^\w\s]", " ", text.lower()).split()) in BOILERPLATE


def wall_clock_minutes(record: dict) -> float | None:
    end = record.get("end") or {}
    try:
        started = datetime.fromisoformat((record.get("start") or {})["at"])
        ended = datetime.fromisoformat(end["at"])
        return (ended - started).total_seconds() / 60
    except (KeyError, TypeError, ValueError):  # missing, malformed, or one side without a timezone
        return None


def above_floor(record: dict) -> list[str]:
    """Why this run is a robot run or above the cheap limit; [] for a cheap run."""
    out = []
    judgement = record.get("judgement")
    cost = judgement.get("cost") if isinstance(judgement, dict) else None
    cost = (
        cost if isinstance(cost, dict) else {}
    )  # a malformed judgement is invalid-judgement's finding
    if cost.get("robot") is True:
        out.append("a robot run")
    usd, hours = cost.get("usd"), cost.get("compute_hours")
    if isinstance(usd, (int, float)) and not isinstance(usd, bool) and usd > CHEAP_USD:
        out.append(f"above the cheap limit (usd {usd:g} > {CHEAP_USD})")
    if isinstance(hours, (int, float)) and not isinstance(hours, bool) and hours > CHEAP_HOURS:
        out.append(f"above the cheap limit (compute_hours {hours:g} > {CHEAP_HOURS})")
    if cost.get("external_action") is True:
        out.append("above the cheap limit (an action in an external account)")
    minutes = wall_clock_minutes(record)
    if minutes is not None and minutes > 60 * CHEAP_HOURS:
        out.append(
            f"above the cheap limit (wall clock {math.floor(minutes)} min > {60 * CHEAP_HOURS})"
        )
    return out


def press_missing(record: dict) -> bool:
    """A confirmatory or costly run whose "unexplained" says nothing, with no press outcome yet."""
    j = record.get("judgement") or {}
    pressed = record.get("class") == "confirmatory" or above_floor(record)
    return bool(pressed) and is_boilerplate(j.get("unexplained") or "") and not j.get("press")


def findings(record: dict, settings: rec.Settings, run_id: str) -> list[tuple[str, str]]:
    """(case, detail) pairs for `exp check`; see the module docstring."""
    out = []
    if record.get("class") == "smoke":
        reasons = above_floor(record)
        if reasons:
            out.append(("smoke-above-floor", "a smoke run cannot be " + "; ".join(reasons)))
    if "judgement" not in record:
        return out
    bad = problems(record["judgement"])
    if bad:
        return out + [("invalid-judgement", "; ".join(bad))]
    if record["judgement"]["rerun_reason"] is None:
        key = record.get("question_key")
        earlier = rec.prior_runs(
            settings, key, before=(record.get("start") or {}).get("at"), exclude=run_id
        )
        if earlier:
            out.append(
                (
                    "rerun-without-reason",
                    f"{len(earlier)} earlier run(s) of {key} (first {earlier[0]['run_id']})",
                )
            )
    if record.get("status") != "in-flight" and press_missing(record):
        out.append(
            (
                "press-outcome-missing",
                "unexplained is empty or boilerplate and no press outcome is recorded",
            )
        )
    return out


def finished_record(settings: rec.Settings, run_id: str) -> dict:
    record = rec.load_run(settings, run_id)
    if record["status"] == "in-flight":
        # The wrapper saves its own copy of the record when the run ends, which would erase the judgement.
        raise rec.ExpError(
            f"run {run_id} is still in flight: write the judgement once it has ended"
        )
    return record


def cmd_judge(args: argparse.Namespace) -> int:
    settings = rec.load_settings(rec.repo_root(Path.cwd()))
    record = finished_record(settings, args.run_id)
    try:
        new = rec.read_json(Path(args.file))
    except (OSError, json.JSONDecodeError) as exc:
        raise rec.ExpError(f"cannot read {args.file}: {exc}") from exc
    if isinstance(new, dict):
        new.pop("press", None)
        new.pop("at", None)
    bad = problems(new)
    if bad:
        raise rec.ExpError("; ".join(bad))
    old = record.get("judgement") or {}
    if old.get("press") and old.get("unexplained") == new["unexplained"]:
        new["press"] = old[
            "press"
        ]  # the press answered this very text; a new text needs a new press
    new["at"] = rec.now()
    record["judgement"] = new
    rec.save(record, settings)
    print(f"exp_judge judge: judgement written to {args.run_id}")
    for case, detail in findings(record, settings, args.run_id):
        if case != "press-outcome-missing":
            rec.stderr_print(
                f"exp_judge judge: warning: {case}: {detail} (`exp check` will report it)"
            )
    if press_missing(record):
        print(
            f"exp_judge judge: press required for {args.run_id}: unexplained is empty or boilerplate"
        )
        return PRESS
    return 0


def cmd_press(args: argparse.Namespace) -> int:
    settings = rec.load_settings(rec.repo_root(Path.cwd()))
    record = finished_record(settings, args.run_id)
    judgement = record.get("judgement")
    if not judgement:
        raise rec.ExpError(f"run {args.run_id} has no judgement: write it with `judge` first")
    if not args.outcome.strip():
        raise rec.ExpError("--outcome is empty: write what the press checked and found")
    judgement["press"] = {"result": args.result, "outcome": args.outcome.strip(), "at": rec.now()}
    if args.result == "found":
        judgement["unexplained"] = args.outcome.strip()
    rec.save(record, settings)
    print(f"exp_judge press: {args.result} written to {args.run_id}")
    return 0


# --- CLI -----------------------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="exp_judge", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    key = sub.add_parser(
        "key", help="check a question key against the registry", allow_abbrev=False
    )
    key.add_argument("key")
    key.add_argument(
        "--add", action="store_true", help="register the key after listing the nearest"
    )
    key.add_argument("--question", help="the question the key stands for (with --add)")

    threshold = sub.add_parser(
        "threshold", help="compute a sample threshold by a rule of the table"
    )
    threshold.add_argument("rule", choices=RULES)
    threshold.add_argument("--p", type=float, help="zero-failure: the failure rate to rule out")
    threshold.add_argument(
        "--sigma", type=float, help="two-sample-16: the spread (σ, or σ_d paired)"
    )
    threshold.add_argument(
        "--delta", type=float, help="the smallest difference worth detecting (δ)"
    )
    threshold.add_argument(
        "--paired", action="store_true", help="two-sample-16: paired on the same tasks"
    )
    threshold.add_argument("--p1", type=float, help="two-proportion-16: one arm's pass rate")
    threshold.add_argument("--p2", type=float, help="two-proportion-16: the other arm's pass rate")

    judge = sub.add_parser("judge", help="write the judgement into a finished run's record")
    judge.add_argument("run_id")
    judge.add_argument(
        "file",
        help="the judgement as JSON (fields: module docstring, SKILL.md step 5; example: RUN.md § 5)",
    )

    press = sub.add_parser("press", help="write the fresh-context press's outcome into the record")
    press.add_argument("run_id")
    press.add_argument("--result", required=True, choices=PRESS_RESULTS)
    press.add_argument("--outcome", required=True, help="what the press checked and what it found")
    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "key":
            return cmd_key(args)
        if args.cmd == "threshold":
            return cmd_threshold(args)
        if args.cmd == "judge":
            return cmd_judge(args)
        if args.cmd == "press":
            return cmd_press(args)
    except rec.ExpError as exc:
        rec.stderr_print(f"exp_judge {args.cmd}: {exc}")
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
