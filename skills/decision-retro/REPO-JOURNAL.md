# Repo journal: team decisions

A project shared by several people keeps its decisions in the repo, under `docs/decisions/`, one file per decision. The rules for the format are in that directory's `README.md`; read it first. The project's `decisions.md` still holds this user's solo decisions for it, so a batch can draw on both journals.

**The format is the README's**. The README lists what this retro reads in its section «Что читает `/decision-retro`»: the fields, the body sections, the confirmation table, where the review goes and the check command to run after a write. Read that section before Step 1; it wins over the names below, which are the ones it gave when this file was written. A README without that section: take each name from the format the rest of the README defines, and name for the user every field or section below that it does not define; judge without it rather than guess one. The section names below are Russian, and `confirm.py` looks for exactly these: a file that names them otherwise comes out of its list as a `skip` line, and that cell is the person's to fill by hand.

The fields that matter here:

- `decided_by`: the logins of the people who **made** the decision. Several logins mean a joint decision.
- `participants`: the logins of the people who **confirm** it, each in their own column.
- `status`, `supersedes`, `confidence`, `reversibility`.
- The body sections `## Почему`, `## Альтернативы`, `## Возражения` (`возражение: <login> — <point>`), and the confirmation table.

Agents work under their person's login, so the file does not record the agent's share. That share is read from the dialogue. One status does record it.

**`accepted`: the agent took the decision.** It is in force at once and waits for no signature: the participant's cell is empty by design, and anyone can still dispute it. The README's definition of the status binds; where it has none, no file carries the status. The form it takes:

- **The small class only**: under `## Класс` the lines `трогает ядро`, `уровень milestone` and `необратимо` read `нет`, and `решают` reads `один`. A missing or incomplete section is not the small class.
- **From the day the README names** for the status, by the file's `date`, such a decision with `origin: manual` is never `proposed`. Older files are not rewritten, so an earlier `proposed` one still waits for its signature, and so does a grill's: there `proposed` means the grill lacked data.
- A decision with the person's own words is `confirmed`, and one that waits on an outside event is `blocked`.

## Step 1: subjects

A subject is any file in `docs/decisions/` other than `README.md` and `INDEX.md` whose `status` is `accepted`, `confirmed`, `disputed` or `superseded` and whose history holds a lock (Step 2). A `proposed` or `blocked` decision is not locked yet, so it stays out of the scored batch; a `proposed` one goes through the *Confirmation pass* instead. Neither is a `superseded` file that no commit ever set to `accepted`, `confirmed` or `disputed` — one that went from `proposed` straight to `superseded`, or was born `superseded`: list it for the user as unlocked, outside the batch.

A subject is due when either holds:

- its `date` is more than 30 days old;
- its `status` is `superseded`. The file that names it in `supersedes:` is the reversal.

A repo file's `predicts` is its `## Предсказание` section, where the repo's `README.md` defines one. When the section names an observable and a date, judge the outcome against it. When the file has no such section, or it reads `нет (…)`, judge against `## Почему` and note `no prediction`.

Skip a file whose review comment already exists (see Step 6), unless that review said `too-early` and its recheck date has passed. List each file by `date`, `slug` and `decided_by`.

## Step 2: lock and pre-lock material

The **lock** is the first commit to the file that sets `status` to `accepted`, `confirmed` or `disputed`. If the file was born `accepted` or `confirmed`, the lock is its first commit; a later signature on an `accepted` file does not move it. Find it with `git log --reverse --format='%H %aI' -p -- <file>`.

Build `<scratch>/pre-lock-<n>.txt` from the following, cut at the lock's timestamp:

1. The file as of the lock: `git show <lock-sha>:<path>`.
2. The thread of the PR that added the file: its body, comments and reviews dated before the lock. Find the PR with `gh pr list --state all --search <first-commit-sha>`, then read it with `gh pr view <N> --json body,comments,reviews`. Do the same for any Discussions thread linked from a confirmation cell.
3. The decider's own session, when this user is in `decided_by` and the file was written in a local session. Run `pre_lock.py --entry "<30–80 chars of the ## Ответ line>"`. It finds an Edit or Write of a file under a `decisions/` directory. Append its output.

Leave out everything after the lock: later commits to the file, and later comments. A teammate's own session is on their machine, so their reasoning reaches the judge only through the PR or Discussions thread and the file itself. A judge that sees only part (1) marks `transcript: file-only`.

