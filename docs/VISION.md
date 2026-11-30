# Jarvis — vision and frame

> **Status: draft, 2026-11-30.** Built from the principal's interview of 2026-11-28..30. Rows
> marked "agent" in the *Source* column are the agent's guesses, accepted only as part of the
> whole file. Rows marked "principal" are the principal's words from that interview. Changes go
> through a PR.

**When to read:**
- before you build, keep, work around or delete a part of Jarvis;
- before a discussion that picks an approach;
- when something seems untouchable and nobody can say why.

**What this file is not:**
- **Not a roadmap.** Jarvis has none on purpose (§1). Work lives in issues and milestones.
- **Not a risk map.** What is dangerous to touch is decided by the merge gates and
  `config/protected-paths.json`. This file answers a different question: what not to hold on to.

## 1. Why

**What Jarvis is.** A personal agent that helps with everything it can reach: work, study, daily
life, hobbies. Many separate systems connected to one brain. The physical world stays out of
reach, except through narrow interfaces with limited access (a smart home, say).

**The brain** is what Jarvis adds on top of the model: what it knows about the principal and
their affairs, its judgment rules, and its ability to get a tool it does not have. The model's raw
intelligence is not built here.

**Growth is organic.** No list of features to ship: Jarvis grows as the world and the principal
do, in depth (quality, cost per task) and in breadth (new capabilities). A factory for shipping
ideas works only on top of a good brain — built before it, it falls apart.

**Where it stands.** The code factory works and is mostly autonomous. Outside code the brain
handles only what it was prepared for. The gap is adaptation: when a task has no process, tool or
skill, building one costs the principal a lot of effort. One ready-made skill (`teach`) closed a
whole need (learning a subject without a tutor), tuned by what surrounds it, not by edits to it.
Next: Jarvis notices what it lacks, finds or builds it, and uses it in the same session.

**How we know it works:**
- **Code factory.** Per merged PR, as a trend over time, from git and transcripts: tokens spent,
  times the principal stepped in, rework (follow-up fixes and reverts within N days). Each split
  two ways: work on Jarvis itself vs all other work, so overhead is visible next to useful work.
- **Everything else.** No metric for "hobbies" as a whole. Each new capability names, when it is
  born, its own success signal and the condition that removes it.

**We don't know:**
- the spending ceiling (a ceiling is likely needed; its size is not);
- whether cloud routines are billed from subscription limits or as extra usage;
- how much personal context helps outside work, and how much it hurts at work;
- whether Jarvis should be something others take and adapt (see *Jarvis for others* in §4).

## 2. Fixed from outside

Jarvis adapts to these; it does not change them. A proposal that needs one changed is a question
for the principal.

| Fact | Source |
|---|---|
| Money: the Claude subscription only. No other spend unless it pays for itself, and always ask first | principal 2026-11-30 |
| Principal's time: at least 2 h a day under any conditions, up to 6 h on weekdays, 4 h median of active work. Everything Jarvis asks or reports spends it | principal 2026-11-30 |
| Devices: two Windows machines (desktop, laptop) and a phone through Remote Control. No always-on server: the former workshop PC is now part of a company Linux cluster, reachable only over the network | principal 2026-11-30 |
| Other people's data: not used unless that person consented | principal 2026-11-30 |
| Physical world: no direct access | principal 2026-11-28 |

