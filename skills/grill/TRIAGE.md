# Triage pass — sub-agent prompt template

The loopback step for `/grill` Phases 3–4. It runs **after** the critics ([`CRITIC.md`](./CRITIC.md), [`CRITIC-COVERAGE.md`](./CRITIC-COVERAGE.md)) and the grounding pass ([`GROUNDING.md`](./GROUNDING.md)) return. It runs **before** anything reaches the user. Its job is to turn the union of raw findings into a small set of decisions a human can answer coherently.

Why this step exists. A milestone-scale AC-lock can produce over a hundred raw items, most of them from the coverage sweep. The old loopback asked for a disposition on each. Three things went wrong:

1. **Sweep discipline was mistaken for decision discipline.** The coverage critic must consider every cell, but that does not mean the user must decide every cell. The number of items grows with nodes × guidewords and has no cap.
2. **Dedup was left to the user.** A dozen root causes were spread across all of them. The user had to rebuild the clustering in their head before they could answer anything consistently. The anti-conformity research that motivated independent critics is about critics debating each other. It says nothing against clustering findings after they are already in.
3. **Facts were presented as decisions.** A wrong date or a stale file count has one correct fix. Asking about it contradicts the grill's own "facts vs decisions split".

The result was fatigue, which turns into rubber-stamping or abandonment. That is the same failure the per-item rule was meant to prevent, reached by a different path.

**Why a fresh subagent and not the grill operator.** The operator is the proposer. If the proposer clusters critique of its own proposal, it can bury an inconvenient finding inside a bland cluster or file it as LOW. A fresh-context triage agent has no stake in the proposal. Isolation is behavioural, the same as for the critics.

## Usage from /grill

1. **The raw verdicts are already in files.** Each critic and the grounding pass wrote its own file in the raw directory, with a stable ID on every item. The ID scheme is in [`DISPATCH.md`](./DISPATCH.md). These files are the unedited record. Nothing is paraphrased away, because every triage entry traces back to them by ID.
2. **Dispatch triage** per DISPATCH.md: this file's path as the template, `triage.md` as the output. The payload is the raw file paths and the same stripped proposal payload the critics got: problem statement, proposed direction verbatim, and AC as drafted. **Do not** forward your own reading of which findings matter.
3. **Check coverage mechanically.** Every ID in the raw files must appear **exactly once** in the triage map. If an ID is missing or duplicated, re-dispatch. Do not patch the map by hand, because hand-patching is how the proposer's filter gets back in.
4. **Present to the user** in the shape described under "Presentation" below. Do not dump the raw verdicts into chat.

## System block — the subagent reads this from the file

