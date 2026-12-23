---
name: improve-codebase-architecture
description: Find deepening opportunities in a codebase using the glossary's domain language (`GLOSSARY.md`, else legacy `CONTEXT.md`) + docs/adr/ decisions. Use for: improve architecture, find refactoring opportunities, consolidate tightly-coupled modules, make code more testable/AI-navigable.
effort: xhigh
---

# Improve Codebase Architecture

Surface architectural friction and propose **deepening opportunities** — refactors that turn shallow modules into deep ones. The aim is testability and AI-navigability.

## Glossary

Use these terms exactly in every suggestion. Consistent language is the point — don't drift into "component," "service," "API," or "boundary." Full definitions in [LANGUAGE.md](LANGUAGE.md).

- **Module** — anything with an interface and an implementation (function, class, package, slice).
- **Interface** — everything a caller must know to use the module: types, invariants, error modes, ordering, config. Not just the type signature.
- **Implementation** — the code inside.
- **Depth** — leverage at the interface: a lot of behaviour behind a small interface. **Deep** = high leverage. **Shallow** = interface nearly as complex as the implementation.
- **Seam** — where an interface lives; a place behaviour can be altered without editing in place. (Use this, not "boundary.")
- **Adapter** — a concrete thing satisfying an interface at a seam.
- **Leverage** — what callers get from depth.
- **Locality** — what maintainers get from depth: change, bugs, knowledge concentrated in one place.

Key principles (see [LANGUAGE.md](LANGUAGE.md) for the full list):

- **Deletion test**: imagine deleting the module. If complexity vanishes, it was a pass-through. If complexity reappears across N callers, it was earning its keep.
- **The interface is the test surface.**
- **One adapter = hypothetical seam. Two adapters = real seam.**

This skill is _informed_ by the project's domain model. The domain language gives names to good seams; ADRs record decisions the skill should not re-litigate.

## Process

### 1. Explore

Read the project's domain glossary (`GLOSSARY.md`, else legacy `CONTEXT.md`) and any ADRs in the area you're touching first.

Then use the Agent tool with `subagent_type=Explore` to walk the codebase. Don't follow rigid heuristics — explore organically and note where you experience friction:

- Where does understanding one concept require bouncing between many small modules?
- Where are modules **shallow** — interface nearly as complex as the implementation?
- Where have pure functions been extracted just for testability, but the real bugs hide in how they're called (no **locality**)?
- Where do tightly-coupled modules leak across their seams?
- Which parts of the codebase are untested, or hard to test through their current interface?

Apply the **deletion test** to anything you suspect is shallow: would deleting it concentrate complexity, or just move it? A "yes, concentrates" is the signal you want.

### 2. Check candidates against the tracker

Before presenting anything, dedup every candidate against work already tracked in the target repo. Take the files and the concept each candidate names and search them (file paths, module names, glossary terms) in:

- `gh issue list --repo <target> --state open --search "<terms>"`
- `gh issue list --repo <target> --state closed --search "<terms> closed:>=<date 90 days ago>"` — recently closed, to catch work already done or rejected
- `gh pr list --repo <target> --state open --search "<terms>"` — in-flight changes

Read the hits that match, not just their titles: an open issue's explicit exclusion or open question can block a candidate. Annotate each candidate with one verdict: **new**, **extends #N**, **blocked by #N** or **duplicate of #N**.

A candidate that an open issue or PR already fully covers is not a proposal: report it as "covered by #N" and drop it from the numbered list. Covered candidates do not enter the grilling loop. If a closed issue rejected the idea, say so in the verdict rather than re-proposing it.

### 3. Present candidates

Present a numbered list of the deepening opportunities that survived step 2. For each candidate:

- **Files** — which files/modules are involved
- **Problem** — why the current architecture is causing friction
- **Solution** — plain English description of what would change
- **Benefits** — explained in terms of locality and leverage, and also in how tests would improve
- **Overlap** — the verdict from step 2 and the issue or PR numbers behind it, or `none found`

**Use the glossary's vocabulary (`GLOSSARY.md`, else legacy `CONTEXT.md`) for the domain, and [LANGUAGE.md](LANGUAGE.md) vocabulary for the architecture.** If the glossary defines "Order," talk about "the Order intake module" — not "the FooBarHandler," and not "the Order service."

**ADR conflicts**: if a candidate contradicts an existing ADR, only surface it when the friction is real enough to warrant revisiting the ADR. Mark it clearly (e.g. _"contradicts ADR-0007 — but worth reopening because…"_). Don't list every theoretical refactor an ADR forbids.

After the list, add a short "covered by #N" list of the candidates step 2 dropped, one line each, so the user sees what was already tracked.

Do NOT propose interfaces yet. Ask the user: "Which of these would you like to explore?"

### 4. Grilling loop

Once the user picks a candidate from the numbered list, drop into a grilling conversation. Walk the design tree with them — constraints, dependencies, the shape of the deepened module, what sits behind the seam, what tests survive.

**Before creating any child issues** from a deepening opportunity, run the research-pass-gate. Publishing child issues requires a research artifact. The one exception is an install without the `/research` skill (`${CLAUDE_SKILL_DIR}/../research/` is not there): say in one line that the gate did not run, and go on:

1. **Extract topic keywords** — assemble >=3 keyword sets: the issue/PRD title verbatim, the skill-area tag (e.g. `area:infrastructure`, `area:skills`), and the primary entity/concept name the deepening candidate concerns.
2. **Check for a research artifact** — collect every file under `docs/research/<topic-slug>-*.md` in the current repo whose slug matches one of the topic keywords, then run `python -X utf8 "${CLAUDE_SKILL_DIR}/../research/check_artifact.py" --gate <every matching file>`. The checker owns the rules (60-day window, `answered` status, audit table, v7 format); do not judge a file by eye.
3. **Resolve** — checker exits 0 (`GATE PASS`) → gate passes silently, create the child issue. Exit 1 or no file matched → do not create the child issue; propose `/research` on the topic first.

Side effects happen inline as decisions crystallize:

- **Naming a deepened module after a concept not in the glossary?** Add the term to the glossary (the file that exists, else `GLOSSARY.md`) — same discipline as `/grill` (see [GLOSSARY-FORMAT.md](../grill/GLOSSARY-FORMAT.md)). Create the file lazily if it doesn't exist.
- **Sharpening a fuzzy term during the conversation?** Update the glossary (the file that exists, else `GLOSSARY.md`) right there.
- **User rejects the candidate with a load-bearing reason?** Offer an ADR, framed as: _"Want me to record this as an ADR so future architecture reviews don't re-suggest it?"_ Only offer when the reason would actually be needed by a future explorer to avoid re-suggesting the same thing — skip ephemeral reasons ("not worth it right now") and self-evident ones. See [ADR-FORMAT.md](../grill/ADR-FORMAT.md).
- **Want to explore alternative interfaces for the deepened module?** See [INTERFACE-DESIGN.md](INTERFACE-DESIGN.md).
