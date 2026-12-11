# CONTEXT.md — Jarvis domain model

**Purpose:** the "what is" of this repo, separate from the "what to do" (`AGENTS.md`), "who Jarvis is" (`config/SOUL.md`) and "what we hold on to" (`docs/VISION.md`). Glossary, invariants pointer, architectural shape. Only what is true now: history lives in git, `docs/decisions/` and `docs/research/`.

**Read order at session start:** `AGENTS.md` (rules) → `config/SOUL.md` (identity) → `CONTEXT.md` (domain). Any ADRs in `docs/adr/` override conflicting glossary entries.

---

**Section index** — read the one section you need, not the whole file (find it with `grep -n '^## ' CONTEXT.md`). One line per `##` section:

- **Glossary** — read when a repo-specific term, flag, skill or mechanism name is unfamiliar; its `### Index` lists every term.
- **Invariants** — read when you need the pointer to where the always-loaded invariants live (they are in `AGENTS.md`).
- **Architectural shape** — read when you need to know what lives where in the repo, devices and paths, or the key flows.
- **How to grow this file** — read when you are about to add or trim an entry here.

**Research reports live in this repo's `docs/research/` and nowhere else.** `/research` and `/grill` sessions started from any other repo or directory must look here, not in their own tree.

---

## Glossary

Terms used across the codebase. Definitions are domain-meaningful, not implementation-detail. If a term doesn't carry weight beyond "the obvious" — don't add it.

### Index

