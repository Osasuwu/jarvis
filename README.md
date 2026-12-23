# Jarvis

Personal AI agent built on [Claude Code](https://claude.ai/code).

> **Jarvis — a personal agent for everything it can reach: work, study, daily life, hobbies.**

Many separate systems connected to one brain: what Jarvis knows about its principal, its judgment
rules, and its ability to get a tool it does not have. It grows organically, with no roadmap.
What is fixed, decided and still an experiment: [`docs/VISION.md`](docs/VISION.md).

This repo is the public version of the setup one developer works with every day: skills, guard
hooks, subagents and routines for coding with agents. Take the plugin whole, or read one skill as a
reference. Why agents fail and what helps is in
[ai-dev-kit](https://github.com/Osasuwu/ai-dev-kit); this repo holds the tools.

## Quick start

In Claude Code:

```
/plugin marketplace add Osasuwu/jarvis
/plugin install jarvis@jarvis
```

The hooks are on from the next session. Two of them say no: an agent session may not push to
`main`/`master` or run `gh pr merge --admin`, and `git add -A` is refused. Set branch protection
first; the hooks are a seatbelt. Three more serve `/implement` and `/experiment`.

Some skills ask which repos count as yours. By default those are the ones your `gh` login owns. To
add others, keep a `config/repos.conf` in a repo of your own ([example](config/repos.conf.example))
and name that repo in `~/.claude/operator.json` ([example](config/operator.example.json)).

To set up your own copy instead of installing this one, follow [`docs/setup.md`](docs/setup.md).

> **Cost of entry:** Claude Code requires a paid Claude.ai plan (Pro, Max, or Team) or Anthropic
> API billing — there is no free tier.

Prerequisites: Claude Code, Python 3.11+ with [`uv`](https://docs.astral.sh/uv/), the
[GitHub CLI](https://cli.github.com); Node.js 18+ only for the optional `obsidian` MCP server.

## How it fits together

```
You (desktop, laptop, phone via Remote Control)
  |
  |-- Claude Code (CLI / desktop app / web)
  |     |-- user-level plugin: skills, subagents, hooks (the author runs it from a private repo;
  |     |     this repo publishes the part that is useful to others)
  |     |-- CLAUDE.md + SOUL.md of your own, imported by ~/.claude/CLAUDE.md
  |     |-- native file-based memory, synced through that private repo
  |     |-- MCP servers registered per device (github, obsidian)
  |     |-- this repo: AGENTS.md (rules), CONTEXT.md (domain model), .claude/ (project hooks)
  |
  |-- GitHub Actions on this repo: the seven required merge checks, the code reviewer,
  |   risk-tier, and the pinned actions other repos call
```

## What is in the plugin

| Part | What it does |
|---|---|
| [`/grill`](skills/grill/SKILL.md) | Stress-tests a plan: questions first, then critics with a fresh context |
| [`/diagnose`](skills/diagnose/SKILL.md) | Debugging that starts from one command that produces the failure |
| [`/briefing`](skills/briefing/SKILL.md) | A text for someone who was not in the conversation, checked by a cold reader |
| [`/prototype`](skills/prototype/SKILL.md), [`/to-spec`](skills/to-spec/SKILL.md), [`/improve-codebase-architecture`](skills/improve-codebase-architecture/SKILL.md) | From a rough sketch to a spec; where to deepen a codebase |
| [`/file-issue`](skills/file-issue/SKILL.md), [`/triage`](skills/triage/SKILL.md), [`/to-tickets`](skills/to-tickets/SKILL.md) | The issue tracker: one well-formed issue, a state for every open one, a plan cut into slices |
| [`/implement`](skills/implement/SKILL.md) | One issue from claim to merge or hold: a plan reviewed by critics when the change calls for it, tests first, a review with a fresh context |
| [`/orchestrate`](skills/orchestrate/SKILL.md) | Many issues at once: a session that hands them to worker sessions and checks what comes back. Needs the Claude Code desktop app |
| [`/research`](skills/research/SKILL.md) | A question answered from sources, with every claim tied to a quote and audited |
| [`/experiment`](skills/experiment/SKILL.md) | A run on record: the question, the threshold set before it, the result, and a stop when it says nothing |
| [`/weekly-release`](skills/weekly-release/SKILL.md) | A routine: this week's GitHub release for each repo in your list. Needs `config/repos.conf`, see the example beside it |
| [`hooks/`](hooks/hooks.json) | No `git add -A`, no program piped into an interpreter, no push to the default branch, no deleting a branch other PRs stand on; a warning in a checkout that lags, a re-check list after a compaction, a check that your `CLAUDE.md` imports loaded |
| [`reference/`](reference/test-quality.md) | What makes a test worth having, where a rule should live, engineering principles |

`/grill`, `/diagnose`, `/prototype`, `/to-spec`, `/to-tickets`, `/triage` and
`/improve-codebase-architecture` build on
[Matt Pocock's skills](https://github.com/mattpocock/skills) (MIT, [notice](THIRD_PARTY_LICENSES/aihero-skills-MIT.txt)).
His `teach`, `wizard` and `writing-for-agents` are used here unchanged, so take them from him.

Memory and self-improvement follow. Some pages already mention them.

The plugin files are built from the author's private repo, where each part is tried first, and are
not edited here; [`PUBLISHED.json`](PUBLISHED.json) lists them. A pull request to one of them is
welcome: the change is made at the source, credited to you, and returns with the next release.
Everything else has its home here: the project rules, the CI gates and their scripts, the
plan-review grammar (`agents/`) and the docs.

**Design principle:** Claude Code native first — skills, hooks, subagents, native memory; custom
code is justified on merit ([`docs/reference/native-first-substrate.md`](docs/reference/native-first-substrate.md)).

## Memory

Native and file-based: `MEMORY.md` is the always-loaded index (one line per fact, pointing at a
topic file), and `decisions.md` is the dated decision journal. There is no memory service and no
recall tool — reading a file is the recall. A project's memory can live in a git-synced store so
every device reads the same files.

## Repository layout

```
jarvis/
  AGENTS.md          <- agent rules (read natively by Claude Code)
  CONTEXT.md         <- domain model: glossary, architectural shape
  REVIEW.md          <- the code reviewer's rules
  config/            <- SOUL.md template, protected-paths.json, plan_review.yaml, examples of the hand-written configs
  skills/            <- the plugin's skills
  hooks/             <- the plugin's hooks and hooks.json
  reference/         <- pages the skills point to
  agents/            <- plan-review grammar and path policy (Python package); the plugin's subagents (.md)
  scripts/           <- AFK-fit helper, gate backtests, maintenance checks; the weekly release's code
  .github/           <- workflows, required checks, pinned actions
  .claude/           <- project hooks (secret scanner, protected files)
  tests/             <- see tests/README.md
  docs/              <- VISION, setup, reference, decisions, ADRs, security
```

## What's next

[`docs/VISION.md`](docs/VISION.md) §4 maps each area as EXTERNAL, DECIDED, EXPERIMENT or open;
live work is in [GitHub milestones](https://github.com/Osasuwu/jarvis/milestones).

## Contributing

See [open issues](https://github.com/Osasuwu/jarvis/issues) and
[milestones](https://github.com/Osasuwu/jarvis/milestones).

## License

MIT — see [LICENSE](LICENSE).
