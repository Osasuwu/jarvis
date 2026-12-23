# Development process details

Pull-only detail for AGENTS.md → *Development process*.

## Design RFC / proposal / debate

Goes to **GitHub Discussions, not an issue and not a PR.** Approval = thread resolution by the task initiator (user if user-started; orchestrator/PM if agent-started). The decision lands in `docs/decisions/` with the PR of the work it belongs to.

## Fix > track for trivial reversible (#428)

Trivial, reversible, scope-obvious change (<30 min, own repo): **fix inline**. Don't open a tracking issue you'll close in 5 minutes — that's paperwork. Issues are for things you can't finish now, want to discuss, or that will outlive this session.

- **Fix inline**: stale doc fragment (broken link, version mismatch); missing test for newly-touched code; typo/comment cleanup adjacent to other work; config drift between two files; lint warning on a file you just touched.
- **Open issue**: architectural reshape >1h; cross-cutting refactor needing coordination; behavior change user should weigh in on; anything touching another active area mid-flight; foreign-owner repo where Jarvis can't merge.

The `Fix > track` rule does **not** override the rest of the development process — fixes still go through PR review, with the `[no-issue]` commit-msg marker.

## Checking the code-review verdict before merging

The code-review bot posts nothing on the PR. Its findings are the `review-evidence-<attempt>`
artifacts of the Code Review run for the head SHA, one per run attempt, and the `code-gate` check
is the verdict read from them:

```bash
gh run list --workflow code-review.yml --commit <head sha> --json databaseId,conclusion
gh run download <run id> --pattern 'review-evidence-*'
```

Address valid findings with code changes, or explain in the PR why no change is needed.

## Linking a sub-issue to a parent

```bash
# The internal ID, not the issue number
CHILD_ID=$(gh api repos/OWNER/REPO/issues/CHILD_NUMBER --jq '.id')
gh api repos/OWNER/REPO/issues/PARENT_NUMBER/sub_issues --method POST -F sub_issue_id="$CHILD_ID"
```

Use `-F`, not `-f`: the ID must go as an integer. A parent is not auto-closed; the principal
closes it once its children are done.

## Deliberate simplifications carry a `ceiling:` marker

When you knowingly ship a shortcut with a known limit — global lock, O(n²) scan over a list
assumed small, naive heuristic, hardcoded single-device path — leave an inline `ceiling:` comment
naming *both* the limit and the upgrade path:
`# ceiling: O(n²) over labels, fine <200; switch to a set-diff if a repo crosses that`.

Not for ordinary "could be prettier" code — only for a corner cut against a limit you can name.
This is the cheap end of "tech debt must be visible" (`~/.claude/SOUL.md` → *Judgment
calibration*): `grep -rn 'ceiling:'` is the debt list, so a shortcut no longer needs an issue to
stay visible. An unnamed limit means you don't understand the shortcut well enough to ship it.

## No state in static storage

State (% done, ✅/❌ markers, "shipped in PR #X", sprint dates, "last audit YYYY-MM-DD") belongs
in GitHub Issues/Projects/PRs/commit history — not in markdown files, not in memory. Static
storage (this repo's `.md` files, `docs/**`) may hold: evergreen lessons, decisions + rationale,
reference info (API shapes, config locations), target architecture, pointers ("see #633 for
current status"). If a field would be wrong in two weeks, it belongs in GitHub, not here.

## Skills are edited in the operator's private repo

A skill is edited in one place (#1923): `skills/<name>/SKILL.md` in the operator's private repo,
which each of his devices loads as a Claude Code plugin from that repo's own marketplace, so the
loaded copy is the tested copy. Edit in the clone, run its tests, commit and push; plugin
auto-update brings the commit to every device (see [`docs/setup.md`](../setup.md)).

The published skills, with their tests, arrive here as a build and are never edited here:
`PUBLISHED.json` lists every such file. Rare project overrides live under `.claude/skills/`.

## Other pointers

- Decisions belong in the queryable memory store, not a markdown file (#1274).
- Path-filtered CI guards require a meta-test (#326): [`tests/ci/test_guard_test_convention.py`](../../tests/ci/test_guard_test_convention.py), detail in [`docs/reference/ci-guard-meta-tests.md`](ci-guard-meta-tests.md).
