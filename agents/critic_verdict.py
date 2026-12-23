"""Critic verdict schema, fail-closed resolution, and consensus (#1686).

Each objection carries either a ``resolution`` or ``blocking: True`` plus a
``rationale`` — an objection that is neither resolved nor a rationalized
blocker is malformed input, not a valid disposition (AC6). So is a verdict
without an ``objections`` list, and a blank ``resolution`` is none. An absent or
schema-invalid verdict, after exactly one re-run, is treated as an
unresolved blocking objection: fail-closed, never fail-open (AC7).
Consensus requires zero unresolved objections after at most one revision
cycle (AC8), counted after the tiebreak rulings below apply, so
``consensus_reached`` and ``check`` agree on the same panel (#2275).

An objection that cites a locked or rejected decision carries ``source_path``
and a verbatim ``source_quote`` (#1984); while unresolved, the objection is
rejected when the quote is not a substring of that file, so a critic cannot
invent a constraint and attribute it to a record.

CLI: ``python -m agents.critic_verdict check <verdict.json> [...]`` (#2018).

``check`` judges the panel's files together (#2270). A verdict whose ``critic`` is
``"tiebreak"`` holds rulings on the objections the two primary critics disputed. A
tiebreak objection rules on every primary objection whose ``description`` equals its
own once both are stripped of surrounding whitespace and have ``\\r\\n``/``\\r`` turned
into ``\\n``; there is no other normalisation and no extra schema field. A primary
unresolved blocking objection is cleared only when at least one tiebreak objection
rules on it and every one that does carries a ``resolution``. A blocking tiebreak
objection always blocks, and a file that is missing, unparseable or schema-invalid
blocks whatever the tiebreak says, as does a verdict ``resolve_verdict`` forced for a
critic that never returned (``FORCED_CRITIC``).
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path


class InvalidVerdictError(Exception):
    """Raised when a raw verdict/objection payload does not match the schema."""


@dataclass(frozen=True)
class Objection:
    description: str
    resolution: str | None = None
    blocking: bool = False
    rationale: str | None = None
    source_path: str | None = None
    source_quote: str | None = None

    def is_unresolved(self) -> bool:
        return self.blocking and self.resolution is None


@dataclass(frozen=True)
class Verdict:
    critic: str
    objections: tuple[Objection, ...] = field(default_factory=tuple)

    def has_unresolved_blocking(self) -> bool:
        return any(o.is_unresolved() for o in self.objections)


def validate_objection(raw: object) -> Objection:
    if not isinstance(raw, dict):
        raise InvalidVerdictError("objection is not a JSON object")
    description = raw.get("description")
    if not description:
        raise InvalidVerdictError("objection missing 'description'")

    resolution = raw.get("resolution")
    if isinstance(resolution, str) and not resolution.strip():
        resolution = None  # an empty answer answers nothing
    blocking = bool(raw.get("blocking", False))
    rationale = raw.get("rationale")

    if resolution is None and not blocking:
        raise InvalidVerdictError(
            "objection must carry either 'resolution' or 'blocking'+'rationale'"
        )
    if blocking and resolution is None and not rationale:
        raise InvalidVerdictError("blocking objection missing 'rationale'")

    source_path = raw.get("source_path")
    source_quote = raw.get("source_quote")
    # The quote check guards only an objection that can still block. A resolved one has
    # been answered, often precisely because its quote did not hold up (planner.md), and
    # failing it here would turn that answer into a fail-closed block (#2018).
    if resolution is None and (source_path is not None or source_quote is not None):
        _check_source_quote(source_path, source_quote)

    return Objection(
        description=description,
        resolution=resolution,
        blocking=blocking,
        rationale=rationale,
        source_path=source_path,
        source_quote=source_quote,
    )


def _check_source_quote(source_path: object, source_quote: object) -> None:
    """Reject a decision citation whose quote is not verbatim in its file.

    Both fields are required together. A relative ``source_path`` resolves
    against the current working directory (the repo root for the callers).
    Line endings are normalized on both sides; nothing else is.
    """
    if not isinstance(source_path, str) or not source_path.strip():
        raise InvalidVerdictError("objection citing a decision missing 'source_path'")
    if not isinstance(source_quote, str) or not source_quote.strip():
        raise InvalidVerdictError("objection citing a decision missing 'source_quote'")
    try:
        # Text mode reads with universal newlines, so the file side is LF.
        text = Path(source_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InvalidVerdictError(f"source_path {source_path!r} is not readable: {exc}") from exc
    quote = source_quote.replace("\r\n", "\n").replace("\r", "\n")
    if quote not in text:
        raise InvalidVerdictError(
            f"source_quote is not a verbatim substring of source_path {source_path!r}"
        )


def validate_verdict(raw: dict) -> Verdict:
    critic = raw.get("critic")
    if not critic:
        raise InvalidVerdictError("verdict missing 'critic'")

    # A missing or misspelt key would read as a critic with no objection.
    objections_raw = raw.get("objections")
    if not isinstance(objections_raw, list):
        raise InvalidVerdictError("verdict 'objections' is not a list")
    objections = tuple(validate_objection(o) for o in objections_raw)
    return Verdict(critic=critic, objections=objections)


FORCED_CRITIC = "unknown"
"""The ``critic`` of the verdict ``resolve_verdict`` forces for a critic that never returned."""


def _forced_unresolved_verdict(reason: str) -> Verdict:
    return Verdict(
        critic=FORCED_CRITIC,
        objections=(
            Objection(
                description=f"verdict resolution failed: {reason}",
                blocking=True,
                rationale=reason,
            ),
        ),
    )


def resolve_verdict(raw: dict | None, *, retried: bool) -> Verdict | None:
    """Resolve a raw verdict payload per AC7's fail-closed rule.

    Returns ``None`` when the payload is missing/invalid and a re-run has
    not yet been attempted — the caller should re-run once. After a retry,
    a still-missing or still-invalid payload is forced into an unresolved
    blocking verdict rather than silently passing.
    """
    if raw is None:
        return _forced_unresolved_verdict("no verdict returned") if retried else None

    try:
        return validate_verdict(raw)
    except InvalidVerdictError as exc:
        return _forced_unresolved_verdict(f"schema-invalid verdict: {exc}") if retried else None


def consensus_reached(verdicts: list[Verdict], *, revisions: int) -> bool:
    """True when no objection blocks after at most one revision.

    Applies the tiebreak rulings the way ``check_files`` does (#2275), so the planner's
    consensus and ``check`` agree on the same panel: a primary objection a tiebreak
    resolves stops blocking. A verdict forced for a critic that never returned
    (``FORCED_CRITIC``) blocks whatever the tiebreak says, as a missing file does in
    ``check_files``.
    """
    if revisions > 1:
        return False
    cleared = _cleared_by_tiebreak(verdicts)
    return not any(_still_blocks(v, o, cleared) for v in verdicts for o in v.objections)


def planner_actor(run_id: str) -> str:
    """Actor stamp for planner-role recorded decisions (AC3)."""
    return f"planner:{run_id}"


TIEBREAK_CRITIC = "tiebreak"


def _ruling_key(description: str) -> str:
    """How a tiebreak objection is matched to the primary objection it rules on (#2270).

    Both descriptions are stripped of surrounding whitespace and have ``\r\n``/``\r``
    turned into ``\n``; nothing else is normalised, so a paraphrase matches nothing.
    """
    return description.replace("\r\n", "\n").replace("\r", "\n").strip()


def _cleared_by_tiebreak(verdicts: list[Verdict]) -> set[str]:
    """The ``_ruling_key``s the tiebreak verdicts resolve (#2270).

    A key is cleared only when every tiebreak objection with that key carries a
    ``resolution``; one blocking ruling on it keeps it uncleared.
    """
    resolved_by_ruling: dict[str, bool] = {}
    for verdict in verdicts:
        if verdict.critic == TIEBREAK_CRITIC:
            for o in verdict.objections:
                key = _ruling_key(o.description)
                resolved_by_ruling[key] = resolved_by_ruling.get(key, True) and (
                    o.resolution is not None
                )
    return {key for key, resolved in resolved_by_ruling.items() if resolved}


def _still_blocks(verdict: Verdict, objection: Objection, cleared: set[str]) -> bool:
    """Whether ``objection`` of ``verdict`` blocks once the tiebreak rulings apply.

    An unresolved objection blocks unless its ``_ruling_key`` is in ``cleared``. A
    tiebreak's own blocking objection always blocks: its key is cleared only when every
    ruling on it carries a ``resolution``, and it carries none. A forced verdict's
    (``FORCED_CRITIC``) objection is never cleared.
    """
    if not objection.is_unresolved():
        return False
    if verdict.critic == FORCED_CRITIC:
        return True
    return _ruling_key(objection.description) not in cleared


def _load_verdict(path: str) -> Verdict | str:
    """The validated verdict at ``path``, or the reason the file blocks on its own.

    Fail-closed like ``resolve_verdict(..., retried=True)``: a missing, unparseable or
    schema-invalid file blocks. The file is read as UTF-8 whatever the locale (#2018).
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return "missing verdict file"
    except (OSError, UnicodeDecodeError) as exc:
        return f"unreadable verdict file: {exc}"
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        return f"not valid JSON: {exc}"
    if not isinstance(raw, dict):
        return "verdict is not a JSON object"
    try:
        return validate_verdict(raw)
    except InvalidVerdictError as exc:
        return f"schema-invalid verdict: {exc}"


def _unresolved_reason(critic: str, objection: Objection) -> str:
    return (
        f"unresolved blocking objection ({critic}): {objection.description}: {objection.rationale}"
    )


def check_file(path: str) -> list[str]:
    """Every reason the verdict file at ``path`` blocks on its own, or ``[]``.

    Judges the one file, with no tiebreak rulings applied; ``check_files`` judges a panel.
    """
    verdict = _load_verdict(path)
    if isinstance(verdict, str):
        return [verdict]
    return [_unresolved_reason(verdict.critic, o) for o in verdict.objections if o.is_unresolved()]


def check_files(paths: list[str]) -> list[tuple[str, str]]:
    """Every ``(file, reason)`` the panel's verdict files block on, in file and objection order.

    Tiebreak rulings (verdicts whose ``critic`` is ``TIEBREAK_CRITIC``) apply across the
    files: a primary objection is cleared when at least one tiebreak objection matches it
    by ``_ruling_key`` and every one that does carries a ``resolution``. A tiebreak's own
    unresolved objections and every file-level reason always block (#2270).
    """
    loaded = [(path, _load_verdict(path)) for path in paths]
    cleared = _cleared_by_tiebreak([v for _, v in loaded if isinstance(v, Verdict)])

    findings: list[tuple[str, str]] = []
    for path, verdict in loaded:
        if isinstance(verdict, str):
            findings.append((path, verdict))
            continue
        for o in verdict.objections:
            if _still_blocks(verdict, o, cleared):
                findings.append((path, _unresolved_reason(verdict.critic, o)))
    return findings


def main(argv: list[str] | None = None) -> int:
    """``python -m agents.critic_verdict check <verdict.json> [...]``.

    Judges the files as one panel (``check_files``; the tiebreak matching rule is in the
    module docstring). Exits 0 when nothing blocks; otherwise prints ``<file>: <reason>``
    per finding on stderr and exits 1.
    """
    parser = argparse.ArgumentParser(prog="python -m agents.critic_verdict")
    sub = parser.add_subparsers(dest="command", required=True)
    check_cmd = sub.add_parser("check", help="fail when the critic verdict files block")
    check_cmd.add_argument("files", nargs="+", help="verdict JSON files")
    args = parser.parse_args(argv)

    findings = check_files(args.files)
    for path, reason in findings:
        print(f"{path}: {reason}", file=sys.stderr)
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
