# Orchestrate: merge detail

Read from SKILL.md § 5. Merge, before the step it names.

## A trial that moves HIGH to you

**A trial that moves HIGH to you.** When the repo's merge section names one (a decision that lets the orchestrator merge HIGH PRs of its own workers, until a date), that decision on the default branch, not this skill, says which HIGH PRs of your own workers you may merge and what you do first (your own read of the diff, the comment it asks for); read it at kickoff. Past its date, superseded or gone, HIGH is the user's again. The checks are yours to do: never count on a hook of the repo to ask first. `present`: run it on a turn the user started (§ Modes), after the user's yes in chat to that PR. `away`: don't run it. Do the decision's checks, then a packet item "The merge is yours" with what they found and the paste-ready `gh pr merge`, and watch the PR (§3.6). The comment the decision asks for goes only on a merge you run, since the trial counts by it.

## Repo state

Risk, for SKILL.md § 5's risk condition: in a status-rule repo (the review-bot row below) the final tier of its risk status on `headRefOid`, else the PR's `Risk:` line. A HIGH a trial moves to you goes by the trial above; a PR in a repo whose merger is `agent, outside human paths` skips this condition and goes by that merger's row below, which merges by the repo's own `AGENTS.md`, on its default branch, § *Merge: the agent merges outside the human paths*.

The repo-state rows follow `/implement` §7's table, with `PROT`/`AUTO` from the policy row:

| Repo state | How |
|---|---|
| `PROT=yes`, `AUTO=true` | `gh pr merge <PR> --repo <r> --auto --squash`, then confirm it lands. |
| `PROT=yes`, `AUTO=false` | A background `gh pr checks <PR> --repo <r> --required --watch`. Exit 0 → `gh pr merge <PR> --repo <r> --squash`. Non-zero → read the red check and send it to the worker or the packet. |
| `PROT=no`, review bot | Merge only when all of these hold: the bot has a verdict for `headRefOid` and it is green; at least one check ran and all are green; no touched path matches the repo rules' `## Merge denylist`. A missing heading → no merge. A status-rule repo is one whose `## Merge denylist` states the merge rule by commit statuses on `headRefOid`: a risk status computed from the diff, never below the `Risk:` line, and the bot's verdict status. Read that section and apply it as written, with its status names and the tiers it lets an agent merge; a missing, pending or failed status it names reads HIGH. A verdict it sends to a person's admin-merge (the PR changes the review itself) is a packet item. Where it says a path alone holds no merge, the path list does not apply. |
| `PROT=no`, no review bot, merger `agent, outside human paths` | Merge by that section of the repo's own `AGENTS.md`, not by the risk condition above: the checks it names green on `headRefOid`, the PR `CLEAN`, no touched path on its human-path list, then `gh pr merge <PR> --repo <r> --squash --match-head-commit <headRefOid>`. A touched human path whose head the user has approved on GitHub merges the same way, whoever arms it; one they have not approved, or a stop by the section's breaker (for example the default branch's tests red after an agent merge, an agent-merged PR reverted), → packet item. |
| `PROT=no`, no review bot (any other repo), or a human merger | Packet item with the PR link. |

## Pre-merge steps

Sections a merge section points to: a rebase rule, a CI and merging section. Steps a merge section may name: a fresh base (a PR behind the default branch brought up to date and green again on the new head, when and where the rules ask: `gh pr update-branch`, never a rebase or force-push, *Conflicts* in SKILL.md § 5), a manual test run on the paths they list, or evidence in the PR body. A step you can't run, the worker runs (`SendMessage`) and you verify its evidence.

## Record a merge

`"$RUN/ledger" row "<issue>" --verified State=merged "PR=<url>"`, and an event naming the merge commit.

## A PR you don't merge

The condition that failed: risk HIGH, denylisted path `<path>`, red check `<name>`, a verdict the merge section sends to a person, a human merger per the policy row, a pre-merge step not done or not verifiable. A merge command the harness refuses is one too (the auto-mode classifier can).

## Plugin version

In a plugin repo whose CI bumps the version (its rules file says so), PRs leave `version` in `.claude-plugin/plugin.json` alone (WORKER-RULES). After a merge that changes `skills/`, `agents/`, `hooks/` or `plugin.json`, its CI job (`plugin-version`) commits the next patch to the default branch; no PR check waits for it. Elsewhere the version follows the repo's rules.

## A gate found fail-open or false-failing

- **A gate found fail-open** (passing when it should not) **or false-failing:** freeze merges in that check class; write the freeze into `$RUN/WORKER-RULES.md` § Run-specific rules and `SendMessage` it to working worker sessions; `--disable-auto` every queued PR relying on the gate; record run attempts and artifact ids; add a packet item. Never re-run the gate. Lift the freeze when the fixing PR merges and a canary passes, and ledger the lift.

## After each merge

- **After each merge:** 1. **Post-merge check.** `gh pr view <PR> --repo <r> --json state,mergeCommit` reads `MERGED`; the default-branch runs on the merge commit (`gh run list --repo <r> --commit <sha> --json name,status,conclusion`) finished green; and in the worker's worktree `git -C <worktree> status --porcelain` prints nothing (no uncommitted change) and `git -C <worktree> log --branches --not --remotes --oneline` prints nothing (no unpushed commit). Runs still going → check again next wake; a red run → an event and a packet item, and the session stays for the fix. 2. Comment the outcome on the dispatch-ledger issue. 3. Re-run §2 for what the merge unblocked; start it on the next turn that may start a session (§3.3).

## Archive sweep

- **Archive sweep.** At the end of every wake's work and in §7, walk `list_sessions {"linked": true}` (entries carry `startedBy`, `isRunning`, `prNumber`, `prState`). Archive a session with `archive_session` (reason: what finished it, e.g. `PR #N merged, post-merge check green`) only when all of these hold:
  - it is this run's worker: `startedBy` is this session and its id is on a ledger row; leave any other session alone;
  - its work is finished: every ledger row with its session id is `merged` with its post-merge check passed, `closed` (a person closed the PR), or `refused:` / `failed:` with no PR;
  - it has no open PR on any branch it pushed: its ledger rows' branches and its `claude/pm-<slug>` heads in `gh pr list --repo <r> --state open --json number,headRefName`, any author (a worker's PR may be under the worker login of *Run logins*);
  - nothing in it would be lost: the post-merge check's two `git -C <worktree>` commands print nothing, whatever the row's state;
  - nobody waits on it: `isRunning` is false, no packet item or question in § Human queue names the session or its issue, and its last turn did not end on a question to the user (`list_events`, limit 2);
  - your permission mode is auto or bypass permissions (`get_session self`, `permissionMode`), or the mode is `present` and the user started this turn (the approval card is then theirs). In `away` under any other permission mode `archive_session` would stall at the prompt: don't call it; list the session in HANDOFF under *archive later*.

  Archiving removes its worktree, the run's only worktree cleanup; then `row "<issue>" State=archived`. A refused or held call: ledger it, list the session in HANDOFF, move on. Never turn on `auto_archive_on_pr_close` in its place (invariant 7).
