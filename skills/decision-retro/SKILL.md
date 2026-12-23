---
name: decision-retro
description: "Retrospective on past decisions: how each was made and what came of it, judged separately; puts a repo journal's proposed decisions to the user for confirmation. Invoke only when the user typed /decision-retro, or a scheduled task or the weekly routine asks for it, never on your own initiative."
---

A **decision retrospective**: you are judging decisions already in the decision journal on two separate verdicts — **process** (how the decision was made, given what was known at the time) and **outcome** (what came of it) — and turning the patterns into changes to how the user *and* the agent decide. `/retro` improves the agent's environment; this skill improves judgment.

Two leading words govern every verdict:

- **Resulting** is grading a decision by its outcome. A sound process can meet a bad break; a flawed one can get lucky, and the lucky win is the dangerous case, because it teaches the shortcut.
- **Hindsight** is judging the process with information that arrived after the lock. Telling a judge to ignore what it knows does not hold, so the process judge never sees the outcome: a subagent reads the dialogue only up to the lock.

## Modes

- **Attended**: the user typed `/decision-retro`. The steps below run as written, in the current project.
- **Unattended**: a scheduled task started it, the weekly routine where the plugin has one. The prompt sits in a `<scheduled-task>` block. Nobody is at the keyboard. Read [`UNATTENDED.md`](UNATTENDED.md) before step 1: it runs every project in the memory store and changes steps 1, 5, 6 and 7.

**Unattended, report files are the run's only writes.** It asks nothing: whatever needs the user is a `- [ ]` line under `## Pending` in the project's report, for the next attended run. It opens no PR and posts nothing: no branch, PR, comment, journal line or commit. The memory-sync hook commits the store at Stop, where the device has a store. The skill carries no `disable-model-invocation` because the scheduler reaches a skill only through the Skill tool, which that flag refuses (see `weekly-release`); the description is what keeps the model from starting it on its own.

## Steps

1. **Pick the batch.** The journal is `decisions.md` in the project's memory directory (user-level CLAUDE.md § Memory) plus `decisions-archive.md` beside it. That directory is the synced store's when the project is set up for it, else Claude Code's own machine-local `~/.claude/projects/<project>/memory/`; every attended step works the same on both. No `decisions.md` there and no repo journal (below): say that there is nothing to judge yet, and stop. Subjects are the decision entries, the ones carrying `why:`, `rejected:` and `confidence`. `/implement`'s claim and outcome lines and the lines the retired `/dispatch` wrote are evidence for step 3, not subjects. List them with `python <this skill's dir>/fields.py <decisions-archive.md> <decisions.md>`: one row per subject, tab-separated, holding its date, its own `predicts` by-date, its own `confidence` (`-` where the entry has none) and its first clause. Take the dates and confidences from those rows, not from reading the line: an entry's answer, `why:` or `counter:` may quote `predicts:` or `confidence`, and the script reads the entry's own field only. If the user named entries or a date range, take those. Otherwise take the due entries, oldest first, up to 10:
   - an own by-date that has passed;
   - entries a later line marks `revisits <date> "<first clause>": reversed`, which marks only the one entry of that date whose answer the quote opens; the bare `revisits <date>: reversed` is legacy, on old lines only, and names just a date;
   - entries with no own by-date (`-`), older than 30 days.

   Skip an entry that already has a `review of <its date>` line, unless that review said `too-early` and its recheck date has passed.

   If the project repo has `docs/decisions/`, it is a second journal, in one of two forms; a repo may hold both:
   - **quarter shards**, `<year>-Q<n>.md` (Osasuwu/jarvis): list them with `python <this skill's dir>/shards.py docs/decisions` and read [`SHARDS.md`](SHARDS.md) before going on. A row it marks `loop` is a self-improve loop's own prediction (a routine that changes the agent's setup and predicts what that will do) and carries a **loop verdict**, which the user confirms; SHARDS.md covers each step for it. No `loop` row, no loop verdict.
   - **team decisions**, one file per decision, made and confirmed by several people, in the format the directory's `README.md` defines. Read [`REPO-JOURNAL.md`](REPO-JOURNAL.md) before going on; it covers each step for those files.

   Attended, open what unattended runs left first: `grep -n "^- \[ \]" <memory dir>/decision-retro/*.md`. Each `verdict`, `loop-verdict` and `dispute` line is an entry already scored: it skips steps 2–4 and goes to step 5 as written, beside this batch, a `loop-verdict` as SHARDS.md step 5 presents it. Its `finding` lines join step 5's findings. Its `confirm` lines need nothing here: step 7 lists afresh.

   Done when the batch is listed for the user, each entry by date and first clause, or by slug and `decided_by` for a repo decision.

2. **Get a process verdict for each entry, blind.**
   - Cut its transcript at the lock: `python <this skill's dir>/pre_lock.py --entry "<30–80 chars of the entry, no quotes or backslashes>" --out <scratch>/pre-lock-<n>.txt`. If the entry ends in `session <id8>`, add `--session <id8>`.
     - Exit 1 means no session found: transcripts age out, or the line was written by hand. Judge from the journal line alone and mark it `transcript: none`.
     - Exit 2 means several sessions appended it. Rerun with a longer substring; if it still matches several, rerun with `--session` set to the first one it lists, which wrote the entry earliest.
     - If the cut dialogue opens as a continuation (a handoff file, "continue from …"), the deliberation happened in an earlier session. Grep `~/.claude/projects/*/*.jsonl` for the handoff's distinctive text and rerun with `--prior <id8>` of the session that wrote it. Exit 3 means that prefix matches no session or several: lengthen it.
   - Dispatch one `general-purpose` subagent per entry, in parallel. Give each the brief in [`PROCESS.md`](PROCESS.md), the entry's journal line, and its pre-lock file path. Pass nothing else: no later journal lines, no issue or PR state, no account of what happened since.

   Done when every entry has a verdict block in the `PROCESS.md` format. The main thread records it as returned. A verdict you dispute goes to the user in step 5 as a dispute; it is never silently rewritten.

