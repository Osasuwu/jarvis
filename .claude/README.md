# `.claude/` — project-scoped Claude Code config for jarvis

Core Jarvis machinery — skills, SOUL, user-level hooks, MCP servers — lives at user level
(`~/.claude/`), delivered from the operator's private dotfiles repo as a Claude Code plugin, so
every project gets the same setup ([`docs/setup.md`](../docs/setup.md) §3). This directory holds
only what is specific to this repo:

- [`hooks/`](hooks/) — `secret-scanner.py`, `protected-files.py` and `private_words.py`, which the
  required `gitleaks` check runs too.
- `settings.json` — wires three `PreToolUse` matchers: `secret-scanner.py` on file writes
  (`Edit|Write|NotebookEdit`), on `Bash`, and on a ten-tool `mcp__github__` write matcher;
  `protected-files.py` on file writes; `private_words.py` on `Bash` and the `mcp__github__` writes.

## Where to look next

- **Editing a core skill** → `skills/<name>/SKILL.md` in a clone of the private dotfiles repo;
  commit and push there.
- **Editing SOUL** → [`config/SOUL.md`](../config/SOUL.md) is the template.
- **Protected-file rules** →
  [`docs/security/agent-boundaries.md`](../docs/security/agent-boundaries.md).