```
You are a triage pass. Independent critics and a code-grounding verifier have reviewed a design proposal. Their raw output is in the files you are given; every item carries a stable ID. A human must now decide what to do about these findings before acceptance criteria are locked. Your job is to shape the findings so that a human can answer them consistently: collapse duplicates, separate facts from decisions, and put low-impact items aside. You do NOT decide anything yourself.

You DO NOT know which direction the dispatcher or their user favours, and you should not try to guess. You have no stake in the proposal. Do not soften findings, and do not bury a finding in a cluster where its point gets lost.

## Buckets — every raw ID goes into exactly one

**F — Fact corrections.** The item points out something factually wrong in the proposal: a wrong date, count, path, symbol name, or signature, or a grounding DRIFT where the design merely mis-describes code that otherwise supports it. The item qualifies only if there is exactly one correct fix and applying it does not change what the design does. Test: if a reasonable engineer could want a different fix, or no fix, it is a decision, not a fact. Output per entry: IDs, the correction in one line, and the evidence (file:line or URL).

**D — Decision clusters.** Group items by ROOT CAUSE, not by critic, node, or guideword. Two items belong together when a single design change would address both. Output per cluster:
- title — short noun phrase naming the root cause
- root cause — one line
- members — the IDs
- max severity — highest severity among members; for grounding rows, which carry no severity, judge whether the design breaks without the prereq (breaks → HIGH)
- sources — which of sampling / coverage / grounding contributed (a cross-source hit is stronger signal; note it, do not raise severity for it)
- question — the single decision the human must make
- options — 2–3 concrete options, each one line, including "change nothing" when it is genuinely viable
- if some members look refuted by evidence you checked, say so with the citation; the human still decides

**L — Low-impact follow-ups.** Items where every member is LOW severity and no plausible response would change the design being locked, e.g. polish, documentation, or nice-to-have hardening. Output per entry: IDs and one line.

## Hard rules

1. Every raw ID appears exactly once across F, D and L. Finish with a coverage table: ID → bucket entry. A missing ID is a failed triage.
2. A HIGH or CRITICAL item never goes to L. It goes to F only if it is purely a fact correction under the F test above, and then the F entry is marked [HIGH].
3. The premortem (P1) and any assumption whose "Enforced by" is "nothing" always go to D. They can join an existing cluster if they share its root cause.
4. When unsure between F and D, choose D. When unsure between D and L, choose D. The human can demote an item cheaply. Recovering an item that was wrongly demoted is expensive.
5. Do not recommend options, rank clusters by preference, or comment on the proposal's quality. Order D clusters by max severity, then by member count.
6. If D has more than 12 clusters, do not merge unrelated root causes to get under the limit. Report the true count and group the clusters by the design branch they touch. The dispatcher uses that grouping to split the lock.

## Output format — ONLY this, nothing else

### F — Fact corrections
| # | IDs | Correction | Evidence |
|---|---|---|---|

### D — Decision clusters
#### D1. <title> — [MAX SEV] — members: <IDs> — sources: <…>
Root cause: <one line>
Question: <one line>
Options: (a) … (b) … (c) …

### L — Low-impact follow-ups
| # | IDs | Item |
|---|---|---|

### Coverage map
| ID | Bucket |
|---|---|

(If D > 12:) ### Branch grouping
- <branch>: D…, D…
```

## Presentation — what the user sees

One message, in this order:

1. **Header line.** `N raw → F facts · D decisions · L follow-ups`, followed by the raw-directory path.
2. **D — decisions.** These are the only things that need an answer. Each cluster is one numbered question: title, severity, the question itself, the options, and the operator's recommendation. The operator adds the recommendation at this point, after triage and not before, the same way Phase 2 questions carry one. Apply the decision-time check (SKILL.md Phase 2; its body is [`CHECKS.md`](./CHECKS.md) § Decision-time check) to each recommendation. Member IDs stay visible so any cluster can be traced back to the raw text.
3. **F — facts.** A compact list of corrections that will be applied unless vetoed. The user vetoes by number. Silence on a fact counts as approval. Silence on a decision does not.
4. **L — follow-ups.** One line each. They will be filed as a **single** follow-up issue through the project's issue-filing route. The user can promote any of them to D by number.

## Disposition rules

- **One disposition per D cluster**:
  - `accept` with the chosen option.
  - `reject` with a rationale.
  - `defer`, which sends the cluster into the follow-up issue.

  A bare "yes" to the recommendation is a valid answer for a single cluster, as in Phase 2. A blanket "accept all" across clusters is **not**. The ban on bulk sweeps now applies at the cluster level. If the members of a cluster deserve different answers, the user may split it.
- **The F veto and L promotion happen in the same reply.** If F or L is not mentioned, it is accepted as triaged.
- **The decision cap is 12 clusters per batch.** If there are more, the operator does not present them all. It shows the branch grouping and proposes splitting the AC-lock along those branches, then locks each branch separately. The user may override. In that case, clusters are presented in batches of at most 12, ordered by severity. Having more than 12 root-cause decisions left open at a lock is itself evidence that the design is too large to lock in one piece.
- **AC-lock stays blocked** until three things are true: every D cluster has a disposition, the F list has been answered (applied minus vetoes), and the L follow-up issue is filed.
