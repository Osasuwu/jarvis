### F — Fact corrections
| # | IDs | Correction | Evidence |
|---|---|---|---|
| — | none | No raw item passes the F test (exactly one correct fix, no change to what the design does). Every grounding DRIFT here leaves a choice open, so each one is in a D cluster. | — |

### D — Decision clusters

24 clusters. That is over the cap of 12, so a branch grouping follows the coverage map. Items that carry no severity in the raw files (S4–S7, A1–A5, P1) do not raise a cluster's max severity; where a cluster's rank rests on a grounding judgment, the line says so.

#### D1. Third-party code on the main PC is not bounded by the guard — [CRITICAL] — members: S1, C58, C57, C60, C16, C18, C19, C59, A3, S6 — sources: sampling, coverage
Root cause: an installed plugin or MCP server runs as a process with the principal's full user rights, outside the sandbox and the permission rules, so "read the code, pin, remove" and the whitelist's ban on secrets bind the agent and not that process; data that leaves the machine cannot be taken back.
Member points: S1/C58 the action is not reversible and the host holds tokens, `.env` files and the personal-data hub; C57 the guard reads hooks and server only, not monitors, `bin/`, LSP servers, skill text or URL-only servers, and "anything reversible" also covers non-plugin packages; C16 what executes is resolved after the read (dependencies, server command); C18 the pin is a movable branch or tag outside the community catalog; C19 removal leaves dependencies, a 14-day cache and marketplace entries; C60 removal is the session's last act and fails when the session dies; C59 the install changes every session on the device at an hour nobody chose; A3 enforced by nothing outside the agent; S6 is the alternative: keep scan, match, dedup and classification unattended and read-only, and run the probe in a session with none of the host's credentials or in the next attended session.
Question: may an unattended session install and run third-party code on the routine host at all, and if so, under what containment?
Options: (a) no unattended install: steps 1–4 stay unattended and read-only, the probe is offered at the start of the next attended session (S6, attended variant); (b) the probe runs only in a session that holds none of the host's credentials (S6, cloud variant; depends on billing and has no local `gh` auth); (c) keep the unattended install on the host, with the guard widened to every executable or instructing surface, a commit-level pin, and a removal check that does not depend on the probing session surviving.

#### D2. The Telegram rule makes failure, skip and quiet look the same — [HIGH] — members: C31, C5, C68, C32, C33, C4, G6, C89, C88 — sources: coverage, grounding
Root cause: Telegram carries finished probes only and nothing on a quiet week, so the one channel the principal reads cannot tell a failed send, a skipped or dead run, an empty scan and a quiet week apart, and states only he can clear get no message.
Member points: C31 notifications on this setup silently no-opped, then failed three weeks running; C5 a scan that fetched nothing ends like a scan that found nothing; C68 classifier refusal, stalled prompt, leftover plugin, full cap and urgent security finding all get no message; C32 "only finished probes, at most one" collides with "member removal, one Telegram line"; C33 the message is written before the kept change has merged, so "finished" can be reported for a change that never lands; C4 with per-member frequencies a missing report file no longer means a missed run, and no other run record is named; G6 whether the send works from the routine host is unverified, and no unattended send is on record as succeeding after the October fix; C89 a session that dies mid-probe leaves neither a finished probe nor an issue; C88 the cap is per sender, and the channel already carries CI and release notices.
Question: what does the Telegram channel carry besides finished probes, and what record shows that each member ran?
Options: (a) change nothing: finished probes only, silence otherwise; (b) add a fixed-size heartbeat or run-status line (ran / failed / blocked on the principal) inside the one weekly message, plus a per-member run record; (c) keep quiet weeks silent but add a separate message class for states only the principal can clear, and send "finished" only after the merge is confirmed.

