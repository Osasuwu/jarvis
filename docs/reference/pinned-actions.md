# Pinned actions

Two shared actions in jarvis run at one pinned jarvis commit: `risk-tier` and the code review
behind `code-gate`. A repository that adopts them (a *host*; jarvis is one) adds thin callers
pinned to a jarvis commit. Decisions: D2 (host prerequisites), D7 (`risk-tier` from a pinned
checkout) in `docs/decisions/2026-Q4.md`.

## What a host gets, and what it supplies

| Shared file in jarvis | What it is | Caller in the host |
|---|---|---|
| `.github/actions/risk-tier/` | the `risk-tier` required check | one job in a `pull_request` workflow |
| `.github/actions/code-review/` | the review steps behind `code-gate`: stage the PR, run the reviewer, upload the evidence (#2205) | the last step of the host's `code-review.yml` ([Code review caller](#code-review-caller)) |

The shared files carry no operator or host literal: no repo list, login, model or issue number.
Everything host-specific is a caller input; secrets are passed by name. jarvis's own callers
(the `risk-tier` job of `pr-body-check.yml`, `code-review.yml`) are the reference copies.

The `risk-tier` action takes `bot-login`. The `code-review` action takes
`claude-code-oauth-token` (the caller's `CLAUDE_CODE_OAUTH_TOKEN` secret: an action cannot read
secrets), `pr-number`, `head-sha` and `model` (the reviewer's model alias or ID, a plain name
the action checks before use; jarvis passes `opus`), all required. `model` exists from the
commit of #2297 on: a pin older than that ignores it with an "unexpected input" warning, and a
host that bumps its pin past that commit must add `model` in the same change, or its first
review step fails the job.

Never `secrets: inherit`: it hands the host's whole secret store to the pinned callee.
`tests/ci/test_jarvis_pin_guard.py` fails on it in jarvis's own workflows.

## Enablement order

0. **Enforceability, and who releases HIGH.** The host must be able to make `risk-tier` a
   required check, which takes a public repo, a paid plan or an organisation; on a private Free
   repo the hold is advisory only. Name who releases a HIGH/CRITICAL PR: releasing it takes an
   admin's approval of the head SHA.
1. **Protected paths.** Add `config/protected-paths.json` with an entry keyed by the repo's
   `owner/repo` (format: `docs/reference/github-repo-setup.md` § 4). Include `.github/**` in the
   `machinery` bucket. **A missing file, or a file with no entry for the repo, makes every diff
   HIGH**: fail-closed and visible, with the reason naming this doc. The same holds for the
   classifier's production areas (#2200): jarvis's `config/plan_review.yaml`, at the SHA the
   caller pins, needs a `class_2.prod_areas` entry keyed by the repo's `owner/repo`, or every
   diff is HIGH. Add that entry to jarvis first, then pin a SHA that carries it.
2. Merge the `risk-tier` caller job (below) so the check exists.
3. Add `risk-tier` to the required status checks of the default branch.
4. Re-sync open PRs (push, or edit the body) so they report the new required check.

## Caller templates

Replace `<sha>` with a jarvis commit that is already on its default branch, and use the same SHA
in every file.

The `risk-tier` job, inside a workflow triggered on `pull_request` (opened, edited, reopened,
synchronize) and `pull_request_review` (submitted, dismissed). Keep the job id `risk-tier` and
no `name:`, so the check context stays `risk-tier`:

```yaml
jobs:
  risk-tier:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    permissions:
      actions: read
      contents: read
      pull-requests: read
    steps:
      - uses: Osasuwu/jarvis/.github/actions/risk-tier@<sha>
        with:
          bot-login: <bot login>
```

**The reviewer's raise (#2202).** The check also reads the CI reviewer's tier raise from the
review evidence of the host's `.github/workflows/code-review.yml` (`actions: read` above), and
stays red as "waiting for the code review" until a successful review run has left evidence for
the head. A host without that workflow file reads no raise and does not wait. A host with it
also needs the re-run job, or `risk-tier` stays red until the next PR event after the review:
copy the `risk-tier-redecide` job of jarvis's `code-gate-verdict.yml` and
`.github/scripts/risk_tier_redecide.py` into the host's verdict workflow, with the verdict job
waiting for it. Details: `.github/scripts/risk_tier.md`, "The reviewer's raise".

### Code review caller

`.github/workflows/code-review.yml` (keep the file name: `risk-tier` reads the reviewer's raise
from this workflow's evidence):

```yaml
name: Code Review
on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review]
jobs:
  review:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: read
    steps:
      # BASE, never the head or the merge ref.
      - uses: actions/checkout@<checkout sha>
        with:
          ref: ${{ github.event.pull_request.base.sha }}
      - uses: Osasuwu/jarvis/.github/actions/code-review@<sha>
        with:
          claude-code-oauth-token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}
          pr-number: ${{ github.event.pull_request.number }}
          head-sha: ${{ github.event.pull_request.head.sha }}
          model: opus   # required from #2297 on: a pin past it fails the job without it
```

The action's precondition is the caller's job: the workspace is the PR's base commit, so nothing
the PR carries lands on disk as code or config; the job token is `contents: read` and
`pull-requests: read` with no `id-token`, since the reviewer's `gh` runs on it. The host needs a
root `REVIEW.md`: its base copy is the rules the reviewer judges by. The action produces evidence
only; the `code-gate` check is posted by the host's verdict workflow, copied from jarvis's
`code-gate-verdict.yml`. jarvis's own `code-review.yml` adds the maintainer dispatch path, the
`edited`-event concurrency and the `untrusted-review` environment.

**Team-repo copies (#2205).** A repo that copies the review instead of calling the action starts
each copied file with `# copied-from: <owner>/jarvis@<40-hex sha>`. The stable reference for that
copy is three files at that one default-branch commit: `.github/actions/code-review/action.yml`,
`.github/scripts/code_gate_verdict.py` and `.github/scripts/github_client.py`. The weekly retro
diffs the copy against them; a difference is either a local fix to upstream or drift to undo.

## Bumping the pin

1. Pick the jarvis commit (on its default branch) with the change you want.
2. Replace `<sha>` in every caller in one PR: the `risk-tier` job and the `code-review` step
   name one SHA.
3. That PR is a `.github/**` change, so it is HIGH and waits for a human approval on its head SHA
   (below).

Bump monthly: no pin older than 31 days, and sooner when `pin-drift` reports it stale with a
fix you need. The pinned `code_gate_verdict.py` stamps the review evidence and the host's
base-branch verdict workflow reads it, so between a merge and the next bump they are different
commits: an evidence-format change must stay readable by both until the pin moves past it.
The `coverage` record (#2300) is such a change, additive: a verdict copy older than it ignores
the key, and a newer one reads evidence without it as `evidence-clean` with a note that coverage
is unknown.

In jarvis itself the pin must be a commit already on `main` (an earlier merge commit):
`tests/ci/test_jarvis_pin_guard.py` goes red on a pin that is not an ancestor of `origin/main`,
so a fork-only commit cannot be pinned (#2087). On every `main` push that touches the pinned
code or moves the pin, the advisory `pin-drift.yml` run reports the pin as current or stale;
when stale it emits a warning naming the pin and the commits it is missing. It is not a required
check and never fails: a pin it cannot resolve is a warning as well. The guard admits no local
ref: jarvis's own `code-review.yml` names the action by the same SHA as the `risk-tier` job
(#2205).

## Residual: a PR that edits its own pin

`risk-tier` runs the classifier from the pinned commit, and reads protected paths from the tip of
the PR's base branch. The workflow file that defines the check is, however, the one in the PR
being judged: a PR that rewrites the `risk-tier` job's pin runs the new pin on itself. The
defence is the host's protected list: keep `.github/**` in the `machinery` bucket (step 1) so
such a PR is HIGH by path, and a non-admin author's HIGH PR stays red until an admin human
approves the head SHA. It does not hold a pin-rewrite PR whose author is an admin human: that PR
is green whatever its tier (`.github/scripts/risk_tier.md`, residual risk 2). That defence is
only as strong as the classifier it runs: a PR that repoints the pin to a commit whose
`risk_tier.py` always passes judges itself. The independent control is human review of
`.github/workflows/**` changes (CODEOWNERS or a ruleset on that path).

In jarvis the pin-on-main guard (`tests/ci/test_jarvis_pin_guard.py`) is in-tree too: the PR it
judges can turn it off by editing the test or the pytest command in `pytest.yml`. Such a PR
touches `.github/**` and is HIGH, but the HIGH hold is skipped for an admin author, so for those
PRs human review (`waiting-human-review`) and code-gate are the only backstop.
