# Repo journal: quarter shards

Some projects keep their decision journal in the repo as quarter shards, `docs/decisions/<year>-Q<n>.md` (Osasuwu/jarvis). A shard is hand-written: `## <date> — <title>` sections, each holding `### <title>` entries, or one entry written directly under the section, with `- **Answer:**`, `- **Why:**`, `- **Counter:**`, `- **Alternatives:**`, `- **Predicts:**`, `- **Reversibility:**`, `**Confidence:**` and `- **Revisits:**` bullets. These are this user's decisions on a repo with push rights, kept in the repo instead of the project's `decisions.md` (user-level `CLAUDE.md` § Memory), so that file holds none of them; both journals feed one batch. This file says what changes per step; a step it does not name runs as SKILL.md writes it.

## Step 1: the batch

From the repo's checkout root, `python <this skill's dir>/shards.py docs/decisions` prints one row per entry, oldest first: date, by-date, confidence, follow-up, loop, place (`<shard>:<line>`), first clause. Its docstring defines each column. Take dates, confidences and follow-ups from the rows, as with `fields.py`.

An entry is due by SKILL.md step 1's rules, read off the row:

- its by-date has passed;
- its follow-up is `reversed`;
- its by-date is `-` and its date is more than 30 days old.

Skip an entry whose follow-up is `reviewed`, or `recheck <date>` with that date still ahead.

Shard and memory entries share the batch, oldest first, up to 10. A due **loop entry** (`loop` in its row: the loop's own prediction, an entry that predicts something under a self-improve heading or in words; a project with no self-improve loop has none) joins the batch on top of the cap: the loop's prediction is among the newest entries, and an oldest-first cap would never reach it.

To read an entry, open its shard at the place; the entry runs to the next heading. List it for the user by date and first clause.

## Step 2: pre-lock material

Run `pre_lock.py --entry` with 30–80 characters from one line of the entry's `**Answer:**`, or of its body when it has none (an answer wraps across lines, and the match is per line). A section heading ending in `(session <id8>)` gives `--session <id8>`.

## Step 3: outcome

Judge against `Predicts`, or against `Why` when it predicts none. The later lines on the subject are later entries' `Revisits` bullets, and the later sections of the same grill: Osasuwu/jarvis's 2026-Q3 shard records supersession by number instead (`(supersedes D15, D20, D26)` in a heading, `D15 … — superseded` in a bullet), which `shards.py` does not resolve, so read on past the entry for its number before calling it `held`.

A loop entry's evidence is the loop's own output: its run records, its reports, a backtest of it. A verdict built from it is the **loop verdict**: the loop grading itself, so it is a proposal, never a score. It counts only what the loop cannot grant itself (the user's verdicts, issues closed as done rather than dropped). Write it down as proposed and mark it **unconfirmed**.

## Step 4: places

A loop entry stays out of the quadrants and calibration here: the user has not answered yet. Step 5 places it once they do.

## Step 5: present

Loop verdicts come first, in their own block, each with its evidence and the word **unconfirmed**, and each gets its own question: confirm, correct, or leave open. A batch answer about the other verdicts leaves every loop verdict unconfirmed. On confirm or correct, place the entry by SKILL.md step 4's rules, from its process verdict and the outcome as the user answered it: its quadrant goes into its step 6 line, and its confidence joins the calibration buckets. This holds for a `loop-verdict` line an unattended run left too. One left open stays unconfirmed and comes back next run, since nothing marks it reviewed.

## Step 6: where the review goes

Append each confirmed review line, in SKILL.md step 6's format, under a `## <today> — decision-retro reviews` section at the end of the current quarter's shard. Open that shard with its `# Decision journal — <year>-Q<n>` heading when the quarter has none yet. `shards.py` reads `review of <date> "<clause>"` lines from every shard, so quote the clause exactly as its row printed it. A loop entry's line ends ` · loop verdict confirmed` or ` · loop verdict corrected`, and is written only after the user answers about that entry.

The lines go on one branch of the project repo, as one PR for the run, linked and titled as the repo's rules file says. The repo's own gates merge it.
