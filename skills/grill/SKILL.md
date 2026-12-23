---
name: grill
description: Stress-test a plan against the project's domain model and documented decisions, sharpening terminology and updating GLOSSARY.md/ADRs inline as decisions crystallise. A search task (only a measure and a target, no acceptance criteria for the solution) ends in a search plan instead of a design.
effort: xhigh
---

<what-to-do>

Run the grill in phases: the frame first, then the design. Each rule's basis, incident or open question: [BASIS.md](BASIS.md).

**Must not skip** (each at its step): Phase 1 before any HOW; the search task's three stops and fresh-context check; Phase 2's WHY before HOW, open threads, three checks and confirmation gate; Phase 3's triggers, scrubbing and loopback guardrails; *Blocks AC-lock*; Phase 4's triggers; large inputs never Read whole; the in-session reflexes; inline glossary capture; the `needs-grill` removal.

### Phase 1: Frame

Once per topic, before any HOW question, ask five questions **you-first** (below). Before questions 3 and 4 read the project's frame file, if any (`docs/project-frame.md` unless its rules file names another: external, decided, experiment, axes of change), else the code and the decision log.

1. **Pain or proxy.** Which problem does this solve, what if it is never done, and does the plan move the pain or a number standing in for it?
2. **Ceiling.** The goal as a number; the ceiling of the current solution family and of one or two others (simulator oracle, Fermi estimate, literature). When nobody has it, the first ticket measures it cheaply, before any improvement.
3. **What is fixed.** What is external, decided or an experiment; when an experiment stands in the goal's way, "throw it out and do it differently" is one of the options.
4. **Outlook.** On each axis of change the choice *breaks*, *adapts* or is *indifferent*; each *breaks* becomes a question.
5. **What would change your mind.** An observable with a date: the decision's `predicts`, stated before the design; the Predicts check sharpens it at the lock.

Infer the decision stage (exploring options or pressure-testing a preferred direction); ask only if the request leaves it open. Phase 1 closes when all five are answered, or an "I don't know, dig into it" the dig turned into one.

### You-first questions

Phase 1 and `design-forming` questions go out without a recommendation:

- **Options in neutral order**, none marked recommended, no "(Recommended)" in `AskUserQuestion`, plus **"I don't know, dig into it"**, worded in the user's language.
- **Recommendation after the answer**; where it differs, say why in one sentence and let them revise.
- **"I don't know, dig into it"** is legitimate and starts the **dig**: restate the question, give 5–10 terms from adjacent fields, compute the ceilings, `/research` missing knowledge; end on a question the user can answer, asked you-first again.

### Search task — a search plan instead of a design

The sign, seen at the frame questions: nobody can write acceptance criteria for the solution, only a measure and a target. "Improve X", "find a solution to X" or "try options in direction X" is a search task when it holds, a design task when criteria can be written. When the sign holds, the grill ends in a **search plan**, not a design, in one issue that holds the whole search.

The plan holds what the `experiment` skill (`../experiment/SKILL.md`) does not:

- **The pain**: the problem the measure stands for (Phase 1, question 1).
- **The measure and the acceptance rule, with an envelope**: which refinements of the measure the agent makes itself, each with its reason written into the issue; the measure leaves the envelope when it no longer describes the named pain.
- **The families of solutions.**
- **Step 0 per family**: baseline, noise floor and ceiling, taken before any improvement; a family whose ceiling is under the target is dropped without a run.
- **The stop points**, below.

The criterion before each run, the budget and what was tried are runs under one question key in `experiment`: the plan names the key, links there and restates none of them.

The plan stands where a design's acceptance criteria stand: the Phase 3 AC-lock gate fires before it goes into the issue, and `needs-grill` comes off once it is there.

**Working the search.** The agent picks each next step itself, within and between families. It stops and goes to the user at three points: the measure leaves the envelope; the conclusion "nothing further to gain"; the budget runs out. At each family close and before "nothing further to gain", a fresh-context subagent reads only the issue and checks that the measure is the plan's and that the result follows from the records.

### Phase 2: Third-Person Reviewer Grilling — dependency-gated frontier rounds

Interview the user relentlessly on every aspect of the plan, branch by branch, until understanding is shared, in **frontier rounds**, not singly; the user may ask for single-question cadence on an irreversible branch.

**Framing**, third-person: *"The user proposed X. As a senior engineer reviewing this proposal, what would I push back on?"*

**Frontier rounds.** All questions whose prerequisites are settled go out in one numbered round; as answers land, the frontier is recomputed and unblocked questions join the next. Rounds cut the context-switching tax; late interdependence is for co-presence and the conflict rule.

**Weight tags.** Every question in a round carries one: `design-forming` (shapes the design; goes out you-first) or `refining` (narrows a settled shape; carries a recommended answer).

**WHY is a prerequisite of HOW, within a branch.** A round never surfaces a mechanism (HOW) question from one design branch beside an unanswered purpose (WHY) question from another branch — HOW waits for its own branch's WHY to settle first. Cross-branch rounds are fine; a HOW/WHY ordering violation within the same branch is not.

