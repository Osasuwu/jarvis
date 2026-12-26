"""The code /weekly-release runs, as one script instead of `python -c` blocks.

Every decision lives in this plugin's `scripts/weekly_release_engine.py`; this
file only wires files and exit codes around it. Run it from the jarvis checkout's root (the scheduled task's working folder): `gate` reads that checkout's
`config/device.json`, which is per device and gitignored.

    gate      [--device-config PATH]
        Step 0. Exit 0 on the routine host; on any other device print the refusal and exit 1.
    decide    --gather FILE
        Step 2. One JSON line per repo: {repo, release_worthy, bump (null when not worthy),
        first_version (repos.conf `first=`, or null), mode ("auto" | "draft"), latest_tag (the newest published release's tag, or null),
        pending_draft (the tag of an unpublished draft, or null)}. prior_releases is newest first.
        A repo the gather could not read whole gets no line: its errors go to stderr and the exit
        code is 2, with the other repos' lines printed all the same.
    lint      --gather FILE --repo O/R --notes FILE [--remaining FILE]
        Step 3. Lint the notes against the repo's window_refs, the remaining section against
        window_refs | remaining_refs. Print one violation per line and exit 1, or print `ok`.
    assemble  --gather FILE --repo O/R --notes FILE [--remaining FILE] [--experiments FILE]
              [--changelog-url URL] --out FILE
        Step 4. Build the retraction, experiments and disclosure sections from the gather result
        and write the release body to --out, in the first language of the repo's `lang=`. What the
        engine refuses (an uncited experiment line, a language it has no headings for) prints the
        reason and exits 1, writing nothing.
    subject   REPO VERSION STATUS
        Step 5. Print the notification subject, or an empty line when the run made no release
        (STATUS `none`): the stay-silent signal.

FILE for --gather is the JSON `scripts/weekly_release_gather.py` prints (Step 1).
Exit 1 is only ever a refusal. Exit 2: bad arguments, an unreadable or non-UTF-8 file, a repo missing
from the gather result or not gathered whole, or any other failure (an unwritable --out, a crash).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REFUSAL = (
    "refused: routines are host-only (config/device.json routine_host != true).\n"
    'To designate this device as the routine host, set "routine_host": true in config/device.json.'
)


class UsageError(Exception):
    """Bad input: exit 2."""


def engine():
    """This plugin's weekly_release_engine. Its root goes first on sys.path, so `scripts.*` is never
    the `scripts/` of the folder the session runs in."""
    root = str(Path(__file__).resolve().parents[2])
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        from scripts import weekly_release_engine
    except ImportError as exc:
        raise UsageError(
            f"cannot import scripts.weekly_release_engine from {root} ({exc})"
        ) from None
    return weekly_release_engine


def _read(path: str | None) -> str:
    if not path:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise UsageError(f"cannot read {path}: {exc}") from None
    except UnicodeDecodeError as exc:
        raise UsageError(f"{path} is not UTF-8 (PowerShell's `>` writes UTF-16): {exc}") from None


def repo_result(gather_file: str, repo: str) -> dict:
    """The gather result's entry for `repo`."""
    try:
        data = json.loads(_read(gather_file))
    except ValueError as exc:
        raise UsageError(f"{gather_file} is not gather JSON: {exc}") from None
    for entry in data.get("repos", []):
        if entry.get("repo") == repo:
            if entry.get("errors"):
                raise UsageError(f"{repo} was not gathered whole: {'; '.join(entry['errors'])}")
            return entry
    raise UsageError(f"{repo} is not in {gather_file}")


def cmd_gate(args) -> int:
    try:
        device_config = json.loads(_read(args.device_config))
    except ValueError as exc:
        raise UsageError(f"{args.device_config} is not JSON: {exc}") from None
    if engine().is_routine_host(device_config):
        print("routine host: ok")
        return 0
    print(REFUSAL)
    return 1


