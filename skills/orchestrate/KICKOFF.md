# Orchestrate: kickoff detail

Read from SKILL.md § 1. Kickoff, before each step. The step numbers are SKILL.md's.

## Read at load

Claude Code ran these lookups at load and put each output in place of its command (jarvis#2135). Each falls back to a word (one failing command aborts the whole invocation). Adding a line: `tests/test_skill_injection_lines.py` checks it, where the plugin's source has that test.

## Origin

Origin: Osasuwu/jarvis `docs/decisions/2026-Q4.md` § "2026-10-17 — AFK lane frozen; orchestrator session dispatches". The lane itself was later removed (Osasuwu/jarvis#2268).

## 1. Mandate

   - Examples: `/orchestrate web milestone:"v2" until 09:00`, `/orchestrate web#210 api#25`, `/orchestrate resume ~/pm-runs/2026-10-20-v2`.
   - Defaults:
     - back-at: none (the run ends on §7's other conditions);
     - freezes: none;
     - budget gate: weekly 80% / 5-hour 85%;
     - human-queue cap: 8;
     - concurrency: 6;
     - *Pre-authorized*: nothing beyond *Decided without asking*.
   - Stamp the kickoff time; invariant 4 uses it. It is *Loaded at* from *Read at load*, unless you asked a kickoff question: then stamp it with `date -u +%FT%TZ` after the answer.

## 2. Run dir: fill every `<…>` placeholder in the copy

   - `<run-id>`
   - `<run-dir>`
   - `<authors>`
   - `<run-logins>`: every login this run's sessions write to GitHub under, comma-separated. Read them, never type them: your own, `gh api user --jq .login`; the workers', the same login unless this device gives unattended sessions another. One such case: where the plugin has `scripts/secrets/as_bot.py`, its `bot-token` hook runs an unattended session's `gh` calls to a repo listed in the plugin's `hooks/bot-repos.txt` as a bot login, while yours stay the owner's. When a mandate repo is listed there, read that login with `python -X utf8 <plugin>/scripts/secrets/as_bot.py bash 'gh api user --jq .login'`, where `<plugin>` is `~/.claude/plugins/marketplaces/jarvis`. No listed repo, or no such script, leaves the set at your login alone. When it fails, dispatch no worker to a listed repo and name the failure in the kickoff message as an *Owed* item: a worker there would fail on its first `gh` call the same way, and the fix is the user's. Once the user answers that this device has no bot login set up, the set is your login alone and those workers may go. The ledger's *Run logins* row holds the same set, and the author checks below read it there (§1.4, §2, §5).

   **Root.** Run the PM in the project it works on, a checkout or a worktree of it; *Session root* names it. Each worker gets its own worktree from `start_session` (§3), so where this session sits does not limit parallelism. *Session root* `none` (every git failure reads so, a missing git or a `safe.directory` refusal included) is fine too: then every repo is a *place* (step 4). You never edit the session root or switch its branch while workers run.

## 3. Live runs

Two signals, since a run on another device leaves no ledger here:
   - this device: `find ~/pm-runs -mindepth 2 -maxdepth 2 -name LEDGER.md -mmin -1440`, other than `$RUN/LEDGER.md`, that name the repo and lack the `run ended` event §7 writes;
   - GitHub: `gh pr list --repo <r> --state open --json number,headRefName,updatedAt`, heads starting `claude/pm-`. At kickoff none of them is this run's.

   Each hit goes in the ledger as an event and in the kickoff message, with its run dir or PR links. Announce it; don't wait on it: the user, present in this turn, can stop either run.

## 4. Baseline

   ```bash
   gh repo view <r> --json nameWithOwner,owner,defaultBranchRef,visibility
   gh api repos/<r> --jq '{auto: .allow_auto_merge}'
   gh api repos/<r>/branches/<default>/protection --jq '{strict: (.required_status_checks // {}).strict, checks: [((.required_status_checks // {}).checks // [])[].context]}'   # 404/403 = unprotected
   gh run list --repo <r> --branch <default> --limit 3 --json conclusion,name,status
   gh pr list --repo <r> --author <login> --state open --json number,title,isDraft,labels   # once per login in *Run logins*
   ```
   - **Outbound** is read from `config/repos.conf` in the config repo (the repo `operator.json` names), which `python -X utf8 ~/.claude/plugins/marketplaces/jarvis/scripts/operator_conf.py repos-conf` prints. Exit 3: no config repo is named, so no repo has a line and ownership alone decides. Any other failure: the file can't be read.
     - not outbound: the owner is the user and the repo's rules don't call it shared, or its line carries `class=special`;
     - outbound: anything else, including a foreign repo listed without `class=special`, or a file that can't be read.
     - `class=special` covers the work surface only: issue/PR comments, labels, claims under the repo's own rules. Repo settings and protection stay owner-only, and it never changes who the merger is.
   - **Merger:**
     - It is a human when the repo's rules file or the project memory names one, or when the repo is outbound. A rules file with a `## Merge denylist` names a human only for the PRs it sends to one. A status-rule file (MERGE.md § Repo state) sends them by the statuses on the head, as it writes them: a person merges on the tiers and verdicts it sends to one (a missing, pending or failed status it names reads HIGH), and when `waiting-human-review` is red. Any other such rules file: HIGH or CRITICAL by the PR's `Risk:` line, red `waiting-human-review`, a denylisted path. Merge the rest per §5. A trial in force that the merge section names can move HIGH to you (§5).
     - It is a human when the repo is unprotected and has no review bot. A repo whose own `AGENTS.md` has a section *Merge: the agent merges outside the human paths* is the exception (read it on the default branch: `gh api repos/<r>/contents/AGENTS.md -H 'Accept: application/vnd.github.raw'`): record its merger as `agent, outside human paths`. You merge a PR there whose diff touches no human path, by the rule and the one list in that section; a PR touching one waits for the user's approval on GitHub.
     - Otherwise it is you, per §5.
   - Note self-hosted runners where the repo uses them.
   - **Place:** where its worker sessions start. The repo of *Session root* is `here`. Any other repo is the local folder `mcp__ccd_session__list_start_targets` (step 6's tools; load them now if needed) lists for it; never a guessed path. A repo with no listed folder gets no workers: its issues stay `refused: no local checkout`, and the kickoff message asks the user to open a clone of it once in the desktop app.

## 5. Pins

5. **Pins.** Record *Harness pin* from *Read at load* (`unknown` means the lookup failed: run it yourself), and record the dispatch-ledger issue: one issue that gets a comment per dispatch and outcome across runs. It is the one the mandate names, else Osasuwu/jarvis#2115 while it is open and only when your own login is Osasuwu, else `none`: then skip every comment on it.

## 6. Tools

What a run needs: a session in the Claude Code desktop app, since `start_session` and the tools that read and archive worker sessions load nowhere else; git, a signed-in `gh` and Python on PATH; this plugin installed from its marketplace; and, for each repo in scope, a local clone opened once in the app. The user is told of a missing one now, while present.

6. **Tools.** Load with `ToolSearch`: `mcp__ccd_session__start_session`, `mcp__ccd_session__list_start_targets`, `mcp__ccd_session_mgmt__list_sessions`, `mcp__ccd_session_mgmt__get_session`, `mcp__ccd_session_mgmt__archive_session`, `mcp__ccd_session_mgmt__list_events`, `SendMessage`, `TaskStop`, `PushNotification`, `mcp__ccd_session_mgmt__get_usage`.
Then list the allow rules worker sessions will need:
   - Read, Edit and Write in `~/pm-runs/**` (the rules, the brief, the report);
   - git and gh in their worktrees;
   - the repos' test commands.

   If any is missing, put it in the kickoff message for the user to add. A permission prompt in a worker session stalls with nobody there.

## 7. Say it once and go

7. **Say it once and go.** One message: `$RUN` and the mode (in `away`, that new workers start only until the first waker wake, [STANDING.md](STANDING.md) § Modes, *Both modes*), the selection count, the policy table's merger column, any live run on a repo in scope (step 3), missing allow rules, what will wait for the user. Then dispatch in the same turn. Never wait for an "ok".
