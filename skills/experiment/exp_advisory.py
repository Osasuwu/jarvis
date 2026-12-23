"""The checker as an advisory hook: enforcement levels, the manifest's own check, one report.

Each finding has an enforcement level (D17). One check blocks: the confirmatory
refusal in `exp run` (exit 3, `exp.py`); every finding the checker reports is advisory. `hooks/exp-check.py` calls `report()` after a tool
call that touches the experiment layer and shows the result in the session; it never blocks, and
when the check cannot run it says so instead of passing silently.

`exp check` itself is unchanged: it still exits 1 on any finding, for a repo that runs it in CI.

The hook path is hash-only: `report()` calls the check with reproduce off, so it hashes a run's
stored analysis files and never executes its stored script.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

import exp_check
import exp_reach
import exp_record as rec

ADVISORY = "advisory"
BLOCKING = "blocking"
MANIFEST_CASES = ("manifest-incomplete",)
# The one blocking check of the layer (D17): `exp run --class confirmatory` without a criterion.
LEVELS = {
    **{case: ADVISORY for case in (*exp_check.CASES, *MANIFEST_CASES)},
    "confirmatory-refusal": BLOCKING,
}
SHOWN = 10  # findings listed in the session; the rest are counted


def level(case: str) -> str:
    """A case's enforcement level; one not listed is advisory, since only the refusal blocks."""
    return LEVELS.get(case, ADVISORY)


def read_manifest(path: Path) -> dict:
    """The `[manifest]` table of a settings file (an `experiments/exp.toml` or a placement file)."""
    return tomllib.loads(path.read_text(encoding="utf-8")).get("manifest", {})


def check_manifest(manifest: dict, label: str = rec.SETTINGS_FILE) -> list[exp_check.Finding]:
    """The manifest lists the minimum channels and context fields, each channel with a unit and a
    time base (D3). Extra channels in a run are allowed, so nothing here looks at runs."""
    out = []

    def finding(detail: str) -> None:
        out.append(exp_check.Finding(label, "manifest-incomplete", detail))

    channels = manifest.get("channels", {})
    if not manifest.get("context"):
        finding("lists no context fields")
    if not channels:
        finding("lists no channels")
    for name, spec in channels.items():
        spec = spec if isinstance(spec, dict) else {}
        for key in ("unit", "time_base"):
            value = spec.get(key)
            if not isinstance(value, str) or not value.strip():
                finding(f"channel {name} has no {key}")
    return out


@dataclass
class Report:
    """What one check produced: findings over `runs` runs, the parts of the check that were skipped
    (`skipped`, as `exp check` words them on stderr), or why it could not run at all."""

    findings: list[exp_check.Finding] = field(default_factory=list)
    runs: int = 0
    could_not_run: str | None = None
    skipped: list[str] = field(default_factory=list)

    def text(self, repo: str, check_command: str) -> str | None:
        """The findings message for the session; None for a clean, complete check. A report that
        could not run is worded by the hook, which must also word it when this module fails to
        import. A skipped part is shown even with no findings: a check that did not run says so."""
        if self.could_not_run is not None or not (self.findings or self.skipped):
            return None
        n, runs = len(self.findings), self.runs
        head = (
            f"exp-check: {n} advisory finding{'' if n == 1 else 's'} in {runs} run{'' if runs == 1 else 's'} "
            f"({repo}); nothing was blocked:"
        )
        lines = [head, *(f"  [{level(f.case)}] {f}" for f in self.findings[:SHOWN])]
        if n > SHOWN:
            lines.append(f"  ... and {n - SHOWN} more: {check_command}")
        lines += [f"  [skipped] {note}" for note in self.skipped]
        return "\n".join(lines)


def report(root: Path, repo: str | None = None) -> Report:
    """Check every run of the repo at `root` and its manifest. Never raises: a failure is the report."""
    if not (root / rec.SETTINGS_FILE).is_file():
        return Report(
            could_not_run=f"no manifest: {rec.SETTINGS_FILE} is missing in {repo or root.name}"
        )
    try:
        settings = rec.load_settings(root)
    except rec.ExpError as exc:
        return Report(could_not_run=str(exc))
    except Exception as exc:  # noqa: BLE001 - the hook reports any failure rather than passing silently
        return Report(could_not_run=f"the settings failed to load: {type(exc).__name__}: {exc}")
    try:
        manifest = read_manifest(root / rec.SETTINGS_FILE)
        found, runs = exp_check.check(settings)
        note = exp_reach.skip_note(settings.root)
        return Report(check_manifest(manifest) + found, runs, skipped=[note] if note else [])
    except Exception as exc:  # noqa: BLE001
        return Report(could_not_run=f"the checker failed: {type(exc).__name__}: {exc}")
