---
name: experiment
description: "Run an experiment through the shared record: whether to run at all, its class, the sample threshold, the judgement and the verdict. Trigger: 'experiment', 'эксперимент', 'проверь гипотезу', 'measure whether', a comparison of two variants by runs."
---

# Experiment

**Must not skip** (each at its step): step 2's no-reason stop; step 3's yes for a paid or cluster
run, a robot run the user's; step 5's files before the run; step 6's reason for a second launch
under the same key; step 6a before the verdict; step 8 on exit 4; step 9's order, overclaim check
and `exp timeout` only after the due date; § Experiment tickets' three rules.

One mechanism for every experiment: the judgement here, the record and its checks in the scripts
beside this file. It ends in a **record** with a verdict; a negative or inconclusive verdict is a
result, recorded like any other.

Two scripts, run from inside the repo (it needs `experiments/exp.toml`; one to copy, with the
set-up steps: [placement/parser-bench.toml.example](placement/parser-bench.toml.example)):

- `python -X utf8 "${CLAUDE_SKILL_DIR}/exp.py"` — `run`, `exploratory`, `verdict`, `check`, `lookup`, `extend`, `timeout`, `overdue`, `pr-check`, `analyze`.
- `python -X utf8 "${CLAUDE_SKILL_DIR}/exp_judge.py"` — `key`, `threshold`, `judge`, `press`.

Below, `exp` and `exp_judge` stand for these two lines. Each script's docstring lists its
commands and outputs; the judgement's fields and `exp_judge`'s exit codes are in `exp_judge.py`.

## Steps

### 1. The question key

Name the question as a short kebab-case key (`parser-cache-latency`) and run
`exp_judge key KEY`.

- `is registered` → go on with that key.
- `not in the registry` → read the nearest keys it lists. One asks the same question → use it
  instead. None does → `exp_judge key KEY --add --question "<the question in one sentence>"`.

Done when the key you will run under is registered.

### 2. Prior runs: run or not

`exp lookup KEY` lists the key's earlier runs with class, status, verdict, timeout and record path,
and re-verifies each run's stored channels: a reported channel is raw data that no longer checks
out. Open the record of each and read its verdict and `unexplained`.

Which runs lookup lists as aborted, and from which file it decides: [RUN.md](RUN.md) § 2, read
before judging an aborted or `in-flight` run. An aborted run does not answer the question, but a
new run after one still needs a `rerun_reason` (`other` or `instrument-defect` with one line
suffices), and its channels are worth reading for why it stopped.

- No prior runs → run. An aborted run counts as prior: a lookup reading
  `0 runs, 0 problems, 1 aborted` falls under *Otherwise* and needs a `rerun_reason`.
- A prior run already answers the question → do not run; answer from its record.
- Otherwise a re-run needs a reason, recorded as `rerun_reason` in step 5, of one kind:
  `confirm-exploratory` (confirming an exploratory finding), `physics-change` (the system under test
  changed), `instrument-defect` (the earlier measurement was broken), or `other` with the reason in
  its text. No reason → do not run.

Done when the decision is made and, for a re-run, its reason is written down.

### 3. Class and cost

| Class | For |
|---|---|
| smoke | does the path run at all; the record claims that it runs and no rate |
| exploratory | look, find what to measure |
| confirmatory | test a stated hypothesis against a criterion written before the run |

Only a confirmatory run can end `confirmed`; `exp verdict` refuses it for the others.

**The cheap limit**: ≤ 1 h compute (wall clock), ≤ $5 tokens, no robot, no action in an external
account. A robot run is one that moves real hardware; such a run, or one above the cheap limit,
cannot be smoke; `exp check` reports one. Before a run that calls a paid external API or uses a shared compute host (a cluster), get
the user's yes in chat. A robot run is the user's to start.

Done when the class is chosen and the run's expected cost is written down against the limit.

### 4. The sample threshold

Pick the row that fits, then compute n with `exp_judge threshold RULE …`: it prints the
`{rule, inputs, n}` the judgement carries, with a `note:` line where the rule says to compute
exactly. α = 0.05 two-sided, power 80% throughout.

| Row | When | Rule (`threshold` name) | n |
|---|---|---|---|
| R1 | smoke | `existence` | 1 |
| R2 | exploratory, ruling out a rare failure at rate p | `zero-failure` `--p` | ceil(ln 0.05 / ln(1 − p)) runs, zero failures; one failure voids the plan. n counts independently drawn tasks, not repeats on one task |
| R3 | confirmatory, numeric result | `two-sample-16` `--sigma --delta [--paired]` | per arm ceil(16σ²/δ²) + 1; paired on the same tasks ceil(8σ_d²/δ²) + 2 pairs. Below 6 per arm or 7 pairs: compute exactly |
| R4 | confirmatory, pass/fail | `two-proportion-16` `--p1 --p2` | per arm 16·p̄(1 − p̄)/δ²; outside 10–100 per arm, compute exactly |
| R5 | the inputs above are unknown | `unknown-inputs` `--delta` | pass/fail: plan at p̄ = 0.5, n = 4/δ² per arm. Numeric: an exploratory pilot of at least 12 per arm first (its size is an open question), then R3 with the pilot's σ and the main n inflated by the 80% upper-confidence-limit factor for the pilot's total size (24 → ×1.349, so 28 → 38); or an internal pilot, recomputing n from it |
| R6 | confirmatory | — | a fixed three-run comparison is not a threshold; use R3 or R4 |
| R7 | reporting, any class | — | a pass rate with its Wilson score interval; a difference with the Beta(1 + S, 1 + N − S) posterior interval; never a normal-approximation interval |

