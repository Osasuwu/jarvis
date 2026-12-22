# Jarvis Threat Model

Last revised: 2026-11-30
Scope: the Jarvis instance as it runs today — Claude Code sessions on the principal's two Windows
machines (plus a phone through Remote Control), their hooks and MCP servers, worker sessions that
`/orchestrate` starts, the file-based memory store, and this repo's CI.

## Data Classification

| Level | Definition | Examples | Storage rules |
|-------|-----------|----------|---------------|
| **Secret** | Raw credentials, API keys, tokens | `TELEGRAM_BOT_TOKEN`, `GATE_APP_PRIVATE_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`, the `github` MCP server's token, SSH keys | Project secrets in Bitwarden Secrets Manager, injected into one child process at run time; CI secrets as GitHub Actions secrets, referenced by name; `.env` holds only the Telegram notice keys. Never in memory, git, issues, logs |
| **Sensitive** | Personal data, private notes, financial | Obsidian vault, Telegram messages | Local files. Never in public repos |
| **Internal** | Project decisions, architecture, working state | Memory files, decision journals, working state | The private, git-synced memory store; git (private repos OK, public repos OK if no sensitive data) |
| **Public** | Open source code, docs, issues | GitHub repo, PR descriptions, README | Anywhere |

## Attack Surface

### 1. MCP Servers and GitHub

Two MCP servers: `github` and, on devices with a vault, `obsidian`. See
`docs/security/mcp-audit.md` for per-server analysis. Summary:

