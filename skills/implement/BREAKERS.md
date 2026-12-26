# /implement — breaker step

Read from `SKILL.md` step 5: after the local pass, before the first push. Breakers are fresh subagents told to *break* the finished change by running it; a reviewer reads the diff, a breaker executes it. The rules are `docs/plans/breaker-rules.md` on the repo's default branch; the B1–B11 below are the clauses of the decision that file cites. This file is the run's flow; the rules file decides what goes into a breaker's brief, and wins where the two disagree on it.

Running before the push puts every breaker fix into the first pushed head, so CI and step 6's review read the fixes (they introduce defects of their own; the rules file cites the PRs where they did), and the PR leaves draft only after the step.

## Gate

Run the block in the same Bash call that sets `$REPO` and `$DEFAULT` (step 0), `RISK=<LOW|MEDIUM|HIGH|CRITICAL>`, the tier this run writes in its `Risk:` line, and `DANGER_RE`, on a clean tree after the last commit. `DANGER_RE` is an extended regex over repo-root paths for the **danger paths**: the ones the rules file's when-to-run section (§1) says get breakers even on a refactor, called its danger row below. One alternative per path it names there, a directory as `^<dir>/`, a file as `^<file>$`, each written from the repo root as the tree lays it out. Rules that name no such path give `DANGER_RE=''`, and no diff is raised.

```bash
set -e
: "${REPO:?set REPO in this Bash call (step 0)}" "${DEFAULT:?set DEFAULT in this Bash call (step 0)}"
: "${RISK:?set RISK to the tier of the Risk line (LOW, MEDIUM, HIGH or CRITICAL)}"
: "${DANGER_RE?set DANGER_RE to the danger paths of the rules file, empty when it names none}"
case "$RISK" in LOW|MEDIUM|HIGH|CRITICAL) ;; *) echo "RISK must be LOW, MEDIUM, HIGH or CRITICAL, got $RISK" >&2; exit 1 ;; esac
[ -z "$(git status --porcelain)" ] || { echo "commit first: breakers attack a commit, on a clean tree" >&2; exit 1; }
git fetch -q origin "+refs/heads/$DEFAULT:refs/remotes/origin/$DEFAULT"
BASE="refs/remotes/origin/$DEFAULT"
git rev-parse --verify -q "$BASE^{commit}" > /dev/null || { echo "no origin/$DEFAULT after the fetch" >&2; exit 1; }
if ! git cat-file -e "$BASE:docs/plans/breaker-rules.md" 2>/dev/null; then
  echo "breakers: skip — no docs/plans/breaker-rules.md on origin/$DEFAULT"; exit 0
fi
git show "$BASE:docs/plans/breaker-rules.md" > <scratch>/breaker-rules.md
git diff "$BASE"...HEAD > <scratch>/breaker.diff
[ -s <scratch>/breaker.diff ] || { rm -f <scratch>/breaker-rules.md <scratch>/breaker.diff; echo "empty diff against origin/$DEFAULT" >&2; exit 1; }
NUMSTAT=$(git --attr-source="$BASE" diff --numstat "$BASE"...HEAD -- . ':(exclude,glob)**/*.lock' ':(exclude,glob)**/*-lock.json' ':(exclude,glob)**/*-lock.yaml' ':(exclude,glob)**/*.snap' ':(exclude,attr:linguist-generated)' ':(exclude,attr:linguist-generated=true)')
LINES=$(printf '%s\n' "$NUMSTAT" | awk '$1 != "-" { s += $1 + $2 } END { print s + 0 }')
DANGER=no
if [ -n "$DANGER_RE" ]; then
  git diff --name-only -z --no-renames "$BASE"...HEAD > <scratch>/breaker-paths
  HIT=0; grep -qzE -e "$DANGER_RE" <scratch>/breaker-paths || HIT=$?
  rm -f <scratch>/breaker-paths
  case "$HIT" in 0) DANGER=yes ;; 1) ;; *) echo "grep cannot read DANGER_RE: $DANGER_RE" >&2; exit 1 ;; esac
fi
case "$RISK" in HIGH|CRITICAL) N=2 ;; MEDIUM) N=1 ;; LOW) N=0 ;; esac
if [ "$DANGER" = yes ] && [ "$N" -lt 2 ]; then N=2; fi
SECOND=after-fix
if [ "$LINES" -gt 600 ]; then
  if [ "$N" -eq 0 ]; then N=1; else SECOND=always; fi
fi
if [ "$N" -eq 0 ]; then
  rm -f <scratch>/breaker-rules.md <scratch>/breaker.diff
  echo "breakers: skip — risk $RISK, no danger path, 600 lines or fewer"; exit 0
fi
echo "breakers: count=$N second-round=$SECOND sha=$(git rev-parse HEAD) risk=$RISK danger=$DANGER lines=$LINES"
```

