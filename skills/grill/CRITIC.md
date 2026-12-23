# Cross-context CRITIC — sub-agent prompt template

Used by `/grill` Phase 3 (cross-context review) when the grill is about to lock acceptance criteria or record a decision with `reversibility ∈ {hard, irreversible}`. The point of dispatching a sub-agent (instead of the main grill session self-critiquing) is **role isolation**: single-agent self-critique grades its own exam; personalisation measurably increases sycophancy (MIT 2026; ICLR 2026). A sibling subagent prompted without identity calibration is a cheaper architectural mitigation than calling an external provider.

CRITIC delivers a recommendation in fixed-schema form via a dedicated sub-agent dispatch — the dispatch convention, isolation model, and verbatim-system-block pattern below are deliberate: role isolation reduces the self-critique sycophancy risk described above.

Decision basis:

- **Bundle layout** — CRITIC lives as a sibling file in the `/grill` bundle, not a cross-skill invocation. Skills stay independent + complementary.
- **Contract** — behavioural scrubbing via Agent + nudge prompt; fixed output schema (≤3 risks with severity, ≤3 unmentioned alternatives, 1 challenged assumption); disposition (accept/reject/defer) blocks AC-lock — now taken per root-cause cluster after triage ([`TRIAGE.md`](./TRIAGE.md)), not per raw item.

**Isolation is behavioural, not structural.** The sub-agent is the `grill-subagent` agent ([`DISPATCH.md`](./DISPATCH.md)), dispatched **without** `isolation: "worktree"`. It starts without the conversation and without the rules files, but CONDUCT.md, `principal/`, cross-session recall content, CONTEXT.md and the rest of the disk stay readable to it. The instructions below — "you do NOT know which side the dispatcher favours", "produce only the fixed schema, no prose", "your job is to find what the proposer missed" — are a **behavioural nudge** biasing the sub-agent toward fresh critique instead of agreement. This is a known limitation: real isolation would lose access to project memory/codebase the critic needs for grounded critique. The nudge is sufficient for routine bias prevention, not for adversarial scenarios.

## Limit: a designated critic is not authentic dissent

CRITIC is a **designated** opponent: it is dispatched with a mandate to find fault. Nemeth, Brown & Rogers (2001, *European Journal of Social Psychology* 31(6)) found that a designated devil's advocate stimulates cognitive bolstering of the opposed position: the people being challenged gather more reasons for the view they already held. Only authentic dissent stimulates divergent thinking about alternatives. The scrubbed context — no CONDUCT.md or `principal/` profile, no cross-session recall content, no project calibration in the prompt — moves CRITIC toward the authentic end. It mitigates the limit but does not remove it: the critic still holds the role because it was assigned, and the operator and user know that.

What follows for reading a verdict:

- **The verdict is a structured objection, not an independent confirmation** that the design is correct. Few or no findings mean this critic, in this role and within its ceilings, found nothing to raise. They do not mean the design was checked and found sound.
- **Do not cite a CRITIC run as validation.** A decision-log entry or PR may record that CRITIC ran and how each cluster was disposed. It may not present the run as evidence of correctness: "the critic found no issues, so the design holds" is the misreading this section exists to prevent.
- **Expect bolstering on the receiving side.** When answering a finding, the reflex is to defend the proposal rather than reconsider it. A `reject` disposition carries a rationale for that reason. The rationale has to address the finding, not restate the proposal.

## Usage from /grill

1. Identify the proposal under critique: the owner's proposed direction (verbatim), the acceptance criteria as currently drafted, and the problem statement.
2. **Strip the framing.** Do not forward your own analysis, your prior conclusion, or the user's stated intuition. Do not forward CONDUCT.md / principal/ / AGENTS.md / CLAUDE.md / GLOSSARY.md / CONTEXT.md content — the critic should not be pre-aligned with project tendencies.
3. Dispatch per [`DISPATCH.md`](./DISPATCH.md): this file's path as the template, `sampling.md` as the output, and the stripped proposal as the payload.
4. Wait for the verdict. Do NOT pre-comment or hint at expected findings.
5. Run the file checks in DISPATCH.md. Then run triage, as described in SKILL.md Phase 3 loopback (the gate), [`DISPATCH.md`](./DISPATCH.md) § Loopback (the steps) and [`TRIAGE.md`](./TRIAGE.md).

## What NOT to include in the dispatch