- **Milestone** — GitHub grouping of ≥2 capability-coherent slices; closed when the capability ships.
- **Slice** — One vertical PR; a one-off ships without a milestone.
- **Skill** — Reusable agent capability, single source in the `jarvis-private` plugin.
- **Subagent** — Isolated agent dispatched via the Agent tool from a parent session.
- **Special-class repo** — Foreign-owner repo the principal authorized Jarvis to manage as its own work surface.
- **Backlog vs ready** — `status:*` labels are the source of truth; the board is not.
- **Merge-gate failure axis** — fail-CLOSED (false-failing, visible) vs fail-OPEN (false-passing, invisible).
- **Code-gate** — The code-review verdict check: deterministic Layer A plus an LLM reviewer, Layer B.
- **Layer A / Layer B** — The two halves of the code-gate; a class belongs to exactly one.
- **Tier rule (per project)** — What decides whether Layer B fires; an in-repo file per project.
- **Review evidence** — The SHA-bound artifact `code-gate` is decided from.
- **Risk tier** — Required `risk-tier` check: LOW..CRITICAL per PR; HIGH+ by a non-admin waits for an admin's approval.
- **Exact-prefix allowlist** — Permission rules match a literal command prefix; compound commands are denied.
- **AFK class** — `afk:1-auto` / `afk:2-plan` / `afk:3-human`: how far an issue can go without a human.
- **AFK-fit checklist** — Four-question gate at slice creation that picks the AFK class.
- **Plan review** — `/implement`'s planner + critic panel for an `afk:2-plan` / `afk:3-human` issue.
- **needs-human** — Label that routes an issue to the human.
- **Acceptance criteria (AC)** — Buffer between scope and tests; must be literally verifiable.
- **Vertical slice / tracer bullet** — Task crossing the whole stack to a verifiable end-state.
- **Smart zone** — Context-window region of high reasoning quality (~first 100K tokens).
- **Plan / Execute / Clear** — Long-session rhythm: write plan, execute, dump state, fresh window.
- **Deep module** — Small interface over a large hidden implementation.
- **Deletion test** — Delete the module in your head and see where complexity reappears.
- **Implicit assumption** — Domain rule obvious to the human but unwritten; source of scope shrinkage.
- **Sycophancy** — Model tendency to agree regardless of correctness.
- **Personalization-sycophancy paradox** — Heavy user-modeling increases agreement bias.
- **Cross-context review** — A scrubbed-context subagent critiques a proposal cold.
- **Research-pass gate** — A research artifact must exist before certain skills publish.
- **TDD-mode** — `/implement` mode: one acceptance criterion at a time, red→green.
- **Testable interface** — Designed so behaviour is verifiable without reaching into the implementation.
- **Trust ramp** — `/weekly-release` publishes directly once a repo's last 3 releases were published.
- **Fact-anchoring linter** — Every release-note line cites a PR/issue from the window.
- **Draft-aware anchor** — The release window starts at the last release or a pending draft's anchor.
- **Retraction marker** — `Reverts #N` in a PR body or commit message.
- **Type 1 trigger** — Event/cron-driven skill invocation in a fresh session.
- **Type 2 trigger** — Intent-shaped prompt matched to a skill description.
- **Type 3 trigger** — Mid-task self-trigger by the model; not designed for (ADR-0001).
- **Protocol layers** — Prompt rules → hooks → skill gates, each a backstop for the one above (ADR-0002).
- **Push/pull split** — Always-loaded surfaces cost every session; pull-only bodies are read on demand.
- **Carrier tiers** — Must-hold rules ride `AGENTS.md`; advisory file-scoped rules ride `.claude/rules/`.
- **Post-compaction replay is not ours to tune** — The harness re-injects skill bodies after compaction.
- **Devices** — Two Windows machines and a phone via Remote Control; nothing device-pinned.
- **JARVIS_HOME** — Env var holding the absolute repo root.
- **~/.claude/** — User-level config: stub `CLAUDE.md` importing from the `jarvis-private` plugin.
- **jarvis-oss** — Public knowledge base of dev-cycle failure classes; not a mirror of `jarvis`.
- **Evidence location** — `docs/incidents/`: one dated file per incident, the copy of record.

### Work units

- **Milestone** — GitHub milestone grouping ≥2 capability-coherent slices that share a goal or depend on each other. Its description carries the PRD. Closes when the capability ships, not on a date; 0 open issues + state=open is a bug. "Epic" is not used.
- **Slice** — one PR, vertical. A single independent slice with no dependencies ships without a milestone.
- **Skill** — an atomic, reusable agent capability, `skills/<name>/SKILL.md` in the `jarvis-private` repo, which also carries the skills' tests and CI. Loaded as a plugin skill (`/<plugin>:<name>`, bare `/<name>` too). This repo carries no skill copy.
- **Subagent** — an agent dispatched via the `Agent` tool from a parent session. Runs in isolation (own context, own worktree if requested) and reports back. Not the same as a skill.
- **Special-class repo** — a foreign-owner repo (e.g. `SergazyNarynov/redrobot`) the principal has authorized Jarvis to manage as its own, declared by the `class=special` token in `config/repos.conf`. The scope is the work surface (issue/PR comments, labels, claims under the repo's own rules); repo settings and protection stay with its owner.
- **Backlog vs ready** — workflow state lives in `status:*` labels; automation (triage, `/implement`) reads labels, never the ProjectV2 board, which nothing keeps in sync. `ready` = carries `status:ready`; `in-progress` = `status:in-progress`; `backlog` = open with neither.

### Merge gates

- **Merge-gate failure axis** — a required gate fails in two opposite directions. **Fail-CLOSED / false-failing**: it blocks a PR it should pass; visible and noisy. **Fail-OPEN / false-passing**: it greens a PR it should block; invisible, because nothing fails. A gate's default when its input is absent fixes its direction, so for a security or quality gate, absence of a verdict must never read as a pass: require a fresh positive signal and block without it. Canonical instance: #1109.
- **Code-gate** — the code-review verdict check on every PR, two layers with no overlap. **Layer A**, deterministic: `ruff` plus the diff-shape verifier, exit code only. **Layer B**, the LLM reviewer: the diff plus history read under an allowlist (`git blame`/`log`/`show`/`grep`), findings closed to eight classes (regression of a fixed bug, exception-handling semantics, intent-vs-logic mismatch, contract break for callers outside the diff, concurrency, AC-conformance, design erosion, in-diff performance), one blocking bit, no severity ladder. Since #2297 the reviewer answers with a claims check (a verdict, its claims checked against the code, its conflicts with `docs/decisions/`) and the base-branch script derives the blocking bit from it (`REVIEW.md` § What blocks). The target is `findings == []`. Governing split: what a script can check, a script checks; only what a human reviewer would be assigned goes to an agent. The review runs as the shared action `.github/actions/code-review/` (`docs/reference/pinned-actions.md`).
- **Layer A / Layer B** — the two halves of the code-gate; the boundary between them *is* the anti-overlap rule. A class checkable deterministically may not also go to Layer B.
- **Tier rule (per project)** — what decides whether Layer B fires. Jarvis fixes the contract only: input (PR diff + labels), run point (the review CI job) and the undeterminable default (fire, fail-closed). The tier list is an in-repo file each project writes.
- **Review evidence** — `code-gate` is green only when (a) a successful, provenance-checked `code-review.yml` run bound to the head SHA carries a valid non-blocking `review-evidence.json` artifact and no bound run left a blocking or unreadable one (a clean run for the SHA supersedes other reds; blocking clears only with a new commit), or (b) every changed file is cosmetic under the allow-list read from main and a bound run carries the review job's own SHA-stamped `reason: cosmetic` marker. Unread paths: green `evidence-partial`; none read: red (#2300). Everything else is red, including drafts, Dependabot/fork PRs without a maintainer dispatch, expired artifacts and PRs touching the gate machinery (those go through the review-blind admin-merge). The LLM writes its reply only; a deterministic base-branch step validates it, derives the blocking bit and the findings from it (`blocking ⇔ findings non-empty`), stamps `sha`/`base_ref` and uploads. The verdict runs as a separate base-pinned `pull_request_target` workflow, and the check run is posted by the CI GitHub App branch protection binds the context to. Detail: `docs/reference/github-repo-setup.md`.
- **Risk tier** — LOW/MEDIUM/HIGH/CRITICAL from the diff, the classifier and the `guarded` path bucket read from the base commit (the only bucket that floors at HIGH, #2200); the PR's `Risk:` line and the CI reviewer can raise it, never lower it. A HIGH+ PR whose author lacks the releasing role (admin; not a `Bot` account, not the configured bot login) stays red until a holder of that role leaves an APPROVED review at the head SHA. Grammar and rules: `.github/scripts/risk_tier.md`.
- **Exact-prefix allowlist** — the permission model matches tool calls on a literal command prefix (`Bash(git show:*)`), so it cannot match a compound command: redirection, pipes into new commands and `;`/`&&` chaining are denied even when each half is allowed, and no safe prefix admits them. Not fixable by widening the allowlist. Corollary: a control that depends on an agent choosing to follow a prose instruction is not a control; the fix is structural.

### Issue readiness

- **AFK class** — how far an issue can go without a human, one label: `afk:1-auto` (an agent can take it end to end), `afk:2-plan` (shared-surface or high-churn: an agent may edit only after a reviewed `## Plan`), `afk:3-human` (human in the loop throughout). Orthogonal to `status:*`. Written by `/to-tickets` and `/triage`; read by `/orchestrate` and `/triage`'s frontier. An issue can be `status:ready` and still not AFK-ready (no AC, unclassified, or `afk:3-human`).
- **AFK-fit checklist** — the four questions `/to-tickets` applies to each slice at creation to pick its AFK class: (1) do the declared files intersect the protected zones in `config/protected-paths.json` (a `hitl` match ⇒ `afk:3-human`, `guarded` ⇒ `afk:2-plan`); (2) does the slice need session-loaded memory beyond what the AC carry; (3) is there a mid-execution judgment call with no programmatic acceptance test; (4) cross-cutting, multi-repo or external-state side effects. Helper: `scripts/to_tickets_afk_fit.py`; rubric: `/to-tickets` §3a.
- **Plan review** — `/implement`'s step for an `afk:2-plan` / `afk:3-human` issue: the jarvis plugin's `jarvis:planner` agent writes a checkable `## Plan`, the critic panel (goal-fit, state-fit, a tiebreak on disagreement) reviews it, and the plan locks before any edit. Agents: jarvis-private `agents/` (the jarvis plugin), which runs a vendored copy of this repo's `agents/` and config; config: `config/plan_review.yaml`; code: `agents/`. The classifier in `agents/` is also what `risk-tier` runs.
- **needs-human** — label that routes an issue to the human, never an assignee. `/triage`'s frontier lists it as its own bucket; `/orchestrate` does not pick it up.

### Workflow vocabulary

- **Acceptance criteria (AC)** — buffer between scope and tests. Must be **literally verifiable**: not "handles edge cases" but "given input X, output Y; given empty input, raises ValueError E". Source of test cases.
- **Vertical slice / tracer bullet** — task that crosses the entire stack to a verifiable end-state. Default decomposition unit of `/to-tickets`.
- **Smart zone** — context-window region where reasoning quality is high (~first 100K tokens). Past it is the "dumb zone"; that triggers Plan / Execute / Clear.
- **Plan / Execute / Clear** — long-session rhythm: write a plan, execute against it, dump state, start a fresh window for the next phase.
- **Deep module** — small interface, large hidden implementation. Caller knows the minimum, gets the maximum. Anti-pattern: shallow modules whose interface is as complex as their implementation.
- **Deletion test** — diagnostic for module depth: imagine deleting it. If complexity vanishes, it was a pass-through. If complexity reappears across N callers, it earned its keep.
- **Implicit assumption** — domain rule that's "obvious" to the human but not written down. Source of scope shrinkage. Surfaced via `/grill`, fixed by adding it here or to the AC.
- **Sycophancy** — the model's tendency to agree with the user's proposal regardless of correctness, ~63.7% under user-opinion exposure ([arxiv 2508.02087](https://arxiv.org/html/2508.02087v1)). A correctness issue, not a tone issue: it drives scope shrinkage and missed alternatives.
- **Personalization-sycophancy paradox** — heavy user-modeling (SOUL.md, memory, calibration to the principal) *increases* agreement bias ([MIT 2026](https://news.mit.edu/2026/personalization-features-can-make-llms-more-agreeable-0218), [ICLR 2026](https://openreview.net/pdf?id=igbRHKEiAs)). The identity layer is deliberately suspended on consequential decisions.
- **Cross-context review** — anti-sycophancy mechanism: at critical forks, a subagent with scrubbed context (no SOUL, memory or CONTEXT) critiques the proposal cold. Self-critique is grading your own exam.
- **Research-pass gate** — a check that a `/research` artifact exists for the topic before `/grill` locks a high-stakes decision, `/to-spec` publishes, or `/improve-codebase-architecture` files child issues (there unconditional). Implemented by the `/research` skill's `check_artifact.py --gate`. Override: an explicit principal waiver.
- **TDD-mode** — `/implement` mode that runs red→green one acceptance criterion at a time; refactor is a separate pass over the whole green suite. Engaged when the grill trigger checkbox fires.
- **Testable interface** — behaviour verifiable without reaching into the implementation: (1) take dependencies as parameters; (2) return results instead of hidden side effects; (3) keep the surface small.

### Weekly release

- **Trust ramp** — the first releases per repo stop as drafts for the operator; once the 3 most recent releases are all published, `trust_ramp_state()` returns `"auto"` and the skill publishes directly. Read live from the GitHub releases API, no local state. Notification for both outcomes goes through `scripts/notify_telegram.py`.
- **Fact-anchoring linter** — `lint_release_notes`: every release-note line must cite ≥1 PR/issue number from the collected window or be rejected. Checks provenance, not phrasing.
- **Draft-aware anchor** — `compute_window()`: the window starts at the last published release or a pending draft's original anchor, capped at 30 days with the truncation disclosed. Re-running against a pending draft updates it in place.
- **Retraction marker** — `Reverts #N` in a PR body or commit message (`_REVERTS_RE` in `scripts/weekly_release_gather.py`), so the notes' "Отозвано" section can name the original and the revert. Required whenever a fix reverts already-released behaviour.

### Skill trigger model (ADR-0001)

- **Type 1 trigger** — event- or cron-driven skill invocation (hook, scheduled task, webhook). The skill fires in a fresh session without the model deciding.
- **Type 2 trigger** — a user or orchestrator supplies an intent-shaped prompt; the model matches the skill description and invokes it. Examples: `/grill`, `/implement`, `/diagnose`.
- **Type 3 trigger** — mid-task self-trigger by the model. **Not designed for**: it eats smart-zone budget and fires unreliably. Let the task finish; the orchestrator triggers the next skill in a fresh session.

### Context delivery

- **Protocol layers** — durable behaviour rules live in three tiers, each a backstop for the one above: **Tier 1**, prompt rules in the user-level `CLAUDE.md`, loaded every session; **Tier 2**, `PreToolUse`/`PostToolUse` hooks for binary checks a prompt rule might be skipped on; **Tier 3**, gates inside one skill. A rule moves from Tier 1 to Tier 2 when soft enforcement measurably fails. Rationale: [`docs/adr/0002-shared-protocol-in-global-claude-md.md`](docs/adr/0002-shared-protocol-in-global-claude-md.md).
- **Push/pull split** — a surface is *pushed* (always loaded, so it costs every session) or *pulled* (read on demand). `AGENTS.md` is pushed, capped at 100 lines by `tests/ci/test_context_extraction_guard.py`; this file is pulled, with a byte ceiling in `tests/ci/fixtures/context_md_ceiling.json`. Always-loaded content is re-paid after every compaction, not freed.
- **Carrier tiers** — Tier A (must hold every time) rides the root `AGENTS.md`, read natively by Claude Code; Tier B (advisory, file-scoped) would ride `.claude/rules/*.md` with `paths:` globs, which fire when a matching file is read, resolve from the project root and are not re-injected after compaction. This repo has no `.claude/rules/` today. Carrier order: the `jarvis-private` plugin's `reference/baseline-carriers.md`.
- **Post-compaction replay is not ours to tune** — the harness re-injects invoked skill bodies and the recent tool-result tail after a compaction; no jarvis hook can filter it. Detail: [MCP & environment](docs/reference/mcp-and-environment.md).

### Devices & paths

- **Devices** — two Windows machines (desktop, laptop) with different usernames and paths, and a phone through Remote Control. Anything device-pinned is a bug. There is no always-on host (`docs/VISION.md` §4).
- **JARVIS_HOME** — env var holding the absolute repo root; scripts use it instead of a hardcoded `C:\Users\...` path.
- **`~/.claude/`** — user-level Claude Code config: a stub `CLAUDE.md` of bare `@import` lines pointing into the `jarvis-private` plugin's marketplace checkout, which Claude Code keeps up to date. User-level skills, `CLAUDE.md`, `SOUL.md` and `reference/` live only there; edit them in a clone of `jarvis-private` and push. Setup: [`docs/setup.md`](docs/setup.md).

### jarvis-oss

- **jarvis-oss** — public repo: a knowledge base of dev-cycle failure classes (one doc per class, plus an incidents table), for anyone building their own agent setup. Not a mirror or distribution of `jarvis`. Coverage map: `docs/reference/failure-class-coverage.md`.
- **Evidence location** — [`docs/incidents/`](docs/incidents/) in this repo: one dated file per incident (what happened, what it cost, what rule came out of it), the copy of record that failure-class evidence points to.

---

## Invariants (must always hold — add per `/grill`)

Live in [`AGENTS.md`](AGENTS.md) (root, ≤100 lines), read natively by Claude Code every session. Add new invariants there, not here. The admission test for `AGENTS.md` is a stated violation cost — what concretely goes wrong at the *next* tool call if the rule is absent; a rule that fires only inside one kind of task goes to a pull-only `docs/reference/*.md` file instead.

---

## Architectural shape

What lives where. Higher-level than a directory listing — describes intent.

```
jarvis/
├── AGENTS.md            ← rules (process, conventions); read natively
├── CONTEXT.md           ← this file (domain, glossary)
├── REVIEW.md            ← the rules the CI code reviewer judges by
├── config/
│   ├── SOUL.md          ← identity of the Jarvis the principal talks to
│   ├── repos.conf       ← tracked repos and their classes
│   ├── protected-paths.json  ← per-repo protected zones (AFK class, risk tier)
│   ├── plan_review.yaml ← plan-review and classifier config
│   └── scheduled-ci.conf
├── .claude/             ← project-scoped: secret and protected-file hooks
├── .github/
│   ├── actions/         ← shared actions run at a pinned commit (risk-tier, code-review)
│   ├── scripts/         ← the gate scripts the workflows run
│   └── workflows/
├── agents/              ← plan review and the change classifier
├── scripts/             ← weekly release, scheduled CI reader/fixer, maintenance checks
├── tests/
└── docs/
    ├── VISION.md        ← the frame: what is fixed, decided, experimental or open
    ├── reference/       ← pull-only detail for AGENTS.md and the gates
    ├── decisions/       ← dated decision journal
    ├── research/        ← dated research reports
    ├── incidents/       ← one file per incident
    ├── security/        ← threat model and agent boundaries
    └── adr/             ← Architecture Decision Records
```

### Key flows

- **Session start:** Claude Code reads the root `AGENTS.md` natively and the project's memory index (`MEMORY.md` in the memory store, synced through git by the `jarvis-private` plugin's hook). No jarvis-owned push step.
- **Skill change:** edit `skills/<name>/SKILL.md` in a `jarvis-private` clone → run its tests → commit + push → the plugin's auto-update brings the commit to every device, so the tested copy is the loaded copy.
- **A PR:** `code-review.yml` runs the review action at the pinned commit and uploads evidence → `code-gate-verdict.yml` posts `code-gate` → `pr-body-check.yml` posts `require-linked-issue` and `risk-tier` → merge when all required checks are green.

---

## How to grow this file

1. **Don't write anything you can't ground in a real session.** Theorising glossary entries upfront produces a stale document.
2. **Inline updates from `/grill`.** When a session surfaces an implicit assumption, add it here in the same session, not "later".
3. **No state, no history.** This file is for what's *true now*. Sprint numbers, % done and dates belong in GitHub; how a term got here belongs in git and `docs/decisions/`.
4. **Delete what died.** When a mechanism is retired, its entry goes in the same PR — not a "historical" note.
5. **ADRs override.** A specific ADR in `docs/adr/` always beats the generic glossary entry for that area.