A worked example of R3 and the sources: [BASIS.md](BASIS.md) § 4.

Done when n and the rule that gave it are fixed.

### 5. Before the run: the judgement draft and the criterion

Write the judgement as a JSON file outside the repo; read the example in [RUN.md](RUN.md) § 5
before writing it.

`axes` names every axis held fixed and every axis varied; `rerun_reason` is the step 2 reason as
`{"kind": …, "text": …}`, or `null` for a first run.

Confirmatory: also write the **criterion** file: the hypothesis, the threshold, the axes, and which
result confirms it and which rejects it. `exp run` copies it into the run folder and records its
hash; a confirmatory run without one is refused.

Done when both files exist and nothing in them depends on the run's outcome.

### 6. The run

One `exp run` covers the whole sample: the harness loops over the n runs and writes its results
into `$EXP_CHANNELS_DIR`. A second launch under the same key is a re-run and needs a reason.

A channel is a file at the top of `$EXP_CHANNELS_DIR`; only those are scanned for secrets and
stored. Write one file per channel, the trial in its rows, not in subfolders. What becomes of any
other file the harness leaves, and the environment it runs in: [RUN.md](RUN.md) § 6, read before
writing the harness.

Open each channel file once, write each event as a row and flush after it; hold nothing back for the
end. The wall-clock kill leaves no chance to flush: only what is on disk survives, and the wrapper
still places it in the record. A crashed or killed run is the one most worth reading.

```
exp run --key KEY --class CLASS [--criterion FILE] [--input PATH]... [--config FILE]... [--model NAME] [--material TEXT] [--timebox DAYS] -- COMMAND [ARG]...
```

The record gets a timebox: a due date `DAYS` after the start, 14 by default or the repo's
`[closure] timebox_days`. Past it with no verdict, each session start lists the run (step 9).

The run's id is on the stderr line `exp run: <run id> in-flight`, after any warning about a
missing context field. A confirmatory run that turns out not to test its
criterion → `exp exploratory RUN_ID --reason TEXT`.

### 6a. The analysis

The numbers, tables and figures the verdict rests on come from one script, stored with the run so
anyone can re-run it on the stored channels: one self-contained Python file (standard library and
installed packages only) that reads the channel files in `$EXP_CHANNELS_DIR` and writes each result
as a named file into `$EXP_ANALYSIS_DIR`, deterministic: fixed seeds, sorted order, no timestamps or
paths in what it writes, text files written with `encoding="utf-8"` and `newline="\n"`. Then:

```
exp analyze RUN_ID --script FILE [--output NAME]... [--figure NAME]... [-- ARG...]
```

It runs the script on copies of the stored channels in an empty folder for at most an hour, and
stores the script and each named file under the run folder's `analysis/`, named with their hashes in
the record's `analysis`; a file it writes that no flag names is not stored, and is named on stderr.
Run it after the run has ended and before the verdict: `exp analyze` refuses a run with a verdict,
and a second one replaces the stored analysis whole.

- **Which runs need one.** A run that started confirmatory, fixed at run start (one demoted with
  `exp exploratory` still needs it); for smoke and exploratory runs it is optional. `exp verdict`
  refuses a run that needs one and has none unless given `--no-analysis REASON` (stored in the
  verdict). An aborted run (step 2) has no complete result to analyze: `exp analyze` refuses it, so
  its verdict takes `--no-analysis`.
- **What reproduces means, and host-local inputs.** [RUN.md](RUN.md) § 6a, read before writing the
  script.
- **The secret scan.** What goes to `analysis/` is scanned as channels are: a finding refuses the
  whole analysis, nothing stored, so change the script not to write the secret. An output or figure
  that is not UTF-8 text cannot be scanned and is kept out of git in `unplaced/analysis/`; a script
  that cannot be scanned is refused.

### 7. After the run: the judgement

Read the channels, and the analysis outputs when the run has them. In `unexplained`, write every result the hypothesis and the known mechanism do
not account for: an outlier, a run that behaved differently, a number off the expected scale.
Update `cost` to what the run actually spent. Then `exp_judge judge RUN_ID FILE`, which writes the
judgement into the record (an ended run, not one in flight) and warns about each judgement case
`exp check` will report.

