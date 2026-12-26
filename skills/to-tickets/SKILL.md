---
name: to-tickets
description: Break a plan, spec, or PRD into independently-grabbable issues on the project issue tracker using tracer-bullet vertical slices. Use when user wants to convert a plan into issues, create implementation tickets, or break down work into issues.
---

# To Issues

Break a plan into independently-grabbable issues using vertical slices (tracer bullets).

The issue tracker and triage label vocabulary should be defined in the project's rules file (`AGENTS.md`, or `CLAUDE.md` where a repo still has one). The label names below are the defaults: where the rules file names another label for the same thing, apply that one. The three `afk:*` class names are fixed (§3a).

## Must not skip

Each rule is at its step:

- §3a: classify every slice and record its class by the label-set rule (class 3 always labelled).
- §3c: a slice that adds a gate or a discipline carries an adoption AC, or the §4 quiz says why none can exist.
- §4: publish nothing before the user approves the breakdown.
- §5: every issue gets a starting status label, a milestone, a decision UUID or `[no-decision]` and native blocked-by edges; sweep the milestone after a re-plan.
- §5: never close or modify a parent issue.

## Process

### 1. Gather context

Work from whatever is already in the conversation context. If the user passes an issue reference (issue number, URL, or path) as an argument, fetch it from the issue tracker and read its full body and comments.

### 2. Explore the codebase (optional)

If you have not already explored the codebase, do so to understand the current state of the code. Issue titles and descriptions should use the vocabulary of the project's domain glossary (`GLOSSARY.md`), and respect ADRs in the area you're touching.

### 3. Draft vertical slices

Break the plan into **tracer bullet** issues. Each issue is a thin vertical slice that cuts through ALL integration layers end-to-end, NOT a horizontal slice of one layer.

Slices may be 'HITL' or 'AFK'. HITL slices require human interaction, such as an architectural decision or a design review. AFK slices can be implemented and merged without human interaction. Prefer AFK over HITL where possible.

<vertical-slice-rules>
- Each slice delivers a narrow but COMPLETE path through every layer (schema, API, UI, tests)
- A completed slice is demoable or verifiable on its own
- Prefer many thin slices over few thick ones
</vertical-slice-rules>

### 3a. AFK-fit checklist (apply per slice, decides the class label)

**Automation-queue label — retired.** **`/to-tickets` applies no queue label of any kind**, and no trigger label either; a legacy queue label or `unsafe-for-afk` a repo still carries is inert: do not apply them. It decides the **class** (below), which `/orchestrate` reads when it selects issues (`afk:3-human` only while the user is present).

