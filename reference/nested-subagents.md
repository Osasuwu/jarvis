# Nested subagents and the cloud

Pull-only. Lives at `~/.claude/plugins/marketplaces/jarvis/reference/nested-subagents.md`.
Read it before you write a skill or agent that spawns subagents, or before you run a spawning skill
from inside a subagent.

**The fact.** In a cloud Duet session a subagent gets no `Agent` tool: neither listed nor
deferred (`ToolSearch "select:Agent"` finds nothing). The session at the top level has it. Checked
2026-12-21 in a cloud Duet thread with a `general-purpose` subagent. Locally,
in the desktop app and the CLI, the planner's nested panel has run; this file does not claim more
than that about local sessions.

So in the cloud, whatever a subagent is meant to spawn does not run. The first hit was the
planner's critic panel: on 2026-12-18 two cloud runs of `/implement` got a plan with no verdicts,
and each plan waited for a person's check.

**The rule.** A skill that spawns subagents runs in a session: a Duet thread, an `/orchestrate`
worker, a CLI or desktop session. It is never dispatched into a subagent, and it never declares
`context: fork`, which runs the skill as a subagent (the built-in `/code-review` ran that way on
2026-12-21; `/diagnose` forks and spawns nothing). An agent that holds the
`Agent` tool checks its tool list first and says what it could not spawn, rather than doing the
spawned agents' work itself or returning as if they had run.

In the plugin's source repo, `tests/test_nested_subagents.py` walks its `agents/` and `skills/`: every agent whose
`tools` list `Agent`, or that has no `tools` (it then inherits every tool), and every skill whose
files mention subagents, needs a row here, and
no such skill may fork. Add the row in the same PR as the spawn. The table is that repo's, so it also
names skills that a published copy of the plugin does not have.

## Agents that hold the Agent tool

| Name | Spawns | Nested when | Cloud |
|---|---|---|---|
| `jarvis:planner` | `jarvis:critic-goal-fit`, `jarvis:critic-state-fit`, `jarvis:critic-tiebreak` | always: `/implement` step 2a spawns it | No panel. It returns `panel: not_run: no Agent tool`, and step 2a's caller runs the panel |

The other agents (`critic-*`, `research-gatherer`) hold no `Agent` tool and
spawn nothing: they are leaves wherever they run.

## Skills that dispatch subagents

A row may name a skill your copy of the plugin does not have. Each of these spawns from the
session that runs the skill. At a cloud session's top level that
works; dispatched into a subagent, the spawn does not happen there.

| Name | Spawns | Nested when | Cloud |
|---|---|---|---|
| `/implement` | the planner (step 2a), the local-pass reviewer (step 5), breakers (step 5), the step 6 reviewer, which runs `/code-review` | step 2a's planner always; the rest only when `/implement` itself runs in a subagent | Top level: works, with the caller-run panel. `/code-review` called from the step 6 subagent ran as a forked run on 2026-12-21 and returned findings at `high`, naming only Bash as used, so it likely started no reviewers of its own; whether it can at `max` is not checked. Run inside a subagent: every one of these spawns fails, so step 1 ends the run `blocked — no Agent tool` before the claim |
| `/orchestrate` | worker sessions through `start_session`, not subagents | never: each worker is a session of its own | Not available: it needs the desktop app's session tools |
| `/research` | `jarvis:research-gatherer` per sub-question, one auditor | only when `/research` runs in a subagent | Top level: works. In a subagent: no gatherers, and with no auditor the report is not saved (its own rule) |
| `/grill` | `jarvis:critic` | only when `/grill` runs in a subagent | Top level: works. In a subagent: no critic, so the grill locks nothing and hands its questions back |
| `/retro` | one `general-purpose` reader per project, workaround classifiers | only when `/retro` runs in a subagent | Top level: works. `/weekly-retro` runs it in its own session, not in a subagent |
| `/decision-retro` | one process judge per entry | only when it runs in a subagent | Top level: works |
| `/archived-tails` | `general-purpose` readers | only when it runs in a subagent | Top level: works |
| `/experiment` | a fresh-context judge | only when it runs in a subagent | Top level: works |
| `/briefing` | one outside reader | only when it runs in a subagent | Top level: works |
| `/improve-codebase-architecture` | an `Explore` walk, three or more interface designers | only when it runs in a subagent | Top level: works |
| `/weekly-retro` | its members' subagents, judge launches; the probe is a `claude -p` process, not a subagent | only when it runs in a subagent | Top level: works; members run in the same session |
| `/transcript-search` | nothing: it reads subagent transcripts | never | Not affected |
| `/writing-for-agents` | nothing: it mentions subagents in its guidance | never | Not affected |