3. **Judge the outcome of each entry.** This step is yours, after the lock and with everything visible:
   - later journal lines on the same subject (`revisits`, outcome lines);
   - the issues, PRs and commits the entry or those lines name;
   - the current state of the code or config it decided.

   With `predicts`, judge against the prediction. Without it, judge against the `why`, meaning whether the reason it was taken for materialised, and note `no prediction`. Verdicts:
   - `held`: the reason materialised, and the risk the decision accepted has had a chance to bite. A deferred safeguard nobody has tested yet is `too-early`, not `held`;
   - `partial`: the reason materialised in part, or the accepted risk bit without defeating the reason;
   - `failed`: the reason did not materialise, or the accepted risk bit and defeated it;
   - `reversed`: undone by a later decision. Name the later entry;
   - `too-early`: no evidence either way yet. Name a recheck date. Evidence that the accepted risk has bitten is an outcome, so it is `partial` or `failed`, never `too-early`.

   Done when every entry has a verdict with at least one link or quote as evidence.

4. **Place each entry and find the patterns.**
   - Quadrant per entry:
     - sound + held = **deserved**;
     - sound + failed = **bad break**: keep the process, and check whether the failure was among the risks named at the time;
     - flawed + held = **dumb luck**: the shortcut is being reinforced;
     - flawed + failed = **earned**: the flaw is the lesson.
   - A `mixed` process names its flawed elements. For the quadrant it counts as flawed, `partial` as held and `reversed` as failed, and the quadrant reads `near <quadrant>`: sound + reversed is near bad break, mixed + held is near dumb luck and goes with the dumb-luck entries in step 5. A `too-early` outcome or an `unclear` process stays out of the quadrants.
   - The quadrant follows the overall process verdict, which leaves `record` out. A flawed `record` is reported beside the quadrant.
   - A **pattern** is one `PROCESS.md` element flawed in two or more entries, `record` included. One occurrence is a note, not a pattern.
   - Keep the attribution on every pattern: user, agent, or both. For a repo decision, use logins.
   - **Calibration**: bucket the entries that have an outcome by stated confidence (<0.6, 0.6–0.8, >0.8), as `fields.py` printed it in step 1, leaving out an entry that shows `-`, and give each bucket's held rate with its N. Below N=10 in a bucket, say it is a trend, not a calibration.

   Done when every entry has a quadrant, `too-early` or `unclear`, and every pattern lists its entries.

5. **Present** in this order:
   1. dumb-luck entries;
   2. patterns, most entries first;
   3. calibration;
   4. single notes.

   Each finding states the process element, the entries behind it, who it is attributed to, and one candidate change with its carrier. Pick the carrier with `~/.claude/plugins/marketplaces/jarvis/reference/baseline-carriers.md`:
   - `CONDUCT.md` *Judgment calibration* (with `principal/profile.md` *Tendencies*), for how either side weighs a decision; where the user-level rules have no such files, user-level `CLAUDE.md`;
   - `/grill`, for checks that belong at decision time;
   - the journal format in user-level `CLAUDE.md`;
   - a repo's `AGENTS.md`, when the pattern is project-scoped.

   List the subagent verdicts you dispute separately. Ask the user to confirm or correct the per-entry verdicts. That confirmation is the spot-check, since Claude grading its own framings carries self-preference. Edits wait until the user picks candidates. For a skill or rules-file edit, call the Skill tool with `writing-for-agents` first, where it is installed.

6. **Write the review lines.** For each confirmed entry, append one review line to the journal holding the entry, with the heredoc recipe in `~/.claude/plugins/marketplaces/jarvis/reference/memory-bounds.md`:

   `- YYYY-MM-DD — review of <entry date> "<first clause>" — process sound|mixed|flawed|unclear (<flawed elements>) · record sound|flawed|unclear · outcome held|partial|failed|reversed|too-early [recheck <date>] · <quadrant> · lesson: <one clause> · by user|agent|both`

   A repo decision's review goes to its PR, in the format in `REPO-JOURNAL.md`; a shard entry's goes to the current quarter's shard, by PR, as `SHARDS.md` step 6 says.

   Mark each pending line the user answered `- [x] <date> confirmed|corrected|dropped` in its report.

   Done when every confirmed entry has its line or PR comment, every answered pending line is marked, and `tail -n <k> decisions.md | wc -c` shows each journal line ≤1 500 bytes.

7. **Confirm the repo journal's `proposed` decisions.** Only when the project repo has `docs/decisions/`, and on every run, whatever batch steps 1–6 took. Follow *Confirmation pass* in [`REPO-JOURNAL.md`](REPO-JOURNAL.md): the oldest files waiting on this user's login, one question for the batch, one PR in the project repo.

   Done when that PR is open, the list printed `-- 0 of 0`, or the user left every listed file as it is.
