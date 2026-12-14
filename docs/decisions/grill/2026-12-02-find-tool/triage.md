### F — Fact corrections
| # | IDs | Correction | Evidence |
|---|---|---|---|
| F1 | G1 | `sessions.py` does not read transcript text: it lists sessions (first `cwd`, timestamps, bytes), and one subagent per project reads the transcripts. The draft's "`sessions.py` reads the transcripts" becomes "`sessions.py` lists sessions; subagents read them". The weekly sweep stays possible. | jarvis-private `skills/retro/sessions.py:57-69`, `:110`; `skills/retro/SKILL.md:21`, `:25` |

### D — Decision clusters

#### D1. Guard admits almost no real candidates — [CRITICAL] — members: S1, C11, A2, G3, G4, C74, S6 — sources: sampling, coverage, grounding
Root cause: AC4 reuses a guard that refuses fetcher-launched servers (`npx`, `uvx`, `pipx`, `docker`), URL and bundle servers, any runtime dependency, copies over 300 files or 400 000 bytes, and has no `skill` kind. Those are the forms real MCP servers ship in. The pass rate on real candidates is unmeasured: the harness has no production run and slice 0 does not sample it. S1 adds that AC7 denies the same launchers, so nothing replaces the installs that work today (see D6).
Question: Does the in-session route keep the existing guard unchanged, and if so, what is the route for a candidate the guard cannot admit?
Options: (a) Keep the guard as is and add a guard pass-rate sample on real candidates to slice 0, with a threshold that decides whether AC4 stands. (b) Widen the guard (runtime dependencies, fetcher launchers, a `skill` kind), which is an edit to closed-path files and to the 2026-11-30 probe decision. (c) Keep the guard as is and add the first-party route from S6: a recurring workaround becomes a jarvis-private skill by branch and PR, and third-party search is the fallback. (d) Change nothing: accept that most searches end in a refusal.

#### D2. Kill conditions are silent when the mechanism never fires — [HIGH] — members: C39, C40, C41, C42, C65, G31, C27, C66 — sources: coverage, grounding
Root cause: All three AC9 conditions need activity to become true, so zero activity reads as "not killed". The read is one date about four weeks after slice 0 is due. `/decision-retro` does not read a gap journal, counters or a hook log today, and no hook log exists. Unattended it handles at most 10 due entries and opens nothing. The "more than half unused" condition turns on one tool when one to three are connected. A gap line with no outcome yet counts toward "≥3 noticed, 0 used". Nothing lists what a kill removes.
Question: What does the 2027-02-28 read conclude when little or nothing has happened, and what does it read from?
Options: (a) Add a silence condition (for example, fewer than N journal lines by the date counts as a kill or a forced re-decision), define the hook log and where it syncs, and list what a kill removes. (b) Move the read date later, or add a second read, so that trial periods and weekly runs fit between slice 0 and the read. (c) Change nothing: silence reads as "not killed" and `/decision-retro` returns `too-early`.

#### D3. No working path from a guard pass to same-session use or a trial — [HIGH] — members: C47, C51, G5, A3, C6, C4, G13 — sources: coverage, grounding
Root cause: The probe deletes its folder, copy and marker when its single run ends, so nothing remains to use in the session (step 6) or through a trial (step 8). The steps form a circle: a trial needs use, use needs an install, AC7 allows an install only for a listed or marked package, the list needs the trial elapsed, and the marker is already deleted. Three of the four routes in matrix 0(A) are closed to agents by the design itself or write `enabledPlugins` in `settings.json`, which AC5 forbids. The matrix does not vary session surface, although plugin MCP servers do not connect on reload without an interactive terminal.
Question: By what route does a guard-passed candidate become usable in the session that found it and stay usable through its trial?
Options: (a) Name one trial route (for example, a kept pinned copy loaded by nested `claude -p --mcp-config` on each use), exempt it in AC7, and narrow matrix 0(A) to that route across session surfaces. (b) Drop same-session use: the session journals the gap and probes, and the tool arrives only through the list. (c) Allow a session-scope install after a guard pass, accepting that it writes a settings file, and amend AC5. (d) Change nothing: slice 0(A) runs as drafted and the route is chosen from its result.

