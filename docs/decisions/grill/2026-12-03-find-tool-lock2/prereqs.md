## Asserted prerequisites (for the grounding pass)

Each is a claim the design in `payload.md` makes or implies about the existing code. Paths are in the jarvis-private marketplace checkout `C:/Users/petrk/.claude/plugins/marketplaces/jarvis-private` (c32b4c1) unless marked jarvis.

1. `skills/weekly-retro/registry.md` lists a member `retro` that the weekly routine runs unattended, and that member runs the skill in `skills/retro/`.
2. `skills/retro/` reads the transcripts of the week's sessions (via `skills/retro/sessions.py` or equivalent), so a workaround category can be added to what it already reads.
3. The weekly routine opens no PR; a change it would propose is a `- [ ]` line under `## Notes` of its run record.
4. The weekly run reaches the transcripts of sessions on both devices (desktop and laptop), not only the device it runs on.
5. The memory store is a sparse clone of jarvis-private limited to `memory/`; `hooks/memory-sync.py` pulls at session start, commits and pushes at Stop, never forces, and on a merge conflict aborts the merge and stops syncing.
6. A file at the store-wide path `memory/gaps.md` (outside any `memory/<owner>/<repo>/` directory) is staged, committed and pushed by `memory-sync.py` like the per-project files.
7. A `memory/gaps.md merge=union` line added to the repo-root `.gitattributes` takes effect in the store's sparse clone (the root `.gitattributes` is present or honoured there).
8. `hooks/memory-bounds-check.py` (or another existing mechanism) can carry a size bound for a new file such as `memory/gaps.md`.
9. A session can read its own session id (for example `CLAUDE_CODE_SESSION_ID`) to write it into a journal line.
10. The user-level `CLAUDE.md` lives in jarvis-private and is loaded into every session on both devices through `~/.claude/CLAUDE.md` import lines.
11. A skill merged to jarvis-private master reaches both devices through the marketplace auto-update without any further step (for example without a plugin version bump in a manifest).
12. Calls to a skill are visible in session transcripts (JSONL) in a form a weekly run can count per skill.
13. `skills/decision-retro/` can read a dated condition (adoption on 2027-01-31, kill on 2027-02-28) and present it to the owner on or after that date.
14. The probe chain (`skills/weekly-retro/probe.py`, `PROBE.md`) and any external-search member can be parked (not run) without breaking the weekly routine's registry or plan step.
15. The deny on the catalog tools `SearchPlugins` and `SuggestPluginInstall` has been lifted in the reference `settings.json` (`reference/settings.json`).
16. jarvis (`C:/Users/petrk/GitHub/jarvis/.claude/worktrees/pm-jp234-lock2`): `docs/decisions/` exists and its journal shard for the quarter is `docs/decisions/2026-Q4.md`.
