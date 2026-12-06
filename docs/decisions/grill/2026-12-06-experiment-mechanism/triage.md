### F — Fact corrections
| # | IDs | Correction | Evidence |
|---|---|---|---|
| F1 | G2 | Prerequisite P7 should read: the "Exploratory slices" section names no experiment-specific label. The slice is not unlabelled; it gets an `afk:*` class label (or a HITL marker) and a starting status label at publish. | `C:/Users/petrk/jarvis-private/skills/to-tickets/SKILL.md:71-83`, `:156-161`, `:166` |
| F2 | G4 | Prerequisite P14 should read: the gitignored data root of music-intel-mcp is `data/` itself, not `data/petr/`. The only sub-root named is `data/participants/<id>/`. | `C:/Users/petrk/GitHub/music-intel-mcp/src/music_intel_mcp/store.py:53`, `:183-188` (re-checked: `DEFAULT_DATA_DIR = "data"` at `:53`); `.gitignore:47-48`; `AGENTS.md:49-55` |
| F3 | G5 | Prerequisite P16 should read: jarvis `docs/decisions/` has no README. The decision-file format is stated in each quarterly shard's header. A README that defines such a format exists in redrobot, not in jarvis. | Glob `docs/decisions/*` in `C:/Users/petrk/GitHub/jarvis` returns only `2026-Q2.md`, `2026-Q3.md`, `2026-Q4.md` (re-checked in the working tree, which may be behind origin/main); `docs/decisions/2026-Q4.md:3-4`; `C:/Users/petrk/GitHub/redrobot/docs/decisions/README.md:13-111` |

### D — Decision clusters

20 clusters. This is over the cap of 12, so a branch grouping follows the coverage map.

#### D1. Timebox closure produces verdicts without substance — [HIGH] — members: C26, C45, C44, C24, C25, C59, C64, C65 — sources: coverage
Root cause: An expired timebox is closed by a list shown to whichever session starts next, and "no verdict, time ran out" counts as a verdict, so the "ended with no verdict" failure can be closed by renaming it, by a session that holds neither the context nor the data.
Question: Who closes an expired experiment, and does a timeout count as a verdict for the PR-close check and AC7(b)?
Options: (a) Change nothing: any session that sees the list writes a verdict or "time ran out", and both count. (b) Keep the display but make timeout a separate status that the PR-close check and AC7(b) do not count as a verdict, with rules for an in-flight run, an extension and a later superseding verdict (C59, C64, C65). (c) Route expiry to a named owner or to the originating issue instead of to arbitrary sessions (covers C24, C25, C44, C45), with timeout either counted or not as a second sub-decision.

#### D2. Pre-registration rests on git commit order, checked after the run — [HIGH] — members: S1, S4, C18, A3, C2, C17, C40, C62 — sources: sampling, coverage
Root cause: "Criterion before run" is judged post hoc from commit order, which squash merges collapse and the committer controls; the class is not committed at all, and the wrapper does not refuse a confirmatory run that has no criterion.
Question: What binds the criterion (and the class) to a point before the data was seen, and is that checked before the run or after it?
Options: (a) Change nothing: the checker compares the criterion commit with the run-record commit after the fact. (b) Bind by content hash at run start: `exp run` refuses a confirmatory run unless a criterion and class exist, and writes their hash into the run record, following the `config_freeze.py` precedent (C18, C40, C2). (c) As (b), with the criterion held at a server-timestamped location the wrapper does not control, such as an issue body or comment (S4); this needs network at run start and an issue per confirmatory run.
Note: S1's premise is supported by the cited merge rows (`jarvis-private/skills/implement/SKILL.md:246-248`, `skills/orchestrate/SKILL.md:331-334`, all `--squash`). C17 also carries a second point that belongs with D5: in public repos a private record is already pushed when a post-hoc checker reports.