**Can be changed or bought if it is worth it** (ask, with the reason it can't be done without):
- a plan or tier upgrade;
- leaving the desktop on around the clock (reboot every few days only if the OS needs it);
- cloud routines, if they draw on the subscription the way local ones do.

## 3. Axes of change

What happens and when is unknown. What matters is which part breaks first. The *Where it hits*
column is the agent's draft.

**Over time:**

| Change | Where it hits |
|---|---|
| The harness gains a capability (skills, plugins and MCP servers loading mid-session) | the adaptation loop, skills, the user-level rules |
| A better or cheaper model, another provider | only the launch layer, if replaceability (§4) holds |
| A new area of life: study, hobby, home | skills, personal context, the entry point |
| Subscription limits or prices change | routines, orchestration, the spending ceiling |
| Devices change | paths and per-device config in `jarvis-private` |

**At the same time:**

| Change | Where it hits |
|---|---|
| Several sessions at once | worktrees, memory sync conflicts in the memory store |
| Someone else takes Jarvis | anything personal or hardcoded in this repo |

## 4. Map: what we hold on to

**Classes:**
- **EXTERNAL** — set by the world (§2). Not changed; write an adapter to it.
- **DECIDED** — there is a recorded decision. Reopened only by a new fact, with a link to it.
- **EXPERIMENT** — the best tried so far. Replace it whole if the new thing is shown better by a
  measure written down before the run. No need to protect it or work around it.
- **?** — not decided. Ask the principal; don't guess.

| Area | Class | Why | What would reopen it | Source |
|---|---|---|---|---|
| The model (Claude) | DECIDED | best option today | a model better for the same cost | principal 2026-11-28 |
| The harness (Claude Code) | DECIDED | replaceable, but the switch is expensive | a harness whose gain pays for the switch | principal 2026-11-30 |
| Replaceability: any part swappable through config or an adapter; provider, model and repo literals live in operator config | DECIDED | no single provider to depend on; a swap must not cost much | — | principal 2026-11-30, `AGENTS.md` |
| GitHub as the work surface (issues, PRs, CI) | DECIDED | | | agent, confirmed 2026-11-30 |
| Memory: files in the memory store, synced through git | DECIDED | | | jarvis-private#62 |
| Skills, user-level rules, `SOUL.md`: one source, the `jarvis-private` plugin | DECIDED | | | #1923 |
| Asking the principal: only what they can judge. Internal changes need no yes. A change aimed at the principal needs no yes either: say what they should do differently, in a channel they read, then check that they did. Money, the irreversible and messages to people keep the yes | DECIDED | starting from minimal rights only loaded the principal and brought none of the benefit | a change that went wrong for lack of a yes | principal 2026-11-30 |
| Merge gates: 7 required checks, `code-gate`, `risk-tier` | EXPERIMENT | the aim is reliability (main stays working, throughput holds), not strictness | — | principal 2026-11-18 |
| The principal's approval on HIGH PRs | EXPERIMENT | the gate asks a question the principal can't answer: is this code right | — | principal 2026-11-30 |
| `/orchestrate` with `/implement` workers | EXPERIMENT | the best way to run a batch of issues today | — | agent |
| `weekly-release`, scheduled CI reader and fixer, Telegram notices | EXPERIMENT | | | agent |
| Adaptation loop: find a missing tool, connect it, use it; propose work nobody filed (Ideate) | EXPERIMENT, not built | the gap named in §1 | — | principal 2026-11-28 |
| Always-on host: cloud routines or the desktop left on | ? | the workshop PC is gone | billing of cloud routines | principal 2026-11-30 |
| `/retro`, `/decision-retro`, the decision journal | ? | | | agent |
| Personal context about the principal | ? | minimal on purpose: noise for work, useful elsewhere | | principal 2026-11-28 |
| Jarvis for others: clone it, adapt it with the agent, later take what you want by asking the agent; no sync machinery, passive support | ? | replaceability already gives most of it; personal data lives in `jarvis-private` by design | | principal 2026-11-30 |
| One entry point: start every session in one place, the session moves to the right project | ? | wanted; not yet known whether a session can relocate itself | | principal 2026-11-28 |

## 5. How to use it

- **Before a change**, find the row for its area. If there is none, it is "?": ask.
- **EXPERIMENT.** Before improving it, ask how close it is to the best this family of approaches
  can do. If it is near that ceiling, change the approach instead.
- **DECIDED.** A proposal to reopen it starts with a link to the decision and the new fact.
- **EXTERNAL.** Write an adapter. A proposal to change the fact itself is a question for the
  principal.
- **A class change** is a PR with one line in this file: was → now, and why.
- **A dead part** — an experiment that lost, a system nobody runs — is deleted, not frozen. Git
  keeps the history; this file and the docs describe only what is.