- **Where.** Only a repo whose default branch carries the rules file; elsewhere the block prints the skip and the PR gets no breaker section. The rules come from a freshly fetched `origin/$DEFAULT` (an explicit refspec, so a single-branch clone gets the ref too), so a PR cannot write its own brief or switch the step on for itself. The block names it in full, `refs/remotes/origin/$DEFAULT`: a tag or a local branch called `origin/$DEFAULT` would win over the short name.
- **How many (B3).** HIGH/CRITICAL 2, MEDIUM 1, LOW none. A diff on the danger paths (`$DANGER_RE`) gets at least 2, refactor included (a file moved out of them counts: `--no-renames` lists both sides): there the breakers confirm the behaviour did not change. Every path the rules' danger row names is raised; a path only some other row names gets its tier's count. The run takes that row as it stands: the skill adds no path and drops none, so a path that should not count is an edit to the repo's rules file, never a carve-out here.
- **Size (B4).** Lines are counted without lock files (`*.lock`, `*-lock.json`, `*-lock.yaml`), snapshots (`*.snap`) and generated code where `.gitattributes` marks it `linguist-generated` or `linguist-generated=true`. The attributes are read from `origin/$DEFAULT` (`--attr-source`, git 2.41 or later), so a PR that marks its own code generated does not shrink its own count. Above 600 the rules add a round on another lens, alongside step 6's independent review and a green CI: the second round always runs, and at LOW, with no round otherwise, that round is the one breaker (`count=1`). Otherwise the second round runs only after a fix. A PR never gets more than 3 breakers.
- A skip line is the run log's record of why no breaker ran; only two exist, an absent rules file and LOW off the danger paths at 600 lines or fewer. Any other failure (unset or unknown `RISK`, `DANGER_RE` unset or not a regex grep reads, dirty tree, failed fetch, no `origin/$DEFAULT`, a rules file that cannot be written, empty diff, a failed line count) stops the block with a non-zero exit; it is fixed and re-run, never read as a skip.

## Round 1

Spawn `count` breakers with the Agent tool, **one at a time, in the foreground**, never two at once: probe runs are heavy, and the rules forbid parallel heavy runs. Each gets a different lens from the rules file's five (§2.5); with `danger=yes`, state and safety is one of them; pick the others by what the diff changes. The PR section names each lens exactly as the section's parser reads it, lowercase:

Lenses: `состояние и безопасность`, `границы входа`, `конкурентность и очередь`, `вызывающие и совместимость`, `тесты`.

The prompt is the rules file's brief template (§5) filled in, and gives paths, not this session's reasoning: `<scratch>/breaker-rules.md` (to read whole), `<scratch>/breaker.diff`, the issue's body and comments as the contract (`gh issue view <N> --json title,body,comments` into `<scratch>/breaker-issue-<N>.json`), the worktree path and the lens. Copy these rules in, whatever the template says:

- it executes only mocks, simulations and tests, never a live system or anything real the code drives (B1): copy in, word for word, the rules file's work rules (§3) that keep it off those, every flag, endpoint and variable they ban included; a lock refusal is itself a finding;
- no commit, no push, no branch switch, no edit to a tracked file; it writes only under `<scratch>/breaker-<i>/` or `%TEMP%` and deletes its files before it returns;
- targeted tests only, no full suite;
- each finding: title, severity («важно» or «придирка», at most 5 nits), reachability scenario, `file:line`, repro command and its actual output; then what it tried that held. "Nothing broke" is a valid report.

After each breaker returns, `git status --porcelain` is empty again; a tracked edit is restored from the commit and named in the run's report as a rule breach.

## Mechanical check

A finding reaches the fix list only with a repro command, its actual output and a `file:line` (B2). One that lacks any of them is returned to its breaker once (`SendMessage` to the same agent). One still incomplete after that, or disputed (the breaker's own doubt, a mitigation it names, a premise nobody can check), goes to a separate fresh Agent that gets only the finding and the worktree, tries to reproduce it and labels it with one of these, written exactly:

Labels: `дефект`, `неверный тест`, `артефакт мока`.

The label ends the finding's cell as ` (метка: <label>)`; a finding the separate check never saw has none. A label never drops a finding: a defect joins the fix list; a wrong test in this PR's own tests is fixed like a defect; a mock artefact is a refusal, `отклонено: <why the real path holds>`.

## Fix

- **«Важно» in this PR's own code**, outside the danger paths: fixed in this PR, in a new commit. Never deferred.
- **Danger paths** (the gate's `$DANGER_RE`): fixed in place only inside this diff and only when the issue has a locked `## Plan` (step 0); otherwise deferred (B7).
- **A nit**: the author's call (B4). Fixed → like a «важно». Put off for later → deferred with a plain reason that does not use the word «отклонено» (e.g. `придирка на потом: <why>`); it counts as accepted. Rejected → deferred, reason `отклонено: <why it is not a problem>`; only this counts against the lens.
- **Pre-existing**, there before this PR: deferred, reason `до PR: <where>`. It counts as accepted.
- **Exotic, on a path not reachable from outside** (NaN, huge numbers, encodings; rules §2.4): no code change and no row; it goes on the section's optional `К сведению:` line, which the retro does not count. Input from an external client is not exotic.

Every fix — a «важно», a nit the author takes, a danger-path fix made in place — comes with a regression test that goes red before it (B6; [TESTING.md](TESTING.md) applies to it like to any test); that is what an `исправлено в` row promises. A wrong test outside this PR's own tests is pre-existing: `до PR: `.

Deferral is legal only for those: a nit, a danger path without a plan, a pre-existing problem, a refusal. A refused finding's reason starts exactly with `отклонено: ` (that spelling, the colon and the space); the parser rejects the word «отклонено» in any other spelling or position as a format error. The lens metric (B11) counts every other row as accepted.

## Round 2

When round 1 led to a fix commit, or the gate printed `second-round=always`: one more breaker, on a lens round 1 did not use, aimed at `<checked sha>..HEAD` as well as the change. Its findings go through the same check and fixes. There is no third round.

## Deferred issue

Every deferred row goes into **one issue per PR**, filed with `/file-issue` before the push (B7): one line per finding with its lens, label or reason, repro command and `file:line`, and the branch and checked SHA it came from. The table links it; the PR body's mention cross-links it to the PR. No deferred row → no issue. Under `/orchestrate` the worker names it in its report under "filed".

## PR section

The PR body carries this block, in the format the rules file's § «Секция в теле PR» defines (B5). A retro parses it by regex, so every fixed string is written exactly as here, and a row that fits no form is a format error, not a skipped row. CI does not read the section and it blocks nothing.

The rules give the section no place in the body (the repo's PR template does not change for it), so the block below places it: right before the first `## Testing` heading outside a code fence (after `## Local pass`, in this skill's body template); else at the end of the body, before its closing run when it ends with one (one or more closing lines, blank lines between them allowed: `Closes`, `Fixes`, `Resolves` or another GitHub closing keyword, then the issue; the section goes before the first line of the run). A repo template without a `## Testing` of its own still gets one, since step 5 adds the `## Testing` lines to it, so such a body gets the section right before them too; only a body without that heading gets it at its end. Write the section to `<scratch>/breaker-section.md` and the body to `<scratch>/pr.md`, then run:

```bash
set -e
[ -s <scratch>/breaker-section.md ] || { echo "no breaker section to place" >&2; exit 1; }
awk -v sec=<scratch>/breaker-section.md '
  function place(  l) { while ((getline l < sec) > 0) { sub(/\r$/, "", l); print l }; close(sec); print "" }
  { sub(/\r$/, ""); body[NR] = $0 }
  END {
    for (i = 1; i <= NR; i++) {
      if (body[i] ~ /^ *(`[`][`]|~~~)/) fence = !fence
      else if (!fence && body[i] == "## Testing") { at = i; break }
    }
    if (!at) {
      k = NR; while (k > 0 && body[k] == "") k--
      while (k > 0 && tolower(body[k]) ~ /^(close[sd]?|fix(e[sd])?|resolve[sd]?):? +[^ ]*(#|\/issues\/)[0-9]+/) {
        at = k; k--; while (k > 0 && body[k] == "") k--
      }
    }
    for (i = 1; i <= NR; i++) { if (i == at) place(); print body[i] }
    if (!at) { if (NR && body[NR] != "") print ""; place() }
  }' <scratch>/pr.md > <scratch>/pr.placed.md
