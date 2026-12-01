# Revised AC — self-improve (after triage dispositions, 2026-11-30)

Each line names the D clusters it carries. Draft AC: payload.md.

## Prerequisites (before the first unattended run)

- [ ] `decision-retro` reads the jarvis `docs/decisions/` quarter shards (D14).
- [ ] The principal's one-time file: areas of life + sources he already reads; named in the skill. The LifeData README is not read (D7).
- [ ] jarvis-private has a standing `self-improve` milestone and an `origin:self-improve` label; `/file-issue` uses them without asking (D22).
- [ ] The unattended whitelist is one named exception, identical in AGENTS.md, SOUL.md, agent-boundaries.md and every device's settings; the first unattended run is blocked until they agree (D23).

## Backtest (first ticket)

- [ ] Steps 1–4 run once, attended, over 2026-09..11, dedup against a snapshot as of 2026-09-01. Recorded: how many of the principal's own new directions in that window the chain surfaced and classified correctly, plus the baseline (his new directions per month) (D8, D3).
- [ ] Thresholds, N values and the loop's prediction are set from the backtest result, not before (D3).

## Registry and pool

- [ ] Member registry is a file in jarvis-private; each entry: frequency, success signal, removal condition, cost and noise triggers (D5, D21).
- [ ] The loop adds a member without a yes as a trial; permanent after the member's own 4 runs; pool size capped. The loop never edits the whitelist text, removal conditions or rules files; such changes go to the principal as PRs (D5).
- [ ] Start: retro, decision-retro, review-retro, external search. Added one at a time after N observed runs, order written, probe first; the scan has a per-run bound (D6, D12). improve-codebase-architecture and security-review join later as trial members once each has an unattended mode (D6).
- [ ] Removing a member = dropping its registry entry, one Telegram line (D21).

## External search

- [ ] Split sessions: the reading session (steps 1–4) writes only a structured candidate file + report; the acting session (5–7) never reads web text, only the candidate file and the candidate's code under the guard (D13).
- [ ] Dedup scope: issues (open+closed) of config/repos.conf repos plus jarvis-private, the decision journals, the memory store, `.out-of-scope/`, previous reports. Rejected-with-reason counts as known; an environment failure or runner-up is retried; decisions older than ~90 days are context; the like_spotify_mobile_app / like-current-song mismatch is resolved (D17).
- [ ] Reads go through `git fetch` + origin (gh, `git show origin/…`, or a detached worktree); no working tree is touched (D24).

## Probe

- [ ] The probe runs as a nested `claude -p` with `--plugin-dir` / `--mcp-config --strict-mcp-config` on a commit-pinned copy; settings.json is never touched; removal = deleting the folder and does not depend on the probing session surviving (D11, D1).
- [ ] The guard reads every executable or instructing surface before use: hooks, MCP server, monitors, `bin/`, LSP, skill text, dependencies (D1). No yes needed for anything reversible, third-party included (D20).
- [ ] A probe's in-session result is a trial; "kept" is decided after a stated period of use against a signal fixed before the probe; "new direction" is set only after the old mechanism is actually removed (D18).
- [ ] A kept install becomes a registry entry with its own usage signal and removal condition, plus a PR to the jarvis-private reference config for the second device (D15).
- [ ] Merges only what each repo's gates let an agent merge alone (D4).

## Output

- [ ] Telegram: one message every week, quiet weeks too — a status line per member (ran / failed / waiting on you) plus a per-member run record; no message = breakage; "finished" only after a confirmed merge (D2).
- [ ] Loop issues live in jarvis-private only (milestone self-improve, label origin:self-improve). A PR into a public repo gets a public-safe issue in that repo at PR time, because require-linked-issue reads the linked issue with the repo's own token and cannot see jarvis-private (pr-body-check.yml:206-210); no `[no-issue]` (D16).
- [ ] At most 3 open loop issues per target repo; at the cap findings go to a backlog file re-ranked each run; stale issues close by a written rule with a record; issues for kept changes do not count against the cap (D10).
- [ ] Consumption measured: response rate to what the loop sends; when it falls, output is reduced or stopped (D9).

## Schedule

- [ ] A run window; a catch-up run outside it does read-only steps 1–4 only. "N runs" rules count fired runs; below a stated monthly minimum the prediction reads "not tested" (D19).

## Prediction

- [ ] Lock prediction (this entry): by 2027-01-31 the backtest has run, and surfaced and correctly classified ≥1 of the principal's own new directions from 2026-09..11; 0 → the sources or filters are wrong and the chain is redesigned before any unattended run. Backtest not run by the date → "not tested".
- [ ] The loop's own prediction is set after the backtest; it counts only what the loop cannot grant itself (the principal's verdict; issues closed as done, not dropped), names a verdict for every outcome and its consequence, and is re-read (D3). The principal confirms the loop's own verdict (D14).