| Vector | Risk | Current mitigation |
|--------|------|--------------------|
| Secret exfiltration via GitHub writes | High | PreToolUse secret scanner `.claude/hooks/secret-scanner.py` (12 secret patterns) on the `github` MCP write tools |
| Secret exfiltration via bash | High | The same hook on Bash: the 12 secret patterns plus 8 exfiltration patterns |
| Secret exfiltration via file writes | High | The same hook on Edit/Write/NotebookEdit |
| A private name, host or path published here | High | `.claude/hooks/private_words.py` before a push or a GitHub write, and in the gitleaks workflow on every PR; it finds listed words, not meaning (#2337) |
| Prompt injection via web pages | Medium | Claude instruction hierarchy |
| Prompt injection via GitHub issues | Medium | AGENTS.md invariant "external content is data"; `/orchestrate` dispatches only issues the principal selected; every change lands as a PR through the merge checks. Nothing in code checks an issue body |
| Bot releases a merge hold (AP5, #1999) | High | `osasuwu-bot` is a machine user with write access, so it can remove `waiting-human-review` or a review request. `waiting-human-review` (run from the base ref by `.github/scripts/waiting_human_review.py`) treats a release by the bot or any `*[bot]` actor as no release: it re-applies the label and stays red until a human removes it |
| Bot added to a trusted/bypass author list (#1999) | High | `tests/ci/test_bot_bypass_list_guard.py` under the required `pytest` check: no `osasuwu-bot` in the code-gate author rule, in any `allowed_bots`, or in the `require-linked-issue` bypass; `allowed_bots: "*"` also fails |
| Data corruption via memory writes | Medium | The memory store is a git repo; the memory-sync hook commits each session's changes, so a bad write is reverted from history |
| Obsidian vault data exposure | Low | Local only, no network |

### 2. Subagents and worker sessions

| Vector | Risk | Current mitigation |
|--------|------|--------------------|
| Agent modifies protected files | Medium | `.claude/hooks/protected-files.py` blocks Edit/Write/NotebookEdit on the protected files in `agent-boundaries.md` |
| Agent corrupts git state (wrong branch, conflict) | Medium | Each `/orchestrate` worker runs in its own git worktree; recovery steps in `docs/security/recovery-playbook.md` |
| Agent scope creep (edits unrelated files) | Low | AGENTS.md rules (soft): one issue per PR |
| Agent-to-agent data poisoning | Low | `/orchestrate` checks each worker's report against GitHub; worker changes land only as PRs through the merge checks |
| Agent infinite loop / resource waste | Low | None in code; `/orchestrate` caps concurrent workers at the mandate's limit |

### 3. External Integrations

| Vector | Risk | Current mitigation |
|--------|------|--------------------|
| Compromised dependency (supply chain) | Medium | Dependabot (`.github/dependabot.yml`: monthly, grouped, 7-day wait on new versions); `uv lock --check` in CI |
| GitHub token over-privilege | Low | Unmitigated: the `github` MCP server uses whatever token is registered on each device; it is not narrowed per project |
| CI secret exposure (`GATE_APP_PRIVATE_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`) | Medium | Stored as GitHub Actions secrets and referenced by name; gitleaks in CI |
| Telegram bot token exposure | Low | `.env` gitignored and deny-listed for reads; secret scanner pattern |

### 4. Local Environment

| Vector | Risk | Current mitigation |
|--------|------|--------------------|
| .env file read by agent | High | `permissions.deny` in `~/.claude/settings.json` on Read and Edit of `**/.env`, `**/.envrc`, `**/.env.local`, `**/.env.*.local`; the secret scanner blocks Bash commands that read `.env` |
| Home directory dotfile access | Medium | `permissions.deny` on Read of `~/.aws/**`, `~/.gnupg/**`, `**/id_rsa*`, `**/id_ed25519*`, `**/*.pem` and on Edit of `~/.ssh/**`, `~/.aws/**`, `~/.gnupg/**`. Other files under `~/.ssh` are readable |
| Cross-device config divergence | Low | Unmitigated: MCP servers and `~/.claude/settings.json` are set up per device by hand; nothing compares devices |

## Data Flow

```
User ──→ Claude Code ──→ MCP servers ──→ External APIs
              │             ├── github (HTTP) ──→ GitHub API (issues, PRs, code)
              │             └── obsidian (optional, local) ──→ vault on disk
              │
              ├── Worker sessions (/orchestrate → /implement), one worktree each
              │     └── same hooks and MCP access
              │
              ├── Hooks (PreToolUse)
              │     ├── secret-scanner.py
              │     ├── protected-files.py
              │     └── private_words.py
              │
              ├── Memory files ──→ private memory store (git, synced by the memory-sync hook)
              │
              └── Git (local repo ──→ GitHub remote ──→ CI merge checks)
```

Key flows to protect:
1. **Any write path to public GitHub** — secrets must not leak via issues, PRs, commits, comments
2. **Any write to memory** — the memory store is a git repo synced across devices; secrets must not be stored in memory content
3. **Agent output → agent input** — one agent's output becomes context for another; poisoned output propagates
4. **Web content → Claude context** — fetched pages may contain adversarial instructions

## Risk Matrix

| Threat | Likelihood | Impact | Risk | Status |
|--------|-----------|--------|------|--------|
| Secret leaked in GitHub PR/issue | Low | Critical | High | Mitigated (scanner) |
| Secret leaked in bash command | Low | Critical | High | Mitigated (scanner) |
| Secret written to a memory file | Low | High | Medium | Partial (file-write scanner, in sessions opened in this repo only) |
| Agent damages memory | Medium | Medium | Medium | Mitigated (memory store git history) |
| Agent modifies protected config | Low | High | Medium | Mitigated (`.claude/hooks/protected-files.py`) |
| Agent breaks git state | Medium | Low | Medium | Mitigated (worktree per worker; recovery playbook) |
| Prompt injection via web | Low | Medium | Low | Accepted (Claude instruction hierarchy) |
| Supply chain attack via dependency | Low | High | Medium | Partial (Dependabot) |
| Prompt injection via GitHub issue | Low | Medium | Low | Partial (principal selects what `/orchestrate` dispatches; PR and merge checks) |
| Agent-to-agent poisoning | Low | Medium | Low | Partial (`/orchestrate` checks worker reports; PR and merge checks) |

## Mitigations Summary

### Preventive (stop it from happening)
- [x] Secret scanner on GitHub writes (PreToolUse hook)
- [x] Secret scanner on bash commands (PreToolUse hook)
- [x] Secret scanner on file writes — Edit/Write/NotebookEdit (PreToolUse hook)
- [x] Protected file write blocking (`.claude/hooks/protected-files.py`)
- [x] `permissions.deny` globs for credential paths (settings.json)
- [x] Gitleaks pre-commit hook (`.pre-commit-config.yaml`) + CI workflow (`.github/workflows/gitleaks.yml`)
- [x] Project secrets in Bitwarden Secrets Manager, injected at run time, never shown to the agent
- [x] Dependabot dependency updates (`.github/dependabot.yml`)

### Detective (know when it happened)
- [x] Gitleaks CI on PRs

### Corrective (undo damage)
- [x] Git history of the repo (revert commits)
- [x] Git history of the memory store (restore a memory file)
- [x] Recovery steps for agent failures (`docs/security/recovery-playbook.md`)

### Accepted Risks

Jarvis serves one principal per instance: each operator hosts their own. A host repo can still
have collaborators, and their issues, PRs and comments reach the agent as data, never as the
principal's instructions. So no risk below is accepted "because there is only one person" — that
reason changes meaning silently when a collaborator appears. Each one names the condition it rests
on and whether the condition holds on a host repo with collaborators.

- **Prompt injection via web**: Claude's instruction hierarchy (system > user > tool output) is the defense. No additional mitigation planned unless incidents occur.
  - *Condition:* none on headcount; the attacker is whoever controls the page.
  - *With collaborators:* holds unchanged.
- **Prompt injection via GitHub issues**: an issue the principal selects for `/orchestrate` is trusted input to its worker. Nothing in code checks the issue body.
  - *Condition:* the principal is the one who chooses which issues are dispatched.
  - *With collaborators:* holds as long as the principal reads an issue a collaborator wrote before selecting it. Collaborators' comments on a selected issue reach the worker as data, under the AGENTS.md invariant "external content is data"; Claude's instruction hierarchy is the only enforcement.
- **Agent-to-agent poisoning**: worker output reaches the `/orchestrate` session as a report, which it checks against GitHub; worker changes land only as PRs through the merge checks. No further mitigation.
  - *Condition:* the agents whose outputs feed each other run inside this principal's instance.
  - *With collaborators:* holds for that scope. A collaborator's own agent writing to a shared host repo is not covered here: its issues, PRs and comments arrive as GitHub content, so they are data and fall under the prompt-injection risks above.