#### D4. An admin credential is not bound by the required check — [HIGH] — members: S2, C22, A4, G18, G20, G19, G2 — sources: sampling, coverage, grounding
Root cause: With "Include administrators" off, or the owner as bypass actor, GitHub exempts the owner's credentials, and agent sessions merge and push with those credentials. What then holds an agent merge is a local hook that reads command text and a soft_deny clause. Auto mode already allows agents to merge jarvis-private PRs (`settings.json:135`), so `CLAUDE.md` line 45 is not what restricts merging today. Three prerequisites are unverified: the repo's current protection state (G2), which identity the agent's merge uses (G18), and whether a ruleset with a bypass actor is available on GitHub Pro (G19).
Question: What makes the AC6 check binding on the account the agent merges with?
Options: (a) Give agents a separate non-admin identity (machine user or GitHub App) for merges, and keep the owner bypass for the memory-sync push only. (b) Turn "Include administrators" on and move the memory-sync push to a route that passes protection. (c) Keep the admin exemption and state in AC6 that the check is advisory for agents, enforced by the local hook. Under any option, verify G2, G18 and G19 before the lock.

#### D5. The detector-2 member cannot run as drafted under the weekly-retro rules — [HIGH] — members: C61, G27, C30, G28, C31, C60, C78 — sources: coverage, grounding
Root cause: AC8 has an unattended member open PRs, while the routine's hard limits say "no issue, PR, merge" in a closed-path file, and AC4 says unattended runs go no further than the probe. The registry holds a new member: the pool cap of 6 is already claimed, and a later entry waits for the previous one to fire plus 4 fired runs, so few or no runs exist by 2027-02-28. The member repeats the `retro` member's categories on the same transcripts at the 20-subagent limit. Its finds feed no search. The entry lacks the removal condition and triggers the registry requires.
Question: Who does the weekly sweep and the duplicate merging, and with what powers?
Options: (a) Extend the existing `retro` member's output with a workaround category and write proposals as `- [ ]` notes for an attended session to turn into PRs. (b) Add a new member, with the owner changing the pool cap, the addition order and the "no PR" limit by hand. (c) Move detector 2 out of the weekly routine into an attended `/retro` run. (d) Drop detector 2 and the duplicate-merge PRs from this milestone.

#### D6. Hook 7 denies installs that are allowed today and misses other routes — [HIGH] — members: C28, G25, C58, C29, G24, C57 — sources: coverage, grounding
Root cause: AC7 denies `pip install <name>`, `npx -y` and `uvx` for anything not on a list that holds only plugins and MCP servers, so ordinary project libraries have no route. `pip install` of a PyPI package by name is allowed by the 2026-11-10 decision. The "probe marker" exemption selects nothing: the marker is deleted with the probe folder and names a git commit, not a package. The deny pointer turns a refused library install into a web search and a probe. The deny list leaves open `claude mcp add-json`, a written `.mcp.json`, nested `--mcp-config`, and other fetchers (`bunx`, `pnpm`, `yarn`, `deno`, `docker`, `podman`, `go`).
Question: What exactly does hook 7 deny, and what is its exemption keyed on?
Options: (a) Narrow it to persistent tool installs (`claude mcp add`, `add-json`, `claude plugin install`, `.mcp.json` writes) and leave package fetchers to the existing auto-mode rules. (b) Keep the fetcher denials, but only when the command launches an MCP server or plugin, with a persistent exemption record that replaces the marker. (c) Drop hook 7 from this milestone. (d) Keep AC7 as drafted, superseding the 2026-11-10 `pip install` allowance.

