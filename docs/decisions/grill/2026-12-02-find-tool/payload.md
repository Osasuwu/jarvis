## Problem

A single operator runs Claude Code agent sessions on two Windows devices (desktop, laptop): interactive sessions, `/implement` worker sessions, and unattended scheduled runs. When a task needs a capability the session has no tool for, the agent today works around it by hand (manual steps, ad-hoc scripts) and nothing finds or connects an existing tool that would do it. Nobody counts how often this happens.

## Proposed direction (verbatim)

A global rule, home in the operator's private repo `Osasuwu/jarvis-private`: «нет инструмента → найди плагин/скилл/MCP, подключи, слей пересекающиеся» ("no tool → find a plugin/skill/MCP server, connect it, merge the overlapping ones").

## Acceptance criteria as drafted (milestone; one slice per item)

0. **Ceiling first (first ticket, due 2027-01-31).**
   - (A) Same-session availability matrix: 4 install routes (`/plugin`, shell `claude plugin install`, `claude mcp add`, nested `claude -p --mcp-config`) × 2 permission modes (default, auto) × 2 devices = 16 cells, 2 runs each. The Claude Code version auto-updates and is not frozen: it is recorded per cell, and both devices run the same day. Cells already known unclear: whether `claude mcp add` mid-session is usable in that same session; whether the agent can trigger `/reload-plugins` itself.
   - (B) Gap rate: 100 transcripts from the last 60 days, stratified project (jarvis / redrobot / other) × session kind (interactive / worker / unattended), fixed window and fixed classifier prompt. Zero found ⇒ rate ≤3% at 95% (rule of three).
1. **Trigger.** Either the agent notices it is about to do a manual workaround, or the user says so.
2. **Carrier.** One line in the user-level CLAUDE.md ("about to work around by hand → /find-tool") plus a skill `/find-tool`.
3. **Search.** Registries plus GitHub/web. A candidate comes only from a search result fetched in this session, and its URL is recorded.
4. **Probe.** The existing probe chain in jarvis-private (`skills/weekly-retro/probe.py`, merged in jarvis-private PR #232): commit-pinned copy, a guard reads the code first, then the candidate runs in a nested `claude -p` process. Unattended runs may go as far as the probe and no further.
5. **Persistence and delivery.** A plugin bundle in the jarvis-private marketplace: `plugin.json` `dependencies` plus `mcpServers`, exact pinned versions, delivered to both devices by marketplace auto-update. Agents never write `settings.json`.
6. **Merging list PRs.** An agent merges a PR that changes the bundle list after a required CI check passes. The check re-runs the guard from master on the pinned commit and checks form: version pinned, trial period elapsed, the PR changes only the list. jarvis-private `CLAUDE.md` line 45 (today: "branch + PR + manual merge") changes to allow this. Owner's manual steps: buy GitHub Pro; enable master protection with "Include administrators" off (or a ruleset with the owner as bypass actor) so the memory-sync hook's direct push to master keeps working; add an API key as an Actions secret.
7. **PreToolUse hook.** Denies, with a pointer to `/find-tool`: persistent installs (`claude mcp add`, `claude plugin install`) and download-and-run commands (`npx -y`/`--yes`, `uvx`, `pipx run`, `pip install <name>`, `npm i -g`) for packages that are neither on the list nor carry a probe marker. The probe harness is exempt.
8. **Counting.** A gap journal in the memory store (a jarvis-private clone synced by the memory-sync hook; union merge like `decisions.md`), one line per gap, written by the skill (detector 1). A weekly-retro member (detector 2) counts per-tool calls, sweeps transcripts for manual workarounds, and opens PRs that merge duplicates (removing the less-used tool of an overlapping pair). Capture–recapture across the two detectors estimates the gaps both missed.
9. **Kill conditions**, read by `/decision-retro` on 2027-02-28 from the journal, counters and hook log: ≥3 gaps noticed and 0 found-and-used; more than half of connected tools unused after their first session; an incident the probe missed.
10. **Separate issue.** A local-model agent that obtains API keys and puts them into Bitwarden Secrets Manager, so key values never reach the model provider (needs-research).

## Mechanism chain as drafted

1. Input: a task needs a capability that is missing.
2. The CLAUDE.md line names the sign («собираешься делать обход руками → /find-tool»).
3. The skill writes a journal line (detector 1).
4. Search; the candidate's URL is recorded.
5. Probe: pinned commit, guard, nested process.
6. Use in the same session (unverified; slice 0 measures it).
7. The outcome goes into the journal.
8. If useful through the trial period: PR to the list → CI re-runs the guard → agent merges → bundle → both devices.
9. The weekly sweep finds workarounds that step 2 missed (detector 2).

## Constraints already in force

The self-improve loop whitelist (jarvis `docs/security/agent-boundaries.md` § Self-improve loop whitelist) allows: reading the web and repos; probing third-party plugins and MCP servers in a nested process on a commit-pinned copy under the guard; branch and PR; merging only what each repo's gates let an agent merge alone; issues in jarvis-private under a cap; one Telegram message a week. It forbids: secrets from the secrets manager; pushing to a default branch; messages to people; money; deleting data; editing its own whitelist, removal conditions or rules files.

## Where to read

- jarvis-private at `origin/master` e4295b8: the plugin's marketplace checkout (read only).
- jarvis at `origin/main` 31b3f356: a worktree of the repo (read only).
- Claude Code docs fetched 2026-12-01: the run's copies of the plugins reference and plugin dependencies pages.
