# Experiment — tickets

Moved here from [SKILL.md](SKILL.md) to keep it under the size Claude Code re-attaches after a
compaction. Step numbers are SKILL.md's.

## Experiment tickets

An issue whose deliverable is an answer rather than a behaviour (a hypothesis, measured against an
acceptance criterion pre-registered before the run) is an experiment ticket. `/to-tickets` files
such a slice, `/triage` classifies one filed without it, and `/implement` works one; all three
link here.

**The label.** An experiment ticket carries the `experiment` label in every repo that has it
(`gh label list --search experiment --json name`, matched by its exact name: the search is
fuzzy): apply it when you file one, add it when you take one that lacks it. The label is the repo's; where it is missing, the ticket goes without. The adoption count
below finds experiment issues by it.

**The adoption count.** `python <skill dir>/exp_adoption.py` counts, over the repos listed in
`adoption.toml` beside it (private repos included; a repo adopting this layer is added there), the
share of closed experiment issues that name a run whose record has a verdict. Without that file it
counts nothing and exits 2: copy `adoption.toml.example` and name your repos. Its
first line, `repos configured:`, lists every repo in that file, and it names every repo it could
not read. Two kinds of issue stay out of the share, each printed with its reason and counted beside
it: one closed as anything but completed (not planned, duplicate, any other reason, or none), and
one that is unverifiable (no named record could be read from the default branch, or a closing PR
could not be read). A run that names an unreadable repo (exit 1) is a partial count, not the share.

**Its AFK class follows its oracle and its run.** It is classified by task type, never by the paths
it touches. It is **AFK-eligible if and only if its criterion has an objective, machine-checkable
oracle and its run can start without the user** at step 3. The oracle is one of:

- **pseudo-oracle** — a second implementation derived independently from the spec (the code's own
  steps written out again are not one);
- **analytical solution** — a closed-form answer for some inputs;
- **metamorphic relation** — a known relation between outputs of related inputs;
- **property invariant** — a property every output must hold;
- **golden run** — a stored output from a trusted earlier run.

These five are a selection from the nine oracle approaches catalogued in Kanewala & Bieman's review
of scientific-software testing (arXiv:1804.01954); "property invariant" is this skill's name for the
review's property-based testing, and the review found no applications of property-based testing or
golden runs in the studies it covered.

Each outcome is a class, labelled by `/to-tickets`' class-label rule (`../to-tickets/SKILL.md`
§ 3a):

- **AFK-eligible** → class 1, `afk:1-auto`: an unattended `/implement` worker runs it and its
  oracle checks the result.
- **Interactive** → class 3, `afk:3-human`, for either of two reasons. A slice with no oracle from
  this list is interactive, since a human judges its result. A slice whose run calls a paid external
  API, uses a shared compute host (a cluster) or is a robot run is interactive whatever its
  oracle, since step 3 has the user say yes to a paid or cluster run and start a robot run
  themselves. Record the reason as the slice's AFK decision and route it to interactive
  `/implement`: `afk:3-human` keeps it out of an unattended `/orchestrate` run.

**A negative result is a result.** The ticket's AC says so: when the criterion comes out false, the
run must still record it, in the record's verdict (step 9) and in the PR and the issue, exactly as a
positive one: the criterion, what the run produced, true or false. That text is the answer: write it
from step 9's checked draft, and when step 9 required the check, put any sentence it adds or changes through it
again. The PR or comment that closes the
issue names the run id and its verdict; a timeout is a status, not a verdict. After
`gh pr create|edit|ready|merge`, a hook checks a PR that closes an `experiment` issue for that and
prints an advisory finding when no named run has a verdict; `exp pr-check [PR]` runs the same
check by hand. In a repo without
`experiments/exp.toml` there is no record to write: the PR and the issue carry the result, and
the repo's journal or experiment log too, where one exists. The overclaim check still runs on that
result in the same two cases as step 9: the run was planned as confirmatory, or it is a robot run
or above the cheap limit by step 3's definition (compute, money, wall clock or an external action),
a cost not written down counting as above. The subagent gets the criterion and the run's output in
place of the record and the channels, and judges the axes by the ones the criterion or the issue
names.