#### D7. Counts and the capture–recapture estimate do not measure what AC8 and AC9 need — [HIGH] — members: C33, G29, C34, G30, C32, G15 — sources: coverage, grounding
Root cause: The two detectors are not independent and do not cover one population: detector 2 runs on the desktop only, over local transcripts that show detector 1 firing, by sampling, and no key matches a gap across the two. No code yields per-tool call counts or a session-kind label. Probe runs leave no transcript, so their use counts as zero. "Less-used" removes the newer tool of a pair by construction. The bundle list is not the whole set of connected tools: `github`, `obsidian` and `frontend-design` are registered per device outside any manifest.
Question: Which counts does the milestone commit to, over which devices and which tools?
Options: (a) Drop capture–recapture and report the two detector counts separately with their stated coverage. (b) Keep it and add what it needs: a match key in the journal line, a device-independent data source, counters built as a slice, and a stated bias caveat. (c) Count only tools on the list on the host device and say so in AC8 and AC9, with an equal-exposure rule for the duplicate comparison. (d) Change nothing.

#### D8. A `dependencies` version is not the commit the guard read — [HIGH] — members: S5, C19, A5, G10, C16 — sources: sampling, coverage, grounding
Root cause: AC5's "exact pinned versions" resolve as semver against `<plugin-name>--v<version>` git tags in the third party's repository. A force-moved tag delivers a new commit, and a missing tag fails the install or falls back to the marketplace's current copy. The probe pins a 40-character SHA. A commit pin exists only as `sha` on a marketplace entry's source in `marketplace.json`, which AC5 and AC6's "the PR changes only the list" do not name. `mcpServers` shapes the guard refuses (URL, bundle, fetcher command) are valid in `plugin.json`.
Question: Which file and field carry the pin that both the CI check and the devices use?
Options: (a) One `marketplace.json` entry per kept tool with a `sha` source, as in S5, and a PR for each upstream update. (b) Vendor the guard-read copy into jarvis-private and serve it by relative path. (c) Keep `dependencies` with `=x.y.z` and accept tag-level trust, with the CI check comparing the tag's commit to the guard-read SHA at merge time only.

