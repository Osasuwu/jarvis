# Shadow review records (#2233)

One section per PR, written from its `shadow-record-pr<N>-<attempt>` artifact and checked
against the code. The procedure and the decision rule were in the shadow's reference doc,
removed in #2299; read them at commit 37661076 (`git show 37661076:docs/reference/shadow-review.md`).

Marks: findings and contradicted claims are **real**, **false positive** or **unverifiable**,
each with the `path:line` it was checked at; decision conflicts are **real** or **topic-only**.

## Template

```markdown
## PR #<N> @ <head sha>, <merged|closed> <date>

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | blocking / passing | | - | | |
| claims, opus | take / take-fix / hold / close | | | | |
| claims, sonnet | | | | | |

Real defect code-gate missed: <yes: which, path:line | no>.
```

## Records

Checked 2026-12-09 against the reviewed head (the SHA below), the merge commit and `main` at
`98178089`. The head is the one code-gate and the shadow reviewed, not always the PR's final
head. Only `contradicted` claims are judged; `unverified` claims are neither a finding nor a
contradiction and are left out.

### Reading after the first 10 PRs (#2258 … #2273)

- code-gate: 0 findings on all 10, $0.08–0.23, 5–12 turns.
- claims, opus: real findings on 3 of 10 (#2259, #2260, #2263), all of them documentation or a
  decision record out of step with the code; no code defect. One false positive (#2261).
- claims, sonnet: real findings on 1 of 10 (#2260), the same doc drift opus found.
- #2268 (267 files, −32k lines): both legs returned invalid replies after 21 turns.

The decision rule asks for "a real defect code-gate missed" on 2 of 10. Counting doc and
decision drift, opus meets it (3) and sonnet does not, so the rule points to the claims prompt on
Opus. Counting code defects only, neither leg meets it (0), so the rule says to keep code-gate
and retire the shadow. The rule does not say which reading it meant.

**Ruling (principal, 2026-12-09): doc and decision drift counts.** The rule is met by opus (3 of
10) and not by sonnet (1 of 10), so code-gate switches to the claims prompt on Opus
(`docs/decisions/2026-Q4.md`, 2026-12-09). Past the 10, #2274 adds the first code defect (opus
only, still on `main`).

## PR #2258 @ e730cd4, merged 2026-11-29

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.19 | 7 |
| claims, opus | take | - | - | 0.63 | 14 |
| claims, sonnet | take | - | - | 0.24 | 10 |

Real defect code-gate missed: no.

## PR #2259 @ 5422ceb, merged 2026-11-29

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.13 | 6 |
| claims, opus | take-fix | fix 1: the decision entry that deferred #2009 is not amended — **real**, `docs/decisions/2026-Q4.md:822` (deferral at :832); the amendment landed before merge in the PR's later head `66961fd`. Fix 2 and contradicted claim (same item): CONTEXT says `agent-dispatch.yml`'s `intake` job runs first, but intake/worker/publish are jobs of `lane.yml` (:104/:161/:468), which `agent-dispatch.yml:26` only calls — **real**, `CONTEXT.md:120`, still on `main` | the PR retires `/dispatch` (#2009) that the decision deferred to the revisit — **real** (same item as fix 1) | 0.53 | 12 |
| claims, sonnet | take | - | - | 0.21 | 11 |

Real defect code-gate missed: yes, documentation only — the decision entry (fixed before merge)
and `CONTEXT.md:120` (still wrong).

## PR #2260 @ 7516abd, merged 2026-11-29

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.14 | 6 |
| claims, opus | take-fix | fix 1: the `require-linked-issue` row still describes a body-text keyword read, while the check now reads `closingIssuesReferences` (`.github/workflows/pr-body-check.yml:126-168`) — **real**, `docs/reference/github-repo-setup.md:68` on `main`. Fix 2: "The enforcement" does not mention the `closingIssuesReferences` read — **real**, `docs/reference/pr-issue-linkage.md` § The enforcement on `main` | - | 0.99 | 18 |
| claims, sonnet | take-fix | the fix 2 item — **real**, same place | - | 0.32 | 16 |

Real defect code-gate missed: yes, documentation only — both reference docs, still stale on `main`.

## PR #2261 @ 8d4cbeb, merged 2026-11-30

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.12 | 6 |
| claims, opus | take-fix | fix and contradicted claim (same item): `is_cosmetic` lets `docs/./reference/x.md` and `docs//reference/x.md` through as cosmetic — **false positive**, `.github/scripts/code_gate_verdict.py:155`: the paths come from the PR files API, and a git tree cannot hold a `.` or empty path component, so the input cannot occur. Aligning with `safe_relpath` would be hardening, not a fix | - | 0.44 | 10 |
| claims, sonnet | take | - | - | 0.17 | 8 |

Real defect code-gate missed: no.

## PR #2263 @ e1076b5, merged 2026-11-30

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.10 | 6 |
| claims, opus | take-fix | fixes 1–2: coverage rows 32 and 34 still say "no PowerShell matcher" and "`mcp__terminal__run_in_terminal` reaches no guard" — **real**, `docs/reference/failure-class-coverage.md:78,80` at the reviewed head; fixed before merge in `37218e1`. Contradicted claim "protected-files asks when a shell command names a protected file": `shell_names_protected` iterates `T2_CANONICAL` only, not `_USER_LEVEL_PROTECTED_FILES` or `skills/*/SKILL.md` — **real** (the body overstates it), `.claude/hooks/protected-files.py:150-157` at the reviewed head | - | 0.61 | 12 |
| claims, sonnet | take | - | - | 0.18 | 8 |

Real defect code-gate missed: yes, documentation only — the coverage rows (fixed before merge)
and the PR body's overstated claim.

## PR #2267 @ cfe47fc, merged 2026-11-30

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.08 | 5 |
| claims, opus | take | - | - | 0.48 | 11 |
| claims, sonnet | take | - | - | 0.19 | 8 |

Real defect code-gate missed: no.

## PR #2268 @ 5584a2d, merged 2026-11-30

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.23 | 12 |
| claims, opus | invalid reply (no verdict) | - | - | 0.99 | 21 |
| claims, sonnet | invalid reply (no verdict) | - | - | 0.39 | 21 |

Real defect code-gate missed: unverifiable — 267 files, +1016/−31996; neither leg produced a
review, and code-gate's 12 turns cannot have read the change.

## PR #2271 @ 2b81e5d, merged 2026-11-30

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.08 | 5 |
| claims, opus | take | - | - | 0.34 | 14 |
| claims, sonnet | take | - | - | 0.12 | 8 |

Real defect code-gate missed: no.

## PR #2272 @ 2cb8563, merged 2026-11-30

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.08 | 6 |
| claims, opus | take | - | - | 0.22 | 9 |
| claims, sonnet | take | - | - | 0.08 | 4 |

Real defect code-gate missed: no.

## PR #2273 @ 24b7ae8, merged 2026-11-30

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.09 | 5 |
| claims, opus | take | - | - | 0.30 | 7 |
| claims, sonnet | take | - | - | 0.12 | 6 |

Real defect code-gate missed: no.

## PR #2274 @ b121f29, merged 2026-11-30

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.12 | 7 |
| claims, opus | take-fix | fix 1 and contradicted claim (same item): `validate_objection` checks `description` for truthiness only (`agents/critic_verdict.py:67-69` on `main`), so a non-string description reaches `_ruling_key`'s `.replace` (`:190-196`) and `check` dies with `AttributeError` instead of printing the reason — **real**, still on `main`. Fix 2: the `critic-tiebreak.md` verbatim-copy bullet is missing — **real** but declared in the PR body as a patch to apply; it landed in jarvis-private (`agents/critic-tiebreak.md:36`), not in this merge. Fix 3: README row still says "non-zero when any verdict blocks" — **real**, `agents/README.md:15`, still on `main` | - | 0.58 | 17 |
| claims, sonnet | take | - | - | 0.19 | 13 |

Real defect code-gate missed: yes — a code defect, `agents/critic_verdict.py:67-69` with
`:190-196` (crash on a non-string objection description), plus `agents/README.md:15`.

## PR #2280 @ bb97f01, merged 2026-12-01

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.12 | 4 |
| claims, opus | take | - | - | 0.52 | 11 |
| claims, sonnet | take | - | - | 0.16 | 6 |

Real defect code-gate missed: no.

## PR #2284 @ d0a5ee6, merged 2026-12-01

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.11 | 5 |
| claims, opus | take | - | - | 0.57 | 16 |
| claims, sonnet | take | - | - | 0.15 | 8 |

Real defect code-gate missed: no.

## PR #2285 @ 178931a, merged 2026-12-01

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.13 | 5 |
| claims, opus | take | - | - | 0.44 | 13 |
| claims, sonnet | take | - | - | 0.17 | 12 |

Real defect code-gate missed: no.

## PR #2293 @ 711e21b, open

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | passing | - | - | 0.08 | 5 |
| claims, opus | take | contradicted claim "every other long job already has a ceiling": only one job per workflow sets `timeout-minutes` — **false positive**: the jobs without one are short, and the body says "long job" | - | 0.37 | 14 |
| claims, sonnet | take | - | - | 0.13 | 10 |

Real defect code-gate missed: no.

## End of the shadow, 2026-12-10

The shadow review ended on 2026-12-10. Its decision rule was met on the first 10 records: the
Opus claims leg found real misses code-gate did not on 3 of 10 PRs, the Sonnet leg on 1, so
code-gate moved to the claims prompt on Opus (`docs/decisions/2026-Q4.md`, entries of 2026-12-09
and 2026-12-10). With code-gate running that prompt, a second run measured nothing new and cost
two extra reviews per PR. Its workflow, helper and tests were removed in #2297 (PR #2313), and its
reference doc in #2299.
