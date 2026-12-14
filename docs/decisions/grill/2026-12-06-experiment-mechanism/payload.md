# Proposal under review: one mechanism for every experiment

## Problem statement

The owner runs experiments in four repositories. Each repository is a local clone:
- `SergazyNarynov/redrobot` at `C:/Users/petrk/GitHub/redrobot`: private, an industrial robot, a simulator and collaborators who do not have the owner's agent plugin.
- `Osasuwu/jarvis` at `C:/Users/petrk/GitHub/jarvis`: public, the agent's tooling.
- `Osasuwu/jarvis-private` at `C:/Users/petrk/jarvis-private`: private. It is the owner's agent plugin, which ships the skills and hooks.
- `music-intel-mcp` at `C:/Users/petrk/GitHub/music-intel-mcp`: public, music listening data.

There are many kinds of experiment: real-robot days, simulator campaigns, small probes between two candidates, hypothesis tests, checks that a skill or tool works, data-collection replays, comparisons of approaches, bottleneck hunts and blind exploration.

Internal catalogues found three failures:
- About 11 re-measurements in 6 months happened because a cheap channel or the run's context (config, code version, material, path history) was not recorded.
- Past results could not be found. Records sit in 12+ places per repo, and one question family was reopened about 8 times.
- Some experiments ended with no verdict. They had no criterion, n=1, or were simply never concluded.

The existing rules are fragments spread across several skills: a checklist in the planning-review skill, exploratory tickets in the ticket and implementation skills, and a regulation document in redrobot.

## Owner's proposed direction (verbatim, translated from Russian)

"Experiments should collect the maximum of raw data; hypotheses just pick only what they need. If you collect only what you want to measure, new data arrives only in the next iteration; if you measure everything, even what is unneeded now, post-analysis may find something interesting in the 'unneeded' data, and long after the fact you can compare things that are not obvious now. A skill 'experiment', for example. … Experiments exist to understand whether to invest in an option, fix, improve, replace, consider a new option, find a bottleneck, or just collect data blind because it is unclear where to dig. Finding levers too. … One mechanism (a skill or something else) should handle any experiment in any domain for any purpose."

## Design as resolved in the planning session

1. **Raw data by default.**
   - Record all channels of a run, plus mandatory context: code version, config, content hashes of inputs, environment and model, and material.
   - Storage is split by data class and retention period.
2. **Where records live.**
   - The summary and the index live in the project repo, in git.
   - Heavy or private raw data goes to a shared store, and the record holds its hash and address.
   - Personal projects use OneDrive. Run folders are written once under a run id; the index stays in git.
   - Work (redrobot) uses permanent storage on the company cluster.
3. **Form: a skill plus code.**
   - The `experiment` skill holds the judgment: whether to run, which class, how strict, what the verdict is.
   - Code does what can be checked on the artifact.
4. **Strictness is set by the experiment's class** (smoke / exploratory / confirmatory / …).
   - The cost of a run raises strictness within a class.
   - smoke: a record and a yes/no.
   - confirmatory: the criterion and the sample threshold are committed before the run.
   - exploratory: the output is hypotheses.
5. **Fragments.**
   - General experiment rules from other skills move into `experiment`.
   - The diagnosis, prototype and research skills keep their own local experiment contracts and link to `experiment`.
6. **Code in three layers.**
   - **Shared layer:**
     - the record schema, with a schema version in each record;
     - an `exp run` wrapper that captures common context, creates the run folder and writes the index line;
     - a checker that validates the schema and the index, and verifies the criterion was committed before the run record.
   - **Per-repo harness:** writes the domain channels into the run folder the wrapper provides.
   - **Distribution:** redrobot gets a vendored copy. The owner's other repos get the code through the plugin.
   - **Where the checker runs:** in redrobot, in CI. In the other repos, as a plugin hook inside the agent session, because public-repo CI cannot read the private plugin.
7. **Post-hoc findings.**
   - A finding in the raw data that answers a question nobody asked before the run is labelled exploratory only.
   - Status "confirmed" is possible only from a run whose criterion was committed before the run record. The checker enforces this.
8. **Index lines carry a question/topic key.** When an experiment is opened, the wrapper shows past runs with the same key.
9. **Redaction.**
   - Secrets and private fields are redacted before writing.
   - Agent prompts and tool output, and listening history, go only to the personal store.
10. **Robot reference run.** A confirmatory robot experiment includes a re-run of a fixed reference condition beside the new condition.
11. **Record fields replace a human-facing checklist.** No questions are put to the human. The agent fills these fields:
    - the axes the run fixes and the axes it varies;
    - an "unexplained" field written at run time;
    - the sample threshold, with the rule name and inputs, committed with the criterion before the run.

    The threshold rule per class (e.g. smoke n=1; rule of three for rare failures; n from measured noise and the smallest decision-changing difference) is written from sources during implementation.