#### D3. The prediction and goal are not falsifiable as worded and trigger nothing — [HIGH] — members: C44, C76, C78, C86, C45, C84, C46, C47, C91 — sources: coverage
Root cause: the measurement ACs fix thresholds before the baseline exists, count things the loop itself produces and labels, and name no consequence for a failed reading.
Member points: C44 "≥1 closed issue" is met by the loop dropping its weakest finding and "≥1 kept new direction" by one plugin the loop classified itself; C76 "both zero → the loop is wrong" stops, removes or rolls back nothing; C78 the goal is a monthly rate, the prediction a single count at half that rate, and nothing measures after 2027-01-31; C86 the verdict is undefined when exactly one count is zero; C45 nine weeks, an unbuilt milestone and one probe per run give a small sample, and `decision-retro` can answer `too-early`; C84 a 4-run member judgment takes 4–8 weeks, so at most one add-and-remove cycle is visible by the read date; C46 thresholds are locked before the first ticket measures the baseline; C47 baseline and outcome are classified by different instruments; C91 nothing orders the baseline ticket before the first run, and the baseline window contains this request.
Question: how are the goal and the prediction worded so that they come out false when the loop is wrong, and what happens on a false reading?
Options: (a) change nothing; (b) rewrite the prediction: counts the loop cannot satisfy by itself (the principal's verdict on each kept direction; closed-as-done, not dropped), a defined verdict for every outcome, a named consequence, and a later read date or repeated reads; (c) lock only the baseline ticket now and set thresholds and prediction after the baseline is recorded.

#### D4. "What the gates let an agent merge alone" is not a boundary — [HIGH] — members: S2, C24, C62, C20, A2, G17, C71, C82 — sources: sampling, coverage, grounding
Root cause: the design delegates the limit on merging to each repo's gates, and those gates do not separate agent-mergeable from human-held work for the identity the routine runs under.
Member points: S2/C24 in jarvis the HIGH hold does not bind an admin-authored PR, the tier starts from a `Risk:` line the agent writes, and agent sessions act under the operator's token; S2/C62 jarvis-private has no branch protection, advisory CI, an allow rule for agent merges, and holds SOUL.md, the hooks, the skills and the whitelist's own text, so the loop can merge changes to its own limits; C20 the same repo's README and merge step word the merge as by hand, so under that reading every kept skill or rule change lands in the principal's queue; A2 enforced by branch protection in three public repos only; G17 only jarvis has a `risk-tier` check; C71/S2 redrobot is another owner's shared repo driving a robot arm, its gate set is unreadable and a HIGH merge there asks the user, which unattended is a stall; C82 two of six repos have no documented gates.
Evidence note: C20 and C62 read jarvis-private in opposite directions. Grounding row P11 (MATCH) cites both: `jarvis-private/settings.json:131` allows `gh pr merge` by an agent session, while `jarvis-private/README.md:37` and `CLAUDE.md:45` word that merge as by hand. Both findings stand on real text; which one governs the unattended run is part of the decision.
Question: what bounds the loop's merges, per repo, and which paths and repos are outside its reach?
Options: (a) change nothing: rely on each repo's existing gates; (b) the loop never merges: every kept change is a PR in the principal's queue; (c) the loop merges under its own explicit limits written into the whitelist: a repo allow-list (redrobot and undocumented repos out), a risk ceiling, and a forbidden-path list covering the registry, removal conditions, rules files, hooks and settings.

#### D5. Self-extension without a yes: no write path, and a standing actor from web text — [HIGH] — members: C39, C74, C41, C75, G1, G11, G12, C85 — sources: coverage, grounding
Root cause: the registry and the routine prompt exist in no repo file today, and "adding a member is a probe, no yes" lets the loop create a permanent unattended actor under an approval given before that actor existed.
Member points: G1/G11 the routine's prompt, schedule and member list are in no file of either repo, and no registry or code reading one exists; C39/G12 a member is a skill in jarvis-private (merge by hand), and a task changing its own prompt needs an approval per call; C74 a new member is instructions found on the web turned into a skill that runs every week with the whitelist's rights, and the guard does not read skill text; C75 the whitelist is pre-approved before the actors it covers exist, unlike the CI-fixer exception, which is bound to one fixed prompt file; C41 the add is made permanent on a one-session signal, before any 4-run evidence exists; C85 the pool has no size limit.
Question: where does the registry live, and who may add a member to it?
Options: (a) the registry is a repo file and every add is a PR the principal merges (an add needs a yes); (b) the loop adds members without a yes as a trial, bounded by a pool size limit, with permanence only after the member's own 4-run evidence; (c) as drafted: add is a probe, no yes, with the write path still to be built.

#### D6. The starting members cannot produce routable output unattended — [HIGH] — members: S3, C25, G14, C65, G4, C30, G5, C66 — sources: sampling, coverage, grounding
Root cause: the design routes "kept changes" and "unfinished findings → issues" from members whose unattended contracts are report-only, or which have no unattended mode, or which do not exist as a skill.
Member points: S3/C25/G14 unattended `retro`, `decision-retro` and `review-retro` write report files only and leave `- [ ]` lines for an attended run; the one run so far left 79 unchecked lines; C65/G4 `improve-codebase-architecture` stops on a question to the user, gates issues on a research artifact, and has no path-skip input; C30/G5 no `security-review` skill exists, and the built-in command reviews a branch diff that is empty in a routine on the default branch; C66 "finishes the work itself" for `decision-retro` means edits to rules carriers, against that member's own rule that edits wait for the user; S3 the ACs check that members run, not that any output is consumed.
Question: for each starting member, what is its unattended output and where does it go?
Options: (a) change the member contracts: each gets an unattended mode that emits issues or PRs under the whitelist; (b) keep the report-only contracts and add a consumption step (pending lines surfaced at the start of an attended session), with the internal side out of the "kept changes" count; (c) start with fewer members: only those that already run unattended, with `improve-codebase-architecture` and `security-review` deferred until each has a defined unattended mode.

#### D7. Step 2 matches against inputs that are not what the design says — [HIGH, by grounding judgment on G7; coverage members are MEDIUM] — members: C9, G7, C29, G15, G2, C6 — sources: coverage, grounding
Root cause: the matching inputs named in step 2, and the "sources the principal does not read" premise of step 1, have no record behind them.
Member points: C9/G7 the hub README is an inventory of data sources and caveats, with no list of areas of life, so that arm has nothing to match against as specified; C29/G15 friction is one machine's transcripts, read by sampling, and the principal works on two machines; G2 a retro report exists only for repos with top-level sessions on the host in the window, lands in the store only when the project directory already exists there, and holds candidate changes with a quote as evidence, not friction as such; C6 nothing records what the principal reads or already knows, and the first named source is the Claude Code changelog.
Question: what does step 2 match against, and how is "the principal does not read / does not know this" established?
Options: (a) change nothing: use retro reports and the README as they are; (b) add an explicit input the principal writes once (areas of life, sources he already reads) and name it in the AC; (c) drop the "areas of life" arm for this milestone and match on friction only.

#### D8. The chain's reach excludes the stated target (new directions, unknown-unknowns) — [HIGH] — members: C8, C61, C42, A4, S4 — sources: sampling, coverage
Root cause: the friction match, the one-session unattended keep and the "kept changes" survival measure each select for small increments on observed problems, which is the recorded cause of death of the earlier loops.
Member points: C8 step 2 drops every candidate with no match to recorded friction, so a direction with no noticed friction is removed by construction; C61 the principal's own examples (another review engine, memory on a server) need gate-machinery changes, an issue first and an interactive session, so they fall to step 7 and his queue; C42 "kept changes" selects for members whose output an agent can merge alone; A4 enforced by nothing, with no evidence in the payload; S4 is the alternative: before building, run steps 1–4 once, attended, against the last three months and count how many of the principal's own directions the chain surfaces and classifies correctly. S4 also notes a third earlier design of this shape in the journal that the payload's list of deaths omits (`jarvis:docs/decisions/2026-Q2.md:1892-1902`).
Question: is the premise (public sources plus a friction match plus the novelty test yield directions he values) tested before the build, and what happens to candidates the chain cannot finish alone?
Options: (a) change nothing; (b) backtest first (S4) and lock the rest of the ACs on its result; (c) build now, but relax the filter (a no-match candidate is kept under a quota instead of dropped) and count a mechanism-scale candidate delivered as a prepared proposal toward the goal.

#### D9. The principal's queue is not draining, and the design adds to it — [HIGH] — members: A1, C37, C67, C28, C34 — sources: coverage
Root cause: the design assumes the principal reads and acts on reports, issues and checks at the rate the loop produces them, and nothing enforces or measures that.
Member points: A1 enforced by nothing; manual items open since 2026-10-16, eight retro candidates and 25 decision confirmations waiting; C37 the cap still allows three more open issues in each of six repos against the stated pain "не успеваю доделать одно"; C67 pending lines never expire, and an unread report blocks `decision-retro` from rescoring an entry; C28 `decision-retro` takes 10 due entries, oldest first, and due entries already fall past that cap; C34 the consent rule's second half, "a check that his behaviour changed", has no step and no AC.
Question: how much may the loop add to the principal's queue, and what does it do when he does not consume it?
Options: (a) change nothing: per-repo cap of 3; (b) one global cap across repos and reports, counting pending report lines, with expiry of unread items; (c) add a consumption AC: the loop measures the response rate to what it sends and reduces or stops output when the rate falls.

#### D10. The issue cap has no working "finish it itself" branch — [HIGH] — members: C70, C72, C38, C22, C26 — sources: coverage
Root cause: at the cap the design says "finish the work itself or drop the weakest finding", but the first branch has no slot or route, and the second has no ranking and leaves no record.
Member points: C70 the budget is one probe per run and unattended code work goes to an interactive `/orchestrate` session, so the steady state is dropping; C72 three issues the principal does not act on hold a repo's cap indefinitely, and findings written to a report are then "already known"; C38 "weakest" is unnamed and applied by the loop across unlike things; C22 a kept change in jarvis needs a linked issue first, so the loop's own cap can block its own kept probe; C26 a dropped finding leaves no tracker record and can be re-derived every pass.
Question: what happens at the cap?
Options: (a) as drafted: finish or drop; (b) drop only, with a named ranking, a record of each drop, and kept-change issues exempt from the cap; (c) at the cap the loop files nothing and holds findings in a backlog file that it re-ranks each run, with stale open issues aged out by a stated rule.

#### D11. Under the current permission config an unattended install does not run, load or pin — [HIGH] — members: C14, G10, G18, C15, G16 — sources: coverage, grounding
Root cause: the install path assumed by step 5 is blocked or incomplete on this setup.
Member points: C14/G10 every install scope writes a `settings.json`, which the auto-mode rules soft-deny unless the user's own chat message asks for that edit; the same classifier stopped weekly-release three weeks running; G10 the install command has no flag that selects a version; G18 no allow rule names `claude plugin` or `claude mcp`, and the task's own permission mode on the host could not be read; C15/G16 a plugin installed from the shell loads only after `/reload-plugins` or in a new session, and a scheduled prompt does not expand slash commands, so a one-session probe can report on a plugin that never loaded.
Question: how does the probe get a plugin or server installed, pinned and loaded with nobody present?
Options: (a) the principal adds the needed allow rules on the host by hand, and the probe spans two runs (install in one, try in the next); (b) the probe does not use the plugin installer: it tries the candidate in a throwaway checkout or separate process that never touches user settings; (c) installs are attended only (see D1 option a).

#### D12. The weekly session's usage and capacity are unobserved and already tight — [HIGH] — members: C51, C50, C2, C87 — sources: coverage
Root cause: the design adds an Opus probe, an `xhigh` member per project, an installer and an unbounded scan to a routine with one run on record, on the subscription allowance the principal's own work draws from.
Member points: C51 a scheduled run on this subscription already died on the weekly usage limit before any tool call; C50 member order is unstated, and the three existing members already hit the 20-subagent limit and read sessions by sampling; C2 reliability, length and cost are unobserved at AC-lock; C87 the scan has no per-run bound.
Question: what is the run's budget, and what is observed before members are added?
Options: (a) change nothing; (b) add members one at a time, each after N observed runs, with a stated order (probe first) and a per-run bound on the scan; (c) split into separate scheduled tasks per member group, on different days.

#### D13. One session reads untrusted text and holds install, merge, issue and message rights — [HIGH] — members: C52, C49, C7 — sources: coverage
Root cause: the unattended rule exists because nobody is there to catch an injection, and this exception gives the session that reads the open web, transcripts, PR bodies and issues the rights to act on them.
Member points: C52 the existing exception reads CI logs and never merges, files or messages; this one reads the page of the thing it decides whether to install; C49 the routine's present safety argument is "the report files are the run's only writes", and settings-shaped text and harness-signal tags already surfaced from its input in the first run; C7 catalog text is written by the parties who want to be installed, is summarised on the cheaper model, and that summary is what steps 2–5 judge.
Question: is the reading session the same session that acts?
Options: (a) change nothing: the instruction hierarchy is the defence; (b) split: a read-only session writes a structured candidate file, and a second session that never reads web text acts on it (the split in S6, see D1); (c) the reading session keeps issue and report rights only; install and merge go to an attended session.

#### D14. Nothing can read the prediction on 2027-01-31 — [HIGH] — members: C43, G3, C77 — sources: coverage, grounding
Root cause: a jarvis decision is recorded in quarter shards that `decision-retro` does not parse, and the reader is itself a pool member running unattended.
Member points: C43/G3 the unattended run took 0 entries from the jarvis repo journal, the skill expects one file per decision with frontmatter, the overdue hook reads only the memory journal files, and a prediction due that day is the newest entry behind a 10-entry oldest-first cap; C77 the verdict on the pool comes from a member of the pool, without the user confirmation the skill relies on.
Question: where is the prediction recorded, and who reads it?
Options: (a) record it where `decision-retro` reads today (the memory journal), with the check as an attended read; (b) teach `decision-retro` to read the jarvis shards, as a prerequisite ticket of this milestone; (c) take the read out of the pool: a dated reminder to the principal, who reads the counts himself.

#### D15. A kept third-party install has no gate, no lifetime and reaches one device — [HIGH] — members: C21, C23, C64 — sources: coverage
Root cause: step 6's "through the normal rules" covers repo changes only; keeping a plugin or MCP server is a change to one machine's user config.
Member points: C21 the keep rests on the loop's verdict on a signal the loop wrote, recorded as a report file and one Telegram line; C23 the second machine gets the kept capability only through the principal's hands; C64 only pool members have removal conditions, so a kept install stays indefinitely, pinned, with no later check that it is used.
Question: what makes a third-party install "kept", and how is it tracked afterwards?
Options: (a) as drafted; (b) keeping an install always needs the principal's yes (the loop proposes, with the probe result); (c) a kept install becomes a registry entry with its own usage signal and removal condition, and a PR to the reference config that carries it to the other device.

#### D16. Unattended issues and the hub README put private material next to public surfaces — [HIGH] — members: C36, C54 — sources: coverage
Root cause: findings built from private transcripts, security review and the personal-data hub are filed unattended into trackers of which three are public, and the hub inventory is read into a session that also holds web text.
Member points: C36 jarvis, music-intel-mcp and like-current-song are public, and the settings say of the private config "never copy its content into the public repos"; C54 the hub README inventories personal data sources, some about other people, against the constraint "other people's data only with their consent".
Question: where do self-improve issues go, and may the unattended session read the hub at all?
Options: (a) change nothing; (b) all `origin:self-improve` issues are filed in a private tracker, whatever repo they concern; (c) public trackers get a redacted line with the detail in the private store, and the hub README is replaced by a principal-written list that names no data (see D7 option b).

#### D17. Dedup has no horizon and an incomplete scope — [MEDIUM] — members: C12, G8, C13, C56, C11 — sources: coverage, grounding
Root cause: step 3 treats anything ever written down as known for good, and reads a repo list that leaves out the repo where the loop's own subjects are tracked.
Member points: C12/G8 jarvis-private is not in `repos.conf`; G8 also: the file names `like_spotify_mobile_app` where other files name `like-current-song` (whether these are one repo was not established), and the parser returns names only; C13 with no horizon the principal's own examples of a new direction are already "known"; C56 a probe that failed for an environmental reason removes its candidate for good; C11 a runner-up written into the report is suppressed from the next run on.
Question: what counts as "already known", and for how long?
Options: (a) change nothing; (b) add a horizon and states: rejected-with-reason is known, failed-for-environment and runner-up are retried, and decisions older than a stated age are context; (c) as (b), plus jarvis-private added to the dedup scope and the repo-name mismatch resolved.

#### D18. "Kept" and "new direction" are decided by the loop about its own work, inside one session — [MEDIUM; S7 carries no severity] — members: S7, C17, C55, C53 — sources: sampling, coverage
Root cause: the success signal is written, run and read by the session that picked the candidate, and the goal, member removal, the Telegram message and the prediction all read off that one word.
Member points: S7 the principal's own examples show their worth only as a trend over weeks of use, and "one run = one session" keeps nothing to observe later; the outside checks are weak, and no AC measures the second pain (parallel unfinished work); C17 a signal that must resolve in one session can only be a smoke test; C55 the novelty label is set before the probe, and whether an old mechanism was removed is known only after; C53 "the principal checks the classification in the report" has no trigger, and the report is outside the channel he reads.
Question: who decides "kept" and "new direction", and when?
Options: (a) as drafted: the loop, in-session; (b) the in-session result is "trial"; "kept" is decided after a stated period of use, against a signal fixed before the probe; (c) the principal records the verdict on each trial and on its classification, asked in one line through a channel he reads.

#### D19. The weekly run may not fire, or may fire at an hour nobody chose — [MEDIUM] — members: C1, G13, C3, C48 — sources: coverage, grounding
Root cause: a local scheduled task runs only while the desktop app is open and the machine awake, gives one catch-up run at wake, and is skipped when another task is running.
Member points: C1/G13 this run is the loop's only clock and there is no always-on host; C3 a catch-up run can start an install and a heavy session while the principal works on that machine; C48 the host also starts a daily CI reader and a Saturday release.
Question: what does the design require of the schedule?
Options: (a) change nothing: accept skipped weeks (made visible only if D2 changes); (b) a time window: a catch-up run outside it does read-only steps only; (c) any member whose "N runs" drives a rule counts actual runs, with a stated minimum of fired runs per month below which the prediction is read as "not tested".

#### D20. The accept step of the original request was dropped — [MEDIUM; P1 and S5 carry no severity] — members: P1, C69, S5 — sources: sampling, coverage
Root cause: the request reads propose → accept → try ("предлагает мне через канал, я смотрю, принимаю, дальше он сам идёт пробовать"); step 5 runs try → keep → notify, and the unit of work became what one unattended session can install, judge and keep.
Member points: P1 names this step, with "one run = one session", as the earliest preventive decision point of the failure narrative (small self-labelled keeps, silent failed weeks, a prediction that read true, a leftover install, the routine switched off for unconsumed output); C69 the payload quotes no statement that drops "принимаю" for third-party installs, and the consent decision it leans on is recorded at confidence 0.65; S5 is the alternative: trigger the search from a friction event inside an attended session and try the find on the task at hand (reaches only needs that show up as friction, spends attended time).
Question: does a probe start without the principal's yes?
Options: (a) as drafted: no yes for anything classed reversible; (b) restore the accept step: one proposal line in Telegram, and the probe runs after his yes; (c) no yes for repo-only probes, a yes for anything that installs third-party code or changes user-level config; (d) pull instead of push (S5), in place of the scheduled probe.

#### D21. The default removal rule removes members that work as built and keeps costly ones — [MEDIUM] — members: C40, C73, C90 — sources: coverage
Root cause: "0 kept changes in 4 runs" is the only removal trigger, and "removed" is undefined.
Member points: C40 report-only members have 0 kept changes by contract, a `security-review` that finds nothing is removed for a good result, and `decision-retro` must exist to read the prediction; no starting member has its own condition; C73 a costly or noisy member with one small kept change in four runs is never removed; C90 dropping a registry entry and deleting a skill are different acts, some members also have an attended use, and the whitelist forbids deleting data.
Question: what is each member's removal condition, and what does removal do?
Options: (a) as drafted; (b) each starting member gets its own declared condition at lock, removal means dropping the registry entry only, and cost and noise triggers are added; (c) no automatic removal in this milestone: the loop reports the numbers and the principal removes.

#### D22. The unattended issue-filing route ends on a question nobody answers — [MEDIUM, by grounding judgment on G9: an orphan issue can still be filed] — members: C35, G9, C83 — sources: coverage, grounding
Root cause: issues must go through `/file-issue`, which asks the user when no open milestone fits, and the `origin:self-improve` label exists nowhere.
Member points: C35 a new direction fits no existing milestone, so the issue is not filed or is filed orphan, invisible to milestone-scoped triage; G9 a filed issue stays unclassified until `/triage`, jarvis-private has no issue templates, and the other repos' templates and live label lists were not read; C83 the cap count depends on a label that has to exist in six repos, one under another owner.
Question: how does an unattended run file an issue that satisfies each repo's schema?
Options: (a) a standing self-improve milestone and label per repo, created once by the principal; (b) `/file-issue` gets an unattended mode with a stated default (no milestone, a fixed status); (c) the run files no issues and writes a queue file that an attended session files from.

#### D23. The new exception contradicts the rule carriers it is to be written into — [MEDIUM; A5 carries no severity] — members: A5, C63 — sources: coverage
Root cause: the design treats the consent rule and the CI-fixer precedent as already permitting it, while the carriers say the unattended exception never merges, list Telegram under blocked outbound, and change by three different routes.
Member points: A5 enforced by nothing yet; the AC covers rule text, not the per-device permission settings; C63 AGENTS.md, SOUL.md and agent-boundaries.md each say "never merges", SOUL.md limits the Telegram notice to `weekly-release`, and one carrier is a gated PR, one a hand-merged PR, one a per-device hand merge, so until all agree the run reads rules that forbid what its prompt allows.
Question: which carriers change, in what order, before the first unattended run?
Options: (a) as drafted: one AC, "written as a named exception in the rules files"; (b) an AC that lists every carrier (AGENTS.md, SOUL.md, agent-boundaries.md, per-device settings) and blocks the first run until all agree; (c) shrink the exception to match the precedent (no merge, no direct send), which removes most of the contradiction.

#### D24. The routine reads checkouts and the memory store as they are, without fetching — [MEDIUM] — members: C10, C27 — sources: coverage
Root cause: the routine fetches nothing before it reads (jarvis 11 commits behind, redrobot 40 at the first run), and the memory store stops syncing on a merge conflict.
Member points: C10 something decided or filed since the last pull passes dedup as unknown; C27 architecture and security findings can describe code that has already changed.
Question: does the run bring its inputs up to date before reading?
Options: (a) change nothing; (b) fetch and fast-forward every checkout and the store as the run's first step, and abort the member on failure; (c) read through the remote (`gh`, `git show origin/…`) without changing the working tree.

### L — Low-impact follow-ups
| # | IDs | Item |
|---|---|---|
| 1 | C79 | Nothing binds the run to one device; a task registration left on a second machine doubles the per-run caps. |
| 2 | C80 | The budget names two models and one session; a task has one model setting. Grounding row P14 (MATCH) shows the second model is reached through a subagent; state that in the implementation. |
| 3 | C81 | The native plugin search tools are on the deny list of the reference settings, so the "plugin directories" source runs through web fetches of catalog pages only. |

### Coverage map
| ID | Bucket |
|---|---|
| [S1] | D1 |
| [S2] | D4 |
| [S3] | D6 |
| [S4] | D8 |
| [S5] | D20 |
| [S6] | D1 |
| [S7] | D18 |
| [C1] | D19 |
| [C2] | D12 |
| [C3] | D19 |
| [C4] | D2 |
| [C5] | D2 |
| [C6] | D7 |
| [C7] | D13 |
| [C8] | D8 |
| [C9] | D7 |
| [C10] | D24 |
| [C11] | D17 |
| [C12] | D17 |
| [C13] | D17 |
| [C14] | D11 |
| [C15] | D11 |
| [C16] | D1 |
| [C17] | D18 |
| [C18] | D1 |
| [C19] | D1 |
| [C20] | D4 |
| [C21] | D15 |
| [C22] | D10 |
| [C23] | D15 |
| [C24] | D4 |
| [C25] | D6 |
| [C26] | D10 |
| [C27] | D24 |
| [C28] | D9 |
| [C29] | D7 |
| [C30] | D6 |
| [C31] | D2 |
| [C32] | D2 |
| [C33] | D2 |
| [C34] | D9 |
| [C35] | D22 |
| [C36] | D16 |
| [C37] | D9 |
| [C38] | D10 |
| [C39] | D5 |
| [C40] | D21 |
| [C41] | D5 |
| [C42] | D8 |
| [C43] | D14 |
| [C44] | D3 |
| [C45] | D3 |
| [C46] | D3 |
| [C47] | D3 |
| [C48] | D19 |
| [C49] | D13 |
| [C50] | D12 |
| [C51] | D12 |
| [C52] | D13 |
| [C53] | D18 |
| [C54] | D16 |
| [C55] | D18 |
| [C56] | D17 |
| [C57] | D1 |
| [C58] | D1 |
| [C59] | D1 |
| [C60] | D1 |
| [C61] | D8 |
| [C62] | D4 |
| [C63] | D23 |
| [C64] | D15 |
| [C65] | D6 |
| [C66] | D6 |
| [C67] | D9 |
| [C68] | D2 |
| [C69] | D20 |
| [C70] | D10 |
| [C71] | D4 |
| [C72] | D10 |
| [C73] | D21 |
| [C74] | D5 |
| [C75] | D5 |
| [C76] | D3 |
| [C77] | D14 |
| [C78] | D3 |
| [C79] | L1 |
| [C80] | L2 |
| [C81] | L3 |
| [C82] | D4 |
| [C83] | D22 |
| [C84] | D3 |
| [C85] | D5 |
| [C86] | D3 |
| [C87] | D12 |
| [C88] | D2 |
| [C89] | D2 |
| [C90] | D21 |
| [C91] | D3 |
| [A1] | D9 |
| [A2] | D4 |
| [A3] | D1 |
| [A4] | D8 |
| [A5] | D23 |
| [P1] | D20 |
| [G1] | D5 |
| [G2] | D7 |
| [G3] | D14 |
| [G4] | D6 |
| [G5] | D6 |
| [G6] | D2 |
| [G7] | D7 |
| [G8] | D17 |
| [G9] | D22 |
| [G10] | D11 |
| [G11] | D5 |
| [G12] | D5 |
| [G13] | D19 |
| [G14] | D6 |
| [G15] | D7 |
| [G16] | D11 |
| [G17] | D4 |
| [G18] | D11 |

### Branch grouping
- Probe execution and third-party trust (chain step 5): D1, D11, D13, D15, D20
- Merge and keep authority, rule carriers (chain step 6, whitelist): D4, D18, D23
- Internal pool and self-extension (members, registry): D5, D6, D21
- Search chain inputs (chain steps 1–4): D7, D8, D17, D24
- Output to the principal (Telegram, issues, queue): D2, D9, D10, D16, D22
- Measurement (baseline, goal, prediction): D3, D14
- Routine host (schedule, usage): D12, D19
