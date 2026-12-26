# The plan-review modules (`agents/*.py`)

Plan-review pipeline — shared grammar and classification logic for
`/implement`'s plan stage, whose planner and critic agents live in the jarvis
plugin (`agents/*.md`, built from jarvis-private), and for CI's risk-tier.

| Module | Role |
|--------|------|
| `path_policy.py` | The one reader of `config/protected-paths.json` and its glob dialect: per-repo buckets → AFK class, risk floor, gate-machinery flag. Read by `risk_tier.py`, `to_tickets_afk_fit.py`, the plan classifier, and `code_gate_verdict.py` (by file path, stdlib only) (#2067) |
| `plan_review_config.py` | Loader for `config/plan_review.yaml` — `exempt`/class-2/class-3 thresholds & criteria; shared-surface globs are the `guarded` bucket of `config/protected-paths.json` (#1685, #1707, #2067) |
| `plan_classifier.py` | `classify()`/`classify_task_row()` — change-set → ordinal `1`/`2`/`3`; `label_for()` maps to `afk:2-plan`/`afk:3-human` (#1685, #1707) |
| `plan_lock.py` | `## Plan` section strict parser (a plan section holds only steps and one `lock:` line; text below the lock, such as a client's footer, is outside it), `verify_lock`, and `python -m agents.plan_lock publish <issue> --plan-file <path>` — the single path that writes a locked plan into an issue body (#1685, #2008) |
| `implement_plan_gate.py` | `evaluate_trigger()` — `/implement`'s ex-ante plan-gate trigger; no label waives the class-2 plan (#1688, #2110) |
| `plan_assumptions.py` | Assumption-extraction helpers for the planner subagent |
| `critic_verdict.py` | Critic verdict grammar shared by the critic panel, fail-closed resolution, and `python -m agents.critic_verdict check <verdict.json> [...]` — `/implement`'s runtime check, non-zero when any verdict blocks (#1686, #2018) |

## Vendored into the jarvis plugin

`/implement` runs a byte-identical copy of these files from jarvis-private
`skills/implement/plan_stage/`, pinned to a jarvis commit in its `UPSTREAM.json`:

- `agents/{__init__,critic_verdict,implement_plan_gate,path_policy,plan_assumptions,plan_classifier,plan_lock,plan_review_config}.py`
- `config/plan_review.yaml`
- `config/protected-paths.json`
- `tests/plan_review/**`

After changing any of them, run `python scripts/sync_plan_stage.py --jarvis <jarvis clone>`
in jarvis-private and open a PR there. Until then `/implement` keeps the older copy:
jarvis-private#226 added no automatic drift check.

## Running tests

    pytest tests/plan_review/ -x -q

Hermetic — no live services required.