#### D3. Nothing checks that a record's channels and context are complete or correct — [HIGH] — members: S2, C8, A2, C7, C10, C11 — sources: sampling, coverage
Root cause: The checker's three rejections (schema version, index line, criterion order) do not touch the failure that motivated the work: a missing channel or context field, a context that does not describe the code that ran, a channel with no units or time base, and an empty channel file all pass.
Question: Does the locked design include a check on channel and context completeness and correctness, and against what reference?
Options: (a) Change nothing: completeness is left to whoever writes each harness, and AC7(a) is the only test. (b) Add a per-repo channel and context manifest, and have the checker reject a record with a missing or empty channel or a missing context field (S2, C8, C11), with channel metadata such as units and time base in the manifest (C10). (c) As (b), and also capture code version in the executing environment and refuse or flag a dirty tree or an unidentified cluster copy (C7).
Note: S2 also says AC7 cannot fail from experiments that bypassed the mechanism; that part overlaps D4 and D12. A2 questions whether the channel set can be enumerated in advance at all, which bears on option (b).

#### D4. A run that bypasses the mechanism is not detected — [HIGH] — members: S7, C4, A1, P1, G1 — sources: sampling, coverage, grounding
Root cause: Every check acts on records that exist; no component notices a run that produced no record, and the existing voluntary regime in redrobot got one entry in six months.
Question: What makes a run go through `exp run`, or makes its absence visible, on the paths where runs actually start (cluster batch scripts, robot days, quick probes)?
Options: (a) Change nothing: use is voluntary and adoption is read from AC7. (b) Put the wrapper on the launch paths themselves, so that cluster batch scripts and robot-day preflight refuse to start without a run id. (c) Add a detector that compares what ran (scheduler logs, trace directories, artifacts) with the index and reports unrecorded runs, and add an AC that fails when such runs exist.
Note: G1 corrects prerequisite P4: the recorder check in `rr/docs/ROBOT_DAY_RUNBOOK.md:358,369` is a prerequisite of block D only and "Не блокирует выезд"; what gates the whole day is the positive controls 0.3 and 0.4 (`:202`, `:389`). So recording is not today a blocking prerequisite of a robot day. P1 names design item 6 (checker scope) as the earliest preventive point; its narrative also spans D1, D3, D7, D9 and D12.

#### D5. One storage and visibility scheme conflicts with per-repo privacy rules — [HIGH] — members: C13, C20, A5, G7, C9 — sources: coverage, grounding
Root cause: The design puts the summary and index in git (two repos are public) and personal raw data on OneDrive, while music-intel-mcp's rules keep personal data, including analyses, out of the repo and out of the cloud; nothing says who decides which channel goes to git and which to the store.
Question: Where do the summary, the index and the raw data of personal-data experiments live, per repo?
Options: (a) Change nothing: summary and index in git for all four repos, raw data on OneDrive for personal projects. (b) Make placement a per-repo setting: for music-intel-mcp keep summary, index and raw data in the local data root, with nothing in git or OneDrive, and have the wrapper (not the harness) route each channel (C9). (c) Keep the proposed scheme and change music-intel-mcp's rules to allow it, as an explicit recorded decision.
Note: Evidence is mixed on C20. `mi/AGENTS.md:43,49` still say "never to the cloud at V0/V1" and "never in the repo and never in the cloud" (re-checked). G7 reports that `mi/INVARIANTS.md:21`, rewritten 2026-09-05, withdraws the locality rule and replaces it with purpose limitation, "never in a shared store"; C20 cites the same line as "never retained past delivery of the profile". The two files disagree, and under either one OneDrive retention of listening history is in question. A5 also covers the redrobot cluster store; that half is in D6.

#### D6. The raw store is assumed permanent and addressable, and neither is checked — [HIGH] — members: C19, G8, C21, C23, C58 — sources: coverage, grounding
Root cause: The record holds a hash and an address written once at run time; nothing verifies later that the address resolves or the hash matches, and the redrobot "permanent storage" is one NFS export with no backup where a missing mount makes a job write to node-local disk silently.
Question: What does the design require of a raw store before a record may point at it, and who verifies the pointer afterwards?
Options: (a) Change nothing: hash and address are written once and trusted. (b) Have the wrapper verify at write time that the target is the intended store (mounted, synced) and use a store-relative address, and have the checker re-verify hash and reachability on a schedule (C19, C21, C23, C58). (c) Treat the cluster store as non-permanent until a backup exists, and hold redrobot raw data in a second location until then (G8).
Note: G8 confirms C19: `rr/docs/plans/compute-cluster-pilot.md:194-195,210-211,503-504`.

