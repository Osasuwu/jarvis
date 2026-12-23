# Unattended run

A scheduled task, the weekly routine where the plugin has one, runs `decision-retro` with nobody at the keyboard. The rule in `SKILL.md` § Modes holds throughout: the report files are the only writes. This file says what changes per step; a step it does not name runs as written.

## Projects

Every project in the memory store that keeps a journal: each `<store>/memory/<owner>/<repo>/` holding a `decisions.md`, where `<store>` is `$JARVIS_MEMORY_STORE` when set, else `~/.claude/memory-store`. A machine-local memory directory is outside this run; its journal waits for an attended run in that project. On a device with no store, the run takes one project, the one it was started in, from its machine-local memory directory. Run steps 1–5 once per project, each with its own batch and its own report.

## Step 1: the batch

Take the due entries as step 1 lists them, oldest first, up to 10 per project, plus every due loop entry on top of the cap (`SHARDS.md` step 1). Leave out every entry an earlier report in `<memory dir>/decision-retro/` still holds as a `- [ ] verdict` or `- [ ] loop-verdict` line: it waits for the attended run, and scoring it twice gives the user two verdicts to reconcile.

A repo journal (`SHARDS.md`, `REPO-JOURNAL.md`) needs a local checkout of the project, read as it is: the run fetches and switches nothing. With no checkout at hand, the report says `repo journal: unread (no local checkout)` and the batch is the memory journal alone.

Done when each project's batch is listed in its report.

## Steps 2–4

As written. The process judge is still blind, and a disputed verdict is still recorded as returned.

## Step 5: the report

Write `<memory dir>/decision-retro/<run date>.md` per project:

```
# Decision retro <owner>/<repo>, <run date>

Unattended run. Batch: <n> entries (<m> from the repo journal). Checkout read: <path> @ <short sha>, or none.

## Pending
- [ ] verdict · <entry date> "<first clause>" · process <verdict> (<flawed elements>) · record <verdict> · outcome <verdict> [recheck <date>] · <quadrant> · lesson: <one clause> · by <attribution> · evidence: <link or quote>
- [ ] loop-verdict · <entry date> "<first clause>" · unconfirmed · process <verdict> (<flawed elements>) · record <verdict> · outcome <verdict> [recheck <date>] · lesson: <one clause> · by <attribution> · evidence: <link or quote>
- [ ] dispute · <entry date> "<first clause>" · judge said <verdict>; disputed because <reason>
- [ ] finding · <element> · entries <dates> · by <attribution> · candidate: <change> → <carrier>
- [ ] confirm · <date> <slug> — <first line of ## Ответ>

## Calibration
<step 4's buckets>

## Unread
- <entry or journal> — <reason>
```

Findings go in step 5's order: dumb luck, patterns, calibration, notes. A `verdict` line carries every field step 6's review line needs, so the attended run writes that line without scoring the entry again. A loop entry (`SHARDS.md`) gets a `loop-verdict` line instead: the loop's verdict on itself, with no quadrant until the user confirms it. A project with an empty batch and nothing to confirm still gets its file, with `none` under `## Pending`: a missing file means a run that did not happen.

## Steps 6 and 7: nothing written

- Step 6 writes no review line and posts no review comment: each waits for the user to confirm its `verdict` line.
- Step 7 runs `confirm.py list` only, against the checkout's `docs/decisions`, and turns each row into a `confirm` line. No branch, no cell, no PR. The attended run lists again, fresh, before it asks.

Done when every project the run took has its report file and the final reply lists the paths.
