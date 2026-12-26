# Jarvis

One developer's working setup for [Claude Code](https://claude.ai/code): skills, hooks, subagents,
and the files that tie them together. It is in use every day, on real repositories.

Take it whole as a plugin, take a few skills, or read it as a reference for your own setup. Why
coding agents fail and what helps is written up separately, in
[ai-dev-kit](https://github.com/Osasuwu/ai-dev-kit); this repo holds the tools.

## What to try first

You do not need all of it. Four places to start:

| Try | When | What it does |
|---|---|---|
| [`/grill`](skills/grill/SKILL.md) | Before a decision that is expensive to undo | Asks you up to four questions a round, then has a critic that never saw the conversation attack the answer. The critic comes with the plugin |
| [`/diagnose`](skills/diagnose/SKILL.md) | A bug you cannot explain | Refuses to guess: first one command that shows the failure, then hypotheses, then the fix. It runs apart from your conversation, so describe the bug in the same line |
| [`/briefing`](skills/briefing/SKILL.md) | Someone who was not there has to act on your work | Writes the text and gives it to a reader with no context before you send it |
| [The guard hooks](#the-hooks) | Always; they come with the plugin | The agent cannot push to `main`, stage everything with `git add -A`, or merge with `--admin` over a check that failed |

If you only read one page, read [what makes a test worth having](reference/test-quality.md).

## Install

You need Claude Code with a paid Claude plan or API billing. The hooks and scripts also need
Python 3.11+ on `PATH`, callable as `python`, and on Windows
[Git for Windows](https://git-scm.com/downloads/win), because the hooks are
shell commands: without it they fail, and Claude Code blocks what they guard. Everything about issues and pull requests needs the
[GitHub CLI](https://cli.github.com), signed in.

### As a Claude Code plugin: everything

In Claude Code:

```
/plugin marketplace add Osasuwu/jarvis
/plugin install jarvis@jarvis
```

Start a new session. The skills are there as `/grill`, `/diagnose` and so on (`/jarvis:grill` if you
already have a `/grill` of your own), the subagents are
installed with them, and **the hooks are on**: they apply to every project you open, and
[some of them refuse commands](#the-hooks). In a repo where the agent should push straight to `main`,
turn the plugin off with `"enabledPlugins": { "jarvis@jarvis": false }` in its `.claude/settings.json`;
there is no finer switch. To update, run `/plugin marketplace update jarvis`; to
remove it, `/plugin uninstall jarvis@jarvis`.

### With `npx skills`: skills only

The [Skills CLI](https://github.com/vercel-labs/skills) copies skill folders into your project. In a
terminal:

```
npx skills add Osasuwu/jarvis --list
npx skills add Osasuwu/jarvis --skill briefing --skill prototype
```

It installs skills and nothing else: no hooks, no subagents, no `scripts/` or `reference/`. So
some skills arrive incomplete. The last column of the [table below](#the-skills) says which. The skills are written
for Claude Code and tested only there. Some of their trigger phrases are in Russian, because the author
works in it; the instructions are in English. Use one way or the other, not both: you would get every
skill twice.

## The skills

| Skill | What it does | With `npx skills` |
|---|---|---|
| **Think** | | |
| [`/grill`](skills/grill/SKILL.md) | A decision made in conversation: questions, a critic, a recorded answer | partly: the critic is missing, and the skill locks no decision without one |
| [`/research`](skills/research/SKILL.md) | A question answered from sources, every claim tied to a quote and audited. Saves the report by a pull request to the repo you are in | works |
| [`/experiment`](skills/experiment/SKILL.md) | A run on record: the question and the threshold first, the result after, and a stop when it says nothing | works, without the hooks that name overdue runs |
| [`/prototype`](skills/prototype/SKILL.md) | Something rough to react to when words are not enough | works |
| **Plan** | | |
| [`/to-spec`](skills/to-spec/SKILL.md) | The conversation so far, turned into a spec | works together with `research` |
| [`/to-tickets`](skills/to-tickets/SKILL.md) | A spec cut into issues that each deliver something | works, except the script that reads a repo's protected paths |
| [`/triage`](skills/triage/SKILL.md) | A state for every open issue, and what is blocked by what | works, with the same exception |
| [`/file-issue`](skills/file-issue/SKILL.md) | One well-formed issue, filed mid-session without losing the thread | works |
| **Build** | | |
| [`/implement`](skills/implement/SKILL.md) | One issue from claim to merge: a reviewed plan where the repo asks for one, tests first, a review with fresh eyes. It assigns the issue to you, pushes a branch and opens the pull request. On a protected default branch it also merges low and medium risk once the checks pass, unless the repo's rules leave that to a person | no: needs the subagents |
| [`/orchestrate`](skills/orchestrate/SKILL.md) | Many issues at once, one `/implement` worker each. Needs the Claude Code desktop app | no: needs the plugin |
| [`/diagnose`](skills/diagnose/SKILL.md) | Debugging that starts from one command that produces the failure | works |
| [`/improve-codebase-architecture`](skills/improve-codebase-architecture/SKILL.md) | Where a codebase should have deeper modules | works together with `research` |
| **Look back** | | |
| [`/retro`](skills/retro/SKILL.md) | Past sessions read for what to change in the setup: a missing check, a rule nobody follows | partly: no log of repeated workarounds |
| [`/decision-retro`](skills/decision-retro/SKILL.md) | Old decisions judged twice: how they were made, and what came of them | no: needs a hook's code |
| **Hand over** | | |
| [`/briefing`](skills/briefing/SKILL.md) | A text for someone who was not in the conversation | works |
| [`/weekly-release`](skills/weekly-release/SKILL.md) | A GitHub release a week for each repo marked `releases=weekly` in your `config/repos.conf` ([example](config/repos.conf.example)) | no: needs `scripts/` |

With `npx skills`, a few skills also point at pages of [`reference/`](reference/test-quality.md), which stay
behind; they run without them.

`/diagnose`, the critic behind `/grill` and the auditor of `/research` ask for the Fable model, which some
plans bill separately. For the first two, in a copy of your own, the `model:` line at the top of
[`skills/diagnose/SKILL.md`](skills/diagnose/SKILL.md) and [`agents/critic.md`](agents/critic.md)
changes that.

One more routine is a script, not a skill: the [scheduled CI reader](reference/scheduled-ci-reader.md) sends you a
Telegram message when a nightly run goes red, and its [fixer](reference/scheduled-ci-fixer.md) has an agent look for the cause first.

`/implement`, `/orchestrate` and `/research` ask which repositories are yours and take the ones your `gh` login owns. To name others, see
[`docs/setup.md`](docs/setup.md).

## The hooks

A rule in a prompt is a request. A hook runs outside the model, so it holds when the model forgets.

| | What happens |
|---|---|
| **Refused** | a push to `main` or `master`; `gh pr merge --admin`, a merge through `gh api`, approving a pull request; `git add -A`, `--all` or `.`; code piped into `python` or `node` (it is saved to a file to run instead); a merge with `--delete-branch` when other pull requests stand on that branch; work left in the background while `/implement` runs; an entry in the decision journal with no objection recorded |
| **Said at session start** | this checkout is behind `origin`; something your decision journal predicted is past its date; a run you started with `/experiment` has no verdict yet |
| **Said as you work** | a memory file outgrew the part Claude Code loads; an `@import` in your `CLAUDE.md` did not load; after a compaction, what to re-check before going on |
| **Only if you set it up** | [memory shared between your devices](docs/setup.md#4-memory-shared-between-devices-optional) through a private repo |

The *decision journal* is a file, `decisions.md`, with one line per decision: the answer, why, the strongest
objection, and what should be true by when if it was right. Its
[format](docs/setup.md#4-memory-shared-between-devices-optional) is checked only in files with that name.

The hooks are a seatbelt, not a lock: a plain merge of a red pull request gets through. Protect your
default branch on GitHub too.

## How the files fit together

```
always in context   ~/.claude/CLAUDE.md ─ imports ─▶ your process rules · the agent's conduct · who you are
                    AGENTS.md or CLAUDE.md of the repo you are in
                    MEMORY.md, the index of what was learned
                    the description of each skill and subagent
read when needed    SKILL.md when a skill is called ─▶ its own pages ─▶ reference/
                    memory topic files · GLOSSARY.md · docs/
a fresh context     agents/*.md: critics, planner, researcher
outside the model   hooks/ · permissions · CI checks
```

What a script can check goes to a hook or a test; only the rest is prose, and only what matters in every
session is always in context. Which file does what, when it is read, and what happens step by step in one
`/implement` run: [**`docs/file-hierarchy.md`**](docs/file-hierarchy.md).

## What is in the repo

```
skills/  hooks/  agents/*.md  reference/     the plugin
config/                                      SOUL.md, an example of an agent's conduct file; example configs
scripts/                                     code behind the skills and hooks
docs/file-hierarchy.md  docs/setup.md        how it fits together; building your own
docs/research/  docs/decisions/              what was looked into, what was decided and why
AGENTS.md  GLOSSARY.md  REVIEW.md  .github/  this repo's own rules, terms and merge checks
agents/*.py  tests/                          the plan-review code CI and /implement share; the tests
```

## Where it comes from

The plugin is built from the author's private repo, where each part is used first. The files listed in
[`PUBLISHED.json`](PUBLISHED.json) are not edited here. Pull requests to them are welcome: the
change is made at the source, credited to you, and comes back with the next release. What the
project is for and what is still an experiment: [`docs/VISION.md`](docs/VISION.md).

`/grill`, `/diagnose`, `/prototype`, `/to-spec`, `/to-tickets`, `/triage`, `/retro` and
`/improve-codebase-architecture` build on
[Matt Pocock's skills](https://github.com/mattpocock/skills) (MIT, [notice](THIRD_PARTY_LICENSES/aihero-skills-MIT.txt)).
His `teach`, `wizard` and `writing-for-agents` are used here unchanged, so take them from him.

MIT, see [LICENSE](LICENSE).
