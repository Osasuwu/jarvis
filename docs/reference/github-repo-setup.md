# GitHub repo setup — manual checklist

Guidance for bringing a new or existing owned repo to the current GitHub-infrastructure
baseline **by hand, in one pass**. This is not enforcement and not a spec for a sync tool —
per-repo deviation is legal by design (a throwaway repo doesn't need the full jarvis gate
stack; a private repo on the Free plan can't have some of it at all). Read it top to bottom once
per repo, tick what applies, stop there.

**Why this doc exists, not a sync mechanism**: decision `bfd16494-f2e7-46dc-9194-2b43935525f1`
retired the repo-baseline auto-sync approach (milestone #48) — every project needs a
meaningfully different shape, and what actually helps is a document a human follows to set up
a repo's infra, not an automated re-sync that fights per-repo customization. This doc is that
replacement. It describes the *current* jarvis baseline as a reference point to copy from and
adapt, not a canon that must match byte-for-byte. The repo-baseline machinery
(`scripts/repo_baseline/`, its manifests, CONTEXT.md's Repo-baseline glossary section) has
been fully torn down (#1755) — this doc is now the only process for bringing a repo to
baseline.

## What a new repo copies

A repo carries its own rules, hooks and gates (Osasuwu/jarvis-private#325). Copy these from
jarvis and adapt them; the numbered sections below cover the rest of the setup.

- **A rules file with its merge section** — `AGENTS.md` and its *Merge rules*: the checks that
  gate a merge, the hold, and the admin-merge carve-outs.
- **The test-quality rule file** — `docs/reference/test-quality.md`, with the rules file
  pointing at it.
- **Repo hooks in `.claude/`** — `.claude/settings.json` and the scripts it registers under
  `.claude/hooks/` (jarvis: `secret-scanner.py`, `protected-files.py` and `private_words.py`;
  adapt the protected list).
- **The required CI checks** — the workflows in §3, the scripts and actions they run, and the
  root `REVIEW.md` the review reads; then require the checks in branch protection (§3).

## 1. Labels

Group by family, not by ad-hoc naming. jarvis's current families:

- **`type`** (bare, no prefix) — `task`, `bug`, `enhancement`
- **`priority:`** — `critical` / `high` / `medium` / `low`
- **`status:`** — `ready`, `in-progress`, `review`, `rework-in-progress`
- **`area:`** — one per subsystem (`docs`, `quality`, `skills`, `config`, `infrastructure`,
  `core-agent`, `memory`, `security`, `ci-quality`, `release`, …) — pick the set that matches
  the repo's actual subsystems, don't copy jarvis's list verbatim
- **`needs-*`** — pipeline-stage gates: `needs-triage`, `needs-research`, `needs-prd`,
  `needs-grill`, `needs-plan`, `needs-rebase`
- **`afk:2-plan`** — plan-review: shared-surface/high-churn change requiring a locked
  `## Plan` section before an unattended agent may edit. `afk:3-human` is the harder tier: true HITL, no
  unattended edit at all. (`class:2`/`class:3`/`tier:1-auto`/`tier:2-review`/`tier:3-human`/
  `unsafe-for-afk` are retired names from an earlier scheme — don't copy them into a new
  repo's label set even if you still see them on older issues here.)
- **`draft`** — rough idea, not ready for triage
- **`decision-made`** — research done, decision documented in the issue
- Dependabot auto-labels (don't hand-create, they appear on first Dependabot PR):
  `dependencies`, `python`/`github-actions`/etc. per ecosystem

Create labels with `gh label create <name> --description "<desc>" --color <hex>`. Keep
descriptions — they're the only in-UI documentation of what a label means.

**If migrating an existing messy label set**: rename in place (`gh label edit <old> --name
<new>`), never delete-and-recreate — deletion detaches every issue/PR association, rename
preserves it. Collisions (old name maps to an already-existing target) need a manual
merge: re-tag bearers onto the target, verify, then delete the empty source.

## 2. Milestones

Milestone is the **single grouping primitive** — there is no separate epic-issue layer above
it. A slice of work gets a milestone, not a milestone *and* a tracking issue. Use the
milestone description for the PRD/problem-statement/decision-basis content; individual issues
link to it directly (`gh issue edit <N> --milestone "<title>"`), no `Parent: #N` epic pointer
required (recommended for traceability, not enforced — see issue-schema-check below).

Close a milestone only when every issue in it is closed or explicitly deferred with a written
reason. Don't leave milestones open indefinitely as a junk-drawer — an empty or long-stale
milestone is a hygiene smell worth a sweep.

## 3. CI gates

Minimum viable gate set, each as its own workflow file under `.github/workflows/`:

| Gate (check name) | Workflow | What it blocks |
|---|---|---|
| `code-gate` | `code-gate-verdict.yml` (evidence from `code-review.yml`) | "Review evidence" rule, see below — red unless a SHA-bound non-blocking review artifact exists, or the diff is all cosmetic and a SHA-bound review run recorded it as such |
| `require-linked-issue` | `pr-body-check.yml` | PR body has no closing keyword or `Refs` reference to an existing issue (`#N`, `owner/repo#N` or issue URL), no `[no-issue]` line (or title-final marker), no `refactor:` prefix, no `priority:critical` hotfix bypass; each bypass leaves a notice on the run. `osasuwu-bot` PRs get no `[no-issue]` / `refactor:` bypass (D14, #2055). `priority:critical` counts only when the most recent `labeled` event for it names a human other than the PR author — a bot account (actor type `Bot`, or `osasuwu-bot`), the author, or an unreadable event list gets no bypass, only a warning (#2082) |
| `pytest` (language-equivalent) | `pytest.yml` / your language's own CI workflow | Tests fail |
| `gitleaks` | `gitleaks.yml` | Secret committed. On a PR the scan reads every non-merge commit from the base branch's fetched tip to the PR's head SHA (`origin/<base>..head`), commits behind a merge's second parent included, however many commits the PR has, and none the base branch already has (#2253); an empty range is red (#2222). A push to `main` is scanned by gitleaks-action over the push's first-parent commits |
| `ruff` | `ruff.yml` | A `ruff check .` violation (rule groups pinned in `pyproject.toml` `[tool.ruff.lint].select`) or `ruff format --check .` drift, repo-wide |
| `waiting-human-review` | `waiting-human-review.yml` | Red while any review request is pending (to a user or a team, whatever the reviewer's role), while the `waiting-human-review` label is present (with or without a request; no role is read), or when the hold was last released by a non-human actor (the label goes back on) |
| `risk-tier` | `pr-body-check.yml` (job `risk-tier`; the action `.github/actions/risk-tier`, script `.github/scripts/risk_tier.py`). A host repo adds the job per `pinned-actions.md` | Red on a missing/malformed/duplicate `Risk:` line for every author, and on a HIGH/CRITICAL PR by a non-admin author (a bot, Dependabot, a write collaborator) until an APPROVED review at the current head SHA from a holder of the releasing role (admin, not a bot) sits on it. An admin-authored HIGH/CRITICAL PR is green, with its tier in the summary (#2088). Tier = max(declared line, base-commit protected paths, test weakening, classifier). Grammar and rules: `.github/scripts/risk_tier.md` |

These seven required checks (`code-gate`, `require-linked-issue`, `pytest`, `gitleaks`,
`waiting-human-review`, `risk-tier`, `ruff`) are the set enforced on jarvis's `main` (read back
from the live branch-protection settings, 2026-10-28). The first five have been enforced since
#1893; `risk-tier` (#2004) joined them once the check was live, `ruff` (#1911) joined via
#2017, and the binding block below carries all seven. Before that, #1796/#1835 had cut it down to the first four, deleting the former `owner-queue-guard`, `meta-tests`/`ci-meta.yml`, the
review retry wrapper and the advisory `issue-checks.yml`; don't copy any of those from older
docs. Repo-custom gates layer on top of this floor as needed; they don't need to match another
repo's set.

`waiting-human-review` (#1892) reports on every PR (triggers: opened, synchronize,
ready_for_review, review_requested, review_request_removed, labeled, unlabeled, and
`pull_request_review: submitted`). Its check name was fixed from the start so it never needed
renaming once #1893 made it required: the job id is `waiting-human-review` with no `name:`
override, same pattern as `require-linked-issue` in `pr-body-check.yml`. It re-fetches PR state
(`pulls.get`) rather than trusting the triggering event's payload, since a `review_submitted`
event's payload snapshot may not yet reflect GitHub clearing the submitting reviewer from
`requested_reviewers`.

A review starts a second run of this check and of `risk-tier`, and the red run from the push stays on
the head beside it. `review-release.yml` re-runs that one when the review's run ends green, so an
approval releases the PR by itself.

**The merge hold is `waiting-human-review`.** A PR with any unresolved review request
(whoever it is to), or with the `waiting-human-review` label on it (whenever it is present), or
whose hold was last released by a non-human actor (the label goes back on) fails this required
check and cannot merge, including via auto-merge. The check reads no role or team size; the
label is how a hold is placed when no review can be requested (GitHub refuses a request to the
PR's own author). Draft status remains the manual hold for a PR that isn't ready for
auto-merge to evaluate at all.

### The `code-gate` rule: "Review evidence" (#1964)

Two workflows, split so a PR can never change the rule that judges it:

- **`code-review.yml` produces evidence, decides nothing.** The review job checks out the *base*
  SHA only, then runs the review steps of the composite action `.github/actions/code-review`
  (#2205; team repos call the same action, `docs/reference/pinned-actions.md`). PR head content
  is fetched through the API into `.pr-head/`. The reviewer's sole
  write grant is `Edit(/${{ github.workspace }}/.review/findings.json)` — absolute once expanded,
  so a reviewer that `cd`s still writes the seeded file (#2179). Deterministic base steps then validate the
  reply, derive `blocking` and `findings` from it (`blocking ⇔ findings non-empty`; the claims
  reply below), check the tree is clean, stamp `sha` /
  `base_ref` and `rules` (the `REVIEW.md` blob SHA), and upload `review-evidence.json` as the artifact `review-evidence-<run_attempt>`
  (one per attempt, `overwrite: false`, 90-day retention). A re-run still deletes the earlier
  attempts' artifacts, so the verdict keeps a blocking result in its own ledger, not in the
  artifact (#2062); the upload is the review job's last step and runs unconditionally, so an
  attempt that succeeded is one that uploaded evidence. Skip paths (draft, fork, Dependabot without dispatch, cosmetic-only) upload
  `status: skipped`. The reviewer gets one retry; concurrency group `code-review-<pr>` cancels a
  superseded run (a push, a dispatch or a base change); a title/body edit gets a per-run group so
  it never cancels the review in flight (#2044). The PR comment is for humans only and is never
  parsed.
- **The reply is a claims check; the script derives the blocking bit** (#2297). The reviewer
  runs on the caller's `model` input (jarvis passes `opus`), `--max-turns 30` per attempt, and
  writes a verdict (`take`/`take-fix`/`hold`/`close`), `sure`, its fixes, its claims (each
  verified/contradicted/unverified with `path:line` evidence) and its conflicts with
  headings of the journal files directly in `docs/decisions/`. `validate` refuses a malformed reply (the retry runs, then the job
  fails and the gate reads no evidence: red); `stamp` derives `blocking` and `findings` by the
  rule in `REVIEW.md` § What blocks, so the evidence keeps `schema: 1` and the verdict side is
  unchanged, and adds a `review` record (prompt `claims-v1`, the model, the full reply, how many
  conflicts were dropped). In jarvis, `code-review.yml` passes `model: opus` at a pin that
  carries it.
- **The evidence says what the reviewer could not read** (#2300). `prepare` writes
  `.pr-head/coverage.json` beside `changes.txt` and hands its sha256 to `stamp` as a step output,
  fixed before the reviewer runs (the reviewer can write `.pr-head/`); `stamp` refuses a record
  that is missing, malformed or not that digest, and adds it to the evidence as `coverage`
  (`schema` stays 1). The record counts the changed files, their `additions` and `deletions`, and
  lists each path the reviewer had no full view of, with its reasons: `no-patch` (a change with
  content but no patch from the files API, such as a binary, a diff too large to serve or a
  removed file with lines, so not in `changes.diff`; marked `(not in diff)` in `changes.txt`), `file-limit` (past the 200 staged files), `no-blob`,
  `size-limit` (the per-file or total byte budget), `image` and `unsafe-path`. At most 500 paths
  are stored, each cut to 1024 bytes as the evidence escapes it; `truncated` counts the rest. A record is `complete`
  when nothing is left out but images: an image is listed, never read, and a code PR with a PNG
  stays `evidence-clean`. The verdict reads the record of every clean artifact it counts:
  - all complete → `evidence-clean`;
  - any incomplete → green **`evidence-partial`**: a pass that is not a full one. The check
    summary lists the unreviewed paths with their reasons (first 50, each in a code span with
    backticks and control characters replaced, then `… and N more`; the full list is in the
    artifact);
  - an incomplete record in which every changed path is listed `no-patch` or `image`, so none of
    the change is in `changes.diff` → red **`evidence-unreviewed`**, a clean result that reviewed
    nothing. A PR of only binaries, or of a generated file whose diff is too large to serve,
    lands here. The cure is a change the reviewer can read in the same PR (the code or doc that
    uses the binary), or a generated file small enough to serve its diff; a lone binary has no
    other way past, since neither admin-merge case covers it. The other reasons do not count toward it: they mean only that no staged copy exists,
    and the hunk is still in the diff (a one-line change to a lockfile over the size cap is
    partial). Paths past the 500 stored entries keep no reasons and count as read, so the floor
    errs toward partial. A record with nothing unread but images is complete, and a path with
    nothing to read (an empty file, a pure rename) is not listed at all and counts as read, so a
    binary beside a pure rename reads partial, not red;
  - a clean artifact stamped before #2300 has no record: `evidence-clean`, whose summary adds
    "This review run recorded no coverage, so what it did not read is unknown."

  Partial is green on purpose: a red would strand every PR over 200 files or with one large
  file, and no sanctioned admin-merge covers a true red. A blocking or unreadable artifact still
  wins over both, and a malformed `coverage` on a clean artifact reads `evidence-invalid` (on a
  blocking one it is ignored, so the block stays sticky). `/review-retro` counts reviewed
  evidence with `coverage.complete: false`.
- **The rules are `REVIEW.md` on the base commit** (#2204). The prompt carries the workspace
  limits, the reply schema and the order of the checks (completeness, claims, recorded
  decisions); what each check looks for is in root `REVIEW.md`, which the reviewer
  reads from its base checkout. A PR that edits `REVIEW.md` is therefore reviewed under the old
  rules; its new text is `.pr-head/REVIEW.md.pr`, data under review. `prepare` reads the blob
  SHA before the reviewer runs and fails the job when the base has no `REVIEW.md`; `stamp`
  refuses evidence without that SHA. The verdict does not read `rules` (an additive field,
  `schema` stays 1). `REVIEW.md` is in the `guarded` bucket (HIGH floor, #2200), not `gate`: a rules
  edit is reviewed like any file and needs no admin-merge. The class names stay pinned to
  `FINDING_CLASSES` by `tests/ci/test_code_gate_verdict.py`.
- **The reviewer is contained, not trusted** (#2024). The review job's token is `contents: read`
  + `pull-requests: read` with no `id-token`, and both reviewer steps pass it as `github_token`,
  so the reviewer's `gh` cannot write and the action cannot mint a write-scoped App token over
  OIDC. `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB=1` scrubs secrets from the reviewer's subprocesses; it
  needs bubblewrap, which a plain step installs before the first attempt and fails by name if it
  cannot. `--allowed-tools` is an exact list of read verbs (`git log`/`show`/`diff`/`blame`/…,
  `gh pr view`/`diff`/`list`/`checks`, …), pinned by `tests/ci/test_code_review_allowed_tools.py`
  — it reverses #1850's wholesale `git`/`gh` grants, which admitted `git config`/`-c`/`grep -O`.
  The allow/deny patterns steer; they are not a boundary (the harness matches command text). Every
  `code_gate_verdict.py` call runs as `python -I`, so a module written next to the script is never
  imported. `prepare`, `verdict` and the scheduled `resolve` also load `github_client.py` (the
  shared GitHub client) by file path from the same checkout as the script;
  `validate`/`check-tree`/`stamp`, and `resolve` on an event, load nothing beside the script.
- **`code-gate-verdict.yml` decides.** Triggered by `pull_request_target`, by a `workflow_run`
  hook on "Code Review", and by a daily `schedule` that re-decides every open PR into the default
  branch at its head (one matrix job per PR, #2079), it runs from the default branch, checks out
  only `.github/scripts` there, and never touches PR code. The `osasuwu-ci` GitHub App (key in the
  `code-gate-verdict` environment, restricted to the default branch) posts the `code-gate`
  check run; branch protection binds `code-gate` to that App's `app_id` (and `gitleaks` to
  15368), so no other workflow can satisfy the gate by creating a same-named check.
- **A public repo needs an Actions event policy for it (#2312).** Since 2026-12-02 GitHub blocks
  `pull_request_target` on a public repo that has no applicable Actions event policy; the run ends
  in `startup_failure` with no job, so nothing shows on the PR and the gate is posted late, only
  by the `workflow_run` and daily `schedule` triggers. Create one policy scoped to this workflow
  (repo admin, `POST /repos/<owner>/<repo>/actions/policies`, header
  `X-GitHub-Api-Version: 2026-03-10`; UI: Settings → Actions → Policies). It lists every trigger
  the workflow uses, since a policy's `allowed_events` reads as an allowlist for the workflows it
  matches:

  ```json
  {"name": "code-gate-verdict events (#2312)", "enforcement": "active",
   "conditions": {"workflow_path": {"include": [".github/workflows/code-gate-verdict.yml"], "exclude": []}},
   "rules": [{"type": "restrict_action_events",
              "parameters": {"allowed_events": ["pull_request_target", "workflow_run", "schedule"]}}]}
  ```

  A trigger added to the workflow later goes into this list too. A private repo is not affected.
  jarvis carries this policy (id 29791); the operator's scheduled CI reader watches the workflow's
  `pull_request_target` runs, so a `startup_failure` there reaches Telegram the next morning.

The binding below is what live protection must carry. `branch-protection-drift.yml` (#1998) reads
this block daily and goes red on any difference from `GET /branches/<default>` — an `app_id: null`
there accepts a same-named check run or commit status from any token, so an unapplied binding is a
fail-open gate. Change the block and the live setting together
(`gh api -X PATCH repos/<owner>/<repo>/branches/<default>/protection/required_status_checks`).

<!-- required-checks-binding -->
```json
{
  "require-linked-issue": 15368,
  "pytest": 15368,
  "code-gate": 3969106,
  "gitleaks": 15368,
  "ruff": 15368,
  "waiting-human-review": 15368,
  "risk-tier": 15368
}
```

**Rulesets: history of the default branch and release tags (#2146).** The same probe also goes red
unless force pushes and deletion of the default branch are confirmed blocked, by an active
ruleset rule (`GET /repos/<owner>/<repo>/rules/branches/<default>`) or by classic protection's
`allow_force_pushes` / `allow_deletions`. The job's `GITHUB_TOKEN` can read only the first:
classic protection needs Administration: read, which a workflow token cannot be given. Classic
protection on `main` blocks both too (read back with an admin token, 2026-12-23), but without the
branch ruleset below the scheduled run is red for want of a readable source, not for a real change.

Two rulesets, both active in jarvis since 2026-11-16 (read back 2026-12-23). In another repo they
are the human's to apply, like any repository setting:

- `default-branch-history`: blocks deletion and non-fast-forward pushes on the default branch,
  in a form the job token can read back.
- `release-tags`: blocks deletion and update (a force-moved tag) of `v*` tags, so a published
  release keeps pointing at the commit it was cut from. Creating a tag stays open, so
  `weekly-release` still publishes; it never moves or deletes a tag (its error path forbids
  `--force`). Without it, a release tag can be deleted or moved by any token with push
  access, the operator's included.

No bypass actors on either: whoever needs to move a tag disables the ruleset for that change, in
the UI, on purpose.

```json
{
  "name": "default-branch-history",
  "target": "branch",
  "enforcement": "active",
  "bypass_actors": [],
  "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}},
  "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}]
}
```

```json
{
  "name": "release-tags",
  "target": "tag",
  "enforcement": "active",
  "bypass_actors": [],
  "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
  "rules": [{"type": "deletion"}, {"type": "non_fast_forward"}, {"type": "update"}]
}
```

Apply each with `gh api -X POST repos/<owner>/<repo>/rulesets --input <file>.json`; read back with
`gh api repos/<owner>/<repo>/rulesets` and `gh api repos/<owner>/<repo>/rules/branches/<default>`.

`code-gate` is **green iff**:

1. at least one successful `code-review.yml` run bound to the evaluated head SHA carries a valid
   non-blocking artifact, **and** no bound run is unfinished, and none of its attempts left a
   blocking or unreadable one (`skipped` artifacts are ignored); **or**
2. every changed file is cosmetic, **and** a successful bound run carries the review job's own
   cosmetic marker for the SHA (`status: skipped`, `reason: cosmetic`, its `sha` and `base_ref`
   the evaluated ones), under the same conditions as 1 otherwise: no unfinished bound run, no
   blocking or unreadable artifact. The verdict classifies the files itself, so a marker never
   passes a PR with a code file. An all-cosmetic PR with no marker is red (`evidence-none`):
   the absence of a review is not a result (#2223). A fork's own run binds to no PR, so an
   all-cosmetic fork PR needs the maintainer dispatch, like any fork PR.

Every attempt of a bound run is read, not only the latest: its live
`review-evidence-<attempt>` artifact, or, when that artifact is listed but expired, an
`evidence-expired` entry, or, when it is not listed at all although the attempt succeeded, an
`evidence-missing` entry (a re-run deleted it). An attempt that did not succeed and left no
artifact has no entry. A run whose latest attempt failed or was cancelled contributes only its
blocking artifacts, such as one an earlier attempt left.

Run provenance: a `pull_request` run counts only if its `pull_requests[]` contains this PR and
every PR it lists is into the default branch; one that also lists a PR into another base may have
run that base's copy of the workflow, so it reads as `evidence-foreign-base` (its blocking
artifact still counts as blocking). A `workflow_dispatch` run counts only if its `run-name` is
`Code review PR #<n> @ <40-hex sha>` and its head commit is the default branch's tip or one of its
ancestors (checked through the compare API, never taken from the run payload). The artifact's
`sha` and `base_ref` must match the evaluated SHA and the current base.

**What clears what.** A clean run for the SHA — a re-dispatch or a re-run — clears
`evidence-missing`, `-expired`, `-invalid`, `-sha-mismatch`, `-base-mismatch` and
`-foreign-base`: each is a failure to produce evidence, not a verdict on the code.
`evidence-blocking` stays in force for the SHA across re-runs and re-dispatches, and after the
blocking artifact itself is gone (a re-run deletes the earlier attempts' artifacts, and every
artifact expires): the verdict records what it has read for the SHA in a ledger in the
`osasuwu-ci` App's own `code-gate` check run, which only that App writes and which never
expires. Each run is a `<!-- code-gate-ledger {...} -->` comment in the check run's
`output.text`; the verdict merges the ledgers of all of the App's `code-gate` check runs for
the SHA, ignores any other app's, and writes the result back to each. A review attempt that
succeeded but whose artifact was gone before the verdict first read it is red as
`evidence-unobserved` for the same reason: it may have been blocking. A ledger the verdict
cannot parse reads as `evidence-unobserved`. Both are sticky over every other verdict,
`verdict-error`, draft and cosmetic included; only a new commit, which starts a new check run
with an empty ledger, clears either. `evidence-unreadable` (an artifact download failed or was cut off, so it may
hide a blocking verdict) is not lifted by a clean run either; it clears when a re-run of the
verdict job downloads the artifact. `verdict-error` (the verdict job crashed; it posts red, then
fails) clears by re-running the verdict job. When the crash is in reading the SHA's own
`code-gate` check runs, the verdict cannot patch them, so it posts a new red `verdict-error`
check (keeping as sticky only a blocking verdict it read in this run) rather than leave an
earlier green one standing; the re-run patches every check of the App, that one included.
When patching a check of the App fails on a red verdict, the verdict likewise posts a new red
check carrying the merged ledger, then fails; on a green verdict it only fails. If that red POST fails too, the job fails with an `::error::` that
an earlier `code-gate` check may still stand for the SHA, and the original error is raised.
`shared-head` clears by closing the other PR or pushing a distinct commit. `listing-truncated` means a listing the verdict reads (open PRs, the
review workflow's runs, a run's artifacts, the PR's files, or the SHA's `code-gate` check runs)
filled its last allowed page, so it may go on unread; the verdict is red rather than decided on
part of the list, and when the check-run listing is the one truncated, the checks of this App
it did read go red and a new red one is posted. Dispatch runs are read only from 35 days before
the PR was created (a run lives at most 35 days and cannot carry the PR's evidence before it
exists). It clears when the listing shrinks below its cap, or the cap is raised, and the
verdict job is re-run. A truncated check-run listing is the exception: check runs cannot be
deleted and every truncated verdict posts one more, so a re-run never clears it; only a new
commit, whose SHA starts with no check runs, does.

**Expiry.** Review evidence is kept 90 days, and nothing fires on the PR when it expires, so a
green `code-gate` would otherwise outlive it. The daily sweep re-decides every open PR into the
default branch: a green that rests only on expired evidence goes red as `evidence-expired`
within a day plus GitHub's schedule delay (a schedule may start late), and a push or a fresh
dispatch clears it. It is not sticky: an attempt already in the ledger is not `unobserved`.
GitHub disables the schedule in a public repo with no activity for 60 days. More than 256 open
PRs (one verdict job each, the most one run holds), or an open-PR listing that fills its last
allowed page, fails the sweep's resolve job and re-decides none of them. In practice the
workflow token's API budget (1 000 requests an hour; each verdict job re-lists runs and checks)
runs out well below 256 open PRs; a job that runs out retries, then posts a `verdict-error` red.

**No verdict, or a shared one.** A PR into a base other than the default branch gets no
`code-gate` verdict at all: the check belongs to the commit, so its verdict would land on any PR
into the default branch with the same head. When two open PRs into the default branch share a
head commit, the commit is red (`shared-head`) until one moves or closes.

**Cosmetic allow-list** (read from the default branch): `docs/**` with extension `md`, `png`,
`jpg`, `gif`, `webp` excluding `docs/reference/**`; root `README.md`, `SECURITY.md`,
`LICENSE*`, `THIRD_PARTY_LICENSES`; `png`/`jpg`/`gif`/`webp` anywhere. Everything else is code.
Renames and deletes are judged on both paths.

**Always red, never skipped:** draft PRs ("draft"); fork and Dependabot PRs until a maintainer
dispatches the review (`workflow_dispatch` with `pr_number` + `head_sha`, run in the
`untrusted-review` environment — red message carries the remediation); and PRs touching the
gate machinery (`code-review.yml`, `code-gate-verdict.yml`, `code_gate_verdict.py`,
`github_client.py`, local actions, `agents/path_policy.py`, `config/protected-paths.json`),
which merge only through the review-blind admin-merge carve-out in
`AGENTS.md` → *Merge rules*, backed by a fresh-session `/code-review` posted against
the final SHA.

A review dispatched at a PR that does not exist, is closed or merged, or whose head has moved fails the
`prepare` step with a message naming which; dispatch again after the final push, with that push's
`head_sha`. A push mid-run supersedes the run (its evidence is bound to the old SHA); the red
`evidence-none` message says so, and for fork/Dependabot PRs `untrusted-needs-dispatch` carries the same
advice. A `pull_request` run whose head moved is refused without a dispatch hint (the run on the new head
reviews it), except for a fork/Dependabot PR, which only a dispatch reviews. A dispatch re-checks merged/closed
on its final PR read, so a merge landing mid-read is refused too.

**Dependabot caveat.** A Dependabot-triggered `pull_request_target` / `workflow_run` run gets
Dependabot secrets, not Actions or environment secrets, so the verdict job may fail to mint
the App token for those PRs. That is fail-closed (check stays pending); use the maintainer
dispatch path or Dependabot-scoped copies of the App secrets. Automated Dependabot review is
deferred (#1979); patch-id carry-forward of evidence across rebases is parked (#1978).

**Branch protection** wires these check names into
`Settings → Branches → Branch protection rules` (or `gh api -X PUT
repos/<owner>/<repo>/branches/<default>/protection`) as required status checks. Two traps:

- A required check that has never run on the branch will deadlock every PR — land the
  workflow first, let it run once, *then* add it to required checks.
- The check *name* in branch protection must exactly match the job's `name:` (or job id if
  unnamed) in the workflow — a job rename silently drops enforcement without erroring
  anywhere. A meta-test pinning name↔job is worth having if this repo will see workflow
  churn.

## 4. `config/protected-paths.json` entry

If the repo participates in AFK/agent dispatch classification, add an entry to
`config/protected-paths.json` (jarvis's copy; adapt path per repo) with two buckets (plus an
optional third, below):

- **`hitl`** — identity/security config; any changed file matching these globs is a hard
  refusal for autonomous agents (class 3, human-in-the-loop only). Mirrors the sensitive
  subset of your repo's own protected-file policy (SOUL.md-equivalent, CI/hook config,
  credentials config).
- **`guarded`** — shared surfaces with consumers outside this repo (a shared schema, a memory
  server, a config file another repo depends on). Any match is class 2 (plan-review required,
  AFK-eligible once a plan locks) — not a refusal, just a higher bar.

- **`machinery`** (optional) — the CI/process machinery that decides what merges: workflows,
  hooks, the plan classifier and this file, dependency manifests, the merge-gate docs. Read
  only by the `risk-tier` check, from the base commit, never by `/to-tickets`. It sets no risk floor (#2200): only `guarded` floors a PR
  at HIGH.
- **`gate`** (jarvis only today) — the code-review gate's own machinery. `code_gate_verdict.py`
  reads it and posts a `gate-machinery` red for any PR touching it; `risk-tier` sets no floor
  for it (#2200). It holds `.github/scripts/github_client.py` too, since the
  verdict job executes it (#2068).

Every reader matches these globs through `agents/path_policy.py`, whose docstring defines the
dialect (case-insensitive; `x/**` also matches bare `x`) (#2067).

A repo with no shared surfaces and no identity-adjacent files can have both arrays empty.
Adding a new repo to this file should never require touching skill logic — it's pure data.

## 5. Dependabot config

`.github/dependabot.yml` — one `updates` entry per ecosystem the repo actually uses (jarvis:
`pip` and `github-actions`), each monthly and grouped into one PR per ecosystem (#1964: a
Dependabot PR is untrusted for `code-gate` and costs a manual review dispatch, so the cadence
is kept low):

```yaml
version: 2
updates:
  - package-ecosystem: pip
    directory: "/"
    schedule:
      interval: monthly
    target-branch: main
    groups:
      python-dependencies:
        patterns:
          - "*"

  - package-ecosystem: github-actions
    directory: "/"
    schedule:
      interval: monthly
    target-branch: main
    groups:
      github-actions:
        patterns:
          - "*"
```

**Gotcha**: `target-branch` must match the repo's actual default branch, not `main`
unconditionally — some repos' default branch is `master`. A hardcoded `main` on a repo whose
default branch differs sends every Dependabot PR at a branch that doesn't exist, and they
silently never land. Check `gh repo view <owner>/<repo> --json defaultBranchRef` before
copying this file into a new repo.

## 6. PR template

`.github/PULL_REQUEST_TEMPLATE.md` — hand-create per repo from this shape:

```markdown
## Summary

<!-- What changed and why, 2-3 sentences -->

## Why

<!-- Problem being solved, motivation -->

Closes #

## Decisions & Alternatives

<!-- Key choices made during implementation. What alternatives were considered and why they were rejected. -->

-

## Risk Assessment

- **LOW**: <!-- cosmetic, imports, naming -->
- **MEDIUM**: <!-- refactors, new helpers -->
- **HIGH**: <!-- logic changes, safety-adjacent -->
- **CRITICAL**: <!-- data loss, security, breaking API -->

## Testing

<!--
A pass count is not evidence.
  - Each acceptance criterion: the test that goes red for it, a command's output, or
    (one-off static facts only) reading.
  - Every test added or changed appears in a line, one line per distinct mutation:
    <production file>:<line> <mutation> → <tests it turns red> red
    (or "no probe — …" / "not probed — …" where test-quality.md allows it)
  - Every test deleted: the kept test and the mutation that reddens it, or why the
    deleted one could not fail, or its "Never write" class.
  - Tests touched: keep the "CI run" line below until the PR run's passed and skipped
    counts have been read against main's, then replace it with the two pairs of numbers.
  - No test touched: say so and delete the "CI run" line.
-->

-
- CI run not checked for skips

- [ ] Manual verification (if needed)

## Files Changed

| File | Change |
|------|--------|
| | |
```

The Testing block asks for what [`test-quality.md`](test-quality.md) → *What the PR's
`## Testing` section holds* defines; it carries no "tests pass" checkbox because a pass count
was the evidence every weak test arrived with. A repo that copies this template copies
`test-quality.md` alongside it, or drops the lines that cite it.

The Risk Assessment tier names (LOW/MEDIUM/HIGH/CRITICAL) are the ones `.github/scripts/risk_tier.md` reads from the
`Risk:` line — keep them in sync if either changes.

## 7. Issue templates

`.github/ISSUE_TEMPLATE/` — at minimum a `task.yml` and a `bug.yml` form, plus a `config.yml`
disabling blank issues (`blank_issues_enabled: false`) so every issue goes through a
structured form. Match the label vocabulary from §1 in the form's default/required fields
(e.g. an `Area` dropdown that emits `area:<x>` so automation can read it back out of the
body).

## 8. Merge discipline

- **Auto-merge**: enable it repo-wide (`Settings → General → Allow auto-merge`), then turn it
  on per-PR the moment a PR opens non-draft (a small workflow calling
  `gh pr merge --auto --squash` works, or GitHub's own auto-merge checkbox for manual use). A
  PR merged with the default `GITHUB_TOKEN` gets attributed to `github-actions[bot]`, and
  GitHub's bot-recursion-prevention silently suppresses **native** linked-issue auto-close for
  *any* automated (bot or App) merge — even a GitHub App token merging doesn't restore it.
  Two ways out. Either queue auto-merge with a **user** PAT, so the merge is attributed to a
  person and native auto-close fires. Or, if merges must be bot/App-authored, both
  of these are required: (1) mint and use a GitHub App token for the merge step so the PR's
  `pull_request: closed` event itself isn't suppressed, and (2) add a second workflow triggered
  on `pull_request: closed` that explicitly closes each issue in the PR's
  `closingIssuesReferences` — the deterministic close path that replaces native auto-close.
- **Draft is the manual hold** — a PR stays in draft while it's not ready for auto-merge to
  even consider it; flip to ready only once gates should start evaluating.
- **`waiting-human-review`** (#1892, required as of #1893) is the developer-count-agnostic
  merge hold: red while any review request is pending (to a user or a team, whatever the
  reviewer's role), while the `waiting-human-review` label is present (with or without a
  request; no role or team size is read), or when the hold was last released by a non-human
  actor (the label goes back on). The label is how a hold is placed when no review can be
  requested (GitHub refuses a request to the PR's own author). Being a required
  check, a red `waiting-human-review` blocks merge outright, including via auto-merge.

### Free-plan / private-repo caveats

A **private repo on GitHub Free** cannot have branch protection rules or paid auto-merge
gating in the same way a public or paid-plan repo can:

- `gh pr merge --auto` is rejected outright.
- Branch protection may be unavailable or limited depending on plan.

For a repo in this situation (private, on the Free plan), don't fight the
platform — treat the CI gates as advisory-only (still run them, still read their output) and
merge manually once they're green: `gh pr merge <N> --squash --delete-branch`. Don't retry
`--auto` in a loop hoping it starts working.

## 9. What this doc deliberately does not give you

- A byte-for-byte canon file to copy-paste blind — the workflow *content* above is a shape to
  adapt, not a template to stamp. Copy from an existing repo's actual `.github/workflows/`
  and cut what doesn't apply.
- Automated drift detection or re-sync. If a repo drifts from what this doc describes, that's
  either fine (the repo has its own reasons) or a manual re-pass through this checklist — no
  tooling watches for it.
