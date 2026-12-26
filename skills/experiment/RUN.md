# Experiment — run detail

Moved here from [SKILL.md](SKILL.md) to keep it under the size Claude Code re-attaches after a
compaction. Step numbers are SKILL.md's; each step there says when to read its
section here.

## 2. Prior runs

Aborted runs, listed after the others under `aborted (no complete result):`, are runs killed at the
wall-clock limit, interrupted, or left `in-flight` past it (the wrapper died); one with no
wall-clock limit left `in-flight` stays listed `in-flight`, as it cannot be told from one still
going; one with a verdict is complete, never aborted, whatever its status. Lookup decides from each
run's record, from its index file only when the record cannot be read.

## 5. The judgement draft

Write the judgement as a JSON file outside the repo, for example:

```json
{
  "axes": {"fixed": ["model", "prompt"], "varied": ["retrieval"]},
  "cost": {"robot": false, "compute_hours": 0.5, "usd": 2, "external_action": false},
  "threshold": {"rule": "two-sample-16", "inputs": {"sigma": 2.0, "delta": 1.5, "paired": false}, "n": 30},
  "rerun_reason": null,
  "unexplained": ""
}
```

`cost.robot` is true for a run that moves real hardware, `cost.external_action` for one that acts in
an external account.

## 6. The run

Any other file the harness leaves in the run folder (under a subfolder of `channels/`, beside it,
a changed criterion copy, a link) stays on this device, moved unscanned into the git-ignored
`unplaced/stray/` and named in the record's `end.stray` and on stderr; one that cannot be moved
there is deleted, and the record says so.

The harness waits for what it starts: anything still running 2 s after it exits is killed and
counted in `end.left_running`, on Linux except a process in a session of its own (`setsid`). There
the harness has no terminal: ssh and sudo cannot ask for a password, and Ctrl-C reaches it as
SIGTERM.

`exp run` sets `PYTHONUNBUFFERED=1` unless the variable is already set, so what a Python harness
prints is stored as it prints it. A file it opens still needs a flush after each row, and a harness
in another language, one started with `python -I` or `-E`, or one that passes a child its own
environment flushes its output itself. An unbuffered `print` writes the text and the line end apart,
so lines that several threads or processes print at once, to stdout or stderr, come out torn: let one
of them write the rows, to a channel file. `PYTHONUNBUFFERED=` (set and empty) switches it off for a
run.

## 6a. The analysis

**What reproduces means.** Each `--output` file comes out byte for byte the same when the stored
script is re-run with the same arguments on the stored channels; a `--figure` only has to be
re-made and non-empty, its bytes not compared, so put the numbers a figure shows in an output too.

**Host-local inputs.** When the analysis reads a personal channel (agent prompts, tool output,
listening history) or a channel kept on this device in `unplaced/` (one that could not be scanned
or reach its store), every output and figure is kept out of git in `unplaced/analysis/`; a channel
in `unplaced/` exists only on this host, so its analysis reproduces only here.

## 9. The `--reproduce` findings

`exp check RUN_ID --reproduce`. Its four findings: `analysis-missing` (needed and none: step 6a,
or `--no-analysis`), `analysis-changed` (a stored analysis file gone or its bytes changed),
`analysis-not-reproducing` (an output came out different, or a figure not re-made),
`analysis-unrunnable` (a channel it reads unreachable, changed or on another host, or the script
failed or ran out of time).
