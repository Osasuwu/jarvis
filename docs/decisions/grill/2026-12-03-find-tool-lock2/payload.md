## Problem

A single operator runs Claude Code agent sessions on two Windows devices (desktop, laptop): interactive sessions, `/implement` worker sessions, and unattended scheduled runs. When a task needs a capability the session has no tool for, the agent works around it by hand (manual steps, ad-hoc scripts), and nothing turns a recurring workaround into a tool. Nobody counts how often this happens.

A first design (third-party plugin/MCP discovery, a probe of third-party code, a pinned bundle list with an agent-merged list PR, a PreToolUse install-deny hook, capture–recapture counting) was locked only as far as a measurement slice. That slice has now reported. Its results:

| criterion | threshold | result |
|---|---|---|
| (B) gap rate: 100 transcripts from 60 days, stratified project × session kind | ≥5/100 sessions with a manual workaround a findable existing tool would have covered → continue | 6/100 (4/100 without 2 deliberate mutation-testing sessions) |
| (C) admissibility of ~30 real registry candidates against the probe's static refusal rules | ≥30% admissible → third-party probe route stays | 3/30 = 10% (95% CI about 3–26%); 0/15 MCP servers admissible |
| (A) a guard-passed kept copy loaded through a nested `claude -p --mcp-config`, interactive / worker / unattended × 2 devices × 2 runs | all pass | 12/12 on CLI ≥2.1.333; on CLI 2.1.179 the init event reported the server `pending` and the cell's `connected` check failed although the tool call worked |
| (D) share of the (B) gaps the claude.ai plugin catalog covers | ≥12/23 → native tier primary | 8/23 strict; a plugin added from the catalog card reaches the local Claude Code only at the next terminal CLI start (desktop-app session starts ran no sync round), never in the session that found it; the synced plugin shipped a top-level third-party `CLAUDE.md` |

Evidence: jarvis-private `evidence/find-tool-slice0-2026-12-02/` (`RESULTS-B.md`, `RESULTS-C.md`, `results-b.jsonl`, `results-c.jsonl`, `PROCEDURE-A-D.md`).

## Proposed direction (owner's words, verbatim, with the question each answers)

- Third-party probe route: «убрать наверное, и строить свои по необходимости, получается.» then «Да, убрать».
- Native catalog: «Свой скилл по найденному плагину».
- Where gaps come from: «Прогон + журнал».
- Workaround detection: «Расширить retro-участника».
- Journal shape: «Один файл на весь store».
- When a workaround becomes a skill proposal: «≥ 2 сессии».
- Counting: «Простые счётчики».
- Kill condition: «Тишина = kill».
- Adoption signal of the journal line: «≥ 3 строки к 2027-01-31».

## Acceptance criteria as drafted (milestone; one slice per item)

1. **Gap journal.** One store-wide, append-only file `memory/gaps.md` in the memory store (a sparse clone of jarvis-private, `memory/` only, pulled at session start and committed + pushed at Stop by the `memory-sync` hook). One line per gap: date, session id, project, what was worked around, how. Its own `merge=union` line in jarvis-private `.gitattributes` (a jarvis-private PR) and its own size bound.
2. **Journal line.** One line in the user-level CLAUDE.md (jarvis-private): about to work around a missing capability by hand → append one line to `memory/gaps.md`. Adoption: ≥3 lines from ≥2 distinct sessions by 2027-01-31, read by `/decision-retro`; fewer → the line is removed and the sweep is the only source.
3. **Sweep.** The existing `retro` member of the weekly routine (`skills/weekly-retro/registry.md`, member `retro`, skill `skills/retro/`) gains a workaround category: it finds manual workarounds in the week's transcripts and reads `memory/gaps.md`.
4. **Promotion.** A workaround seen in ≥2 distinct sessions (journal and sweep combined) becomes a skill proposal: a `- [ ]` line in the run's notes (the weekly routine opens no PR). An attended session takes a proposal and writes a first-party skill in jarvis-private by branch + PR. Catalog plugins and other existing tools found for that gap are read as reference for writing it; no third-party plugin or MCP server is connected. The owner merges; the jarvis-private marketplace auto-update delivers the skill to both devices.
5. **Skill lifecycle.** Each skill PR names the skill's usage signal and its removal condition.
6. **Counters**, reported by the weekly run: journal lines, sweep finds, skills proposed, skills merged, calls to merged skills found in transcripts; each with its stated coverage (what it cannot see).
7. **Kill.** If no skill from a sweep proposal is merged by 2027-02-28, the milestone closes and removes the CLAUDE.md line, the retro category and the journal. Read by `/decision-retro` with the owner.
8. **Parked.** The third-party probe route (the weekly external-search member, the kept-copy route, the probe chain `skills/weekly-retro/probe.py`) is parked, not built further. The catalog search tools stay allowed (a first-lock decision lifted their deny); no catalog plugin is added as a route of this milestone.

