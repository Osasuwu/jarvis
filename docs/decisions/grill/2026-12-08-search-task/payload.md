# Payload — search tasks and the test of the loop's issue path (2026-12-08)

The proposal as sent to the critic. No operator analysis.

## Problem statement

Two things happened in the first week of December 2026.

1. The weekly self-improve loop (`weekly-retro`, in the `jarvis` plugin from `Osasuwu/jarvis-private`)
   filed its first issues: jarvis-private #291–#295 (label `origin:self-improve`, milestone
   `self-improve`). By design (decision 2026-11-30, `docs/decisions/2026-Q4.md`) the loop only finds and
   files; it does not do the work. Nobody has yet run the path that is supposed to do the work: an
   orchestrator session (`/orchestrate`) handing each issue to an `/implement` worker.
2. The owner gave an agent an abstract task ("improve the `/research` skill") with no method. The agent
   ran 12 iterations in one session. Result: two gains, three unproven trials, and the starting problem
   (25 of 27 research reports end with status `open`) did not move. The measure changed twice during
   the series (share of `open` reports → share of confirmed quotes → tokens per run), both times by the
   agent without the owner's word. A baseline and noise floor for the third measure were taken at
   iteration 7 and its ceiling at iteration 11 ("no lever above 2% of a run").

A second case of the same kind of work exists in `SergazyNarynov/redrobot` (local clone
`C:\Users\petrk\GitHub\redrobot`): the planner convergence marathon and rounds 1–9
(`docs/plans/core-marathon.md`, `docs/plans/core-convergence-round*.md`,
`docs/plans/core-convergence-history-synthesis.md`, `docs/plans/round-6/audit-2026-10-14-process.md`,
`docs/plans/round-N/README.md`, `docs/project-frame.md`). A reading of that record counted 15 owner
interventions over about 190 experiments: 8 changed the measure or the acceptance rule, 4 changed the
family of solutions, 3 set a stop or a budget, 4 corrected an agent or instrument error (some count
twice). That repo added, one incident at a time: a criterion written before the run, an exit rule,
an hour-0 baseline, a ceiling estimate before a round, a second-session audit, an index of what was
tried.

Already decided and not reopened here: the 2026-11-30 loop decision, and the 2026-12-06 decision "one
mechanism for every experiment" (an `experiment` skill, record schema, criterion before the run,
verdict at close — decided, not yet built; `docs/decisions/2026-Q4.md` and
`docs/decisions/grill/2026-12-06-experiment-mechanism/ac-revised.md`).

## Proposed direction

1. No new skill for improvement work now. The existing path "loop issue → `/orchestrate` →
   `/implement`" is tested first: one orchestrator mandate naming jarvis-private #291–#295, started by
   the owner, by 2026-12-31. If 2 or more of the 5 issues needed their text edited before or during
   the run, the text the loop files issues with is fixed.
2. `/grill` (the design-interview skill, `skills/grill/SKILL.md` in jarvis-private) tells a search
   task from a design task. Sign: at its frame questions nobody can write acceptance criteria for the
   solution itself, only a measure and a target. Tasks worded "improve X", "find a solution to X",
   "try options in direction X" all fall here when the sign holds. The rule lives in the skill's
   description (one added branch) and a short block in its body.
3. For a search task the grill's output is a search plan in one issue, not a design: the measure and
   the acceptance rule; a step 0 for each family of solutions that takes the baseline, the noise floor
   and the ceiling; a criterion written before each run; an exit rule; a budget; a running list of
   what was tried, kept in the same issue.
4. One session works the search from that issue, step by step, and writes each result into it. Inside
   a family, and when moving from one family to the next, the agent picks the next step itself. It
   must stop and go to the owner at three points: any change to the measure, the acceptance rule or
   the set it is measured on; the conclusion "nothing further to gain"; the budget running out.
   `/orchestrate` is not changed.
5. First case for the search path: the `/research` reports (25 of 27 `open`), started after the
   orchestrator run of point 1, read on 2027-01-31.
6. The loop's own success number: for a skill built from a loop finding, calls > 0 and no new `gap`
   lines with its key after its `built` line in the gap ledger. Counted by hand at the read date; a
   counters line is added when the first built skill exists.
7. Two issues labelled `experiment` in jarvis-private for exit checks from the 12-iteration series
   that have no owner (gatherer agent: audits of the next three reports; auditor model: score against
   person-labelled claims).

Open and stated as open: which command starts the session that works a search issue. `/implement`
takes one issue to one PR; a search will produce several PRs.

## Acceptance criteria as drafted

- AC1. By 2026-12-31 one `/orchestrate` run named jarvis-private #291–#295. Recorded per issue:
  merged, closed with a reason, or left, and whether its text was edited by the owner.
- AC2. The grill skill's description names the search-task branch; its body has a block giving the
  sign and the required contents of a search plan (point 3) and the three stop points (point 4).
- AC3. The `/research` search issue exists after a grill, carries every item of point 3, and at its
  close holds the named measure before and after.
- AC4. Two `experiment` issues filed.

Predictions that come out false if the decision is wrong:

- P1. By 2026-12-31 at least 4 of the 5 loop issues are merged or closed with a reason without the
  owner rewriting their text.
- P2. By 2027-01-31 the `/research` search issue is closed with the named measure before and after,
  the measure did not change without the owner's word, and the owner prompted the method fewer than
  two times.
- P3. By 2027-02-28 at least two search tasks in session transcripts went through a grill that
  produced a search plan. Fewer than two such tasks: "not tested".
