# /grill — basis and history

Why the rules in [SKILL.md](SKILL.md) are shaped as they are. Nothing here is a step: each rule stays in SKILL.md at its step, and this file holds its basis, the incident behind it or an open question about it. Read a section when the reason for a rule is in question.

## You-first questions

Basis: a recommendation seen before answering anchors the answer: the cognitive-forcing result of Buçinca et al. 2021.

## Search task — how a search issue is worked

How a search issue is worked, by one session from the issue or as a parent issue with one child per step taken by `/implement` under an `/orchestrate` mandate, is open: the grill of the first search case decides it.

Why a fresh-context subagent checks the search at each family close and before "nothing further to gain": the searching session cannot see its own drift.

## Phase 2: frontier rounds

Rounds replaced one question at a time (Osasuwu/jarvis#1148, reversed by Osasuwu/jarvis#1413).

## Phase 2: step-by-step mechanism

Basis: Rozenblit & Keil (2002, *Cognitive Science* 26(5)), the illusion of explanatory depth. Confidence in understanding a mechanism collapses when it has to be laid out step by step, and the effect is strongest for explanatory knowledge, which is exactly what "this design will produce that result" is. Asking "why" does not trigger the effect; demanding the steps does.

## Phase 2: anti-sycophancy note

This third-person reviewer framing (based on arxiv 2505.23840) reduces agreement-bias in LLM responses to user proposals by ~64% in multi-turn dialogues.

## Empirical runs

One mechanism for every experiment: the axes, thresholds and class are asked once, by the skill that keeps the record.

## Phase 3: cross-context review

Single-agent self-critique grades its own exam. Personalisation measurably increases sycophancy (MIT 2026, ICLR 2026); same-session self-review has a 64.5% blind-spot rate across 14 models (arXiv 2506.04907); fresh-context review measurably beats same-session (CCR F1 28.6 vs 24.6, arXiv 2603.12123).

Dispatching both tiers in parallel — debate ≤ majority vote in expectation per arXiv 2508.17536, and conformity degrades correct answers per arXiv 2509.05396.

WHY→HOW and HOW→AC mid-session checkpoints, rejected as ceremony: critique cost without distinct leverage.

## Phase 3: context scrubbing

Each critic's system-block nudge does the rest, a known limitation enough for routine bias prevention.

## Phase 3: loopback

**The critics' sweep discipline is not the user's decision load.** The coverage critic has to consider every cell. The user does not have to decide every cell. Under the old per-item loopback, a milestone lock could put over a hundred items to the user. Overload like that ends in rubber-stamping or abandonment, which is the failure the per-item rule existed to prevent. The loopback is therefore a three-step pipeline. Full contract: [`TRIAGE.md`](./TRIAGE.md).

## Phase 4: grounding pass

Critics in Phase 3 are spec-bound by construction: they ask *"what is structurally missing or unexamined in this design?"* They cannot reliably catch the second class of blind spot — drift between the design's mental model of the codebase and the codebase's current state. In short: code-grounded gaps need a Read, not a critique. The run behind it: [GROUNDING.md](GROUNDING.md) § Decision basis, Phase 4 design.

Verification is a different work-shape from critique — the file is deliberately `GROUNDING.md`, not `CRITIC-*`, because mixing the two dilutes both.

## Remove `needs-grill` on success

`/orchestrate`'s selection gate refuses an issue that still carries it.