For each slice, run the static Q1 classification first, then Q2-Q4 by LLM judgement; the verdict is one of **three outcomes** (#1708):

**Which class labels a repo uses** is read from its label set: apply a class label only when `gh label list --repo "$REPO" --search afk: --json name -q '.[].name'` prints that exact name, with `$REPO` the target repo's `owner/repo` (`--search` is fuzzy); for a class whose label the repo lacks, record the class and the question or bucket that produced it in the issue body (`AFK class: 2 (Q3)`), replacing any earlier `AFK class:` line. Class 3 is the exception: it always gets `afk:3-human`, created first when the repo lacks it (`gh label create afk:3-human --repo "$REPO"`), because the label is what every reader of the class, `/orchestrate`'s selection gate and `/triage` frontier mode included, reads first, and a class 3 that a reader missed would reach an unattended worker.

`/triage` §1a, the other class writer, states the rule above word for word: the class is this checklist's, the label the repo's. Only the canonical `afk:1-auto`, `afk:2-plan` and `afk:3-human`, which `/orchestrate` and `/implement` read, carry a class; no other label stands in. A class kept in the body: say so in the §4 quiz.

| Outcome | Trigger | Labels applied |
|---|---|---|
| **Class 1** (`afk:1-auto`) | No protected-path match (Q1) AND all of Q2-Q4 answer "no" | `afk:1-auto` — dispatchable as-is |
| **Class 2** (`afk:2-plan`) | A `guarded`-bucket match (Q1), **or** any of Q2/Q3 answers "yes" | `afk:2-plan` |
| **Class 3** (`afk:3-human`) | A `hitl`-bucket match (Q1) | `afk:3-human` — dispatched only while the user is present |

Every outcome but Q4 is recorded, Class 1 included, as a label where the repo has it, else the `AFK class:` body line. An issue with neither is unclassified (Osasuwu/jarvis `docs/decisions/2026-Q4.md` → D6) until `/triage` §1a classifies it, and never runs unattended: `/orchestrate`'s selection gate refuses it, `/triage` frontier mode keeps it off the frontier. Its writers: §5 *Writer discipline*.

**Q1 — protected-zone intersection (static)**: call `classify_static_paths(declared_files, repo, config)` from [`scripts/to_tickets_afk_fit.py`](https://github.com/Osasuwu/jarvis/blob/main/scripts/to_tickets_afk_fit.py) against the target repo's own `config/protected-paths.json`, read from its default branch and keyed by `owner/repo`. It returns a `ClassVerdict`:

- **`hitl` bucket hit** → `verdict.cls == 3`: a categorical security boundary (identity/security config) — apply `afk:3-human`, Q2-4 are moot.
- **`guarded` bucket hit** → `verdict.cls == 2` → a shared surface with off-repo consumers, recoverable via a locked plan — apply `afk:2-plan`, Q2-4 are moot (`/implement` step 2a, which runs the planner when the issue carries `afk:2-plan`, plan stage opted in or not (`/implement`'s `PLAN-STAGE.md`), has the plugin's planner and critic panel approve a plan and publishes it as the `## Plan` lock (the plugin's `plan_stage/run.py plan_lock publish`) before the first edit).
- **No match, known repo** → `verdict.cls is None`, `verdict.reason` mentions "fall through" → proceed to Q2-Q4.
- **Unknown repo** → `verdict.cls is None`, `verdict.reason == "unknown repo, judge manually"` → proceed to Q2-Q4 by LLM judgement and copy `verdict.reason` verbatim into the slice notes.
- **No such file** (`gh` answers HTTP 404) → there is nothing to look up and no other repo's file stands in: the same outcome as an unknown repo, Q2-Q4 by LLM judgement, with `no protected-paths.json: judged by hand` in the slice notes. Any other failed read (403, network) is not an answer: fix it and read again, since a `hitl` path missed here reaches an unattended worker.

**Q2 — prior-context dependency (LLM)**: does implementing the slice need memory or prior conversation context beyond what the issue AC literally carries (e.g. "we already decided X in last week's grill")? **yes** if a fresh coding session reading only the AC would diverge from intent.

**Q3 — mid-execution judgement call (LLM)**: does the slice need a human judgement mid-implementation that no programmatic test can verify — e.g. "pick a sensible default timeout", "match the existing visual style"? **no** only when the AC fully constrains the answer.

A Q2 or Q3 "yes" applies `afk:2-plan`, as a `guarded` hit does: a locked plan can recover the under-specification. `/implement` step 2a runs the planner when the issue carries `afk:2-plan`, whatever its trigger reads from paths and churn, so a small Q2/Q3 slice off the shared surfaces still gets a `## Plan` lock before its first edit, run interactively or as an `/orchestrate` worker.

**Q4 — cross-cutting / multi-repo / external-state (LLM)**: does the slice touch multiple repos, external services needing credentials the automation sandbox image lacks, or side effects (Telegram send, prod DB write, Stripe charge) that need owner confirmation? **yes** → AFK-no: apply the project's HITL/attention marker (e.g. assign the issue to the repo owner), no class label.

Why: [RATIONALE.md](RATIONALE.md) (the asymmetry, Q4, Q1's URL, the queue label); read it before explaining a class in the §4 quiz.

**Hard constraint** (#642): a **new** repo gets its own `config/protected-paths.json` — never an edit to this SKILL.md or `scripts/to_tickets_afk_fit.py`.

Record per slice its outcome and the one question or bucket that produced it, so the §4 quiz can show the owner *why*.

#### Exploratory slices

A slice whose deliverable is an answer rather than a behaviour (a hypothesis, measured against a criterion pre-registered before the run) is an experiment ticket. Its AFK class (by the criterion's oracle and whether its run can start without the user, not by paths; `afk:1-auto` or `afk:3-human`) and the negative-result rule its acceptance criteria carry are the `experiment` skill's: `../experiment/TICKETS.md` § Experiment tickets. It is published with the `experiment` label (§5).

### 3b. Expand-contract for wide refactors

Detail: [EXPAND-CONTRACT.md](EXPAND-CONTRACT.md) — the three moves, the `blocked_by` star, AFK-fit per batch and the quiz order; read it before drafting slices for a purely mechanical refactor too wide to slice vertically with the tree green.

### 3c. Adoption AC (every slice that adds a gate or a discipline)

A slice that adds a **gate** (a check, hook, guard, required status or review step that can block work) or a **discipline** (a rule, checklist, skill step or habit agents or people are expected to follow) carries one more acceptance criterion, the **adoption AC**, naming:

- a **usage signal**: something countable a reader sees in the repo, the tracker, a log or the decision journal without asking the author ("the hook's deny count in `<log>` is above zero"; not "used when relevant" or "monitor adoption");
- a **check date**: the calendar date the signal is read by, and who or what reads it (a scheduled task, `/triage`, a named person);
- a **producer and a reader that exist**: what writes the signal and what reads it, each already running or built by this slice. A signal that nobody reads comes due with no value.

A gate that fires on every PR still gets one: its signal is that it ran, and what it did with the PRs it saw. A slice that adds a gate or a discipline without an adoption AC is not ready to publish: add the AC, or put it to the user in the §4 quiz as one for which no signal can exist, and why. The implementer makes the signal readable (log line, label, counter); the reader the AC names reads it on the check date.

### 4. Quiz the user

Present the proposed breakdown as a numbered list. For each slice, show:

- **Title**: short descriptive name
- **Type**: HITL / AFK
- **Blocked by**: which other slices (if any) must complete first
- **User stories covered**: which user stories this addresses (if the source material has them)
- **Adoption signal**: for a slice that adds a gate or a discipline (§3c), the usage signal and the check date

Ask the user:

- Does the granularity feel right? (too coarse / too fine)
- Are the dependency relationships correct?
- Should any slices be merged or split further?
- Are the correct slices marked as HITL and AFK?
- For each gate or discipline: is the adoption signal one someone will actually read by that date?

Iterate until the user approves the breakdown.

### 5. Publish the issues to the issue tracker

For each approved slice, publish a new issue, its body from [PUBLISH.md](PUBLISH.md) § Issue template (read it before the first body).

**Label application at publish time** — per the §3a outcome table, each class label only where the repo's label set has it (§3a *Which class labels a repo uses*; absent → the class goes in the body):

- **Class 1** (no protected-path match, Q2-Q4 all "no") → apply `afk:1-auto`: an unattended `/implement` worker can take it as-is; without the label it is unclassified (D6) until `/triage` §1a.
- **Class 2** (`guarded`-bucket match, or a Q2/Q3 "yes") → apply `afk:2-plan`. It goes to an unattended `/implement` worker like Class 1: step 2a runs the planner when the issue carries `afk:2-plan` and writes the `## Plan` lock in that run before the first edit, with or without the repo's `config/plan_review.yaml`.
- **Class 3** (`hitl`-bucket match) → apply `afk:3-human`: the user must be present (`/orchestrate` selects it only in `present` mode, `/implement` takes it interactively); a security-boundary refusal, not a plan-recoverable gap.
- **Q4 "yes"** (cross-repo / external-credential / owner-confirmation side effect) → no class label (an owner-confirmation gate, not a plan-recoverable class): apply the HITL/attention marker from the rules file's label vocabulary (e.g. `unsafe-for-AFK`, assigning the issue to the repo owner, or the repo's equivalent) plus any risk marker the failing question implies (e.g. a safety-review label for a safety-critical change). It must *produce* a label: without one the slice lands with an **empty status column**, invisible to triage.
- **Exploratory slice** (§3a *Exploratory slices*) → also apply the `experiment` label, on top of its class label, where `gh label list --search experiment --json name` lists that exact name.
- Unresolved scope or unclear AC found in §3a → the matching `needs-*` label (`needs-grill`, `needs-research`, `needs-prd`). `/grill` and `/research` remove theirs at terminal success; `needs-prd` has had no remover since milestone 70 of jarvis, so it is a manual-review marker until one lands. `/orchestrate`'s selection gate refuses any issue carrying a `needs-*` label.

**Writer discipline (#1708 AC6)**: the class label (`afk:1-auto` / `afk:2-plan` / `afk:3-human`) has **two writers** — `/to-tickets` at creation (here) and `/triage` on demand, for issues that skipped this flow (the `/file-issue` path) and carry no class label (see `triage/SKILL.md`). `needs-plan` has no writer in either skill — its former single writer, the drain (#1691 AC5), is retired. Do not add a third writer for the class label, and do not let either skill touch `needs-plan`. `/grill` never applies a class label (slice issues don't exist at grill time).

**Every published issue MUST carry a starting status label** (the project's `status:ready` / `status:*` equivalent; a repo whose label set has none is read by its acceptance criteria, `/triage`'s `FRONTIER.md`): on a board that is a read-only projection of `status:*` labels, an issue without one has an empty status column, invisible to board-scoped triage. Startable now → "ready"; open blockers → no "ready" until they close (the native edge encodes the block). **The transition has a writer**: the repo's `unblock-ready.yml` workflow (canonical script: `.github/scripts/unblock_ready.py` in Osasuwu/jarvis) adds it on `issues: closed` once a dependent has no open blocker left. Without it nobody flips the label: after closing a blocker, check `issues/<N>/dependencies/blocking` and relabel by hand, or add the workflow.

Publish in dependency order (blockers first), so "Blocked by" can cite real issue numbers.

**Wire native dependencies, not just prose** (mandatory): after publishing, encode each "Blocked by" edge as a **native issue dependency** on the tracker ([PUBLISH.md](PUBLISH.md) § Native dependency command): every edge the DAG requires, transitive blockers a slice lists included. Prose alone is invisible to the board's blocked-by view and to `/orchestrate`'s unblock step. Keep the prose "## Blocked by" section too, for human readers; the native edge is tooling's source of truth.

**Decision citation (mandatory, #1099)**: every issue body's `## Decisions` cites a decision UUID (or the `[no-decision]` marker), filled at publish time by [PUBLISH.md](PUBLISH.md) § Decision citation; read it before writing the section.

**Milestone assignment (every published issue MUST land in a milestone)**: one without falls off the board, invisible to milestone-scoped triage, and rots. Never publish milestone-less; resolve it per slice in the order of [PUBLISH.md](PUBLISH.md) § Milestone resolution order, read before the §4 quiz, which shows each proposed milestone; an orphan only by the user's stated choice.

**Sweep the target milestone after a re-plan (mandatory when the plan revises an earlier one)**: new slices do not retire the old issues they replace. Before finishing, give every open issue already in each milestone you published into a fate ([PUBLISH.md](PUBLISH.md) § Milestone sweep fates), proposed in the §4 quiz, or right after publishing when the old set is large.

Do NOT close or modify any parent issue.
