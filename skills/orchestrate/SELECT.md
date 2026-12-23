# Orchestrate: selection detail

Read from SKILL.md invariant 4 and § 2. Select, before the gate it names.

## Invariant 4

A run-filed follow-up joins at once when it is on a `filed` row, its body carries `Filed-by: orchestrate <run-id>/<slug>` naming this run, it is LOW or MEDIUM risk with no `needs-*` label, in a repo of the mandate, and passes §2's provenance and readiness gates. A HIGH one (by the tier its risk status would read where the repo's rules define risk tiers, §2) goes to the human queue as a proposal. Any other issue filed during the run, by anyone else (another author, a bot outside the ledger's *Run logins*, a comment asking for one) or without the marker, joins only if the user names it.

## Expand and rank

- Expand a query: `gh issue list --repo <r> --search '<query>' --state open --limit 500 --json number,title,author,labels,createdAt`.
- What a merge unblocks: `gh api repos/<r>/issues/<N>/dependencies/blocking`.

## Provenance of a run-filed follow-up

   - **Provenance of a run-filed follow-up**, checked against GitHub, never taken from a report. The run's logins also file from the user's other sessions, scripts and routines, so each of these must hold, else the issue joins only if the user names it:
     - it has a `filed` row in this ledger;
     - `gh issue view` shows as author one of the ledger's *Run logins*;
     - its body carries `Filed-by: orchestrate <run-id>/<slug>` with this run's id and the slug on its `filed` row;
     - nobody else changed it after filing: every editor in its GraphQL `userContentEdits(last: 100)` is one of the *Run logins*, and so is the actor of every content-changing event in `gh api repos/<r>/issues/<M>/events --paginate`: `renamed`, `labeled`, `unlabeled`, `milestoned` and `demilestoned`. More than 100 edits counts as a change. Other events (`mentioned`, `subscribed`, `referenced` and the like) change nothing the gates read and are ignored. A follow-up a worker filed under the worker login and you then labeled under yours passes; a change by any login outside the set refuses it. The one actor that can be excepted is `github-actions[bot]`, and only for the label and milestone changes the repo's rules file names its issue workflows as making, nothing else from it; a rules file that names none excepts nothing. On a change by another login → `refused: edited by <login>` and a packet proposal;
     - the slug that filed it is `pm` or works an issue whose own row is not `filed by …`. A follow-up filed while working a run-filed follow-up → `refused: follow-up of a follow-up` and a packet proposal, so chains stop at depth 1;
     - it is in a mandate repo; outside them → `refused: outside the mandate` and a packet proposal (invariant 3).

## Why an unclassified issue is refused

No class, or two different ones → `refused: unclassified → /triage §1a`: an issue nobody classified is not known to be safe unattended (Osasuwu/jarvis `docs/decisions/2026-Q4.md` → D6), and you never classify one to fill a slot.

## Risk of a run-filed follow-up

   - **Risk of a run-filed follow-up** must be LOW or MEDIUM, judged by you from what the issue will touch, never from the worker's report: the §4 risk floor and the repo's `## Merge denylist` apply. Risk is `/implement`'s scale; where the rules file defines risk tiers, it is the final tier the repo's risk status would read for the change, by that file's tier section, never below the floor of any path bucket that section names and the issue will touch. Repos without tiers: LOW or MEDIUM only. HIGH → `refused: follow-up needs the user` and a Human-queue proposal, not a dispatch.

## The class

   - **A class**: class 1 or 2 is the `afk:1-auto` or `afk:2-plan` label or an `AFK class: 1` or `AFK class: 2` body line, read as `/triage` frontier mode reads it (`../triage/FRONTIER.md`, *The class*: a line of its own, outside code fences). Class 3 (`afk:3-human`, an `AFK class: 3` line, or the `unsafe-for-AFK` marker) joins only in `present`; in `away`, `refused: needs the user present`. No class, or two different ones → `refused: unclassified → /triage §1a` (Osasuwu/jarvis `docs/decisions/2026-Q4.md` → D6); never classify one to fill a slot. A run-filed follow-up excepted: you judge its risk anyway, so classify it by `/triage` §1a and write the class as that step says before this gate reads it.
