# /grill — glossary layout and in-session reflexes

Read at session start. [SKILL.md](SKILL.md) keeps the inline glossary capture, the `needs-grill` removal and when to offer an ADR; this file holds where the glossary and ADRs live and the reflexes that Phase 2's conflict rule extends to the user's own answers.

### File structure

During codebase exploration, also look for existing documentation.

Most repos have a single context:

```
/
├── GLOSSARY.md
├── docs/
│   └── adr/
│       ├── 0001-event-sourced-orders.md
│       └── 0002-postgres-for-write-model.md
└── src/
```

If a `GLOSSARY-MAP.md` exists at the root, the repo has multiple contexts. The map points to where each one lives:

```
/
├── GLOSSARY-MAP.md
├── docs/
│   └── adr/                          ← system-wide decisions
├── src/
│   ├── ordering/
│   │   ├── GLOSSARY.md
│   │   └── docs/adr/                 ← context-specific decisions
│   └── billing/
│       ├── GLOSSARY.md
│       └── docs/adr/
```

**Legacy names.** Upstream renamed `CONTEXT.md` → `GLOSSARY.md` and `CONTEXT-MAP.md` → `GLOSSARY-MAP.md` (mattpocock/skills `d80fa0f`); repos migrate one at a time. Read `GLOSSARY.md` and fall back to `CONTEXT.md` when it is absent; the same for the map. Resolve the name per path, and keep writing to whichever name already exists there — never start a second file next to it, so the glossary cannot split.

Create files lazily — only when you have something to write. If neither `GLOSSARY.md` nor `CONTEXT.md` exists at the path, create `GLOSSARY.md` when the first term is resolved. If no `docs/adr/` exists, create it when the first ADR is needed.

### Challenge against the glossary

When the user uses a term that conflicts with the existing language in the glossary, call it out immediately. "Your glossary defines 'cancellation' as X, but you seem to mean Y — which is it?"

### Sharpen fuzzy language

When the user uses vague or overloaded terms, propose a precise canonical term. "You're saying 'account' — do you mean the Customer or the User? Those are different things."

### Discuss concrete scenarios

When domain relationships are being discussed, stress-test them with specific scenarios. Invent scenarios that probe edge cases and force the user to be precise about the boundaries between concepts.

### Substrate guideword

When the plan resolves into a new standing rule, constraint, or behavior the agent should follow going forward — not a one-off decision — ask **what substrate will this live on?** before letting it default to prose in a rules file or CONDUCT.md. Walk the selection order in `~/.claude/plugins/marketplaces/jarvis/reference/baseline-carriers.md` (code/CI gate → PreToolUse deny hook → file `@import` → `.claude/rules/` + `paths:` → pull-only reference → memory index) and pick the first carrier that fits the rule's actual violation cost. A rule that "feels important" is not evidence it needs the expensive carriers — importance without a stated violation-cost story is exactly how content ends up in the always-loaded layer by default.

### Cross-reference with code

When the user states how something works, check whether the code agrees. If you find a contradiction, surface it: "Your code cancels entire Orders, but you just said partial cancellation is possible — which is right?"
