# Shadow review

A measurement, not a gate (#2233). After every code-gate review of a jarvis PR, a second review
runs on the same head with AutoCraft's claims-check prompt, once on Opus and once on Sonnet. It
posts nothing on the PR and decides nothing; its results are artifacts, compared by hand against
code-gate's findings on 10 PRs to decide whether code-gate's review should change.

Workflow: [`.github/workflows/shadow-review.yml`](../../.github/workflows/shadow-review.yml).
Helper: [`.github/scripts/shadow_review.py`](../../.github/scripts/shadow_review.py).

## What runs, and when

1. A `Code Review` run of a `pull_request` event completes with success. Its `workflow_run`
   event starts `Shadow Review` from the default branch. Dispatch runs (untrusted PRs) and bot
   actors are not shadowed.
2. Job `target` binds the run to code-gate's `{pr, head_sha}` with `code_gate_verdict.py
   resolve`, takes the base SHA from the run's `pull_requests[]`, and downloads code-gate's
   `review-evidence-<attempt>`. It skips (green, reason in the step summary) when code-gate did
   not review that head: draft, cosmetic, untrusted, files-incomplete, or no evidence.
3. The rate cap, from AutoCraft: at most 3 Opus legs per PR per UTC day, and 120 minutes
   between them. It counts this workflow's own earlier runs for the PR (by run-name) whose
   `review (opus)` job reached its `Run shadow review` step: a leg that stopped before the
   reviewer ran (a head moved after code-gate's review fails `prepare`) spent nothing and
   takes no slot.
4. Job `review`, one leg per model. Same posture as code-review.yml: base checkout, the head
   staged inert under `.pr-head/` by `code_gate_verdict.py prepare`, read-only token, env scrub,
   the composite's tool lists with the one write grant moved to `.review/shadow.json`. Both legs
   run `--max-turns 20 --effort high`. The reply is validated and stamped with its PR, SHAs,
   model and cost, then uploaded as `shadow-review-pr<N>-<model>-<attempt>` (90 days). An invalid
   reply is still uploaded, with its cost, and turns only that leg red.
5. Job `record` pairs code-gate's findings and cost (read from its 7-day execution log, before
   it expires) with each model's newest leg, so a "Re-run failed jobs" attempt keeps the leg
   that passed before: artifact `shadow-record-pr<N>-<attempt>` (90 days) and a table in the
   run's step summary. Code-gate's row reads `missing` when its evidence could not be read.

The shadow cannot reach the merge path: `code-gate`'s verdict reads review runs of
`.github/workflows/code-review.yml` only, no shadow artifact is named `review-evidence-*`, no
check is attached to a PR, and no token can write.
[`tests/ci/test_shadow_review_guard.py`](../../tests/ci/test_shadow_review_guard.py) pins each.

**Limits.** The review job runs `shadow_review.py` from the PR's base commit, so a PR whose base
predates this workflow fails its legs until it is updated. A head that moved after code-gate's
review fails `prepare`; the next `Code Review` run starts a fresh shadow, subject to the cap.
Code-gate's cost is its uploaded execution log's, and the composite uploads one log per run:
the second review attempt's when it needed one. Its cost then leaves out the first attempt,
and the jobs API cannot tell, since it lists the job's steps and not the composite's. Read
code-gate's cost as a lower bound when the run's log shows `Run code review (attempt 2)` ran.

## What the variants isolate

| comparison | isolates | caveat |
|---|---|---|
| claims prompt on Opus vs claims prompt on Sonnet | the model | none: same prompt, turns and effort |
| claims prompt on Sonnet vs code-gate (Sonnet, its own prompt) | the format | not clean: code-gate's effort and turn budget differ, and turns are recorded per leg, not controlled |

## The comparison record

One row per PR in `docs/research/shadow-review-records.md`, written by later PRs from the
`shadow-record-*` artifact and the PR's history (what was later fixed, reverted or reported):

- each finding from code-gate and from each leg, marked **real**, **false positive** or
  **unverifiable**, with the `path:line` it was checked at;
- each `contradicted` claim judged the same way;
- each flagged decision conflict marked **real** (the PR goes against the decision) or
  **topic-only** (it only shares the topic);
- cost per variant in USD, and turns.

## Decision rule, fixed before the first record

After 10 PRs, switch code-gate's review to the claims prompt only if a claims leg found a real
defect that code-gate missed on at least 2 of the 10. The model then follows the Sonnet leg: if
it caught those defects too, Sonnet; otherwise Opus. Fewer than 2 such PRs: keep code-gate as it
is and retire the shadow.

## Stopping it

Set the repository variable `SHADOW_REVIEW` to `off` (Settings → Secrets and variables →
Actions → Variables). Every run then skips at `target`. Remove the workflow when the
measurement ends.

## Not yet covered

music-intel-mcp, the issue's second repo, does not host this workflow yet; it is open work on
#2233.
