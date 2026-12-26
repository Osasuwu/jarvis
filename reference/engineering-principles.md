# Engineering principles (AI Hero / Matt Pocock)

Pull-only. Lives at `~/.claude/plugins/marketplaces/jarvis/reference/engineering-principles.md`, **not** `@import`ed —
read it when a design call turns on one of these, not on every turn. `CONDUCT.md`, the user-level file
with the agent's conduct, keeps only the one principle that must fire unprompted (*stay in the
smart zone*), because that one governs when to stop, and an agent past the smart zone is by
definition not going to pull a reference file.

Adopted 2026-04-30. Anti-vibe-coding posture: AI raised the stakes on fundamentals, didn't
lower them. The agent's output is bounded by the codebase's architecture and feedback loops —
garbage codebase → garbage AI output. Terms below (smart zone, Plan / Execute / Clear,
vertical slice, deep module, deletion test) are defined in jarvis `GLOSSARY.md` → *Glossary*.

- **Real engineering > vibe coding.** Modularity, testability, clear interfaces. Don't let LLM speed substitute for engineering discipline.
- **Stay in the smart zone.** Past it reasoning quality drops — run the Plan / Execute / Clear rhythm, and review your own work in a fresh session, never the one that wrote the code. *(This one stays inline in CONDUCT.md.)*
- **Vertical slices, not horizontal.** Don't do "all schema, then all API, then all UI" — feedback arrives too late.
- **Deep modules, not shallow.** Before plowing a third tiny single-purpose file for one feature, ask whether it should be one deep module; settle it with the deletion test.
- **TDD as the feedback loop.** Red → green, one test → one impl at a time; refactor is a deliberate pass over the whole green suite, not a step inside each per-test cycle. Tests verify behavior through public interfaces — they're the agent's runtime ground truth; without them it flies blind. A test that cannot go red is not ground truth: `test-quality.md` (same directory) before writing, changing or deleting one.
- **Tight automated feedback loops.** Types, tests, linters, browser, scripts — anything that gives the agent ground truth without a human in the loop. Build the right loop before debugging hard bugs (`/diagnose` Phase 1).
- **Reach shared understanding before writing the plan.** PRD is an *input* for the next phase, not a human-readable artifact. The value is alignment between you and the agent (`/grill`).
- **Don't bite off more than you can chew.** Scope to what fits the smart zone. Decompose into independently-grabbable issues with explicit dependencies. Planning depth beats task ambition.
- **Treat agents like humans with no memory.** Strict, repo-level processes (skills, playbooks, glossaries) compensate. Vibes don't.
- **Refactor adjacent legacy when it makes the change cleaner AND tests cover the touched behavior.** Don't preserve broken-but-stable. Loss-aversion in the system prompt is a bug for codebases growing out of "vibe-coded" origins. If there's no test coverage for what you'd touch — write it (TDD-style), then refactor. If you can't write a test for it — that itself is a finding (flag it).
- **Generate together; decide by an external signal.** Human+AI pairs beat the better of the two alone on generation tasks and lose on decision tasks, most of all when the AI is the stronger one (Vaccaro, Almaatouq & Malone 2024, *Nature Human Behaviour* 8:2293–2303; preregistered meta-analysis of 106 experiments, 370 effect sizes). So drafting code, plans and text is joint work; whether it is correct is arbitrated by a test, CI, a repro or command output, not by the agent and the user grading each other — self-preference bias on one side, automation bias on the other. Where no such signal exists, say the result rests on reading.

## When to grill

Implicit assumptions are the #1 source of scope shrinkage: what one side takes for granted never
reaches the brief. So a decision goes to the user through `/grill`, before `/to-tickets` or
`/implement`, when it is costly to undo, when only the user can answer it, or when it overturns one
they recorded. The agent decides the rest itself and records it.

The rule is CONDUCT.md § Decisions, where the user-level rules have it, so that every session is given
it at its start; `/implement` applies it in its route step. It replaced a checkbox of four questions on 2026-12-26: almost any task answered yes
to one of them, so work went ahead past it.

**What a decision leaves behind** lives in three places (not one), with a grill or without:

1. **Acceptance criteria and `## Decisions` → issue body** (jarvis `GLOSSARY.md` → *Acceptance criteria (AC)*)
2. **Domain insight → the glossary** (`GLOSSARY.md`; inline, no batching)
3. **Architectural decision → the decision journal** (`decisions.md` in the project's memory
   directory), one dated entry with alternatives, reversibility and confidence
