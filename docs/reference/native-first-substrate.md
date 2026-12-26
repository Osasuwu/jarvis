# Native-first substrate

Pull-only detail for AGENTS.md → *Substrate rule*.

## Routing table

- Telegram → Channels
- Scheduling → `/loop` or scheduled tasks
- Background → desktop agents

## Existing justified custom code

Claude Code has no primitive for a required CI check or a scheduled job that runs without a
session, so these stay custom code on merit:

- `.github/scripts/` — the merge gates (`risk_tier.py`, `code_gate_verdict.py`,
  `waiting_human_review.py`) and `pin_drift.py`.
- `agents/` — the plan-review grammar and path policy the gates and `/implement` share.
- `scripts/` — the AFK-fit helper `/to-tickets` calls and the gates' backtests. The code of
  the weekly release, the scheduled CI reader and fixer, and memory sync is built here from the
  operator's private repo (`PUBLISHED.json`).

The rule is "native-first, not a ban", for any language — decision `d9be0390` (2026-05-20).