#### D7. Human-facing questions are replaced by fields the running agent fills — [HIGH] — members: S3, C3, A4 — sources: sampling, coverage
Root cause: Design item 11 has the agent that ran the experiment fill "axes", "unexplained" and the threshold with no question to a human, reversing a recorded decision (`ed1f5dc9-8e21-4fed-abe2-ceac735182ba`, `jp/skills/grill/SKILL.md:76-84`) that carries the three questions verbatim to the human, and the proposal does not name that reversal.
Question: Are the axes and "unexplained" fields agent-filled with no human question, and if so, is the earlier decision explicitly superseded?
Options: (a) Change nothing in the mechanism, and record the supersession of the earlier decision explicitly. (b) Keep the agent-filled fields and add an independent pass (a second agent or the human) that presses on an empty or boilerplate "unexplained" field, at least for confirmatory and costly runs. (c) Keep the three verbatim questions to the human for confirmatory runs, and use agent-filled fields for smoke and exploratory runs only.

#### D8. Redaction has no named detector and happens before a single irreversible write — [HIGH] — members: C41, C42, C63 — sources: coverage
Root cause: Redaction must catch every secret in all channels, including binary and unknown formats, before a write-once copy goes to a third-party cloud; no detector is named, an over-broad redaction permanently removes raw data, and the order of hashing and redaction is unstated.
Question: What performs redaction, what happens to a channel it cannot scan, and are input hashes taken before or after redaction?
Options: (a) Change nothing: "redaction runs before writing", with the detector chosen during implementation. (b) Name the detector and a per-channel allow-list in the AC; a channel that cannot be scanned stays local and is not uploaded (C41). (c) Keep an unredacted copy in a local-only store and upload only the redacted copy, so that over-redaction is recoverable (C42), and fix the hash order in the schema (C63).

#### D9. The question key is free text and the prior-run lookup demands nothing — [HIGH] — members: C15, C38, C61 — sources: coverage
Root cause: The key is the only retrieval handle and its vocabulary is unconstrained, so near-synonymous keys split one question family silently; the lookup only displays, and does so at launch, after the decision to run is made.
Question: How is the question key constrained, and what must happen when past runs with the same key exist?
Options: (a) Change nothing: a free-text key, shown at open. (b) Keep a per-repo key registry; a new key needs an explicit "new question" step that lists the nearest existing keys (C15). (c) As (b), and move the lookup into the skill's run/no-run judgment, requiring a recorded reason to re-run when prior runs exist (C38, C61).

#### D10. The class is self-assigned and its strictness rule does not exist at lock time — [HIGH] — members: C36, C37 — sources: coverage
Root cause: The agent picks the class that sets how strict it must be with itself, the cheapest class is always available with no independent check, and the threshold rule per class is to be "written from sources during implementation", after the AC are locked and with no AC covering it.
Question: Is the class assignment checked by anything other than the agent that chose it, and is the per-class threshold rule part of what is locked?
Options: (a) Change nothing: the agent assigns the class, and the rule is written during implementation. (b) Write the per-class rule before lock and add an AC for it (C37). (c) As (b), and add a mechanical floor on class, for example a robot run or a run that backs an investment decision cannot be smoke, checked by the checker (C36).
Note: C2 (class can be relabelled after the data is seen) sits in D2; an answer there that commits the class before the run narrows this cluster.

#### D11. Plugin and vendored copy drift, and collaborators get the code without the judgment — [MEDIUM] — members: C31, C32, C33, C47, C48, C66, C14, G6, C35 — sources: coverage, grounding
Root cause: Two distributions (the auto-versioned plugin and a hand-copied vendored tree in a collaborator-edited repo) are tied together only by an equal schema version checked once at delivery; no re-vendor trigger, owner or multi-version rule exists, and the skill's judgment is not in the vendored copy.
Question: How are the two copies kept in step, what does the checker do with records of other schema versions, and what do redrobot collaborators receive in place of the skill?
Options: (a) Change nothing: vendor once, with AC2 checking equal schema versions at delivery. (b) Add a content-hash manifest with a drift check on both sides, following the `sync_plan_stage.py --check` precedent, name a re-vendor trigger and owner, and state a multi-version rule for the checker (C31, C33, C47, C66, C14, C32). (c) Reverse the direction: the code's source of truth lives in one repo that both sides consume, and the judgment ships as a document inside the vendored copy (C35).
Note: G6 is UNVERIFIABLE from the clones: repo visibility, collaborator access and CI tokens are GitHub settings. The split into plugin hook versus CI rests on them, so they need confirming before lock. C48 notes that each re-vendor changes a CI checker in redrobot and is held as HIGH risk (`jp/skills/orchestrate/SKILL.md:293`), which makes drift the cheap default.