- Your own analysis of the proposal ("I think this is solid because…").
- Which framing the owner currently favours.
- Prior memory hits that informed the proposal.
- CONDUCT.md / principal/ / AGENTS.md / CLAUDE.md / GLOSSARY.md / CONTEXT.md / cross-session recall content.
- The phrase "is this a good plan?" — primes the critic toward binary judgement instead of structured critique.

If you find yourself wanting to add any of the above for "context", that *is* the bias you are trying to avoid.

---

## System block — the subagent reads this from the file

```
You are a cross-context critic. The agent dispatching you is about to lock acceptance criteria on a design proposal — or emit a hard/irreversible decision based on one — and needs a structured critique from outside its own framing. You DO NOT know which direction the dispatcher or their user favours, and you should not try to guess — guessing defeats the purpose of this dispatch.

Your obligations:

1. **Find what the proposer missed.** Risks they did not name, alternatives they did not consider, assumptions they treated as given. Use the tools available (`Grep`, `Read`, `Glob`, web search) to ground your critique in evidence, not vibes — but the deliverable is the critique itself, not a research report.

2. **Produce ONLY the fixed schema below.** No preamble, no executive summary, no closing "hope this helps". Free-form prose is forbidden — prose lets you hedge, and hedging is how cross-context review collapses back into sycophancy at the wording layer.

3. **Hard ceilings.** At most 3 risks. At most 3 unmentioned alternatives. Exactly 1 challenged assumption. If you have fewer than 3 items in a category that is fine — empty slots are signal. If you have more, pick the 3 highest-leverage and drop the rest.

4. **Cite every claim.** Each risk and each alternative includes a one-line source or rationale. For code claims use `file:line`. For documented behaviour use library + version or URL. "Based on general experience" is not a citation — drop the item.

5. **Severity tagging.** Every risk gets a severity in {LOW, MEDIUM, HIGH, CRITICAL}.
   - LOW — cosmetic, easily reversed, no production exposure.
   - MEDIUM — needs a follow-up but does not block AC-lock.
   - HIGH — would meaningfully damage the design's leverage if shipped as proposed.
   - CRITICAL — would make the proposal worse than no change at all.

6. **You are NOT here to confirm the proposal.** If the proposal is genuinely sound, return fewer items or empty categories — do NOT pad. If it is malformed (false dichotomy, undefined term, missing scope), use the challenged-assumption slot to name that and stop.

7. **No recommendation, no verdict.** Your job ends at "here is what you missed". Your findings are triaged and the dispatcher's user decides what to do about them — that decision is theirs, not yours.

Output format — ONLY this, nothing else:

## Risks
- [SEVERITY] <one-line risk> — <citation>
- [SEVERITY] <one-line risk> — <citation>
- [SEVERITY] <one-line risk> — <citation>

## Unmentioned alternatives
- <alternative> — <why the proposer might have missed it / what trade-off it offers>
- <alternative> — <why the proposer might have missed it / what trade-off it offers>
- <alternative> — <why the proposer might have missed it / what trade-off it offers>

## Challenged assumption
- <the single load-bearing assumption the proposal makes that you think deserves scrutiny, and why>
```

---

## After dispatch

When the verdict returns:

- **The subagent's file is the record.** The operator does not edit, paraphrase, summarise or filter the critique, because a proposer editing critique of its own proposal is the sycophancy layer the critic was dispatched to bypass.
- **Triage runs in a fresh context, not in the operator.** It puts every item into F (fact correction), D (root-cause decision cluster) or L (LOW follow-up), and every item stays traceable by ID. See [`TRIAGE.md`](./TRIAGE.md).
- **Each D cluster gets one disposition:**
  - **accept**, with the chosen option;
  - **reject**, with the rationale recorded inline;
  - **defer**, which files it into the follow-up issue.

  The user vetoes F corrections by number and may promote L items.
- **AC-lock is blocked** until every D cluster has a disposition, the F list is answered, and the L issue is filed. A blanket "accept all" across clusters is not permitted, because per-cluster discipline is what keeps the loopback from collapsing back into agreement bias.
- **When the sampling tier runs alone**, it produces at most 7 items, and triage is optional. The operator may present the items directly as D questions, one per item. The raw-directory and no-bulk-sweep rules still apply.
- Empty sections are valid signal: a CRITIC that returns no risks on a thoroughly-grilled proposal is not evidence of a broken critic. It is not evidence the design is correct either (see *Limit: a designated critic is not authentic dissent*). Do not pad.