#### D9. The reading session also probes, installs and merges — [HIGH] — members: S3, C36, G7, S4 — sources: sampling, coverage, grounding
Root cause: The 2026-11-30 decision (D13) keeps the acting session away from web text and rejected a single session with an instruction because "an instruction is not a boundary". `/find-tool` reads search results and READMEs, then probes, uses the candidate in the live session on one guard pass, opens the PR and merges, all in one session. That session holds user settings, secret-named environment variables and the project directory, which the probe run strips.
Question: Does `/find-tool` keep the read/act split of D13?
Options: (a) Keep the split: the session writes a journal line only, and the not-yet-built external-search member (jarvis-private#210, #214) takes the journal as input, as in S4. This removes in-session search, probe and install, matrix 0(A) and hook 7, and closes a gap a week later at best. (b) Split inside the skill: a subagent or nested process reads the web and returns only source and commit, and a separate context acts. (c) Reverse D13 for `/find-tool` with a recorded decision and rely on the guard.

#### D10. The trigger depends on the agent noticing an absence — [HIGH] — members: S7, C1, A1, C2 — sources: sampling, coverage
Root cause: Steps 3 to 8 start from one CLAUDE.md line, a carrier the repo rates "probabilistic (prompt-level)". The thing to notice has no tool call to hang a check on, and an unattended run has no user to say so. Nothing measures live trigger recall: slice 0(B) measures past gap rate. The sign has no threshold, so ordinary scripting can match it, and each firing costs a search plus up to two 540 s Opus calls.
Question: What carries the trigger, and how is its recall measured before the slices that depend on it are built?
Options: (a) Keep the prose line and add a recall measurement to slice 0, such as replaying known-gap tasks with the line present. (b) Make the weekly sweep the primary trigger and the in-session line a secondary one. (c) Add a mechanical trigger on a concrete signal, such as a script written for a capability class, with a stated threshold. (d) Change nothing.

#### D11. Master protection changes other pushes and merge flows — [HIGH] — members: C24, G17, C64, G21 — sources: coverage, grounding
Root cause: The `plugin-version` job pushes the version bump to master as `github-actions[bot]`. Under the protection AC6 describes that push is rejected, and a plugin change without a bump never reaches a device. With protection on, `/implement` switches to its protected-branch row and merges LOW and MEDIUM PRs itself, which goes beyond list PRs. The owner's manual steps have no order relative to these, and the text "no branch protection possible" stays in reference settings.
Question: How do the bump job and `/implement` behave once master is protected, and in what order are the steps done?
Options: (a) Add the bump job as a bypass actor or move the bump into the PR, state the `/implement` behaviour in AC6, and order the manual steps. (b) Protect a path or a separate list repository instead of all of master. (c) Do not protect master: keep the check as a non-required status that the agent reads before merging.

#### D12. Probes run in sessions the standing allowance does not cover — [HIGH] — members: C46, G8, C49, C13 — sources: coverage, grounding
Root cause: The probe allowance covers only the session the weekly-retro scheduled task starts ("Not covered: any other session"), and there a probe starts only after `plan` exits 0. AC4 lets any session, including any unattended run, probe. The probe runs third-party code with the user's rights outside a sandbox, where the secrets-manager token can be decrypted by any of his processes, and the new contexts include the project that drives a physical robot arm.
Question: Which sessions may run a probe?
Options: (a) Only the weekly-retro session: other sessions journal the gap and stop. (b) Extend the allowance to attended sessions only, by an owner edit to `agent-boundaries.md` and its carriers, with named project exclusions. (c) Extend it to all sessions as AC4 drafts, by the same owner edits. (d) Require a sandbox for any probe outside the weekly session.

#### D13. Slice 0 has no decision rule and does not measure the limiting steps — [HIGH] — members: P1, C62, C43, C44 — sources: coverage
Root cause: Only the zero case of 0(B) has a stated reading and 0(A) has no threshold, while AC1 to AC9 are drafted before the ceiling is known. The premortem names this as the earliest preventive point: slice 0 does not measure the guard's pass rate or use after the probe run. The rule of three assumes a simple random sample and a classifier that misses nothing. Nine strata of about 11 bound each stratum near one in four. The unattended strata have almost no transcripts.
Question: What does slice 0 measure, and which results stop or reshape AC1 to AC9?
Options: (a) Lock only slice 0 now, with go/no-go thresholds for each measurement, and lock AC1 to AC9 after it reports. (b) Lock everything now, with slice 0 extended (guard pass rate, post-probe use, classifier recall) and a stated threshold per measurement that reopens named criteria. (c) Change nothing.

#### D14. The trial outcome is graded and recorded by the agent that chose the candidate — [HIGH] — members: C45, C5, C23, G22 — sources: coverage, grounding
Root cause: No actor or trigger is named for the keep decision: `result` writes only the due date and never `kept`. "Signal met" is a caller argument from the session that picked the candidate, against the rule that the loop does not grade its own probe in the same session. The CI check reads "trial period elapsed" from a report the agent writes and memory-sync pushes to master unreviewed. The agent chooses the period, and one day is valid.
Question: Who decides keep, on what evidence, and what does the CI check trust?
Options: (a) The owner makes the keep decision, and CI reads a fixed minimum period from dates it can verify itself, such as the report's commit date. (b) A different session makes it from usage counts, with a fixed minimum period set in the check and not in the report. (c) Change nothing: the same agent reports and decides.

#### D15. The bundle's home can disable the plugin that carries the guard hooks — [HIGH] — members: C20, G11, G9 — sources: coverage, grounding
Root cause: No bundle or dependency list exists today. The marketplace has one plugin, `jarvis`, with every skill and hook. A dependency declared in a plugin's `plugin.json` that fails to resolve makes that plugin fail to load. AC5 does not say whether the list goes into `jarvis` or a new plugin. The bump job also rewrites the same `plugin.json`.
Question: Which plugin holds the list?
Options: (a) A new, separate plugin in the jarvis-private marketplace holds the list, so a failed entry disables only that plugin. (b) The list goes into `jarvis`, with a CI resolve test before merge. (c) No dependency list: each tool is its own marketplace entry (see D8).

#### D16. A single model read is the pass — [HIGH] — members: C12, C14, C25 — sources: coverage
Root cause: A guard pass is one Opus read with no tools, the harness has no production run, and its isolation prediction (confidence 0.5) is read on 2027-01-31. A probe run counts as passed on a non-empty result, not on the capability being exercised. As a required check the verdict can differ between runs on one commit and can be re-run until it passes.
Question: What counts as a pass, in the session and in CI?
Options: (a) Change nothing: one read, and a non-empty result. (b) Require the probe task to exercise the stated capability with a checkable output, and make the CI verdict a recorded one that is not re-run on the same commit. (c) Hold the in-session and CI use of the guard until the harness has production runs and the 2027-01-31 prediction is read.

#### D17. No person between a search result and code on both devices — [HIGH] — members: C17, G12 — sources: coverage, grounding
Root cause: The standing decision (D15, 2026-11-30) keeps an install as a registry entry with its own usage signal and removal condition plus a PR to the reference config, copied to the second device by hand. AC5 and AC6 replace that with agent merge and auto-update, so the path from a web search result to code loaded in every session on both devices has no human step.
Question: Is a human step kept anywhere on the path to both devices?
Options: (a) The owner merges list PRs, and CI is advisory. (b) Agent merge as drafted, with D15 superseded by a recorded decision. (c) Agent merge delivers to one device, and the second gets the tool by the existing manual route.

#### D18. The CI guard run is not specified enough to build — [MEDIUM] — members: C21, G16, C26, C55, C54, C63 — sources: coverage, grounding
Root cause: `probe.py` strips every `_KEY`, `TOKEN` and `SECRET` variable and relies on a stored login a runner lacks, and changing it is a closed-path edit. Workflows today set up Python only, with no `claude`. AC6 does not say which PRs the check runs on: a path filter leaves other PRs pending, and running everywhere passes PRs it did not examine. The check takes a secret while reading PR-controlled input, against the repo's "no secret" precedent. PRs that change the workflow, the form check or the hook are not list PRs. An API key and a paid plan add an agent-driven billing surface, against "money" on the forbidden list.
Question: How does the CI check authenticate, when does it run, and who pays?
Options: (a) An API-key route in CI by an owner edit to `probe.py`, `pull_request_target` from master, a trivial pass for non-list PRs, CODEOWNERS or owner merge for gate files, and a spend cap. (b) No model in CI: CI checks form only, and the guard result comes from a signed or recorded local run. (c) Run the check on a self-hosted runner on the desktop with the stored login.

#### D19. The gap journal does not fit the memory store's rules as drafted — [MEDIUM] — members: C7, C8, C9, C10, G32 — sources: coverage, grounding
Root cause: A new memory `.md` file falls under the 8 000-byte bound and is not union-merged. Each union rule names one file, in a root `.gitattributes` outside what memory-sync commits. Steps 3 and 7 both write while AC8 says one line per gap, so under union an edited line and a concurrent append both survive, and without union they conflict. A conflict stops memory sync for every project. Projects not set up for sync keep the lines on one machine. Whether the journal is per project or store-wide is unstated.
Question: Where does the journal live and what is its line model?
Options: (a) A new store-wide file with its own union rule and bounds exemption, append-only, with separate "noticed" and "outcome" lines joined by a gap key. (b) Lines in each project's existing `decisions.md`. (c) A file outside the memory store, such as a jarvis-private issue or a per-device log collected weekly.

#### D20. The harness is single-probe and the design makes it concurrent and on demand — [MEDIUM] — members: C50, G6, C15, C48 — sources: coverage, grounding
Root cause: Every `setup` deletes all marked probe folders under the shared root with no in-use check, so one session's setup deletes another's running probe. "One probe at a time" is prose. Sweep and report files in the store share paths across devices and are not union-merged, so two devices probing on one day can conflict and stop sync. The weekly "one probe per run" cap does not carry over to an on-demand skill.
Question: How are concurrent and repeated probes bounded?
Options: (a) A lock file plus per-session probe folders and per-device report names, with a cap per gap and per week: owner edits to closed-path files. (b) Probes only in the weekly session (see D12), so the harness stays as is. (c) Change nothing: prose ordering only.

#### D21. Nothing is specified after the merge — [MEDIUM] — members: C56, C53, C18, G14 — sources: coverage, grounding
Root cause: Auto-update runs in an interactive session after a delay of up to ten minutes and loads at the next launch. The second device's auto-update setting and version are unverified. A guard pass is permanent, with no re-run when the upstream moves, and the list has no place for a tool's usage signal and removal condition. Removing an entry does not uninstall it: dependencies stay until `claude plugin prune`, which has no session form.
Question: What does the design promise about arrival, re-checking and removal on each device?
Options: (a) State the real arrival timing in AC5, add a per-entry removal condition and re-check on every pin change, and add a prune step to the device routine. (b) State these as known limits and leave them out of scope. (c) Change nothing.

#### D22. No check on who the candidate is — [MEDIUM] — members: C37, C38, C52 — sources: coverage
Root cause: AC3 records the search-result URL while the probe takes a git source and commit, and the step between them is the agent's inference. The lookalike check was declined with a reopen condition that names unattended runs adding dependencies. Any full SHA is accepted, including one pushed minutes earlier. A third-party plugin whose manifest name is `jarvis` collides with the plugin carrying the guard hooks, and AC6's form check has no name check.
Question: Which identity checks does a candidate pass before the probe and before the list?
Options: (a) Add a minimum commit age, a recorded page-to-repository link, and a name-collision check to the AC6 form check. (b) Add the name-collision check only. (c) Change nothing.

#### D23. The search step has no local check first and its recall is unmeasured — [MEDIUM] — members: C3, C35, G26 — sources: coverage, grounding
Root cause: The chain goes from the sign to an external search without first checking what is installed, listed, already journaled or already refused. `SearchPlugins` and `SuggestPluginInstall` are denied, so catalogs are read with WebFetch. The search backtest has not run, so "no tool exists" and "the search missed it" look the same in the journal.
Question: What does the skill check before searching, and with which tools does it search?
Options: (a) Add a local-first step (installed, listed, journaled, refused) and keep WebFetch-only search, with the journal recording which catalogs were read. (b) Also lift the deny on the native search tools for this skill. (c) Add a search-recall measurement to slice 0. (d) Change nothing.

#### D24. Two new gates are proposed without the repo's three answers — [MEDIUM] — members: C59, G23 — sources: coverage, grounding
Root cause: jarvis-private `CLAUDE.md:50-56` requires, before any new CI gate, hook, guard or required check is proposed, a linked incident that already happened, the cost of a miss and the cost of the check. AC6's required check and AC7's hook have none, and slice 0 counts gaps, not unsafe installs.
Question: Are the three questions answered for AC6 and AC7 before the lock?
Options: (a) Answer them in the proposal now, and drop a gate that has no linked incident. (b) Defer both gates until an incident exists. (c) Record an explicit exception to the rule for this milestone.

### L — Low-impact follow-ups
| # | IDs | Item |
|---|---|---|
| L1 | C67 | No validator for the journal line's format, unlike `decisions.md`. |
| L2 | C68 | Guard plus run can take about 18 minutes inside the task that triggered it. |
| L3 | C69 | A tool that needs an API key is delivered before any key route exists (AC10 is needs-research). |
| L4 | C70 | If the hook slice ships before the list slice, every covered command is denied. |
| L5 | C71 | The hook reads the installed plugin's list, which lags master. |
| L6 | C72 | Whether the hook fails open or closed on a parse error is unstated. |
| L7 | C73 | An upstream repository deleted or rewritten after the probe makes the pinned commit unreachable at the CI re-run. |
| L8 | C75 | A change to vendored server code alone is outside the bump job's watched paths. |
| L9 | C76 | The two devices update at different launches and briefly disagree on the list. |
| L10 | C77 | Two list PRs open at once each pass against master, and the combined list is never checked. |

### Coverage map
| ID | Bucket |
|---|---|
| S1 | D1 |
| S2 | D4 |
| S3 | D9 |
| S4 | D9 |
| S5 | D8 |
| S6 | D1 |
| S7 | D10 |
| C1 | D10 |
| C2 | D10 |
| C3 | D23 |
| C4 | D3 |
| C5 | D14 |
| C6 | D3 |
| C7 | D19 |
| C8 | D19 |
| C9 | D19 |
| C10 | D19 |
| C11 | D1 |
| C12 | D16 |
| C13 | D12 |
| C14 | D16 |
| C15 | D20 |
| C16 | D8 |
| C17 | D17 |
| C18 | D21 |
| C19 | D8 |
| C20 | D15 |
| C21 | D18 |
| C22 | D4 |
| C23 | D14 |
| C24 | D11 |
| C25 | D16 |
| C26 | D18 |
| C27 | D2 |
| C28 | D6 |
| C29 | D6 |
| C30 | D5 |
| C31 | D5 |
| C32 | D7 |
| C33 | D7 |
| C34 | D7 |
| C35 | D23 |
| C36 | D9 |
| C37 | D22 |
| C38 | D22 |
| C39 | D2 |
| C40 | D2 |
| C41 | D2 |
| C42 | D2 |
| C43 | D13 |
| C44 | D13 |
| C45 | D14 |
| C46 | D12 |
| C47 | D3 |
| C48 | D20 |
| C49 | D12 |
| C50 | D20 |
| C51 | D3 |
| C52 | D22 |
| C53 | D21 |
| C54 | D18 |
| C55 | D18 |
| C56 | D21 |
| C57 | D6 |
| C58 | D6 |
| C59 | D24 |
| C60 | D5 |
| C61 | D5 |
| C62 | D13 |
| C63 | D18 |
| C64 | D11 |
| C65 | D2 |
| C66 | D2 |
| C67 | L1 |
| C68 | L2 |
| C69 | L3 |
| C70 | L4 |
| C71 | L5 |
| C72 | L6 |
| C73 | L7 |
| C74 | D1 |
| C75 | L8 |
| C76 | L9 |
| C77 | L10 |
| C78 | D5 |
| A1 | D10 |
| A2 | D1 |
| A3 | D3 |
| A4 | D4 |
| A5 | D8 |
| P1 | D13 |
| G1 | F1 |
| G2 | D4 |
| G3 | D1 |
| G4 | D1 |
| G5 | D3 |
| G6 | D20 |
| G7 | D9 |
| G8 | D12 |
| G9 | D15 |
| G10 | D8 |
| G11 | D15 |
| G12 | D17 |
| G13 | D3 |
| G14 | D21 |
| G15 | D7 |
| G16 | D18 |
| G17 | D11 |
| G18 | D4 |
| G19 | D4 |
| G20 | D4 |
| G21 | D11 |
| G22 | D14 |
| G23 | D24 |
| G24 | D6 |
| G25 | D6 |
| G26 | D23 |
| G27 | D5 |
| G28 | D5 |
| G29 | D7 |
| G30 | D7 |
| G31 | D2 |
| G32 | D19 |

### Branch grouping
True count: 24 decision clusters.
- Ceiling, trigger and search (AC0, AC1, AC2, AC3): D13, D10, D23
- Probe and same-session use (AC4, chain steps 5 to 6): D1, D3, D9, D12, D16, D20, D22
- Install hook (AC7): D6, D24
- Persistence and delivery (AC5): D8, D15, D17, D21
- Merge gate and master protection (AC6): D4, D11, D14, D18
- Counting and kill read (AC8, AC9): D2, D5, D7, D19
