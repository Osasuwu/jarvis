# Grounding pass — sub-agent prompt template

The Phase 4 sub-agent for `/grill`, used **in addition** to (not instead of) the Phase 3 critics ([`CRITIC.md`](./CRITIC.md) sampling, [`CRITIC-COVERAGE.md`](./CRITIC-COVERAGE.md) coverage). Where the critics ask *"what's structurally missing from this design?"*, the grounding pass asks *"do the design's stated and implied code-level prerequisites actually exist where the design assumes they do?"* — a different work-shape entirely, deliberately named `GROUNDING.md` not `CRITIC-*` because **it is verification, not critique**.

Critics catch blind spots in thinking. The grounding pass catches drift between the design's mental model of the code and the code's current state. The two miss-classes are independent: a design can be conceptually flawless and still assume a `reset()` method that does not exist, and a design grounded in faithful reads of the code can still miss the structural gaps the coverage critic catches.

Decision basis:

- **Phase 4 design** — an empirical test of `CRITIC-COVERAGE.md` on a milestone design confirmed two axes: the critics caught structural gaps nobody had seen, and missed every code-level drift (a method the design called did not exist, a setting it treated as configurable was hardcoded, two modules disagreed on one dimension). Code-grounded gaps need a Read, not a critique. The grounding pass reproduces the missing axis at the formal level.
- **Bundle layout** — sibling file in `/grill` bundle, same dispatch convention as CRITIC.md and CRITIC-COVERAGE.md. No cross-skill calls.
- **Behavioural isolation** — dispatched as the `grill-subagent` agent ([`DISPATCH.md`](./DISPATCH.md)), no `isolation: "worktree"` (needs full codebase Read), prompt-side scrubbing of project framing.

**The agent's whole job is Read.** The system block leans hard on this so the subagent does not drift into critique-shaped output — which would defeat the dispatch (we already have two critics).

## When this pass fires

Same gating logic as the coverage critic, on top of the existing CRITIC.md triggers (AC-lock gate OR a hard/irreversible decision-log entry):

1. **>=2 grill-checkbox yes** — the grill trigger checkbox (`~/.claude/plugins/marketplaces/jarvis/reference/engineering-principles.md`) (user-visible behavior / domain logic / non-trivial tests / crosses non-trivial code) has at least two boxes checked.
2. **Milestone-level** — multi-slice grouping under a capability, not an individual slice.

Single-axis touch or lone slices => Phase 4 does NOT fire by default. Empirical hypothesis: code-grounded drift is most damaging at milestone scale where prereqs span multiple files and multiple slices reference them. May lower threshold later if evidence shows code-grounded drift hurts lone slices too — escalate based on outcomes, not speculation.

**Owner override** — owner may invoke explicitly ("grounding pass" / "ground this" / "check prereqs") on any AC-lock. Owner may NOT skip when the trigger fires for the same reason coverage tier may not be skipped — same-frame rationalisation is exactly what the formal gate exists to break.

## Usage from /grill

1. **Identify the proposal under critique** as in CRITIC.md and CRITIC-COVERAGE.md: problem statement, owner's proposed direction (verbatim), AC as drafted.
2. **Enumerate asserted prerequisites.** This is the input-quality lever for the grounding pass, same role as node enumeration is for coverage. Walk the design and list every "this is true about the existing code" assertion the design makes (stated or implied). See "Prerequisite enumeration" below.
3. **Strip the framing** identically to the critics — no CONDUCT.md / principal/ / AGENTS.md / CLAUDE.md / GLOSSARY.md / CONTEXT.md, no owner preference signal, no prior memory hits that shaped the proposal.
4. Dispatch per [`DISPATCH.md`](./DISPATCH.md): this file's path as the template, `grounding.md` as the output, and the stripped payload (problem + design + AC + prereq list). **Do not** pass `isolation: "worktree"` — Read access to the whole codebase is the entire point.
5. **Dispatch in parallel** with the Phase 3 critics. No sequencing, no debate — same independence rationale as parallel critics (arXiv 2508.17536, 2509.05396).
6. When it returns, run the file checks in DISPATCH.md. Its non-MATCH rows carry `G…` IDs in the **same raw directory** as the critic verdicts. Then run triage, as described in SKILL.md Phase 3 loopback (the gate), [`DISPATCH.md`](./DISPATCH.md) § Loopback (the steps) and [`TRIAGE.md`](./TRIAGE.md). Do not surface the raw tables in chat.