#### D12. The adoption signal cannot see what it most needs to see — [MEDIUM] — members: C27, C29, C30, C46, G13 — sources: coverage, grounding
Root cause: AC7's denominator is `experiment`-labelled issues and wrapped runs only, "link a record" is a text match that cannot tell a real verdict from a timeout, no minimum n is set, and no action follows from a low reading.
Question: What does AC7 count, with what minimum sample, and what happens when the reading is low?
Options: (a) Change nothing: AC7(a) and AC7(b) as drafted. (b) Redefine the denominator to include runs found outside the mechanism (depends on D4), count only records with a non-timeout verdict (depends on D1), and state a minimum n (C27, C29, C30). (c) As (b), and name a threshold, an owner and an action for a low share (C46).
Note: G13 is UNVERIFIABLE from the clones: whether an `experiment` label exists or can be added in each repo is GitHub state, and `to-tickets/SKILL.md:10` puts the label vocabulary in each project's rules file. S2 (in D3) makes the same point about AC7's scope.

#### D13. Redrobot already has experiment artefacts the design neither extends nor retires — [MEDIUM] — members: G10, G11, G12, C56, S5 — sources: sampling, coverage, grounding
Root cause: Redrobot has an experiment index with its own columns and add procedure, an artifact writer keyed by scenario that overwrites on re-run, a config hash that omits code version, input hashes and material, and one existing record; the design does not say whether the new mechanism replaces, wraps or sits beside them.
Question: What is the relation between the new mechanism and redrobot's existing index, artifact writer, config freeze and record 001, and does rollout start there?
Options: (a) Change nothing: build the shared layer for all four repos at once, and settle the fate of the existing artefacts during implementation. (b) State the migration in the AC: the existing index and record 001 are converted or explicitly grandfathered (G10, C56), the artifact writer and freeze are re-pointed to per-run folders (G11), and provenance is extended to the mandatory context (G12). (c) Pilot in redrobot only by extending these artefacts, and promote the schema to the plugin after one robot day and one simulator campaign (S5); this changes AC2 and AC3.
Note: G10 also reports that the existing procedure places raw artifacts in `sandbox/logs/`, which the runbook calls rotated and the place where the 2026-06-22 runs were lost (`rr/docs/ROBOT_DAY_RUNBOOK.md:365,658`).

#### D14. The autonomy boundary is self-applied to an estimate — [MEDIUM] — members: C34, C49, C50, C51, C67 — sources: coverage
Root cause: The 1 h and $5 limits are compared by the agent against its own pre-run estimate, with no enforcement, no cumulative cap, no stop when a run exceeds the limit, and no account of costs other than tokens (paid external APIs, contention on a box that hosts CI runners).
Question: What is the boundary measured against, what enforces it, and does it cover cumulative and non-token cost?
Options: (a) Change nothing: a per-experiment limit, estimated and self-applied. (b) Have the wrapper enforce it: a wall-clock kill at the limit and a cumulative budget per question key or per day read from the index (C34, C49, C51, C67). (c) As (b), and widen the conditions that need the owner's yes to paid external API calls and to shared compute hosts (C50).

#### D15. A single index file in git does not reflect runs across branches, worktrees and the cluster — [MEDIUM] — members: C5, C6, C12, C57 — sources: coverage
Root cause: The index is one append-only file per repo, written at run start in whatever branch is checked out, so parallel sessions conflict at merge, unmerged or cluster-side runs are invisible to the lookup, and index lines and raw data can exist without each other.
Question: Where does the index live and when is a line written, so that a lookup sees all runs and a merge cannot drop lines?
Options: (a) Change nothing: one index file in git, appended at folder creation. (b) One file per run in an index directory (no merge conflicts), with the line written at run start as in-flight and finalised at run end, and in-flight a valid state for the checker (C12, C5, C57). (c) Build the index from the raw store, which every branch and the cluster write to, with git holding a derived snapshot (C6).

