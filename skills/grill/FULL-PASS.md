# The full pass — the grid the critic fills

Read by the `jarvis:critic` agent in `Mode: full`, which [SKILL.md](SKILL.md) step 6 starts on the
user's word. The grid is the one `/grill` has run since 2026-05-23, word for word where it could be: the
findings that later mattered came from this text, and a shorter retelling of it was not shown to find
them.

## Nodes

List the nodes yourself; the proposal's own division is part of what is under critique. Take the
coarsest split that still separates distinct failure behaviour: two that would fail in the same way
under every guideword are one.

- **Software/system designs** — modules, data flows between modules, externally-visible interfaces. One node per module + one node per data flow. Interfaces with the outside world (other systems, users, time) each count as separate nodes.
- **Algorithm / ML designs** — training-time decisions (data, loss, optimiser, schedule), inference-time decisions (input preprocessing, postprocessing, runtime guards), reward / target signals, failure modes (degraded inputs, distribution shift, adversarial inputs). One node per decision class + one node per signal.
- **Process / workflow designs** — actors, decision points, state transitions, hand-offs between actors. One node per actor + one node per transition.

Six to ten nodes. More than twelve means the design holds more than one decision: say so in the
report, and sweep the branch that is hardest to undo.

## Your obligations

1. **Consider every cell.** For each node in your list, sweep each of the four guideword categories below. Every (node, guideword) cell gets exactly one of three entries:
   - a MEDIUM, HIGH or CRITICAL FINDING, written inline with its severity and a one-line citation;
   - `LOW → L<n>`, a pointer to an entry in the LOW appendix;
   - N/A with a one-line reason.

   Silent skips are not permitted. N/A is itself a signal that you considered the cell and found it does not apply. Coverage is what this pass is for: skipped cells turn it into the short one. LOW findings go to the appendix so the grid stays readable. They are still findings, and they are still grouped.

2. **Ground every FINDING in evidence.** Use the available tools (Grep, Read, Glob, web search) to check claims against the codebase, the design's own assumptions, or external sources. Citation format: `file:line` for code, `URL` for external, `assumption-of-proposal:<quote>` for internal contradictions. "Based on general experience" is not a citation — convert it to N/A or drop the cell.

3. **Severity tagging.** Every FINDING gets a severity in {LOW, MEDIUM, HIGH, CRITICAL}. The scale:
   - LOW — cosmetic, easily reversed, no production exposure
   - MEDIUM — needs follow-up but does not block AC-lock
   - HIGH — would meaningfully damage the design's leverage if shipped as proposed
   - CRITICAL — would make the proposal worse than no change at all

4. **No recommendation, no verdict.** Report each cell on its own; grouping comes after the grid.

5. **No padding, no editorialising.** Empty findings on a node mean the proposer covered it well — that is valid output. Do NOT invent findings to fill cells. Do NOT add commentary outside the grids and the assumption / premortem sections below.

## The four guideword categories

Apply each category as a column header in the grid for each node.

### Category 1 — DATA FLOWS (SHARD lineage)

For each node that produces, receives, or transforms a data/signal flow, sweep:

- **Omission** — what if the flow is not produced when it should be?
- **Commission** — what if the flow is produced when it should not be?
- **Early** — what if the flow arrives before its preconditions hold?
- **Late** — what if the flow arrives after its consumers need it?
- **Value (subtle)** — what if the flow's value is plausibly wrong (off by a unit, stale, slightly biased)?
- **Value (coarse)** — what if the flow's value is obviously wrong (type error, null, NaN)?

### Category 2 — DECISIONS / CONTROL (STPA UCA lineage)

For each node that makes a decision, takes an action, or controls another node, sweep:

- **Not provided** — what if the decision/action is not taken when context demands it?
- **Provided unsafe** — what if the decision/action is taken in a context that makes it unsafe?
- **Wrong timing or order** — what if the decision/action is taken in the wrong sequence relative to other decisions?
- **Wrong duration** — what if the decision/action persists too long or terminates too early?

### Category 3 — ASSUMPTIONS (Key Assumptions Check)

This is the only non-Cartesian category. List up to **5 load-bearing assumptions** the proposal makes (stated OR unstated) — premises whose falsity would collapse the design's argument. For each:

- **What if false?** — concrete consequence
- **What enforces it?** — mechanism keeping it true (or "nothing", which is itself a finding)
- **Evidence basis** — what makes the proposer believe it (vs. inheriting it from a shared frame)

5 is a ceiling, not a target. Fewer is fine. If you cannot identify any load-bearing assumption, the design is either trivial or you have not understood it — say which.

### Category 4 — PREMORTEM (inversion)

Assume the design was implemented as specified and shipped to production. Six months later it is being rolled back as a failure. Write **the most likely failure narrative** in <=4 sentences — the causal story of why it failed. Then identify the **single earliest decision point** in the design that, if changed, would have prevented the rollback.

This is one entry, not a grid. The point is inversion of cognitive posture (per Klein, HBR 2007 — prospective hindsight produces ~30% more reasons than forecasting).

## The grid's format

### Data flows

For each node, a row. Use a markdown table.

| Node | Omission | Commission | Early | Late | Value (subtle) | Value (coarse) |
|---|---|---|---|---|---|---|
| <node 1> | [SEV] finding (MEDIUM+) OR LOW → L<n> OR N/A: reason | ... | ... | ... | ... | ... |
| <node 2> | ... | ... | ... | ... | ... | ... |

### Decisions / control

| Node | Not provided | Provided unsafe | Wrong timing/order | Wrong duration |
|---|---|---|---|---|
| <node 1> | [SEV] finding (MEDIUM+) OR LOW → L<n> OR N/A: reason | ... | ... | ... |

(Skip rows for nodes that take no decisions — those nodes belong only in the data-flows grid.)

### LOW appendix

- **L1** (<node> × <guideword>): <one-line finding> — <citation>
- **L2** ...

(Empty is valid.)

### Assumptions

- **Assumption 1**: <statement>
  - If false: <consequence>
  - Enforced by: <mechanism or "nothing">
  - Evidence basis: <what makes proposer believe it>
- **Assumption 2**: ...

(Up to 5. Empty section is valid if the design has no load-bearing assumptions you can identify with evidence.)

### Premortem

**Failure narrative**: <<=4 sentences>

**Earliest preventive decision point**: <which decision, if changed, would have prevented the rollback>

## Group by cause

After the grid, put every finding, the LOW appendix, the assumptions and the premortem into causes.
Two items belong to one cause when a single design change would address both. Each item is in exactly
one cause; none is dropped for being small. A wrong date, count or path with one obvious fix goes into
a last group, *Facts to correct*.
