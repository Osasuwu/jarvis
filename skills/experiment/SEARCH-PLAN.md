# Experiment — search plan

What a grill hands over when nobody can write acceptance criteria for the solution, only a measure
and a target: "improve X", "find a solution to X", "try options in direction X". Such a task ends in
a **search plan**, not a design, in one issue that holds the whole search. A task whose criteria can
be written is a design task, however it is worded.

## The plan

- **The pain**: the problem the measure stands for.
- **The measure and the acceptance rule, with an envelope**: which refinements of the measure the
  agent makes itself, each with its reason written into the issue. The measure leaves the envelope
  when it no longer describes the named pain.
- **The families of solutions.**
- **Step 0 per family**: baseline, noise floor and ceiling, taken before any improvement; a family
  whose ceiling is under the target is dropped without a run.
- **The stop points**, below.

The criterion before each run, the budget and what was tried are runs under one question key
([SKILL.md](SKILL.md) step 1): the plan names the key and restates none of them.

## Working the search

The agent picks each next step itself, within and between families. It stops and goes to the user at
three points: the measure leaves the envelope; the conclusion "nothing further to gain"; the budget
runs out. At each family close and before "nothing further to gain", a fresh-context subagent reads
only the issue and checks that the measure is the plan's and that the result follows from the records:
the searching session cannot see its own drift.