**Thin answers vs terse answers.** A thin or ambiguous `design-forming` answer gets an individual follow-up; the round does not close on it unresolved. A terse `refining` answer is accepted as-is. Bare agreement with a recommended answer is legitimate, never itself a follow-up trigger, whatever the tag.

**Step-by-step mechanism, not a thesis.** When a decision rests on an explanatory claim ("X fixes Y"), ask for the mechanism as a numbered chain, input → steps → result, each step following from the last. A thesis is not an answer ("it is simpler", "it decouples them"). The round does not close on that thread until the chain is written in full; a missing link ("…and then it works") is the next follow-up. Agreeing with a recommended thesis leaves it open; with a recommended chain, settles it. The chain goes into the decision-log entry; the operator's own fluent explanations get the same demand. Basis: [BASIS.md](BASIS.md) § Phase 2: step-by-step mechanism.

**No numeric cap** on round size; on a large frontier, `design-forming` questions are ordered first.

**Round summary — display ceiling only.** Each round closes with at most two lines, a hard ceiling on the display: settled / next frontier. The decision-log entry and inline `GLOSSARY.md` capture stay per-resolution and uncapped.

A **decision-log entry** is appended to the git-tracked decision record the project keeps (`GLOSSARY.md` or legacy `CONTEXT.md`, a `docs/decisions/*.md` shard, `docs/adr/`; no hardcoded filename). Fixed routing (user-level `CLAUDE.md` § Memory, *Where a decision goes*): `docs/decisions/` on the default branch plus push rights → a file there in its `README.md`'s format, `origin: grill`; otherwise `decisions.md` in the project's memory directory.

**Answer-vs-answer conflict rule.** A later answer that contradicts a settled one explicitly reopens it: the glossary and code reflexes of [DOMAIN.md](DOMAIN.md), applied to the user's own answers.

**Facts vs decisions split.** Look up what the codebase can settle: asking wastes a round slot. Put each decision to the user and wait. A fact the codebase cannot settle is an open question with no options: "unknown" as a recommended option is a guess dressed as an answer.

**Decision-time check — gate, credential, live system.** Fires when a recommended option (a Phase 2 question or a Phase 3 D cluster) touches a gate (a merge gate, a required check, a guard hook, a review, a permission or tool grant), a credential or a live system (anything running that people or other systems depend on); it runs before the recommendation is shown (with the question, or after the answer on a you-first one), so before the lock: [CHECKS.md](CHECKS.md) § Decision-time check.

**Adoption check — gate or discipline.** Fires when the decision introduces a gate or a discipline (a gate is a check, hook, guard, required status or review step that can block work; a discipline is a rule, checklist, skill step or habit that agents or people are expected to follow) and names no adoption signal; it runs before the decision leaves Phase 2, so before the lock: [CHECKS.md](CHECKS.md) § Adoption check.

**Predicts check — at the lock.** Fires before each decision-log entry is written, so before the lock: [CHECKS.md](CHECKS.md) § Predicts check. Single source: user-level CLAUDE.md § Memory points here.

**Confirmation gate — per phase, not per round.** Phase 2 ends only on the user's explicit confirmation, asked in one line closing the last round's summary: "Shared understanding on [topic] — anything to add before I move on?"

**Anti-sycophancy note**: crisp pushback, not reflexive agreement.

### Empirical runs

A plan resting on an empirical run (measurement campaign, test matrix, field trial, benchmark: any conclusion from collected cases) sends it through the `experiment` skill (`../experiment/SKILL.md`), whose record holds the fixed and varied axes, the unexplained results and the sample threshold with its rule, and which sets the class at run time; none of these is asked here.

### Phase 3: Cross-context review (CRITIC subagents)

Sibling subagents, each a **role-isolated critic** (scrubbed as below), critique the proposal cold, in two tiers with different blind spots; both firing on one AC-lock run in **parallel**, independent, no debate chain:

- **Sampling tier**: ≤3 risks + ≤3 alternatives + 1 assumption. Template: [CRITIC.md](CRITIC.md).
- **Coverage tier**: a Cartesian guideword sweep over every cell, for blind spots proposer and reviewer share. Template and basis: [CRITIC-COVERAGE.md](CRITIC-COVERAGE.md).

#### Triggers

**Sampling tier — exactly two**:

1. **AC-lock gate**: just before the grill commits acceptance criteria to the issue body / GLOSSARY.md / decision-log chain.
2. **A decision-log entry with `reversibility ∈ {hard, irreversible}`**: each one the grill is about to emit, also before any AC exists.

WHY→HOW and HOW→AC mid-session checkpoints were **rejected as ceremony** in the same decision: do not add them as triggers.

