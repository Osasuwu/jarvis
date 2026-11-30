# Jarvis

Personal AI agent built on [Claude Code](https://claude.ai/code).

> **Jarvis — a personal agent for everything it can reach: work, study, daily life, hobbies.**

Many separate systems connected to one brain: what Jarvis knows about its principal, its judgment
rules, and its ability to get a tool it does not have. It grows organically, with no roadmap.
What is fixed, decided and still an experiment: [`docs/VISION.md`](docs/VISION.md).

## Quick start

```bash
git clone https://github.com/Osasuwu/jarvis.git
cd jarvis
```

Then follow [`docs/setup.md`](docs/setup.md): Python env, `~/.claude/` plugin, MCP servers, CI
secrets.

> **Cost of entry:** Claude Code requires a paid Claude.ai plan (Pro, Max, or Team) or Anthropic
> API billing — there is no free tier.

Prerequisites: Claude Code, Python 3.11+ with [`uv`](https://docs.astral.sh/uv/), the
[GitHub CLI](https://cli.github.com); Node.js 18+ only for the optional `obsidian` MCP server.

## How it fits together

```
You (desktop, laptop, phone via Remote Control)
  |
  |-- Claude Code (CLI / desktop app / web)
  |     |-- user-level plugin from a private dotfiles repo:
  |     |     skills, subagents, hooks, CLAUDE.md + SOUL.md (imported by ~/.claude/CLAUDE.md)
  |     |-- native file-based memory, synced through that private repo
  |     |-- MCP servers registered per device (github, obsidian)
  |     |-- this repo: AGENTS.md (rules), CONTEXT.md (domain model), .claude/ (project hooks)
  |
  |-- GitHub Actions on this repo: the seven required merge checks, the code reviewer,
  |   risk-tier, and the pinned actions other repos call
```

Most of Jarvis's behaviour — skills such as `/implement`, `/triage`, `/orchestrate`,
`/research`, `/weekly-release` — lives in the operator's private dotfiles repo, delivered as a
Claude Code plugin, not here. This repo holds the project rules, the CI gates and their scripts,
the plan-review grammar (`agents/`), and the scripts the skills call.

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
  config/            <- SOUL.md template, repos.conf, protected-paths.json, plan_review.yaml
  agents/            <- plan-review grammar and path policy (Python package)
  scripts/           <- scripts the skills and routines call (weekly release, scheduled CI, ...)
  .github/           <- workflows, required checks, pinned actions
  .claude/           <- project hooks (secret scanner, protected files) and plan-review subagents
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