## Step 4: attribution

Attribute by login instead of `user|agent|both`. Use the logins who steered the element, plus `agent` when the dialogue shows the agent steering it. A joint decision is attributed to every login in `decided_by`, unless the thread shows one of them steering. A decision whose lock is `accepted` is attributed to `agent`, unless the dialogue shows a person steering it: its `decided_by` names the login the agent worked under.

A pattern is per person. An element is a pattern when it is flawed in two or more entries attributed to the same login. A flaw shared across logins is a team pattern.

## Step 5: carriers

A team pattern, or a pattern attributed to a teammate, is carried by the repo: its `AGENTS.md`, the decision-file template in the README, or the repo's `/grill`. `CONDUCT.md` and `principal/profile.md` carry only the agent's and this user's own patterns. Present a teammate's pattern as a candidate for them to accept; it is not an edit the user makes on their behalf.

## Step 6: where the review goes

A decision file holds no outcome lines. The README forbids them, because the PR is the record. Post the review as a comment on the PR that added the file, where every participant sees it:

`decision-retro review of <slug> — process sound|mixed|flawed|unclear (<flawed elements>) · record sound|flawed|unclear · outcome held|partial|failed|reversed|too-early [recheck <date>] · <quadrant> · lesson: <one clause> · by <login>[, <login>…][, agent]`

Post only the verdicts the user confirmed in step 5. That confirmation covers the post.

## Confirmation pass

A `proposed` file waits for the people in `participants` to fill their cells, and without a pass that asks, the backlog grows with nobody looking at it. An `accepted` file waits for nobody and never enters this pass. The pass, SKILL.md step 7, puts the oldest of them in front of the user on every run. It stays apart from the scoring: nothing here enters steps 2–6.

**Their cell** is the user's column in the `**Решение целиком**` row of the table under `## Критики и подтверждения`. The README's rule for it (§ Тело, item 6) binds: an agent works under its person's login, so it fills the cell only with the person's **verbatim quote** in «…», with the date, where it was said, and the question it answers when the quote needs one. A paraphrase is no confirmation: the cell stays empty and the file stays `proposed`. A teammate's column is theirs alone.

[`confirm.py`](confirm.py) does every read and write of the table, so the cells and `status` move only by that rule:

1. **List.** Take the login from `gh api user --jq .login`, then run `python -X utf8 <this skill's dir>/confirm.py list docs/decisions --login <login>`. It prints the files waiting on that login, oldest first, at most 25, one per row (date, slug, first line of `## Ответ`), then `-- <shown> of <total> awaiting <login>`. 25 is the batch cap: one answer covers one batch, and an older backlog comes through over several runs. A `skip` line on stderr is a file the script cannot read: broken frontmatter, no participants, a missing or misspelt status, or no cell for the login. Name it for the user, outside the batch. Exit 1 with `no such directory` means the wrong checkout, not an empty backlog.
2. **Ask once.** Show the rows as listed, then one question: `Confirm all <n>, except any you name?` With each named file the user says whether it is disputed, and on what point, or left as it is. A named file with no word on which is left as it is.
3. **Write.** In a branch of the project repo, named by its rules file:
   - `confirm.py confirm --login <login> --cell "<cell>" <files>` for every file the user did not name, where `<cell>` is `«<the user's answer, verbatim; its line breaks as ' / '>» — ответ <login> на «<the question as asked>», чат с агентом <YYYY-MM-DD> (decision-retro, сессия <id8>)`. It fills the user's cell and sets `confirmed` only where every participant's cell is then filled; a file still waiting on a teammate stays `proposed`. It refuses the whole batch, writing nothing, when the cell does not open with the «…» quote or carries no date, or a file is not waiting on this login.
   - `confirm.py dispute --login <login> --point "<the user's point, in their words>" <file>` for each disputed file: an `возражение:` line under `## Возражения` and `status: disputed`.
   - Then the check command that section names, when it names one.
4. **One PR** for the batch, linked and titled as the repo's rules file says. Its body quotes the question and the answer verbatim and lists the files in three groups: `confirmed`, still `proposed` (waiting on whom), `disputed`. Then tell the user how many are left awaiting them.

Done when the PR is open and its diff touches, per file, the `status` line, the user's own cell and, for a dispute, the `## Возражения` section.