**Coverage tier — fires in addition when BOTH hold**: **≥2 grill-checkbox yes** (`~/.claude/plugins/marketplaces/jarvis/reference/engineering-principles.md`: user-visible behavior / domain logic / non-trivial tests / crosses non-trivial code) and a **milestone-level** design (a milestone PRD or equivalent, per the project rules file's milestone-vs-slice hygiene), not a lone slice; otherwise sampling only. The owner may invoke it on any AC-lock ("coverage critic" / "deep critic"); MAY NOT skip it when the trigger fires.

#### Context scrubbing — behavioural, not structural

Every `/grill` subagent (critics, grounding, triage) runs as the `grill-subagent` agent, which pins its model; shape, raw files, checks: [DISPATCH.md](DISPATCH.md). This skill's directory is `${CLAUDE_SKILL_DIR}`: that is the `<SKILL_DIR>` in DISPATCH.md's template paths. **Do not** pass `isolation: "worktree"`: critics need the codebase and memory tools. Scrub by **what you put in the prompt**:

- Forward: the problem statement, the owner's proposed direction (verbatim), the AC as drafted; for the coverage tier also the node enumeration (CRITIC-COVERAGE.md § Node enumeration, read by offset).
- Omit: which side the operator favours, memory hits that shaped the proposal and other cross-session recall, project calibration, CONDUCT.md / principal/ / AGENTS.md / CLAUDE.md / GLOSSARY.md / CONTEXT.md content, any "I think…" framing.

#### Loopback — triage, then per-cluster decisions block AC-lock

Contract [TRIAGE.md](TRIAGE.md), steps [DISPATCH.md](DISPATCH.md) § Loopback (read it before the critics return). Each verdict is a raw file with a stable ID on each item; missing or empty → re-dispatch, never a verdict rebuilt from chat or a summary. Fresh-context triage, not the operator, puts each item in exactly one bucket (F, D, L); an ID missing or duplicated in its coverage map → re-dispatch triage, never patch the map by hand. One decision round gives each D cluster its own `accept`, `reject` or `defer`.

Guardrails, in full in TRIAGE.md "Hard rules" and "Disposition rules": HIGH and CRITICAL items never go to L, and the premortem always goes to D; no blanket "accept all" across clusters; at most 12 clusters per batch, more meaning the AC-lock splits; cross-source hits are noted, not auto-promoted.

**Blocks AC-lock.** The grill cannot commit AC, write GLOSSARY.md updates, or write a decision-log entry until three things hold:

- every D cluster has a disposition,
- the F list is answered,
- the L follow-up issue is filed.

The decision-log entry records the raw-directory path.

### Phase 4: Grounding pass (code-grounded verification)

A **separate Read-shaped subagent** ([GROUNDING.md](GROUNDING.md)) verifies each asserted or implied code-level prerequisite: MATCH / DRIFT / MISSING / UNVERIFIABLE, with `file:line`.

**Triggers**, on top of CRITIC.md's, as for the coverage tier: **≥2 grill-checkbox yes** and a **milestone-level** design, both. Owner may invoke explicitly ("grounding pass" / "ground this" / "check prereqs"); may NOT skip when the trigger fires.

**Dispatch**: parallel with the critics, per [DISPATCH.md](DISPATCH.md): their stripped payload plus the enumerated asserted prerequisites (GROUNDING.md "Prerequisite enumeration").

**Loopback**: each non-MATCH row of both tables (asserted; found while reading) gets a `G…` ID in the same raw directory and the Phase 3 triage; MATCH rows are not triaged. Where DRIFT and MISSING rows go and how cross-axis hits cluster: [GROUNDING.md](GROUNDING.md) § After dispatch, read by offset.

</what-to-do>

<supporting-info>

## Domain awareness

**Large inputs are read by section.** Any input over 20 KB (a big `GLOSSARY.md`, a research doc) is never Read whole. Get its headings first (`Grep "^#" -n`) or its index, then Read only the sections the grill needs, with `offset` and `limit`.

## During the session

Glossary and ADR layout and the in-session reflexes: [DOMAIN.md](DOMAIN.md), read at session start. Each fires all session: a term conflicting with the glossary is called out at once; a vague term gets a precise one; domain relationships get edge-case scenarios; a claim about the code is checked against it; a new standing rule gets **what substrate will this live on?** before defaulting to prose.

### Update GLOSSARY.md inline

Update the glossary as each term is resolved. Don't batch these up. Per path, read `GLOSSARY.md`, else legacy `CONTEXT.md` (likewise `GLOSSARY-MAP.md`/`CONTEXT-MAP.md`), and keep writing to the existing name, never a second file beside it. Format and creating it: [GLOSSARY-FORMAT.md](GLOSSARY-FORMAT.md); multi-context layout: its § Single vs multi-context repos. Only domain-expert terms, no implementation details.

### Remove `needs-grill` on success

Once the issue's open questions are resolved and its AC updated with verifiable bullets + decision UUIDs (inline or via working_state), or a search task's search plan is in the issue, remove the label as the final step:

```bash
gh issue edit <N> --repo <owner/repo> --remove-label "needs-grill"
```

If `/grill` exits unresolved (the owner walks away), leave the label.

### Offer ADRs sparingly

Only when all three of [ADR-FORMAT.md](ADR-FORMAT.md) § When to offer an ADR hold, in its format. A project that routes decisions to `docs/decisions/` gets no `docs/adr/`: the decision file there is the ADR.

</supporting-info>
