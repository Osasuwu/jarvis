# Locked acceptance criteria — one mechanism for every experiment (2026-12-06)

Revised from the drafted AC1–AC7 in `payload.md` by the dispositions in `dispositions.md` (D1–D20, F1–F3). Cluster IDs in brackets.

## AC1 — the `experiment` skill (plugin)

- One `experiment` skill in jarvis-private holds the judgment: whether to run, the class (smoke / exploratory / confirmatory), the strictness, the verdict.
- General experiment rules elsewhere are replaced by one link to it: the grill's experiment-discipline checklist is removed (this supersedes decision `ed1f5dc9`, the three verbatim questions to the human) [D7]; the exploratory-slice rules of `/to-tickets` and `/implement`; redrobot's `docs/experiments` procedure.
- `/diagnose` and `/research`'s local experiment keep their own contracts, unrecorded, with a link. A diagnose probe that needs a matrix or more than one command is raised to an experiment. `/prototype` is out of scope (no hypothesis, run or verdict). "In every case" reads "every experiment run through the skill" [D16].
- `/to-tickets` and `experiment` put the `experiment` label on exploratory slices and experiment tickets [F1].
- Record fields replace questions to the human: the axes fixed and varied, an "unexplained" field written at run time, the sample threshold with its rule name and inputs. For confirmatory and costly runs a fresh-context subagent presses on an empty or boilerplate "unexplained" field [D7].
- Class floor, checked by the checker from the record: a robot run, or a run above the cheap limit, cannot be smoke [D10].
- The per-class threshold rule is in the skill before the first confirmatory run; a research slice writes it from sources [D10].
- The heuristic "a run with no unexplained result is suspicious" is dropped as a rule; the field stays, and the mechanism itself tests it (share of records with an empty field that later led to a re-measurement or a retraction).
- The prior-run lookup by question key is part of the run / no-run judgment; re-running a key with prior runs needs a recorded reason (confirming an exploratory finding, a physics change, an instrument defect) [D9].

## AC2 — shared layer and distribution

- Slice 1 is a probe of at most 1 h, run through the mechanism's own record: MLflow with a local file store against the custom layer, on one jarvis experiment. If MLflow covers the wrapper, index, lookup and per-repo placement (AC5), MLflow is adopted for that layer; otherwise the layer is custom, with a record format exportable to a tracker [D20].
- The shared layer: the record schema with a schema version in each record; the `exp run` wrapper; the checker.
- redrobot gets a vendored copy under a name distinct from `redrobot/experiments.py` and `scripts/exp_*` [D19], with: a content-hash manifest and a drift check on both sides (precedent `jarvis-private/scripts/sync_plan_stage.py`), a named re-vendor trigger and owner, the checker accepting schema versions N and N−1, and the skill's text as a document inside the vendored folder for collaborators [D11].
- The owner's other repos get the code through the plugin.

## AC3 — wrapper, harnesses, index

- At run start `exp run` writes the hash of the criterion and the class into the record; it refuses a confirmatory run with no criterion. A run can be switched to exploratory with one command, and then "confirmed" is unavailable [D2].
- Common context is captured in the executing environment: code version, config, input content hashes, environment and model, material. A dirty tree is flagged, not refused [D3].
- Each repo's harness writes its domain channels into the wrapper-provided run folder.
- Launch paths call `exp run` themselves: cluster batch scripts and robot-day preflight. No refusal; if the wrapper fails, it writes locally and does not block [D4].
- Agent-started runs: wall-clock kill at the cheap limit, a cumulative budget per day and per question key read from the index; paid external API calls and shared compute hosts (the cluster) need the owner's yes [D14]. Cheap = ≤1 h compute, ≤$5 tokens, no robot, no action in external accounts.
- Index: one file per run in an index directory, written at start as in-flight and finalised at the end; in-flight is valid for the checker [D15].
- Question keys come from a per-repo registry; a new key goes through a "new question" step that lists the nearest existing keys [D9].

## AC4 — checker

- Rejects: an unknown schema version (outside N, N−1); a run with no index file; status "confirmed" without a criterion hash written at run start [D2]; a missing or empty mandatory channel or context field per the repo's manifest [D3].
- The per-repo manifest lists the minimum channels and context fields with units and time base; extra channels are allowed; an empty channel is an explicit marker ("0 events"), never a missing file [D3].
- Each finding has an enforcement level. Only the confirmatory refusal (AC3) blocks; the rest is advisory. A hook that cannot run says so visibly [D17].
- Runs as a plugin hook in the owner's repos and in CI in redrobot.

## AC5 — storage, privacy, redaction

- Placement is a per-repo setting, and the wrapper routes each channel [D5]:
  - jarvis, jarvis-private: summary and index in git, heavy or private raw data on OneDrive (run folders written once under the run id).
  - redrobot: summary and index in git, raw data on the company cluster store.
  - music-intel-mcp: summary, index and raw data of personal-data experiments in the local data root (`data/`), nothing in git or OneDrive (`AGENTS.md:49`). Experiments on public metadata follow the normal scheme.
- At write time the wrapper verifies the target is the intended store (mounted, synced) and records a store-relative address; hash and reachability are re-verified when a prior run is looked up; the cluster store is marked "no backup" [D6].
- Redaction: gitleaks directory scan plus a per-channel allow-list; a channel that cannot be scanned stays local; the record's hash is over the stored (redacted) bytes; the redaction log lists what was removed, without values [D8]. Agent prompts and tool output, and listening history, go only to the personal store.
- Retention: keep everything; a size budget per class at write time, heavy channels down-sampled or refused beyond it [D18].

## AC6 — verdict closure, label, release

- The `experiment` label exists in each repo.
- An advisory check on the PR that closes an experiment issue looks for a record with a verdict.
- A session-start hook (CI in redrobot) lists experiments past their timebox. Timeout is a separate status, not a verdict: the PR-close check and AC8(b) do not count it; one extension with a reason is allowed; a later verdict supersedes it [D1].
- The weekly release's `is_experiment` reads the label or the configured path prefix during the transition [D19].

## AC7 — redrobot migration

- Record 001 stays, marked "no verdict, stack deleted". The artifact writer moves to per-run folders. `config_hash` provenance gains code version, input hashes and material. Raw data never goes to `sandbox/logs` [D13].
- Rollout order: jarvis and jarvis-private first, then redrobot; no wait for a robot day [D13].

## AC8 — predicts, read by 2027-03-06 by `/decision-retro`

- (a) Zero re-measurements caused by an unrecorded channel or context among experiments that went through the mechanism, including the first robot day after rollout if one happens by then (no robot day → the robot part is unread).
- (b) At least two thirds of closed `experiment` issues across repos link a record with a non-timeout verdict, counted with a gh query over both owners. Fewer than 10 closed issues → "insufficient data", not a failure (n=10 is the agent's estimate). A low share → a grill, and the bypass detector set aside in D4 [D12].
