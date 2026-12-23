# tests/ — layout & conventions

The suite is organised into **domain subdirectories**. Each `test_*.py` lives in
the subdir for the capability it exercises. Node IDs are
`subdir/test_file.py::test_name`.

## Taxonomy

| Subdir | Owns | Source area |
|---|---|---|
| `ci/` | Meta-tests for CI guards and workflows — one per guarded workflow (#326) | `.github/` |
| `plan_review/` | Plan-review gate (planner/critic classification, plan-lock grammar) | `agents/`, `config/plan_review.yaml` |
| `infrastructure/` | Hooks, secret scanner, protected files, path policy — the cross-cutting **catch-all** | `.claude/hooks/`, `agents/`, `scripts/` |
| `weekly_release/` | The weekly release's gather, engine and notice (built, `PUBLISHED.json`) | `scripts/`, `skills/weekly-release/` |
| `scheduled_ci/` | The scheduled CI reader and fixer (built, `PUBLISHED.json`) | `scripts/`, `reference/` |
| `fixtures/` | Data the tests read (seeded defects); not collected | — |

Files with no domain home stay at the **root**: `test_failure_class_coverage.py`, `test_seeded_defects.py`,
`test_stale_fact_sweep.py`, `test_risk_tier_backtest.py`. `conftest.py` also
stays at root — it must sit at the collection root to apply to every subdir. The tests of the
plugin's skills and hooks stay at the root too: they are built with the code they test and listed in
`PUBLISHED.json`.

## Tie-break order (when a test could fit two domains)

Place by the **most specific domain it asserts against**, first match wins:

1. `ci/` — a meta-test for a CI guard goes here regardless of what the guard
   watches.
2. `plan_review/` — the named capability domain.
3. `infrastructure/` — the catch-all, only when no named domain matches.

## Import contract

- **No `__init__.py` at `tests/` root.** With `--import-mode=prepend` pytest
  inserts `tests/` onto `sys.path`, and the root `conftest.py` puts the repo root
  and `scripts/` there too, so every subdir imports source modules by bare name.
  Each subdir *does* carry an empty `__init__.py`, so a test's package-qualified
  node ID (`subdir.test_x`) stays unique across same-named files.

### Subdir naming caveat — package shadowing

A subdir name must **not** equal an importable top-level source package. Under
`--import-mode=prepend` + per-subdir `__init__.py`, pytest would bind
`sys.modules['<name>']` to the empty test `__init__.py` and shadow the real
package — which is why `agents/` has no test subdir of that name. When adding a
subdir, check that `importlib.util.find_spec('<name>')` returns `None`.