- Exit 0 → go to step 9.
- Exit 4, `press required` → step 8. It comes when a confirmatory run, or a run above the cheap
  limit, has an empty or boilerplate `unexplained` ("none", "as expected").

An empty field is allowed, not by itself a sign of a bad run; the mechanism measures how often one
later led to a re-measurement.

### 8. The press

Dispatch a fresh-context subagent in the foreground with the paths of the record, the run folder's
channels and the criterion, not your reading of them, and the task: find every result in the
channels that the hypothesis does not explain, or say that it found none and what it checked. Then
write its outcome:

```
exp_judge press RUN_ID --result found|none-found --outcome "<what it checked and what it found>"
```

`found` also writes the outcome into the record's `unexplained`: copy it into your judgement file's
`unexplained` too. A later `judge` with a different `unexplained` drops the press, which is then
owed again.

### 9. Verdict and check

Record the verdict last. First run `exp check RUN_ID` and fix each finding you can (a judgement
field → edit the file and re-run `judge`; a re-run that drops the press sends you back to step 8).
When the run has an analysis, run `exp check RUN_ID --reproduce` instead: only it re-runs the stored
script (a plain `exp check` and the hook only hash the stored files). Its four findings:
[RUN.md](RUN.md) § 9, read before fixing one. Then draft the answer: the verdict you mean to record
(`confirmed`, `rejected` or `inconclusive`, by the criterion for a confirmatory run) and the result
with the R7 interval, in a file outside the repo, as step 5's judgement file is. Run the
overclaim check below on that draft, against the judgement as it now stands. Then record the checked
verdict with `exp verdict RUN_ID confirmed|rejected|inconclusive`, give the checked answer, and run
`exp check` once more: name each finding left in your report. Any change to the judgement after the
check (a `judge` re-run) and any `exp exploratory` puts the answer through the check again, and a
verdict that check narrows is recorded again (`exp verdict` overwrites it).

**The overclaim check** (why: [BASIS.md](BASIS.md) § 9) is required in either of two cases: the
record's `class` is confirmatory or its `class_switch` shows it was; or the run is a robot run or
above step 3's cheap limit, read from the `judgement.cost` step 7 set to what the run actually spent
and from its wall clock from start to end. A run with no `judgement.cost` counts as above the limit.
Any other run may skip the check, and its answer says so. Dispatch a fresh-context subagent in the
foreground with the paths of the record, the run folder's channels, the criterion file when the run
has one, and the draft, not your reasoning about them, and the task: list every sentence of the
draft, the drafted verdict included, that claims more than the criterion, the record's
`judgement.axes` and the channels' data allow (a claim wider than the axes varied, a number the
channels do not give, a pass rate or a difference without its R7 interval, an exploratory or
inconclusive result phrased as confirmed), or say it found none and what it checked. Narrow each
listed sentence, the verdict included, or keep it and name it in the answer with why it stands. A
call that errors or returns neither a list nor "none" is not a clean check: dispatch it once more;
if that fails too, the check did not run: the answer's first sentence says it is unchecked, and why.

Done when the record has a verdict, `exp check` shows no finding left unexplained in your report,
the overclaim check has run on the answer as given or the answer names its skip or its failure,
and the answer to the question cites the run id.

**Past the timebox with no verdict** (`exp overdue` lists such runs), close it one of three ways:

- `exp verdict RUN_ID …` as above, when the run can still be judged;
- `exp extend RUN_ID --reason TEXT [--days N]` — once per run (a second is refused), the reason
  saying what the extra time is for;
- `exp timeout RUN_ID --reason TEXT` — after the due date only. A timeout is a status, not a
  verdict: it records that the run was abandoned; a later `exp verdict` supersedes it and keeps it
  as history.

## Experiment tickets

Detail: [TICKETS.md](TICKETS.md) § Experiment tickets, read before filing, taking, labelling,
classifying, working or closing one. At their moment:

- **Label.** Filing or taking one without `experiment`: add it when
  `gh label list --search experiment --json name` prints that exact name (the search is fuzzy);
  a repo without it, go without.
- **Search plan.** A grill that ends with a measure and a target but no criteria for the solution
  hands over a search plan, not a design: [SEARCH-PLAN.md](SEARCH-PLAN.md), read before writing one.
- **Negative result.** A false criterion is still recorded, in the record's verdict and in the PR
  and the issue, exactly as a positive one (criterion, what the run produced, true or false), from
  step 9's checked draft; a sentence added or changed there goes through the check again when
  step 9 required it. The closing PR or comment names the run id and verdict; a timeout is a
  status, not a verdict.
- **No `experiments/exp.toml`.** No record: the PR and issue carry the result, plus the repo's
  journal or experiment log if any; the overclaim check runs when the run was planned as
  confirmatory or is a robot run or above step 3's cheap limit (an unwritten cost counts as above),
  its subagent given the criterion and run output in place of the record and channels, the axes
  from the criterion or issue.