## Mechanism chain as drafted

1. Input: a session needs a capability it has no tool for and does it by hand.
2. Either the session appends a line to `memory/gaps.md` (journal line, AC 2), or it does not.
3. The weekly `retro` run sweeps the week's transcripts for workarounds and reads the journal (AC 3).
4. A workaround seen in ≥2 distinct sessions becomes a `- [ ]` skill proposal in the run's notes (AC 4).
5. An attended session writes a first-party skill for it, using any catalog plugin or existing tool for that gap as reference, and opens a jarvis-private PR naming a usage signal and a removal condition (AC 4, 5).
6. The owner merges; the marketplace auto-update delivers the skill to both devices.
7. Later sessions call the skill instead of working around; the weekly run counts the calls (AC 6).
8. 2027-01-31: journal adoption read. 2027-02-28: no skill merged from a proposal → kill (AC 7).

## Constraints already in force

- Agents never edit `~/.claude/settings.json`; agents never push to a default branch; jarvis-private changes go branch + PR + manual merge by the owner.
- The weekly routine runs unattended, opens no PR, and records proposed changes as `- [ ]` lines.
- The memory store's `.gitattributes` gives `merge=union` only to named append-only journals; other files conflict on concurrent edits to the same region, and a conflict stops the sync for every project.

## Design nodes (for the coverage sweep)

- N1 — the session that hits a gap, and its decision to write a journal line (actor + transition).
- N2 — `memory/gaps.md`: append, union merge, sync by the memory-sync hook, size bound (data store + flow).
- N3 — the `retro` member's workaround sweep over the week's transcripts (actor).
- N4 — the ≥2-distinct-sessions promotion rule producing a `- [ ]` proposal (decision point).
- N5 — the attended session that turns a proposal into a skill PR, reading catalog plugins as reference (actor + hand-off).
- N6 — the owner's merge and the marketplace auto-update delivering the skill to both devices (hand-off).
- N7 — the merged skill's lifecycle: its usage signal and removal condition (state).
- N8 — the counters (signal).
- N9 — the dated reads by `/decision-retro`: adoption 2027-01-31, kill 2027-02-28 (decision point; interface with time).

## Where to read

- jarvis-private at `origin/master` c32b4c1: the plugin's marketplace checkout, `C:/Users/petrk/.claude/plugins/marketplaces/jarvis-private` (read only). Relevant: `skills/weekly-retro/` (`SKILL.md`, `registry.md`, `probe.py`), `skills/retro/` (`SKILL.md`, `sessions.py`), `skills/decision-retro/`, `hooks/memory-sync.py`, `hooks/memory-bounds-check.py`, `.gitattributes`, `CLAUDE.md`, `evidence/find-tool-slice0-2026-12-02/`.
- jarvis at `origin/main`: `C:/Users/petrk/GitHub/jarvis/.claude/worktrees/pm-jp234-lock2` (read only, except the output file named in the dispatch). The first design's raw critique record: `docs/decisions/grill/2026-12-02-find-tool/`.
