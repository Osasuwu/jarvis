# PM run `<run-id>` — ledger

The run's single source of state: every event goes in, in the turn it happens, stamped with UTC (`date -u +%FT%TZ`). After a compaction, read this file first: Mandate, then HANDOFF, then the dispatch rows.

## Mandate (verbatim from the user, then the defaults applied)

> <the user's words>

| Field | Value |
|---|---|
| Kickoff | <UTC> |
| Repos | <owner/repo, …> |
| Selection | <named issues and/or queries, verbatim> |
| Author filter | <user's login(s)> |
| Run logins | <run-logins> (SKILL.md §1.2: yours, plus the workers' bot login when they act as one) |
| Mode | <away or present> (SKILL.md § Modes) |
| Back at | <time, or none> |
| Freezes | <issues, milestones, gates, files — or none> |
| Pre-authorized | <verbatim, e.g. "close the v0.9.0 leftovers as not planned", "edit .claude/settings.json for #N" — or none> |
| Budget gate | weekly <80>% / 5-hour <85>% |
| Human-queue cap | <8> |
| Concurrency | <6> |

## Pins

| What | Value | At |
|---|---|---|
| Plugin marketplace SHA | <sha> | <UTC> |
| Session root | <path on branch, or none> | <UTC> |
| Dispatch-ledger issue | <owner/repo#N, or none> | <UTC> |

## Repo policy

| Repo | Default | Protected / strict | Auto-merge | Required checks | Review bot / denylist | Merger | Outbound? | Place | Runners | Default-branch CI |
|---|---|---|---|---|---|---|---|---|---|---|
| <owner/repo> | main | yes / yes | yes | <list> | yes / n/a | agent (LOW/MEDIUM) | no | here | hosted | green |

Outbound per SKILL.md §1.4 from the config repo's `config/repos.conf`: own repo (not shared) or `class=special` → no; anything else, or the file unreadable → yes. No config repo named → own repo (not shared) → no, any other → yes.

## Dispatch

| Issue | Slug | Source | Prior work | Session id | Model | Worktree | Branch | PR | State | Verified at |
|---|---|---|---|---|---|---|---|---|---|---|

Source: `named`, `query: <query>` or `filed by <slug>` (a run-filed follow-up, SKILL.md invariant 4). Prior work: the pre-dispatch search's result (SKILL.md §3.1), `none` or the hits. States: `queued`, `refused: <reason>`, `dispatched`, `reported`, `verified`, `merging`, `merged`, `archived` (its worker session, by the archive sweep), `closed` (a person closed the PR unmerged), `held: <why>`, `parked: <why>`, `failed: <why>`, `filed` (a follow-up this run's sessions opened; §2 moves it to `queued` when invariant 4's conditions hold, or to `refused: <reason>` with a proposal in the Human queue when one fails).

## Events

- <UTC> — <what happened, one line>

## Decisions taken while unattended

- <UTC> — <issue/PR> — <choice> · rejected: <alt> (<reason>) · reversible

## Human queue

Ordered by cost of delay: blocks the most work first. Each item is a yes/no.

1. **<decision as yes/no>** — <owed-to-user class> · rec: <yes|no, one clause why> · `<paste-ready command or link>` · unblocks: <what>

## HANDOFF

Rewrite this block whenever a slot is refilled and at the end of the run:

- **In flight:** <rows, with the next action for each>
- **Next step:** <§ of the skill and what to do>
- **Merged this run:** <PR links>
- **Mode:** <away or present, as of the latest `mode:` event>
- **Waker:** <task id — watched PRs>
- **Archive later:** <session ids, or none>
- **Waiting on the user:** see Human queue