mv <scratch>/pr.placed.md <scratch>/pr.md
```

Format:

- The blank line after `</summary>` and the one before `</details>` stay: without them GitHub shows the table as plain text.
- One `Проверенный SHA:` line per round, in round order: round 1's is the gate's `sha=`, round 2's the HEAD it attacked; lowercase hex, full.
- One run line (B10), after the last `Проверенный SHA:` line and before the table header, on one line, fields joined by `; ` in this order, written exactly: `Прогон: генераторы <N>; линзы: <линза>[, <линза>…]; возвращено <N>; спорных <N>; метки: дефект <N>, неверный тест <N>, артефакт мока <N>; стоимость: <N> мин, <N> токенов`. Every number is an integer, 0 included; all three labels always appear; lenses come from the closed list above. `генераторы`: breakers started, all rounds (the mechanical check's separate Agents are not counted). `возвращено`: findings sent back to their breaker that reached the table without a separate check. `спорных`: findings sent to a separate check (an incomplete returned one included). A finding counts in one of the two numbers, never both. `метки`: the `спорных` split by the label the check gave; the three sum to `спорных` and to the table rows ending in `(метка: …)`; `возвращено` plus `спорных` never exceeds the row count. `стоимость`: active minutes and tokens of all breakers and separate checks of the section, taken from the subagents' reports.
- One row per finding that passed the mechanical check, its lens first, the label (if any) last in the same cell; a `|` inside a cell is written `\|`. `→` is U+2192.
- No finding → the header and separator with no rows. No exotic note → no `К сведению:` line.
- The caveat line (`Прогон не доказывает: …`, what a run cannot prove in this repo) is the last non-blank line before `</details>`, copied unchanged from the rules file's section. A section that gives no such line: name what the mocks and simulations of this run stand in for.

```markdown
<details>
<summary>Ломатели: прогон до merge</summary>

Проверенный SHA: `<sha>`

Прогон: генераторы <N>; линзы: <линза>[, <линза>…]; возвращено <N>; спорных <N>; метки: дефект <N>, неверный тест <N>, артефакт мока <N>; стоимость: <N> мин, <N> токенов

| Находка | Исход |
|---|---|
| <линза>: <находка> | исправлено в `<sha>` |
| <линза>: <находка> (метка: <метка>) | отложено → #<N>, <причина> |

К сведению: <экзотика>

Прогон не доказывает: <строка из файла правил, без изменений>

</details>
```
