"""The one entry point `/implement` step 2a runs its Python through.

Step 2a runs in whatever repo the issue lives in, and that repo may have its own `agents/`
package (Osasuwu/jarvis does). Running this file by path puts this directory first on
`sys.path`, so `agents` below is always the vendored copy next to it, never the target repo's.
The vendored package is jarvis's (PLAN-STAGE.md § Where the Python comes from); do not edit it here.

    python -X utf8 run.py trigger --config config/plan_review.yaml --churn <lines> <path>...
    python -X utf8 run.py critic_verdict check <verdict.json>...
    python -X utf8 run.py plan_lock publish <issue> --repo <owner/repo> --plan-file <file>

`trigger` prints one line, `requires_plan=<bool> classification=<n> planner=<model>
critic=<model>`, and exits 2 with the reason on stderr when the config cannot be read: step 2a
fails closed on it. `critic_verdict` and `plan_lock` hand their arguments to the vendored
modules' own CLIs, unchanged. `critic_verdict check` adds one check of its own after the vendored
one: the files hold a verdict from each primary lens, `goal-fit` and `state-fit`. A planner with no
Agent tool (a cloud subagent) returns no verdicts at all, and a half panel
would otherwise pass.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERBS = ("trigger", "plan_lock", "critic_verdict")
PRIMARY_LENSES = ("goal-fit", "state-fit")

if sys.path[:1] != [str(HERE)]:
    sys.path.insert(0, str(HERE))


def _fail(message: str) -> int:
    print(f"plan stage: {message}", file=sys.stderr)
    return 2


def _import(name: str):
    """Import a vendored module, refusing one that resolves outside this directory."""
    try:
        module = __import__(f"agents.{name}", fromlist=[name])
    except ModuleNotFoundError as exc:
        if exc.name == "yaml":
            raise SystemExit(
                _fail(f"PyYAML is missing; install {HERE / 'requirements.txt'} (pip install -r)")
            ) from exc
        raise
    origin = Path(module.__file__).resolve()
    if HERE not in origin.parents:
        raise SystemExit(_fail(f"agents.{name} resolved to {origin}, outside {HERE}"))
    return module


def trigger(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="run.py trigger")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--churn", required=True, type=int, help="estimated changed lines")
    parser.add_argument("paths", nargs="+", help="the files the change will touch")
    args = parser.parse_args(argv)

    config_mod = _import("plan_review_config")
    gate = _import("implement_plan_gate")
    try:
        config = config_mod.load_plan_review_config(args.config)
        result = gate.evaluate_trigger(config, paths=tuple(args.paths), churn_lines=args.churn)
    except Exception as exc:  # any unreadable config fails closed, never "no plan needed"
        return _fail(f"{args.config}: {type(exc).__name__}: {exc}")
    print(
        f"requires_plan={result.requires_plan} classification={result.classification} "
        f"planner={config.models.planner} critic={config.models.critic}"
    )
    return 0


def _missing_lenses(paths: list[str]) -> list[str]:
    """The primary lenses no readable verdict file names as its ``critic``.

    Unreadable files are skipped here: the vendored check already blocks on each of them.
    """
    seen = set()
    for path in paths:
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(raw, dict):
            seen.add(raw.get("critic"))
    return [lens for lens in PRIMARY_LENSES if lens not in seen]


def critic_verdict(argv: list[str]) -> int:
    status = _import("critic_verdict").main(argv)
    if argv[:1] != ["check"]:
        return status
    missing = _missing_lenses([a for a in argv[1:] if not a.startswith("-")])
    for lens in missing:
        print(
            f"panel: no {lens} verdict: the critic panel did not run in full"
            " (a planner with no Agent tool runs none; a caller-run panel runs that lens once more:"
            " /implement step 2a)",
            file=sys.stderr,
        )
    return 1 if missing else status


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    verb = argv[0] if argv else ""
    if verb not in VERBS:
        return _fail(f"unknown command {verb!r}; use one of: {', '.join(VERBS)}")
    if verb == "trigger":
        return trigger(argv[1:])
    if verb == "critic_verdict":
        return critic_verdict(argv[1:])
    return _import(verb).main(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
