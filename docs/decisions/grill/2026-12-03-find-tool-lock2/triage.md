### F — Fact corrections
| # | IDs | Correction | Evidence |
|---|---|---|---|
| F1 | G3 | AC 4 and chain step 6: delivery is not "merge, then auto-update". It is merge, then the `plugin-version` CI job commits a patch bump to `master`, then each device picks the new version up at its next Claude Code start. | jarvis-private `README.md:23`, `README.md:44-48`; `.github/workflows/skills-tests.yml:31-34`, `:57-61` |
| F2 | G6 | The reference settings file is the repo-root `settings.json`; there is no `reference/settings.json`. The lift of the `SearchPlugins` / `SuggestPluginInstall` deny holds there. | jarvis-private `settings.json:62-91`; `README.md:25`; `skills/weekly-retro/registry.md:73-74` |

### D — Decision clusters

21 clusters. This is over 12, so the branch grouping is at the end of the file. Order: max severity, then member count. Entries marked "no severity given" are sampling alternatives, assumptions or the premortem, which the critics did not rate.

#### D1. Sweep reach: host desktop, repo sessions, top-level transcripts, one 7-day window — [HIGH] — members: C1, C7, C9, G1, G10 — sources: coverage, grounding
Root cause: The sweep reads only what `sessions.py` lists on the one host device (`Path.home()/.claude/projects`, repo sessions, top-level transcripts, the 7 days ending yesterday), so laptop sessions, no-repo sessions, subagent transcripts and missed weeks never reach it. Prereq 4 (both devices' transcripts) is MISSING (G1). S2 parts (a) and (b), filed under D5, make the same point from sampling.
Question: Which sessions must the detection side see, and by what route do the ones the sweep cannot list get there?
Options: (a) Change nothing: the sweep covers host repo sessions only, the journal line is the only route for everything else, and the AC say so. (b) Widen the sweep's input (carry laptop transcripts to the host or run a sweep per device; list no-repo and subagent transcripts; backfill a missed week). (c) Narrow the milestone's stated scope to host desktop repo sessions and drop the two-device claim from the AC and counters.

#### D2. Two-session promotion rule against slice 0's recurrence data — [HIGH] — members: S1, S5, C11, A1, P1 — sources: sampling, coverage
Root cause: On the slice's own 100 sessions the only capability seen in two or more sessions is mutation testing, the pattern whose status as a gap is disputed; the four other `yes` gaps are one-offs, so the rule has no undisputed proposal source (A1: enforced by nothing, evidence against it). P1 names this step as the earliest preventive decision point. S1 also raises the missing "same workaround" rule and the missing cross-week count, which D3 holds.
Question: What makes a workaround a skill proposal, given that the measured gaps almost never recur within the sample?
Options: (a) Change nothing: keep two distinct sessions and accept that the rule may yield few or no proposals. (b) Change the rule (one sighting of a `yes`-grade gap, an owner pick from the week's finds, or a longer counting window than a week). (c) Seed the queue with the 23 gaps slice 0 already classified (S5), so the build-to-use half of the chain is tested apart from detection.

#### D3. No identity, state or place for the store-wide promotion count — [HIGH] — members: C12, C13, C29, C30, G9 — sources: coverage, grounding
Root cause: The rule is store-wide, cross-project and cross-week, but the `retro` member works one project and one week at a time and writes per-project reports only (G9, DRIFT); nothing defines "the same workaround" or "distinct session", nothing records what was already proposed, declined or built, and the journal read has no cursor. HIGH comes from G9: the count AC 4 needs cannot be made by the member as it works today. The coverage members are MEDIUM.
Question: Where is the count held and made, and what is the key that makes two sightings the same workaround?
Options: (a) A store-wide ledger file (one row per workaround: key, sightings, status) written by a named step, with a stated rule for key and session identity. (b) No stored count: the weekly run lists the week's finds and journal lines, and the owner judges recurrence by eye. (c) Keep the count per project and per week only, and state that cross-project and cross-week recurrence is not counted.

#### D4. Proposal hand-off has no reader — [HIGH] — members: S3, C14, G8, A5 — sources: sampling, coverage, grounding
Root cause: AC 4 puts the `- [ ]` proposal "in the run's notes", but the `retro` member writes only per-project reports (G8, DRIFT), nothing reads the run log's `## Notes`, a cross-project proposal fits no single project's report, and the existing per-project pool has 18 open lines and 0 taken up (A5: attended capacity enforced by nothing).
Question: Where does a proposal land, and what brings it in front of an attended session or the owner?
Options: (a) Per-project retro report `## Pending`, read by attended `/retro` as today, with a stated home for cross-project proposals. (b) A dedicated surface with its own reader (a store-wide proposals file shown at session start, or an issue filed in an attended session from the run's output). (c) Change nothing: run-log `## Notes`, with the owner reading the run log by hand.

#### D5. Sweep detection quality is unmeasured and differs from the slice-0 instrument — [HIGH] — members: S2, S6, C10, A4 — sources: sampling, coverage
Root cause: The sweep is a prose category given to one general-purpose subagent per project reading a whole week for eight categories, not the frozen `digest.py` + classifier that produced 6/100; it has no findability test and no labelled check, so its finds are not comparable with the baseline and low recall reads the same as no demand (A4: enforced by nothing). S2 parts (a) and (b) concern reach and are decided under D1.
Question: Which instrument detects workarounds, and is it checked against a labelled set before its output feeds promotion and the kill?
Options: (a) Change nothing: a new `retro` category, recall unmeasured, stated as such in the counters' coverage. (b) Keep the `retro` category and add an AC that measures it against slice 0's labelled sessions before the kill may read its silence. (c) Run the frozen slice-0 instrument on a schedule as the detector instead of a `retro` category (S6).

#### D6. What the 2027-02-28 kill measures — [HIGH] — members: S7, C24, C25, C36 — sources: sampling, coverage
Root cause: "No skill merged from a sweep proposal by 2027-02-28" is the product of five gates in series plus build latency on an absolute date with no slice ship dates, so it cannot tell absent demand from a stalled gate; it is one-shot and reads a merge, not use; and "from a sweep proposal" disagrees with AC 4's "journal and sweep combined". S7 also covers the read's mechanics (D7) and the adoption threshold (D16).
Question: What does the kill read, counted from when, and does it recur?
Options: (a) Change nothing: silence by 2027-02-28 is a kill whatever caused it. (b) Count the dates from the slices' ship date and read each gate separately (finds, proposals, pickups, merges), so the read names the gate that was zero. (c) Add a later read on use (calls to merged skills) so one early merge does not pass the kill for good, and fix the wording on journal-sourced skills.

#### D7. The dated reads and the kill's removals do not execute as drafted — [HIGH] — members: C23, G4, C44, C46 — sources: coverage, grounding
Root cause: `/decision-retro` judges one by-date per journal entry (two dates in one entry come due only after the later one), unattended it writes a `- [ ]` verdict and asks nothing, entries compete in an oldest-first cap of 10, and the kill's three removals each need an attended session and the owner's merge (G4, DRIFT); AC 7 also does not say what happens to skills already merged.
Question: How are the two dated reads carried, and who performs the kill's removals?
Options: (a) Two decision-journal entries, one per date, with the removals written as an attended checklist the owner runs, and a stated rule for already merged skills. (b) Keep `/decision-retro` for the verdict only and add a separate dated reminder outside its cap for the two reads. (c) Change nothing: one entry, read when it surfaces.

#### D8. Remedy form: a first-party skill is the only outcome — [MEDIUM] — members: S4, A3, C15, C17 — sources: sampling, coverage
Root cause: For all six `yes` gaps the covering tool is an executable or a library, two gaps had an existing tool that went unused, and a marketplace skill is text and scripts with no step that installs a dependency on both devices; AC 4, 6 and 7 offer and count only skills (A3: enforced by nothing, evidence against it for the measured cases). S4 and A3 carry no severity; C15 and C17 are MEDIUM.
Question: What outcomes may a promoted gap have besides a first-party skill?
Options: (a) Change nothing: skill only, and a skill that needs a CLI states the dependency. (b) Add a lighter tier: install an existing CLI or library on both devices plus a one-line pointer, with its own counter and a rule for who installs. (c) Add a check before writing: if a covering tool is already present, the outcome is a pointer or a description fix, not a new skill.

#### D9. Counters: no producer, no home, not comparable, calls under-read — [MEDIUM] — members: C20, C21, C22, G11 — sources: coverage, grounding
Root cause: AC 6 names five counters "reported by the weekly run" without a file or step that produces them; three need cross-run or GitHub state; journal lines (both devices) and sweep finds (desktop) overlap and are not comparable; the call count sees host top-level transcripts only, and whether one skill call is one transcript record is UNVERIFIABLE (G11: matches appear in adjacent pairs).
Question: Who computes each counter, where is it written, and what is each one allowed to claim?
Options: (a) A named script or step with a named output file, a rule for de-duplicating journal lines against sweep finds, and a verified call-record pattern. (b) Cut to the counters the current files can produce without new state (journal lines, sweep finds) and read the rest by hand at the dated reads. (c) Change nothing: counters as drafted, with a prose coverage note each.

#### D10. Journal line: what triggers it and what it may contain — [MEDIUM] — members: C3, C27, C45 — sources: coverage
Root cause: The CLAUDE.md line depends on the session noticing a missing capability, which is what was absent in the measured cases; it gives no rule to tell a gap from deliberate hand work (the mutation-testing pattern); and the free-text line has no limit on what it quotes from personal-data work before it is pushed to a git remote. C45 is LOW; C3 and C27 are MEDIUM.
Question: What exactly does the journal line tell a session to write, and when?
Options: (a) Change nothing: one free-text prose line. (b) Give the line a definition (what counts, what does not, with the deliberate-hand-work case named) and a fixed format that names the capability and bars quoting content. (c) Drop the journal line now and let the sweep be the only source.

#### D11. Third-party and transcript-derived text in the skill-writing session — [MEDIUM] — members: C16, C31, C32 — sources: coverage
Root cause: AC 4 has an attended, full-privilege session read catalog plugins "as reference" and take a proposal built from transcript and journal text as its task, with no stated read route and no guard; "no third-party plugin or MCP server is connected" has nothing holding it now that the catalog tools are allowed and the install-deny hook is not in these AC.
Question: What rule or mechanism governs third-party material and proposal text in the session that writes the skill?
Options: (a) Change nothing: rely on the standing "external content is data" rule and the owner's review of the PR. (b) State a read route and a copy rule in AC 4 (how a plugin is read without adding it, what may be copied) and treat proposal text as data. (c) Drop "read catalog plugins as reference" from AC 4, or restore an install-deny guard for the catalog tools.

#### D12. Size bound for `memory/gaps.md` has no enforcing path — [MEDIUM] — members: C6, G2, C39 — sources: coverage, grounding
Root cause: `memory-bounds-check.py` measures only `<store>/memory/<owner>/<repo>/<file>` and picks bounds by file name, so a store-root file is never checked (G2, DRIFT); enforcing it is a change under `hooks/`, which AC 1 does not name; and with `merge=union` a rotation on one device can bring rotated-out lines back. C39 is LOW.
Question: How is the journal's size bounded, and by what?
Options: (a) Extend the bounds hook to store-root files in a named jarvis-private PR, with a rotation rule that survives union merge. (b) No hook: the weekly run trims or archives the file. (c) Change nothing in mechanism: drop "its own size bound" from AC 1 and accept an unbounded file until the kill date.

#### D13. Which session kinds write the journal, and whether they may — [MEDIUM] — members: C2, C4 — sources: coverage
Root cause: A user-level CLAUDE.md line loads into every session, including the unattended weekly routine whose rules list its only writes and exclude `memory/gaps.md`; and the file sits outside every session's `autoMemoryDirectory`, so whether a worker or unattended session can append without a permission prompt is not established.
Question: Which session kinds are told to write the line, and is the write verified for each?
Options: (a) Carve unattended runs out of the line and add an AC that tests the append in interactive and worker sessions on both devices. (b) Add the write to the unattended whitelist and test all three kinds. (c) Change nothing.

#### D14. Sweep hosted in the `retro` member shares its `- [ ]` pool and removal triggers — [MEDIUM] — members: C8, C28 — sources: coverage
Root cause: Workaround finds are open `- [ ]` lines in the `retro` member's pool, whose noise trigger is more than 40 open lines and whose removal conditions (8 runs with none taken up, usage limits) would remove the sweep with the member; in (B) 15 of 23 gaps were `unsure`, so false flags add lines.
Question: Is the sweep's output and lifetime tied to the `retro` member's?
Options: (a) Change nothing: same member, same pool, same triggers. (b) Same member, but workaround finds go to a separate section or file that the member's noise and removal triggers do not count. (c) A separate registry member for the sweep with its own triggers.

#### D15. `memory/gaps.md` creation and deletion can stop memory sync — [MEDIUM] — members: C5, C34 — sources: coverage
Root cause: A conflict in the store stops sync for every project, and two lifecycle steps of the file are unordered across devices: the CLAUDE.md line can reach devices before the `merge=union` line is on `master` (AC 1 and AC 2 are separate slices), and the kill deletes the file while the other device can still append.
Question: What order of steps creates and removes the journal file?
Options: (a) State the order in the AC: union attribute merged and synced before the CLAUDE.md line; on kill, remove the line first, wait for both devices to restart, then delete. (b) Merge AC 1 and AC 2 into one slice and have the kill empty or archive the file instead of deleting it. (c) Change nothing.

#### D16. Adoption read: threshold and consequence — [MEDIUM] — members: C26, C35 — sources: coverage
Root cause: Three lines from two sessions by 2027-01-31 passes at under 10% compliance (about 35 gap sessions expected on the desktop over eight weeks) and one PM run with two workers can meet it; failing it removes the journal line, the only laptop-visible source, one month before the kill needs proposals. S7 (D6) makes the threshold point from sampling.
Question: What does the adoption read test, and what follows from failing it?
Options: (a) Change nothing: three lines from two sessions, line removed on failure. (b) Raise or reshape the threshold (a share of the gaps the sweep finds, distinct occasions, both devices). (c) Keep the read as a report only: the line stays until the kill date whatever the count.

#### D17. Skill lifecycle fields have no reader after merge — [MEDIUM] — members: C19, C33 — sources: coverage
Root cause: AC 5 puts the usage signal and removal condition in the PR body only; the weekly run reads removal conditions for registry members, not skills; and every merged skill's description is a standing context cost in every session that the fields do not price, on a repo whose `master` is unprotected.
Question: Where do a skill's usage signal and removal condition live, and what reads them later?
Options: (a) Change nothing: PR body, read by the owner at merge. (b) A file the weekly run reads (a row per skill with signal, condition and a context-cost note). (c) A dated decision-journal entry per skill, read by `/decision-retro`.

#### D18. Delivery of a merged skill to both devices is unverified — [MEDIUM] — members: C18, G12 — sources: coverage, grounding
Root cause: The route (merge, CI bump, next start) was not tested by slice 0 for a first-party skill, an open pending action says the marketplace auto-update fails on both machines until a stale entry is removed, and the second device's stub, store and plugin state are UNVERIFIABLE from this pass (G12).
Question: Is delivery checked on both devices before the chain depends on it?
Options: (a) Add an AC: after the first merged skill, confirm the version and the skill on both devices, and clear the pending marketplace action first. (b) Change nothing: assume the existing route works. (c) Check the second device's state once now, before the lock, and record it.

#### D19. What "parked" switches off — [MEDIUM] — members: G5, G7 — sources: grounding
Root cause: AC 8 parks a "weekly external-search member" and a "kept-copy route" that do not exist as a member or as code (G7, MISSING); meanwhile `probe.py sweep` and `probe.py record` run in every weekly run, the registry's `addition-order` still names `external-search` and holds the two later names behind it while it never fires, and registry rule 9 and a `settings.json` allowance still describe the route (G5, DRIFT). Neither row breaks the design; severity judged MEDIUM.
Question: Does parking leave the existing probe hooks and registry rules in place, or remove them?
Options: (a) Change nothing: reword AC 8 to name what exists (the harness and the rules), leave all of it running. (b) Remove `external-search` from `addition-order` so later members are not held, and leave the harness calls. (c) Remove the probe calls, rule 9 and the settings allowance as part of this milestone (closed-path PRs).

#### D20. Slice-0 "continue" result carried to a design that drops its remedy — [no severity given] — members: A2 — sources: coverage
Root cause: (B) counted workarounds "a findable existing tool would have covered" against a threshold frozen for the first design; this design removes existing tools as a route, so demand for first-party skills is unmeasured, and without the two mutation-testing sessions the rate is 4/100, under the continue threshold. Enforced by: nothing. Related to D8, where one option restores an existing-tool outcome.
Question: Does the 6/100 result stand as the go decision for this design?
Options: (a) Accept it as the go decision and record the mismatch in the decision entry. (b) Treat the milestone itself as the measurement of first-party-skill demand and say so in the kill criterion. (c) Re-read the 23 classified gaps for "a first-party skill would have covered this" before the lock.

### L — Low-impact follow-ups
| # | IDs | Item |
|---|---|---|
| L1 | C37 | A session that ends without a Stop leaves its journal line uncommitted until a later session on that device starts. |
| L2 | C38 | `$CLAUDE_CODE_SESSION_ID` does not expand in a quoted heredoc, so a journal line can carry a literal variable name or no id. |
| L3 | C40 | A Stop-time sync that misses the 10-second store lock leaves the line for the next sync, which can be after Monday's run. |
| L4 | C41 | `memory/gaps.md` may be absent; the member's `## Unread` section covers transcripts only, so an unread journal has no place in the report. |
| L5 | C42 | A proposal picked up weeks later can point at transcripts that have aged out. |
| L6 | C43 | Sessions already running keep the old plugin until a restart or a manual marketplace update. |

### Coverage map
| ID | Bucket |
|---|---|
| S1 | D2 |
| S2 | D5 |
| S3 | D4 |
| S4 | D8 |
| S5 | D2 |
| S6 | D5 |
| S7 | D6 |
| C1 | D1 |
| C2 | D13 |
| C3 | D10 |
| C4 | D13 |
| C5 | D15 |
| C6 | D12 |
| C7 | D1 |
| C8 | D14 |
| C9 | D1 |
| C10 | D5 |
| C11 | D2 |
| C12 | D3 |
| C13 | D3 |
| C14 | D4 |
| C15 | D8 |
| C16 | D11 |
| C17 | D8 |
| C18 | D18 |
| C19 | D17 |
| C20 | D9 |
| C21 | D9 |
| C22 | D9 |
| C23 | D7 |
| C24 | D6 |
| C25 | D6 |
| C26 | D16 |
| C27 | D10 |
| C28 | D14 |
| C29 | D3 |
| C30 | D3 |
| C31 | D11 |
| C32 | D11 |
| C33 | D17 |
| C34 | D15 |
| C35 | D16 |
| C36 | D6 |
| C37 | L1 |
| C38 | L2 |
| C39 | D12 |
| C40 | L3 |
| C41 | L4 |
| C42 | L5 |
| C43 | L6 |
| C44 | D7 |
| C45 | D10 |
| C46 | D7 |
| A1 | D2 |
| A2 | D20 |
| A3 | D8 |
| A4 | D5 |
| A5 | D4 |
| P1 | D2 |
| G1 | D1 |
| G2 | D12 |
| G3 | F1 |
| G4 | D7 |
| G5 | D19 |
| G6 | F2 |
| G7 | D19 |
| G8 | D4 |
| G9 | D3 |
| G10 | D1 |
| G11 | D9 |
| G12 | D18 |

### Branch grouping
- Detection, journal (AC 1, AC 2): D10, D12, D13, D15, D16
- Detection, sweep (AC 3): D1, D5, D14
- Promotion and hand-off (AC 4, first half): D2, D3, D4
- Skill build, delivery and lifecycle (AC 4 second half, AC 5): D8, D11, D17, D18
- Measurement and kill (AC 6, AC 7): D6, D7, D9, D20
- Parked route (AC 8): D19
