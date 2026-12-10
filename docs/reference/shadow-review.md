# Shadow review (retired)

A measurement, not a gate (#2233). From 2026-11 to 2026-12, after every code-gate review of a
jarvis PR, a second review ran on the same head with AutoCraft's claims-check prompt, on Opus
and on Sonnet. It posted nothing on the PR and decided nothing.

**Outcome.** The decision rule fixed before the first record was met, under the reading that a
real miss includes documentation or a decision record out of step with the code: the Opus claims
leg found real misses on 3 of 10 PRs and the Sonnet leg on 1, so code-gate moved to the claims
prompt on Opus. The workflow, its helper and its tests were removed in #2297, once
`code-review.yml`'s pin carried the claims-check review.

- Records, one row per PR: [`docs/research/shadow-review-records.md`](../research/shadow-review-records.md).
- Decision: [`docs/decisions/2026-Q4.md`](../decisions/2026-Q4.md), entries of 2026-12-09 and 2026-12-10.
- How code-gate blocks now: `REVIEW.md` § What blocks.
- The removed workflow (Shadow Review), its helper script and its two test files are in git
  history before #2297.

The repository variable `SHADOW_REVIEW`, the workflow's off switch, has nothing left to switch.