#### D16. The side-path skills keep contracts that leave no record — [MEDIUM] — members: C1, C52, G3 — sources: coverage, grounding
Root cause: The design says recording goes through the mechanism "in every case" and also that diagnosis, prototype and research keep their own contracts; the research contract is scratchpad-only, and the prototype skill has no experiment-like step at all.
Question: Which of the diagnose, prototype and research activities count as experiments that must be recorded, and where is the lower bound?
Options: (a) Change nothing: the three skills keep their contracts and link to `experiment`; their runs are not recorded, and the "in every case" wording is narrowed to match. (b) Set a lower bound, for example anything above a one-command claim test is recorded as smoke through the wrapper, and state it in all three skills (C1, C52). (c) Drop prototype from design item 5, since it has no hypothesis, criterion, run or verdict (G3), and decide diagnose and research under (a) or (b).
Note: G3 evidence: `jp/skills/prototype/SKILL.md:26-32`; a grep for "experiment" over `jp/skills` returns no line in either `diagnose` or `prototype`. `diagnose/SKILL.md:78-102` does have hypotheses and one-variable probes.

#### D17. No check in the design blocks anything — [MEDIUM] — members: C16, C39 — sources: coverage
Root cause: The PR-close check is advisory by design, redrobot has no branch protection, and in three of four repos the checker is a session hook that follows the plugin's pattern of exiting 0 when the script or interpreter is missing and never sees a commit made outside a session.
Question: Which checker findings, if any, block a commit or merge, and what is the hook's behaviour when it cannot run?
Options: (a) Change nothing: all checks are advisory and the hook fails open. (b) State an enforcement level per finding, and make the hook fail loudly (visible message) when it cannot run (C16). (c) Add a server-side check where one is possible (jarvis already has a PR-level check that runs without the plugin, `jarvis/.github/workflows/pr-body-check.yml:3-19`), and accept advisory status in redrobot explicitly (C39).

#### D18. Retention is undefined and runs against the reason for collecting — [MEDIUM] — members: C22, C43 — sources: coverage
Root cause: "Retention by class" deletes raw data that index lines still address, which conflicts with the direction's "long after the fact you can compare", while "all channels" with no retention periods and no deletion owner accumulates in a personal OneDrive quota or on a cluster disk with no backup.
Question: Is raw data ever deleted, by whom and by what rule, and what happens to the index line when it is?
Options: (a) Change nothing: retention periods are set per class during implementation. (b) Keep everything by default and set a size budget per run class at write time, with heavy channels down-sampled or refused beyond it (C43). (c) Define retention periods and an owner in the AC, and mark the index line as "raw expired" on deletion (C22).

#### D19. "Experiment" and "exp" already carry other meanings — [MEDIUM] — members: G9, C28 — sources: coverage, grounding
Root cause: Redrobot already has `redrobot/experiments.py` (a guarded robot-day contract), seven `scripts/exp_<issue>_*.py` scripts and "ЭКСПЕРИМЕНТ" as a code status class, and jarvis's weekly release defines an experiment as a merged PR touching a configured path prefix; the new skill, label, wrapper and adoption count add a further meaning with nothing reconciling them.
Question: Are the names `experiment` and `exp run` kept, and how are the existing definitions reconciled with the new one?
Options: (a) Change nothing: reuse the names and let the definitions coexist. (b) Keep the names and reconcile: the weekly release's `is_experiment` reads the label or the index instead of path prefixes (C28), and the redrobot collisions are documented. (c) Choose distinct names for the wrapper and the label so that they do not collide with the redrobot module, scripts and status class (G9).
Note: G9 evidence: `rr/redrobot/experiments.py:1-33`, `rr/AGENTS.md:39,65`, `rr/docs/project-frame.md:109`. C28 evidence: `jarvis/config/repos.conf:24,38` (working tree, may be stale).

