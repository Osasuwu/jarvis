# How the files fit together

Which file does what, who reads it and when. For anyone building a setup of their own, or wondering
why a rule sits where it does. The names are Claude Code's own where it has one; the rest are this
setup's habits.

Two questions decide where a thing goes: **can a script check it, and if not, how often is it needed?** Text that is always
in context costs tokens in every session, and the model can still overlook it. A page read on demand is
free until someone opens it. A hook costs no context and cannot be overlooked, but it can only judge
what a script can judge.

## The layers

### 1. Always in context

Claude Code puts these in front of the model at the start of every session, and again after a compaction.

| File | Holds | Where it lives |
|---|---|---|
| `~/.claude/CLAUDE.md` | Nothing but `@import` lines, each on its own line. One edit in a git repo then reaches every device | your machine |
| ↳ your process rules | How work is done in every project: memory, issues, who may merge | your private repo |
| ↳ the agent's conduct | How the agent talks, what it does without asking, how it treats a decision. Example: [`config/SOUL.md`](../config/SOUL.md) | your private repo |
| ↳ who you are | Facts about you that change how the agent should work | your private repo |
| `AGENTS.md` or `CLAUDE.md` | The rules of one repository: how to build, test and merge here. By default Claude Code reads `AGENTS.md` only where there is no `CLAUDE.md` ([docs](https://code.claude.com/docs/en/memory#agents-md)) | each repo; [this one's](../AGENTS.md) |
| `MEMORY.md` | The index of what was learned on this project, one line per fact. Claude Code loads the first 200 lines or 25 KB, so it stays short | the project's memory directory |
| The `description` of every skill and subagent | When to use it. This is all the model sees until it calls one. A skill you alone may start (`disable-model-invocation: true`, as in `/orchestrate`) is left out | the top of each `SKILL.md` and `agents/*.md` |

The three files under your `~/.claude/CLAUDE.md` are not published: they are personal, and yours will
differ. The author's are called `CLAUDE.md`, `CONDUCT.md` and `principal/profile.md`. Published skills
say `CONDUCT.md` where they mean the agent's conduct, and `CLAUDE.md` § Memory where they mean the
journal format, which [`docs/setup.md` §4](setup.md#4-memory-shared-between-devices-optional) gives
in full. The skills that lean on them say what to do without them.

### 2. Read when needed

| File | Read when |
|---|---|
| `skills/<name>/SKILL.md` | You type `/<name>`, or the model decides that the description fits |
| Other pages in a skill's folder | A step of `SKILL.md` names them. [`FULL-PASS.md`](../skills/grill/FULL-PASS.md) of [`/grill`](../skills/grill/SKILL.md) is read only when you ask for the full pass, and by the critic, not by the session you talk to |
| [`reference/`](../reference/test-quality.md) | Several skills need the same page: what makes a test worth having, where a rule belongs |
| Memory topic files, `decisions.md` | A line of `MEMORY.md` points at one; before a decision, to see whether it was made already |
| `GLOSSARY.md`, `docs/` of a repo | A term is unfamiliar, or `AGENTS.md` sends you there |

### 3. A fresh context

[`agents/*.md`](../agents/critic.md) are subagents. Each starts without the conversation, which is the
point: a critic that has heard you argue for a plan tends to agree with it. [`critic`](../agents/critic.md) and
[`research-gatherer`](../agents/research-gatherer.md) also start without your rules files (`omitClaudeMd: true`).
A skill calls them, and the agent calls the critic itself before a decision that is costly to undo.

### 4. Outside the model

| What | Runs when | What it can do |
|---|---|---|
| [`hooks/hooks.json`](../hooks/hooks.json) and its scripts | Before or after a tool call, at session start, when you send a prompt, when Claude stops | Refuse the call, or tell the agent something |
| `~/.claude/settings.json` | Every tool call | Allow, ask or deny by pattern. A plugin cannot carry it, so it stays yours. A hook of your own goes here too, or into a plugin of your own |
| CI checks and branch protection | A pull request | Block the merge until the checks pass |

### 5. Your own values

Published code has no list of the author's repositories in it. Where a skill needs one, it reads a file you write:

`~/.claude/operator.json` ([example](../config/operator.example.json)) names your private repo (the one from [Start your own](#start-your-own); `setup.md` calls it the config repo) →
that repo's `config/repos.conf` ([example](../config/repos.conf.example)) lists the repositories you work on,
and its `memory/` holds the memory your devices share. Without `operator.json`, the repositories your `gh` login owns count as yours.

## One run through all of it

You, or an agent that hands out work, start `/implement #42`:

1. **Already there:** your rules, the repo's `AGENTS.md`, `MEMORY.md`, and one line saying what `/implement` is for.
2. **The skill loads:** [`skills/implement/SKILL.md`](../skills/implement/SKILL.md). A hook notes that a run is open and, until
   it closes, refuses work left in the background.
3. **It looks back:** decisions and lessons recorded about the files this issue will touch.
4. **It plans, where the repo asks for it** ([how](../skills/implement/PLAN-STAGE.md)): the [`planner`](../agents/planner.md)
   subagent writes the plan, and two critics that have not seen the conversation review it. The agreed plan is
   written into the issue with a hash, so a later edit shows. If an objection stays open, the run stops and leaves it on the issue for a person.
5. **It builds:** before the first test it opens [`reference/test-quality.md`](../reference/test-quality.md). If it
   tries `git add -A` on the way, a hook refuses.
6. **It gets reviewed** twice, under the repo's own rules (here [`REVIEW.md`](../REVIEW.md)): by a subagent with a fresh context before the
   pull request is ready, and on the pull request by the review in CI, or by a fresh one where the repo has none.
7. **It merges or waits:** where the branch is protected or the repo's rules allow it, it merges low and medium risk when the checks
   pass, unless the repo's `AGENTS.md` leaves that to a person. High risk it never merges by itself. A hook refuses
   `--admin`, and refuses an approval by the agent.
8. **It leaves something behind:** the decision and its reason, where step 3 of the next run finds them.

## Where a new rule goes

Take the first that fits. The reasoning and the cost table are in
[`reference/baseline-carriers.md`](../reference/baseline-carriers.md).

1. A script can judge the command → a hook that refuses it.
2. A script can judge the result → a test or a CI check.
3. Only judgment can tell, and it matters in every session → your user-level rules.
4. It matters in one repository → that repo's `AGENTS.md`; for one folder of it, `.claude/rules/` with `paths:`.
5. It matters in one kind of task → the skill for that task, or a page it points to.
6. It is true for now → memory.

## Start your own

1. Install the plugin, or copy the parts you want.
2. Make a private git repo for your own layer and put in it a `CLAUDE.md` with your process rules and a
   `CONDUCT.md`. [`config/SOUL.md`](../config/SOUL.md) is one to start from: keep what fits, rewrite the rest.
   With that name, the published skills find what they refer to. Paste the `## Memory` block of
   [`setup.md` §4](setup.md#4-memory-shared-between-devices-optional) into the `CLAUDE.md`, on one device too: a hook
   checks journal entries against that format.
3. Clone it on each device and let `~/.claude/CLAUDE.md` hold only the imports:

   ```
   @~/my-claude-config/CLAUDE.md
   @~/my-claude-config/CONDUCT.md
   ```

   Start a session and run `/context`: both files should be listed.
4. Write an `AGENTS.md` in each repo you work on: how to build it, how to test it, who merges.

Memory shared between devices, delivering your private repo as a plugin of its own, and scheduled runs:
[`docs/setup.md`](setup.md).