12. **Verdict forcing.**
    - **Ticket close:** an experiment ticket carries the label `experiment`. An advisory (non-required) check on the PR that closes it looks for a record with a verdict in the diff.
    - **Timebox:** each experiment has a time limit. A session-start hook (CI in redrobot) shows experiments whose time is up. The agent then writes a verdict or "no verdict, time ran out", which also counts as a verdict.
13. **Agent autonomy.**
    - An agent may start an experiment alone if it costs at most 1 h of compute and at most $5 of tokens, uses no robot, and takes no action in external accounts.
    - Anything above that needs the owner's yes.
    - Recording goes through the mechanism in every case.
14. **Adoption signal.**
    - The signal is the share of closed `experiment`-labelled issues across repos that link a record, counted with a GitHub query.
    - The `decision-retro` skill reads it.

## Acceptance criteria as drafted

- AC1. One `experiment` skill exists in the plugin. The general experiment rules from the other skills are replaced there by one link to it.
- AC2. The shared schema, wrapper and checker exist in the plugin. A vendored copy with the same schema version exists in redrobot.
- AC3. Each of the four repos has its harness writing domain channels into wrapper-provided run folders, and a per-repo index in git.
- AC4. The checker rejects:
  - a record with an unknown schema version;
  - a missing index line;
  - status "confirmed" when the criterion commit is later than the run record.
- AC5. Raw data goes to OneDrive (personal) or the company cluster (redrobot) by hash and address. Redaction runs before writing.
- AC6. Experiment tickets carry the `experiment` label. The advisory PR-close check and the session-start timebox display work.
- AC7. Prediction, readable by 2027-03-06:
  - (a) zero re-measurements caused by an unrecorded channel or context among experiments that went through the mechanism, including on the first robot day after rollout if one happens by then;
  - (b) at least two thirds of closed `experiment` issues link a record.

## Nodes (for the coverage sweep)

1. N1 — the `experiment` skill: the agent's judgment of whether to run, the class, the strictness and the verdict.
2. N2 — the `exp run` wrapper: common context capture, run folder, index line, prior-run lookup by question key.
3. N3 — the per-repo domain harness: writes channels into the run folder.
4. N4 — the record schema and per-repo index in git: fields, question key, schema version.
5. N5 — the checker: plugin hook in personal repos, CI in redrobot; schema/version, criterion-before-run, advisory PR-close.
6. N6 — raw storage: OneDrive or the company cluster, hash and address, redaction before write, retention by class.
7. N7 — the timebox and verdict closure: session-start display, "no verdict, time ran out".
8. N8 — the issue lifecycle and adoption measurement: `experiment` label, ticket close, GitHub-query share, read by decision-retro.
9. N9 — distribution: plugin versus the vendored redrobot copy; schema-version drift.
10. N10 — the agent autonomy boundary: cheap runs alone, expensive runs need the owner's yes.

## Asserted prerequisites (for the grounding pass)

1. P1 — redrobot `redrobot/sandbox/config_freeze.py` freezes and verifies a config hash before a blind run.
2. P2 — redrobot `redrobot/sandbox/authoritative_artifacts.py` writes provenance including `config_hash` and a session id.
3. P3 — redrobot `docs/experiments/` holds exactly one entry (001), never concluded.
4. P4 — redrobot `docs/ROBOT_DAY_RUNBOOK.md` makes recording a blocking prerequisite of robot days.
5. P5 — the jarvis-private plugin ships executable code and hooks that run in the owner's agent session (e.g. a session-start or stop hook). A new hook can therefore run a checker and a timebox display in any repo the owner opens.
6. P6 — jarvis GitHub Actions do not check out or depend on jarvis-private. A plugin-hosted checker cannot run in public-repo CI.
7. P7 — the ticket skill (`jarvis-private/skills/to-tickets/SKILL.md`) has an "Exploratory slices" section and puts no label on such slices.
8. P8 — the implementation skill (`jarvis-private/skills/implement/SKILL.md`) has a rule for exploratory issues: a negative result is reported like a positive one.
9. P9 — the planning-review skill (`jarvis-private/skills/grill/SKILL.md`) has an "Experiment-discipline checklist" section with three questions and a heuristic.
10. P10 — the research skill (`jarvis-private/skills/research/SKILL.md`) has a "Local experiment" section limited to one claim and at most two attempts.
11. P11 — the `diagnose` and `prototype` skills exist in jarvis-private and contain their own experiment-like steps.
12. P12 — a `decision-retro` skill exists in jarvis-private and could read a countable signal.
13. P13 — jarvis `config/repos.conf` defines "experiment" for the weekly release as a merged PR touching a configured path prefix. Only redrobot configures one. This is a second, competing definition of "experiment".
14. P14 — music-intel-mcp keeps its raw data in a gitignored data root (`data/petr/`).
15. P15 — redrobot has no dependency on jarvis-private and could not install the plugin for collaborators.
16. P16 — jarvis has `docs/decisions/` with a README that defines the decision-file format.