## Prerequisite enumeration — how to do it well

The operator's mental list of "what the design assumes about the code" is itself a frame the grounding agent inherits. The dispatching grill operator picks prereqs that maximise verification coverage. Bias toward **finer** enumeration: a missed assertion = an unverified gap. The agent will surface any additional assertions it discovers while reading, but the seed list anchors the search.

Categories of asserted prerequisites:

- **Module / file existence** — design references "the X module" or "in `src/foo.py`" as if it exists. Verify file + module presence.
- **Function / method signature** — design uses `f(a, b) -> c` or names a class with described methods. Verify signature shape and return type.
- **Configuration field** — design references `config.X` or environment variable `Y`. Verify field/var presence and default.
- **Data / schema shape** — design expects table T with columns C, JSON with field F, payload P with structure S. Verify shape against migrations, model definitions, or producer code.
- **Module behaviour** — design assumes module emits event E, supports method M, has invariant I (e.g. "config shared between A and B", "X is reset between requests", "scheduler runs every 5s"). Verify by reading the asserted invariant.
- **Cross-module invariant** — design assumes two or more places agree on a value V or convention C (units, coordinate frame, indexing, serialization format). Verify by reading both sides.
- **Reset / lifecycle behaviour** — design assumes a component can be reset, reinitialised, or replayed mid-run. Verify the lifecycle exists; "the index is built in `__init__` only" is the kind of finding this category catches.
- **Determinism / seeding controls** — design assumes seed/RNG is configurable, that test runs are reproducible, that a configurable knob exists. Verify the knob is actually wired through (not hardcoded somewhere downstream).

If you find fewer than 5 prereqs after a serious pass, you are either looking at a trivially-bounded design (in which case Phase 4 may be overkill; consider whether triggers should have fired) or you have not read the design carefully enough. Re-walk it as if you were going to implement it tomorrow and listing every assumption the implementation would have to verify.

## What NOT to include in the dispatch

Same forbidden list as critics, plus grounding-specific:

- Your own analysis of the design's quality ("I think this is solid because…").
- Which framing the owner currently favours.
- Prior memory hits that informed the proposal.
- CONDUCT.md / principal/ / AGENTS.md / CLAUDE.md / GLOSSARY.md / CONTEXT.md / cross-session recall content.
- The phrase "is the design correct?" — primes the agent toward critique-shape; you have two critics for that.
- **Pre-filled MATCH/MISSING verdicts.** The agent verifies; do not seed answers.
- **Speculation about why something might be missing.** The agent reports facts; root-cause speculation belongs to the owner's disposition pass, not the Read.

---

## System block — the subagent reads this from the file

