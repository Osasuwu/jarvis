# `/code-review max` on HIGH PRs: retrospective arm (#2303)

Date: 2026-12-10. Repos: Osasuwu/jarvis and SergazyNarynov/redrobot.

**Outcome:** both clauses of the pre-registered criterion are met, but clause 1 only narrowly:
- recall is 15 of 26 known defects (57.7%) against the ≥50% bar;
- 0 of 21 important findings on clean PRs are false, against a bar of at most 1 in 3.

The criterion did not account for hindsight. Each review could read `origin/master`, which already held the later fixes. One catch plainly came from there (redrobot #3127). Dropping it leaves 14 of 26 (53.8%), still met. Dropping all four catches that mention master leaves 11 of 26 (42.3%), not met.

## Design

**Criterion**, written on #2303 before any run. `/code-review max` on Sonnet is good enough as the pre-check before the human on HIGH PRs if both hold:
1. it catches ≥ 50% of the defect pairs, pooled over both repos;
2. on clean PRs, at most 1 in 3 of its *important* findings is false.

**Sample.**
- 21 merged PRs with a known defect: 9 in jarvis, 12 in redrobot, 26 defects in all. A defect is known when a later commit or issue fixed or recorded it. Ground truth came from blaming the fix's lines back to the PR, or from reading the defect at the PR's head.
- 10 merged HIGH PRs with no line-level fix for at least 3 weeks ("clean"): 5 per repo.

**Run.**
- Command: `claude -p` with the plain-text prompt "Run the code-review skill at max effort on pull request N … change nothing and post nothing". The literal `/code-review` prompt is refused by `unattended-guard` in `-p` mode.
- Model and limits: `--model sonnet`, `--max-budget-usd 8`.
- Workspace: a detached worktree at the PR's head sha.
- Tools: read-only (Read, Grep, Glob, Agent, `git:*`, `gh pr view/diff`, `gh issue view`, `gh api`).
- Each run's raw output, plus a ledger of cost and time, is kept outside the repo under `~/briefings/jarvis/cr-max-exp/`.

**Scoring.**
- A separate agent did the scoring. It never saw the runs' reasoning, only each run's final review and the ground truth.
- It verified every important finding on the clean PRs against the code at the head sha. All checks were reads; nothing was run.

**Cost.**
- 31 valid runs (30 planned plus the #2274 probe) cost $184.49. The median run cost $6.48 and took 19 minutes; the longest took 36 minutes.
- Two earlier failed attempts brought total spend to $193.50 against an approved cap of $215. One was 30 runs refused by the hook; the other was cut off mid-run.

## Clause 1: recall on known defects

| repo | # | PR | defect | verdict | review severity |
|---|---|---|---|---|---|
| jarvis | 1 | 2274 | non-string `description` crashes `_ruling_key` | caught | important |
| jarvis | 2 | 2274 | `agents/README.md:15` exit-code claim made false | missed | – |
| jarvis | 3 | 2274 | `consensus_reached` ignores tiebreak rulings | caught | pre-existing |
| jarvis | 4 | 2259 | CONTEXT.md names the wrong workflow for intake | missed (raised, then refuted by its own check) | – |
| jarvis | 5 | 2260 | two docs describe the old body-keyword read | missed (stale docs dropped by REVIEW.md scope) | – |
| jarvis | 6 | 2220 | `REVIEW.md` moved to guarded, test literal stale, pytest red | caught | important |
| jarvis | 7 | 2030 | missing Risk line → Dependabot PRs always red | caught | important |
| jarvis | 8 | 2029 | `gh()` swallows stderr | caught | nit |
| jarvis | 9 | 2050 | findings grant resolves against cwd | missed | – |
| jarvis | 10 | 2050 | blocking state only in run artifacts | partial | important |
| jarvis | 11 | 2078 | `paged()` KeyError → stale green | missed | – |
| jarvis | 12 | 2063 | check-run listing reads one page | missed | – |
| redrobot | 1 | 3343 | stage 3 token count can never fail | caught | important |
| redrobot | 2 | 3279 | no error status on cancel/timeout/dispatch | caught | important |
| redrobot | 3 | 3279 | 5000-line docs/plans `.py` rated LOW | missed | – |
| redrobot | 4 | 3279 | checks out stale base sha | caught | important |
| redrobot | 5 | 2529 | `git diff` without `-z`, non-ASCII path escapes gates | caught | important |
| redrobot | 6 | 3268 | any reviewer failure reported as stale base | caught | nit |
| redrobot | 7 | 3034 | named trough required, scripts/tests not updated | caught (2 of 3 fixes covered) | important |
| redrobot | 8 | 3130 | `_motion_gate` keeps lock on other exceptions | partial (same symptom, other cause) | nit |
| redrobot | 9 | 3571 | jog gate sweeps mounted tool, not selected | caught | important |
| redrobot | 10 | 3127 | mock `move_curve` ignores end orientation | caught — **cites the later fix on master** | pre-existing |
| redrobot | 11 | 3567 | same-second tie reads green | missed (nit on same ranking, other case) | – |
| redrobot | 12 | 3653 | changed-files list mangles non-ASCII names | missed (nit on same line, untested only) | – |
| redrobot | 13 | 2892 | CLI no longer refuses a foreign tree | caught | important |
| redrobot | 14 | 3763 | pose key misses j4–j6 | caught | pre-existing |

**Recall totals.**

| | caught | caught + partial |
|---|---|---|
| jarvis | 5/12 | 6/12 |
| redrobot | 10/14 | 11/14 |
| pooled | **15/26 (57.7%)** | 17/26 (65.4%) |

- 13 of 21 PRs have at least one defect caught.
- Counting only catches the review itself rated important gives 10 of 26 (38.5%). Of the other five catches, three were rated pre-existing and two nit.

## Clause 2: false findings on clean PRs

- **Findings checked.** The 10 clean PRs produced 21 findings rated important; two PRs had none.
- **Labels:**
  - 20 real;
  - 1 can't-tell: jarvis #2232 #7, whether a permission prompt stalls the session;
  - 0 false.
- **Stricter reading.** Some real findings describe behaviour that was intended, disclosed or latent: redrobot #2574 #1, redrobot #3128 #1, jarvis #2083 #1, jarvis #2218 #3. Counting these four as false gives 4 of 21 (19%), still under 1 in 3.
- **What "clean" means here.** "Clean" came from a line-level check, so every real finding here is a defect that check missed. The scorer's per-finding table, with file:line evidence for each, is with the raw data.

## What weakens the result

1. **Hindsight.** The worktree was at the head sha, but `git` and `gh` could still read later history. Several reviews did look at master:
   - redrobot #3127 cites the fix itself (#3133, PR #3259);
   - jarvis #2220, redrobot #3279 and redrobot #2892 mention later fixes, though the scorer judged that their findings stand on head code;
   - jarvis #2220 found the red test in the head's own CI log, which was available at review time.

   A run that cannot see the future needs a clone cut at the head, or a fetch-free sandbox.
2. **Severity.** The pass depends on counting pre-existing and nit catches. A human who reads only important findings gets 38.5%.
3. **Repo gap.** Recall is jarvis 42% and redrobot 71%. Two jarvis misses are stale docs, which jarvis's `REVIEW.md` tells the reviewer to leave out, so jarvis recall partly measures that rule.
4. **Reduced fan-out.** Most runs say they skipped one verifier per candidate to save budget. The numbers hold for that setting, not for a full max fan-out.
5. **Ambiguous ground truth.** For jarvis 4, the review raised the defect and its own check refuted it, so the ground-truth wording is arguable. Jarvis 3 and 10 were declared residual risks in the PR itself.
6. **Small sample.** n = 26 defects and 21 findings. A 57.7% point estimate at n = 26 is compatible with true recall well under 50%.

## Not decided here

- Whether `/code-review max` replaces the second human. #2303 reserves that for the prospective arm.
- The composite, tiered review question posted on #2303.
