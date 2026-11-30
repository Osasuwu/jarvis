# `.claude/` — project-scoped Claude Code config for jarvis

Core Jarvis machinery — skills, SOUL, user-level hooks, MCP servers — lives at user level
(`~/.claude/`), delivered from the operator's private dotfiles repo as a Claude Code plugin, so
every project gets the same setup ([`docs/setup.md`](../docs/setup.md) §3). This directory holds
only what is specific to this repo:

- [`agents/`](agents/) — the plan-review subagents `/implement` runs: `planner.md` and the
  critic panel (`critic-goal-fit.md`, `critic-state-fit.md`, `critic-tiebreak.md`).
- [`hooks/`](hooks/) — `secret-scanner.py` and `protected-files.py`.
- `settings.json` — wires three `PreToolUse` matchers: `secret-scanner.py` on file writes
  (`Edit|Write|NotebookEdit`), on `Bash`, and on a ten-tool `mcp__github__` write matcher;
  `protected-files.py` on file writes.

## Where to look next

- **Editing a core skill** → `skills/<name>/SKILL.md` in a clone of the private dotfiles repo;
  commit and push there.
- **Editing SOUL** → [`config/SOUL.md`](../config/SOUL.md) is the template.
- **Protected-file rules** →
  [`docs/security/agent-boundaries.md`](../docs/security/agent-boundaries.md).
