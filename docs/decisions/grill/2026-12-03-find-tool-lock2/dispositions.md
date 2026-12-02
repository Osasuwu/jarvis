# /grill find-tool, second lock — Phase 3 dispositions (2026-12-02/03)

Raw: `sampling.md` (S1–S7), `coverage.md` (C1–C46, A1–A5, P1), `grounding.md` (G1–G12, dispatched after the critics), `triage.md` (71 IDs → 2 F, 20 D, 6 L; map checked: every ID exactly once). 20 clusters is over 12, so they were put in batches: premise first (D20, D2, D8, D6), then the rest by severity. Answers are the principal's option picks through `AskUserQuestion`; "rec" marks the operator's recommendation.

Fact checked before batch 1 (operator, from `evidence/find-tool-slice0-2026-12-02/RESULTS-B.md`): besides mutation testing, two `unsure` capabilities recur in two sessions each — searching/aggregating Claude Code transcripts (c4f3887e, 69daa563) and Android app usage over adb (c4f3887e, 8acb8b92).

## Batch 1 — premise

- D20: accept (rec) — the milestone itself measures first-party-skill demand; the kill reads it. Mismatch recorded: (B) measured "a findable existing tool", this design builds first-party skills; 4/100 without mutation testing.
- D2: accept (rec) — seed the queue with slice 0's recurring capabilities (transcript search, Android usage over adb); the ≥2-session rule stays for new ones.
- D8: accept (rec) — check before writing: a covering tool already present → a pointer or description fix, not a new skill; a skill that needs a CLI states the dependency.
- D6: accept (rec) — the kill reads each gate separately (finds, proposals, pickups, merges, calls), dates counted from the slices' ship date, absolute backstop 2027-03-31.

## Batch 2

- D1: accept (b), against rec (host only + journal) — widen the sweep. Follow-up (refining, rec): a sweep on each device as its own weekly scheduled task writing finds to `memory/gaps.md`; `sessions.py` widened to no-repo and subagent transcripts; a read-up-to cursor replaces the 7-day window.
- D3: accept (rec) — `memory/gaps.md` is the ledger: sweep finds and session lines in one file, key = capability, status lines (proposed / declined / built).
- D4: accept (rec) — each proposal becomes a jarvis-private issue filed by the weekly run (whitelist: "issues in jarvis-private under the cap", jarvis `docs/security/agent-boundaries.md:51`; weekly-retro `SKILL.md:179` forbids issues today → a skill PR).
- D5: accept (rec) — the retro category is run once over slice 0's labelled sessions; until it finds ≥4 of the 6 `yes` gaps, the kill may not read zero finds as no demand. If the transcripts have aged out, the frozen slice-0 instrument is the fallback check.
- D7: accept (rec) — two journal entries (adoption 2027-01-31; kill by ship date, backstop 2027-03-31); removals as an attended checklist with the principal's merge; merged skills stay under their own lifecycle.
- D9: accept (rec) — one named step of the weekly run writes all counters (gaps.md dedup by key + session, issues via gh, merges from git, calls by a pattern verified on a real transcript).
- D16: accept (rec) — reopens the Phase 2 adoption signal: adoption = share of the sweep's finds that also have a session-written line; ≥25% keeps the line; fewer than 4 finds → not tested.
- D10: accept (rec) — the CLAUDE.md line carries a definition (manual workaround for a capability with no tool; not deliberate hand work a rule demands) and a fixed format (date, session, device, capability key, one sentence, no quoted content).
- D11: accept (rec) — AC states a read route (a plugin's public source read as data, no Add) and a copy rule (compatible licence, attribution); proposal text is data.
- D13: accept (rec) — `memory/gaps.md` joins the weekly run's write list (skill PR); the append is tested in interactive, worker and unattended sessions on both devices.
- D17: accept (rec) — a merged skill gets a `built` line in gaps.md with its usage signal and removal condition, read weekly by the D9 counter step.
- D12: accept (b), against rec (lifetime instead of a bound) — the weekly run trims gaps.md (operator note: from the top, oldest lines, desktop run only, so trims and appends touch different hunks under `merge=union`).
- D15: accept (rec) — order in the AC: the union line merged and synced on both devices before the CLAUDE.md line and the sweep; on kill, line and sweep removed, both devices restarted, then the file archived, not deleted.
- D18: accept (rec) — in the first skill's slice: after merge, the plugin version and the skill are confirmed on both devices.
- D19: accept (rec) — AC 8 names what exists; `external-search` leaves the registry's `addition-order`; `probe.py` and rule 9 stay.
- D14: resolved by D3 + D4 (operator) — finds go to gaps.md and proposals become issues, so the `retro` member's `- [ ]` pool and its noise/removal triggers no longer carry them. Not put to the principal as a question; listed in the lock summary for veto.

## F, L

- F1, F2: applied (no veto).
- L1–L6: one follow-up issue (see the journal entry).