#### D20. Build the shared layer or adopt an existing run tracker — [UNRATED, unmentioned alternative] — members: S6 — sources: sampling
Root cause: The design builds its own schema, wrapper, index and prior-run lookup in two distributions, and does not consider an existing tracker (MLflow Tracking, DVC experiments) for that layer.
Question: Is the shared layer custom code, or an existing run tracker with only the class, strictness and verdict layer written as custom code?
Options: (a) Change nothing: custom schema, wrapper, index and lookup. (b) Adopt an existing tracker for run records, context capture and artifact addressing, and write only the class, strictness and verdict layer; this adds a third-party dependency and a server or remote to operate. (c) Keep the custom layer and make its record format exportable to such a tracker later.

### L — Low-impact follow-ups
| # | IDs | Item |
|---|---|---|
| L1 | C53 | Index lines for aborted or dry runs clutter the prior-run lookup. |
| L2 | C54 | Context capture must produce comparable path and environment fields on Windows clones, Linux runners and cluster nodes. |
| L3 | C55 | Channels buffered in memory are lost when a run crashes; harnesses should flush incrementally. |
| L4 | C60 | The adoption query spans two owners and two private repos; without the right scope it silently leaves repos out. |

### Coverage map
| ID | Bucket |
|---|---|
| S1 | D2 |
| S2 | D3 |
| S3 | D7 |
| S4 | D2 |
| S5 | D13 |
| S6 | D20 |
| S7 | D4 |
| C1 | D16 |
| C2 | D2 |
| C3 | D7 |
| C4 | D4 |
| C5 | D15 |
| C6 | D15 |
| C7 | D3 |
| C8 | D3 |
| C9 | D5 |
| C10 | D3 |
| C11 | D3 |
| C12 | D15 |
| C13 | D5 |
| C14 | D11 |
| C15 | D9 |
| C16 | D17 |
| C17 | D2 |
| C18 | D2 |
| C19 | D6 |
| C20 | D5 |
| C21 | D6 |
| C22 | D18 |
| C23 | D6 |
| C24 | D1 |
| C25 | D1 |
| C26 | D1 |
| C27 | D12 |
| C28 | D19 |
| C29 | D12 |
| C30 | D12 |
| C31 | D11 |
| C32 | D11 |
| C33 | D11 |
| C34 | D14 |
| C35 | D11 |
| C36 | D10 |
| C37 | D10 |
| C38 | D9 |
| C39 | D17 |
| C40 | D2 |
| C41 | D8 |
| C42 | D8 |
| C43 | D18 |
| C44 | D1 |
| C45 | D1 |
| C46 | D12 |
| C47 | D11 |
| C48 | D11 |
| C49 | D14 |
| C50 | D14 |
| C51 | D14 |
| C52 | D16 |
| C53 | L1 |
| C54 | L2 |
| C55 | L3 |
| C56 | D13 |
| C57 | D15 |
| C58 | D6 |
| C59 | D1 |
| C60 | L4 |
| C61 | D9 |
| C62 | D2 |
| C63 | D8 |
| C64 | D1 |
| C65 | D1 |
| C66 | D11 |
| C67 | D14 |
| A1 | D4 |
| A2 | D3 |
| A3 | D2 |
| A4 | D7 |
| A5 | D5 |
| P1 | D4 |
| G1 | D4 |
| G2 | F1 |
| G3 | D16 |
| G4 | F2 |
| G5 | F3 |
| G6 | D11 |
| G7 | D5 |
| G8 | D6 |
| G9 | D19 |
| G10 | D13 |
| G11 | D13 |
| G12 | D13 |
| G13 | D12 |

### Branch grouping
- Checker scope and enforcement (design items 6, 7; AC4): D2, D3, D4, D17
- Skill judgment and agent autonomy (design items 3, 4, 5, 11, 13; AC1): D7, D10, D14, D16
- Raw storage, privacy and redaction (design items 1, 2, 9; AC5): D5, D6, D8, D18
- Index and retrieval (design item 8; AC3): D9, D15
- Verdict closure, label and adoption measurement (design items 12, 14; AC6, AC7): D1, D12, D19
- Distribution, rollout and build-versus-adopt (design item 6 distribution; AC2, AC3): D11, D13, D20
