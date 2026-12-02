## What

First slice of the «нет инструмента → найди плагин/скилл/MCP, подключи, слей пересекающиеся» rule (jarvis VISION row "no tool → find and connect", EXPERIMENT). The `/grill` of 2026-12-02 locked only this slice. It measures the ceiling. The rest of the design (hook, delivery, merge gate, counting) is locked after this report, in a follow-up grill.

Locked design so far:
- A session that notices a missing tool writes a line to a gap journal and does not search or probe itself (read/act split of the 2026-11-30 self-improve decision, D13).
- Probes run only in the weekly-retro session, the only session the probe allowance covers.
- A kept, guard-passed pinned copy is used through a nested `claude -p --mcp-config`. It becomes usable after the weekly probe, before any list merge.
- The weekly sweep is the primary trigger; the CLAUDE.md line is secondary.
- First tier in attended desktop sessions: the native `SearchPlugins` search and the `SuggestPluginInstall` card. The principal clicks Add, and claude.ai sync delivers the plugin to both devices. Anything outside the catalog goes through the weekly probe.

Raw grill record and dispositions: jarvis `docs/decisions/grill/2026-12-02-find-tool/` (`triage.md`, `ac-revised.md`).

## Acceptance criteria

- [ ] **Prerequisite.** A PR to the jarvis-private reference `settings.json` removes `SearchPlugins` and `SuggestPluginInstall` from `permissions.deny`. The PR body names the same two-line removal as a manual step for `~/.claude/settings.json` on both devices.
- [ ] **(B) Gap rate.**
  - The sample is 100 Claude Code transcripts from the 60 days before the run, stratified by project (jarvis / redrobot / other) × session kind (interactive / worker / unattended). The window and the classifier prompt are committed before the run.
  - Each gap records the manual workaround, the missing capability, and whether a findable existing tool would have covered it.
  - The report states the per-stratum counts.
  - **Go/no-go:** ≥5 of 100 sessions with a workaround a findable tool would have covered → the milestone continues. Fewer → the milestone closes, and that is recorded as the result.
- [ ] **(C) Guard admissibility.**
  - About 30 real MCP servers and plugins are drawn from public registries. Each is checked statically against the probe's refusal rules in `skills/weekly-retro/probe.py`: launcher, runtime dependencies, URL-only, file count, size. No model calls are made.
  - The report lists each candidate with its source URL and the rule it failed, if any.
  - **Go/no-go:** ≥30% admissible → the third-party probe route stays. Below that, the primary route becomes a first-party skill in jarvis-private, made by branch and PR from a recurring workaround.
- [ ] **(A) Kept-copy route.**
  - A guard-passed pinned copy (the jarvis-private#213 trial candidate, or a local fixture server) is loaded through a nested `claude -p --mcp-config`.
  - The matrix is interactive / `/implement` worker / unattended scheduled session × desktop / laptop, 2 runs each, both devices on the same day. The Claude Code version is recorded per cell.
  - **Go/no-go:** every cell passes in both runs → the kept-copy route stands. Otherwise a tool arrives only through the list.
- [ ] **(D) Native tier.**
  - For the gaps found in (B), the report counts how many `SearchPlugins` finds in the claude.ai catalog.
  - One attended desktop run checks whether a plugin added from a `SuggestPluginInstall` card loads in that same session through `/reload-plugins`.
  - **Go/no-go:** the catalog covers ≥ half of the (B) gaps → the native tier is the primary route, and the probe branch shrinks at the next lock.
- [ ] **Report.** A comment on this issue gives the four results and the branch each threshold picks. A negative result is a result and is recorded the same way. jarvis `docs/decisions/2026-Q4.md` § "2026-12-02 — find-tool" predicts (B) ≥5/100; the report says whether it held.

Due: 2027-01-31.

Filed-by: orchestrate 2026-11-29-jarvis-ready/pm
