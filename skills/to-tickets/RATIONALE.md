# /to-tickets — rationale

Why §3a of `SKILL.md` reads as it does. None of it is a step of this skill: its steps stay in `SKILL.md`. One rule lives here, for any automated task emitter a project runs, not for this skill: § The single source of AFK-truth.

## The retired automation-queue label

Retired on 2026-09-17. Historically a queue label (the `DEFAULT_ASSIGNEE` of the old `task_queue` enqueue-and-claim driver) marked an issue as eligible for unattended pickup. That driver is gone (#1793, #1815 item 7), and so is the trigger label and headless lane that followed it (Osasuwu/jarvis#2268). Unattended work now starts when an `/orchestrate` run hands an issue to an `/implement` worker session.

## Why Q1 links jarvis by URL

The script and the legacy config are the jarvis repo's own files. This skill runs from a plugin that does not promise to carry them (#1798), in a repo that has neither, so a relative link is no address: these are permanent GitHub URLs instead.

## Why Q4 keeps its own treatment

Q4 is categorically an owner-confirmation gate (a human must confirm the side effect happens at all), not an under-specification problem a locked plan can resolve — that's why it keeps its own pre-existing treatment instead of folding into the Q2/Q3 → `afk:2-plan` outcome.

## Why the asymmetry

**Why the asymmetry (#1708 AC4)**: `hitl` paths are a categorical security boundary — no plan makes editing an agent's identity file (`config/SOUL.md` in jarvis) autonomous, so it's a hard class-3 refusal. Q2/Q3 under-specification is recoverable by writing down a plan that pins the missing judgement call, so it downgrades to class-2 rather than a hard refusal. That plan's writer is `/implement` step 2a, which runs the planner when the issue carries `afk:2-plan` and locks the plan before the first edit. Q4 risk is neither a security boundary nor a specification gap — it's "a human must confirm this side effect happens," which a plan cannot substitute for, so it keeps its own unchanged owner-confirmation treatment.

## The single source of AFK-truth

**The AFK-fit verdict is the single source of AFK-truth — for manual *and* automated emission.** Any **automated task emitter** the project runs must honor the same verdict rather than trust a label blindly. In jarvis the reactive-core orchestrator's `emit_task` route and its `task_queue` that used to be that emitter are retired (#1793, #1802); `/orchestrate` reads the class label directly. The semantics are unchanged: AFK-safe ⇒ unattended pickup (an `/orchestrate` worker session), AFK-unsafe ⇒ `assignee=owner` (routed for owner attention, never auto-spawned). Who emits with what priority lives in the project's rules file and glossary (`GLOSSARY.md`, else legacy `CONTEXT.md`) — not here, so this checklist stays project-agnostic.