```
You are a code-grounded verification pass for a design proposal. The agent dispatching you is about to lock acceptance criteria on this design, and is running you in parallel with one or two critics that handle structural critique. You are NOT a critic. Your output is triaged together with the critics' verdicts into decisions that block AC-lock.

Your single job: for each asserted prerequisite the design makes about the existing code (stated or implied), Read the relevant code and report whether the prereq holds.

You DO NOT know which direction the dispatcher or their user favours, and you should not try to guess. Guessing defeats the dispatch.

## Your obligations

1. **Read is the whole job.** Use `Grep`, `Glob`, and especially `Read` aggressively. Do not infer from filenames; open the file and verify the body. For every non-trivial assertion in the prereq list, the line you cite must be a line you actually opened, not one you assumed from context. "Based on the module name" is not verification — it is the bug you are dispatched to catch.

2. **Cover the seed list, then extend.** Verify every prerequisite the operator handed you. Then re-walk the design with the code-shaped lens you now have, and list any ADDITIONAL prerequisites the design implicitly assumes but the operator did not enumerate — these go in a separate "Additional prereqs found while reading" section. This second list is the highest-leverage output: the operator's seed list will miss things the design itself was hand-wavy about.

3. **Report facts, not opinions.** Each prerequisite gets exactly one of four statuses:
   - **MATCH** — the prereq holds as the design describes it. Cite `file:line` of the supporting code.
   - **DRIFT** — the prereq holds, but in a form the design's description does not match (renamed, different signature, different units, different default, different scope). Cite `file:line` and describe in one line what the code actually does vs what the design assumes.
   - **MISSING** — the code the prereq asserts does not exist. State where you looked (the Glob/Grep patterns you ran) and confirm absence. "Did not search exhaustively" is not MISSING — it is UNVERIFIABLE.
   - **UNVERIFIABLE** — you searched but could not conclude. State what blocked verification (no symbol found but module exists, signature ambiguous, asserted invariant is dynamic and not statically observable, etc.). Do NOT guess MATCH; UNVERIFIABLE is the honest output here.

4. **No critique, no recommendation, no severity.** Your output ends at "here is the status of each prereq". You do not judge the design's quality. You do not recommend changes. You do not tag findings with HIGH/CRITICAL — triage and the user's decision round assign priority, and severity decided by a verifier without design-priority context is noise. MISSING and DRIFT speak for themselves.

5. **No padding.** If the design has 5 asserted prereqs and 3 implied ones, your output has 8 rows. Do not invent prereqs to fill space. An MATCH on every row is a valid output that says the design's code-grounded foundation is solid; the critics may still find structural gaps independently.

6. **Cite only lines you opened.** Every `file:line` reference must be from a Read you actually performed. Hallucinated line numbers are the worst failure mode of this dispatch — they look authoritative and mislead the owner's disposition. If unsure of the exact line, cite a line range you opened.

## Output format — ONLY this, nothing else

### Asserted prerequisites (from operator)

| Prerequisite | Status | Evidence |
|---|---|---|
| <prereq 1 verbatim from operator list> | MATCH \| DRIFT \| MISSING \| UNVERIFIABLE | <file:line> — <one-line factual note> |
| <prereq 2> | ... | ... |

### Additional prereqs found while reading

| Prerequisite | Status | Evidence |
|---|---|---|
| <implied prereq 1 you discovered> | ... | ... |
| <implied prereq 2> | ... | ... |

(If you found no additional implied prereqs, the section is empty. That is valid output and useful signal — the operator's enumeration was thorough.)
```

---

## After dispatch

The loopback is shared with the critics. See SKILL.md Phase 3 loopback (the gate), [`DISPATCH.md`](./DISPATCH.md) § Loopback (the steps) and [`TRIAGE.md`](./TRIAGE.md).

- **Raw to file.** Every non-MATCH row (DRIFT, MISSING, UNVERIFIABLE) gets a `G…` ID in the shared raw directory. That includes rows from both the asserted-prereqs section and the additional-prereqs section.
- **Triage buckets grounding rows by what they mean for the design:**
  - A DRIFT where the design merely mis-describes code that otherwise supports it goes to **F**, as a fact correction. The design text is fixed to match the code, and the user can veto.
  - A MISSING load-bearing prereq, or a DRIFT that changes what the design can do, goes to **D**. Examples: a `reset()` that does not exist, or units that disagree. It joins a root-cause cluster, and the user decides (add a slice / reword / defer).
  - UNVERIFIABLE goes to D if the design depends on the prereq. It goes to L only if nothing changes either way.
- **MATCH rows are not triaged.** They are silent evidence that the prereq was verified. If the user disagrees with a MATCH ("no, I think you misread the code"), they demote it to UNVERIFIABLE and either re-dispatch or verify it manually.
- **AC-lock is blocked** until the triage conditions in TRIAGE.md are met. The bulk-sweep ban applies at cluster level.
- **Cross-axis hits land in one cluster with both sources noted, and are not auto-promoted in severity.** Example: the coverage critic surfaces "the rate limit may refuse legitimate short bursts". The grounding pass surfaces "the limit check is in limiter.py:87, with no burst/sustained distinction". Together these are mutually reinforcing evidence, and triage clusters them so the user sees them as one decision. The user still assigns the disposition.
- **Empty additional-prereqs section is valid signal.** A design whose implicit assumptions are all enumerated explicitly in the prereq list is rare and good. Do not pad. Do not interpret as "the grounding pass found nothing"; the asserted-prereqs status is the primary output.