def cmd_decide(args) -> int:
    eng = engine()
    try:
        data = json.loads(_read(args.gather))
    except ValueError as exc:
        raise UsageError(f"{args.gather} is not gather JSON: {exc}") from None
    errors = data.get("errors", [])
    for error in errors:
        print(f"release.py: not gathered: {error}", file=sys.stderr)
    for result in data.get("repos", []):
        if result.get("errors"):
            continue
        entries = result.get("window_entries", [])
        prior = result.get("prior_releases", [])
        worthy = bool(eng.is_release_worthy(entries))
        pending = next((r.get("tag_name") for r in prior if not r.get("published")), None)
        published = next((r.get("tag_name") for r in prior if r.get("published")), None)
        print(
            json.dumps(
                {
                    "repo": result.get("repo"),
                    "release_worthy": worthy,
                    "bump": eng.classify_bump(entries) if worthy else None,
                    "first_version": result.get("first") or None,
                    "mode": eng.trust_ramp_state(prior),
                    "latest_tag": published,
                    "pending_draft": pending,
                },
                ensure_ascii=False,
            )
        )
    return 2 if errors else 0


def cmd_lint(args) -> int:
    eng = engine()
    result = repo_result(args.gather, args.repo)
    window_refs = set(result.get("window_refs", []))
    remaining_refs = set(result.get("remaining_refs", []))
    violations = eng.lint_release_notes(_read(args.notes).splitlines(), window_refs)
    violations += eng.lint_release_notes(
        _read(args.remaining).splitlines(), window_refs | remaining_refs
    )
    for violation in violations:
        print(violation)
    if violations:
        return 1
    print("ok")
    return 0


def cmd_assemble(args) -> int:
    eng = engine()
    result = repo_result(args.gather, args.repo)
    window_refs = set(result.get("window_refs", []))
    experiment_lines = _read(args.experiments).splitlines()
    try:
        lang = eng.primary_lang(result.get("lang", ""))
        experiments_section = eng.format_experiments_section(
            experiment_lines, window_refs, lang=lang
        )
    except ValueError as exc:
        print(exc)
        return 1
    body = eng.assemble_release_body(
        _read(args.notes),
        _read(args.remaining),
        args.changelog_url,
        footer=eng.RELEASE_TEXT[lang]["footer"],
        retraction_section=eng.format_retraction_section(result.get("retractions", []), lang=lang),
        disclosure_section=eng.format_window_disclosure(
            result.get("window_start", ""),
            result.get("window_end", ""),
            bool(result.get("window_truncated")),
            lang=lang,
        ),
        experiments_section=experiments_section,
    )
    Path(args.out).write_text(body, encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


def cmd_subject(args) -> int:
    notification = engine().weekly_release_notification_for(args.repo, args.version, args.status)
    print(notification[0] if notification else "")
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="release.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gate")
    g.add_argument("--device-config", default="config/device.json")
    g.set_defaults(func=cmd_gate)

    d = sub.add_parser("decide")
    d.add_argument("--gather", required=True)
    d.set_defaults(func=cmd_decide)

    for name, func in (("lint", cmd_lint), ("assemble", cmd_assemble)):
        s = sub.add_parser(name)
        s.add_argument("--gather", required=True)
        s.add_argument("--repo", required=True)
        s.add_argument("--notes", required=True)
        s.add_argument("--remaining")
        s.set_defaults(func=func)
        if name == "assemble":
            s.add_argument("--experiments")
            s.add_argument("--changelog-url", default="")
            s.add_argument("--out", required=True)

    n = sub.add_parser("subject")
    n.add_argument("repo")
    n.add_argument("version")
    n.add_argument("status", choices=("published", "draft", "none"))
    n.set_defaults(func=cmd_subject)
    return p


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # violations and subjects may be Cyrillic
    args = parser().parse_args(argv)
    try:
        return args.func(args)
    except UsageError as exc:
        print(f"release.py: {exc}", file=sys.stderr)
        return 2
    except (
        Exception
    ) as exc:  # exit 1 is a refusal the skill acts on; a crash must never look like one
        print(f"release.py: {args.cmd} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
