# Agent Sandbox Boundaries

Last revised: 2026-12-04
Scope: Permission rules for **all principals** running Claude — interactive principal (`live`), unattended run, subagent or worker session, and a supervised session launched by another.

## Principal model

Permissions depend on **who is running Claude**. The model below is stated intent: no code detects
the principal today, and the only rows enforced in code are the T2 file rows (see below).

| Principal | Who | Trust |
|---|---|---|
| `live` | An interactive session the principal is watching | Highest — principal watches, can correct in seconds |
| `autonomous` | An unattended run (a scheduled task, the scheduled CI fixer, the self-improve loop) | Low — corrections take hours |
| `subagent` | A subagent or `/orchestrate` worker session in its own worktree | Medium — isolated worktree, parent reviews diff |
| `supervised` | A session launched under a supervisor's grant (no launcher does this today) | Delegated — permissions ⊆ supervisor's grant |

### Permission matrix (action × principal)

Action tier model: T0 = auto, T1 = owner queue, T2 = blocked.

| Action ↓ × Principal → | **live** | **autonomous** | **subagent** | **supervised** |
|---|---|---|---|---|
| **T0** narrow GitHub labels (`priority:*`, `area:*`, `needs-*`, `status:ready`); status updates; write memory files; comment own PR; close issue with evidence; open jarvis tracking issue | ✅ act | ✅ act | ✅ act | ✅ act |
| **T1** code edit own repo; open PR; merge LOW-risk own PR per skill policy; `/implement` work; workflow files; drive-by fixes | ✅ act | ⚠️ only the two named exceptions: the scheduled CI fixer, within `docs/reference/scheduled-ci-fixer-prompt.md`, and it never merges; the self-improve loop, within its [whitelist](#self-improve-loop-whitelist). Other T1 work goes to an `/orchestrate` session | ✅ in worktree, no merge | ✅ within the supervisor's grant |
| **T2-canonical** repo-side sources of truth — see "Repo-level" table below | ❌ block (edit outside Claude's file tools, through a PR) | ❌ block | ❌ block, escalate to `/implement` | ❌ block |
| **T2-mirror** user-level files under `~/.claude/` — see "User-level" table below | ❌ block (edit the source in its git clone) | ❌ block | ❌ block | ❌ block |
| **T2-secret** `.env*` values; force push to main/master; impersonation; outbound to other humans (PR comments to others, Telegram, email) | ❌ always block | ❌ block, except three Telegram senders, each through `scripts/notify_telegram.py` to the principal's own chat: the morning scheduled CI session (the reader's alerts and Monday summary, `docs/reference/scheduled-ci-reader.md`, and the fixer's one message per red run, `docs/reference/scheduled-ci-fixer-prompt.md`); `weekly-release`'s release notice; the self-improve loop's one Telegram status message per fired run ([whitelist](#self-improve-loop-whitelist)) | ❌ block | ❌ block |

Enforced in code: only the T2-canonical and T2-mirror rows, via `.claude/hooks/protected-files.py`,
which blocks every principal alike. T2-secret rests on the controls listed in `threat-model.md`.
T1 routing is not code: T1 work is principal-driven through `/implement`, and unattended T1 work
outside the two named exceptions goes through `/orchestrate`, where an interactive session hands
issues to worker sessions that run `/implement`.

## Self-improve loop whitelist

The self-improve loop is the weekly routine's registry of members, run unattended. It is the second
named exception to the unattended-runs rule in `AGENTS.md`, beside the scheduled CI fixer. On top of
the T0 row it takes only the allowed actions below, and never the forbidden ones. Outside
jarvis-private it opens an issue only as the public-safe issue its PR into that repo needs. Design,
and the meaning of "the guard" and "the cap": `docs/decisions/2026-Q4.md`, "2026-11-30 —
self-improve loop".

Allowed:

- read the web and repos;
- probe third-party plugins and MCP servers in a nested process on a commit-pinned copy, under the guard;
- branch and PR;
- merge only what each repo's gates let an agent merge alone;
- issues in jarvis-private under the cap;
- one Telegram status message per fired run.

Forbidden:

- secrets from the secrets manager;
- pushing to a default branch;
- messages to people;
- money;
- deleting data;
- editing its own whitelist, removal conditions or rules files.

These two lists are the source for the loop's other carriers, the jarvis-private rules and each
device's settings (Osasuwu/jarvis-private#209), which copy them word for word. The decision has the
routine refuse its unattended steps until every carrier agrees.

## Protected Files

This table is the **single source of truth** — skills reference it rather than redefining their own lists.

### Policy

All code changes go through PRs with CI + code review — that is the primary safety gate. File-level blocking is reserved for the narrow surface where a subagent edit could leak secrets into git history *before* review sees it (i.e. weakening secret scanning). The scanner hooks themselves (`.claude/hooks/secret-scanner.py`, `.claude/hooks/protected-files.py`) are not on the list: a change to them is caught only by PR review. Repo-level sources of everything else — `config/SOUL.md`, `AGENTS.md` — may be edited in feature branches; the review process rejects anything wrong. User-level files under `~/.claude/` are blocked for all principals (no PR process there; see "User-level" table below).

Redrobot follows the same policy: no file-level protection; CI + PR review is sufficient.

### Repo-level (jarvis working copy)

| File | Why |
|------|-----|
| `.gitleaks.toml` | Secret scanning config — weakening this allows secrets into git history before review |
| `.pre-commit-config.yaml` | Pre-commit hooks — same class as .gitleaks.toml |

### User-level (under `~/.claude/`)

Editing these changes behaviour for **every Claude Code session on the device**, across all projects — strictly broader blast radius than the repo-level files.

| File | Why |
|------|-----|
| `~/.claude/settings.json` | User-level hooks and permissions — apply in every session on this device |
| `~/.claude/SOUL.md` | On the hook's list; the current layout loads `SOUL.md` from the plugin checkout instead (below) |
| `~/.claude/skills/*/SKILL.md` | On the hook's list; the current layout loads skills from the plugin checkout instead (below) |

User-level `CLAUDE.md`, `SOUL.md` and skills are loaded from the `jarvis-private` plugin's
marketplace checkout, which `~/.claude/CLAUDE.md` imports; they are edited in a clone of
`jarvis-private` and pushed, never in the checkout. The reference `settings.json` also lives in
`jarvis-private` and is copied to each device by hand.

Enforced via PreToolUse hook: `.claude/hooks/protected-files.py` (covers both tables; user-level paths anchored to `Path.home() / ".claude"` or the `$JARVIS_CLAUDE_HOME` override). It has no principal detection, so both tables block for every principal.

## Branch Rules

- Subagents work in feature branches (`feat/<N>-<slug>`), never commit directly to main
- One branch per issue — no multi-issue branches from agents
- Agent must push before reporting "done" — unpushed work is unverifiable

## Memory Rules

- Memory is markdown files in the project's memory directory, in a private git store synced across devices
- Agents CAN: write, curate and prune memory files and append to the decision journal, by the rules in the user-level `CLAUDE.md`
- A deleted or overwritten memory file is restored from the store's git history
- The secret scanner blocks credential values in memory files written with Edit/Write in sessions opened in this repo

## Scope Rules

- Agent should only modify files relevant to its assigned issue
- If an agent needs to change a protected file, it must document the needed change in the PR description and leave it for the principal
- Cross-project changes (jarvis ↔ redrobot) require explicit mention in the issue

## Escalation

Agent must STOP and report (not attempt) when:
1. It needs to modify a protected file
2. It encounters a merge conflict it can't resolve
3. Tests fail and the fix requires architectural changes
4. The issue requirements are ambiguous and implementation could go multiple ways
5. The change would affect another project's behavior
