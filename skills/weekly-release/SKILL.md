---
name: weekly-release
description: "Cut this week's GitHub release for each config/repos.conf `releases=weekly` repo and notify via Telegram. Invoke only when the user typed /weekly-release or the weekly-release scheduled task asks for it, never on your own initiative: it publishes under the operator's gh login."
---

# Weekly Release

**Must not skip** (each at its step): Step 0's gate on a routine run; a gather error stops its repo; Step 3's lint gate; the retraction section is never hand-written or linted; never flip a draft to published; Step 5's notice on a routine run; Step 6's gate.

Produces one GitHub release per repo of `config/repos.conf` ([example](../../config/repos.conf.example)) carrying a `releases=weekly` token — published directly or left as a draft, per the trust ramp. Invoke by name (`/weekly-release`); it has no anchored chat trigger.

**Boundary — the trust ramp decides publish vs draft.** [`trust_ramp_state()`](../../scripts/weekly_release_engine.py) returns `"auto"` once a repo's 3 most-recent releases are all published (none still a pending draft); only then does this skill publish directly. `"draft"` → stop at a draft, the owner publishes manually. A pending unpublished draft among the last 3 drops the repo back to `"draft"` automatically — there is no override flag. Step 5's notification reaches the owner either way: a draft needs their action, a published release needs their eyes.

**Identity — the named exception to "Never under the operator's identity".** Releases go out under the operator's `gh` login. An operator whose rules forbid that names this skill there as the one sanctioned exception (here: `CONDUCT.md`), so a run started by `/weekly-release` or by the registered scheduled task creates and publishes without refusing on identity grounds. No other start is covered: the skill is model-invocable only so the scheduled task can reach it (Step 6), and its description forbids starting it on your own initiative. The exception covers the release and the Step 5 notice, nothing else.

**Running the code.** Every step runs from the jarvis checkout's root, where this device's `config/device.json` and `.env` are, a script per call; never a multi-line `python -c`, which `stdin-code-guard` denies. The engine calls go through [`release.py`](release.py) beside this file, which imports this plugin's `scripts/weekly_release_engine.py` and owns only files and exit codes; its docstring lists each subcommand. Exit 1 is always a refusal the step below names; exit 2 from any subcommand means the run itself broke, or, from `decide`, that a repo was not gathered whole (Step 2) (a missing or non-UTF-8 file, an unwritable `--out`, a crash): stop that repo and report the stderr line, never rewrite the notes over it. Write the gather result and every authored section to files in the session's scratch folder (`<scratch>` below), not in the checkout.

Detail: [BASIS.md](BASIS.md) § Weekly Release; read it before Step 4.

## Step 0 — Routine-mode device gate (routine invocations only, #1658 AC1)

Manual invocation (the owner typing `/weekly-release`) skips this step entirely — it runs on any device, exactly as in S1. This gate applies only when the registered weekly scheduled task starts this skill headlessly.

```bash
python -X utf8 "${CLAUDE_SKILL_DIR}/release.py" gate
```

Exit 0 → go on. Exit 1 prints the refusal (`refused: routines are host-only …`, with how to designate the host) → stop, report that line. Exit 2 means `config/device.json` is missing or unreadable → stop, report it; it is never a pass.

Detail: [BASIS.md](BASIS.md) § Step 0; read it before Step 0.

## Step 1 — Gather

No MCP tool is registered for this yet (same registration-ceiling situation the now-retired `mcp-morning` server used to hit) — run the gather module, which prints `gather().to_dict()` as JSON and exits 1 when `errors` is non-empty:

```bash
python -X utf8 "${CLAUDE_SKILL_DIR}/../../scripts/weekly_release_gather.py" > <scratch>/gather.json
```

Read `<scratch>/gather.json`.

Detail: [BASIS.md](BASIS.md) § Step 1; read it before Step 2.

If `result.errors` is non-empty, surface it and stop for that repo — a failed gather must never fall through to an authored-from-nothing release. Each entry opens with the repo and the source gh could not read (a failed call, or a search that filled its 1000 rows); the repo's own `errors` holds the same, and `decide`, `lint` and `assemble` refuse such a repo with exit 2.

## Step 2 — Per repo, decide

```bash
python -X utf8 "${CLAUDE_SKILL_DIR}/release.py" decide --gather <scratch>/gather.json
```

It prints one JSON line per repo of the gather result, from the engine's own functions: `release_worthy` (`is_release_worthy(window_entries)`), `bump` (`classify_bump(window_entries)`, `null` when not worthy), `first_version` (repos.conf `first=`, or `null`), `mode` (`trust_ramp_state(prior_releases)`), `latest_tag` (the newest *published* release's tag, so a pending draft is never the base) and `pending_draft` (the tag of an unpublished draft, or `null`). A repo with gather errors has no JSON line: `decide` names it on stderr and exits 2; report that line, never "no release", and go on with the repos that have a line. For each repo:

1. **Readiness** — `release_worthy: false` (dep-bumps/CI-fixes-only week, or empty window) → skip this repo, no release, no draft touched. State this explicitly in your final report ("o/r: no release — window was dep-bump/CI only").
2. **Semver bump** — `bump` is `"patch"` or `"minor"`, never `"major"` (no breaking-change signal exists in any form; trust ramp is the only human gate — do not escalate on a `!` marker or `BREAKING CHANGE:` body yourself).
3. **Version string** — apply the bump to `latest_tag` (semver arithmetic is a skill-runtime step; no helper computes it, `weekly_release_engine.py` only classifies the bump). With a pending draft (Step 2.6) the version is that draft's own tag, `pending_draft`: Step 4 edits it in place and keeps its tag. Zero published releases (`latest_tag: null`) and no draft → the version is `first_version`, which the operator set when the repo was onboarded; `null` → ask, never a default this skill invents.
4. **Trust ramp** — `mode` `"auto"` → Step 4 publishes; `"draft"` → Step 4 stops at a draft (see Boundary above). Record `mode` in the report.
5. **Draft-aware anchor** — `window_truncated` is already computed by `compute_window()` inside `gather()`; Step 4's `assemble` turns it into the disclosure line with `format_window_disclosure` (#1668). Don't hand-author this line.
6. **Existing pending draft** — `pending_draft` names an unpublished draft (`published: False` in `prior_releases`). If one exists for this repo, you are **updating it in place** (`gh release edit`), not creating a second one — this is what "draft-aware anchor" means operationally, not just windowing.
7. **Retractions** — `repo_result.retractions` (#1659): already extracted by `gather()` from every merged PR in the window whose body carries a `Reverts #<M>` marker (`_reverted_pr_number()`), each entry `{"original_ref", "revert_ref", "title"}`. Empty list is the common case — most weeks have no reverts. Non-empty → this window discloses at least one retraction; Step 4's `assemble` formats the section from the gather result, so there is nothing to carry by hand.

## Step 3 — Author the notes (agent-written prose, then linted)

Write `notes_body`: one line per substantive `window_entries` item, each citing its PR/issue number (`#NNN`) so `lint_release_notes` can validate it against `window_refs`. Write in the first language of `lang=` on the repos.conf entry (`repo_result.lang`), English when there is none; `lang=ru,en` → append an English `<details>` block translating the same cited facts, no new claims.

Write `remaining_section` as prose over `repo_result.remaining_issues` (LLM rewrites the open-milestone-issue list into prose; the issues themselves are the source of truth, this step only rewrites into readable text under a `## Осталось` heading, `## Remaining` when the release's first language is English — omit the heading entirely if there's nothing to say).

**Lint gate — mandatory, not advisory.** Write `notes_body` to `<scratch>/<repo-slug>-notes.md` and `remaining_section` (when there is one) to `<scratch>/<repo-slug>-remaining.md`, then:

```bash
python -X utf8 "${CLAUDE_SKILL_DIR}/release.py" lint --gather <scratch>/gather.json --repo <owner/repo> --notes <scratch>/<repo-slug>-notes.md [--remaining <scratch>/<repo-slug>-remaining.md]
```

It runs `lint_release_notes` on the notes against `window_refs` and on the remaining section against `window_refs | remaining_refs`, prints one violation per line and exits 1, or prints `ok`.

Exit 1 → rewrite the offending lines (add a real citation from the applicable ref set, or drop the uncited claim). Never bypass this by loosening a claim's wording to dodge the digit check — fix the citation or cut the claim.

**Retraction section — do not author, do not lint.** Step 4's `assemble` builds it from the gather result's `retractions` with `format_retraction_section` — the *only* step for the retraction section. Do **not** hand-write this section, and do **not** pass it (or its lines) through `lint_release_notes` in Step 3 above (AC2 of #1659: the section exists only when `retractions` is non-empty; an empty list means the formatter returns `""` and the section is omitted entirely, not emitted blank).

**Experiments section — author, then the formatter lints.** Only for a repo whose repos.conf line carries `experiments=` (#2184). `repo_result.experiment_refs` lists the window PRs that touched an experiment path. Empty → no section, write nothing. Non-empty → read those PRs and write 2–5 lines, each `- <hypothesis> → <result with a number> → <conclusion> (#N)` in the release's language, citing only refs from the window; a PR that only moved files or fixed docs is not an experiment and gets no line. Negative results count. Write the lines to `<scratch>/<repo-slug>-experiments.md` and pass that file to Step 4's `assemble`, which hands them to `format_experiments_section(lines, window_refs, lang=…)`: it adds the heading in the release language and refuses an uncited line or more than 5 lines (`assemble` prints the reason, exits 1 and writes no body); fix the lines, do not drop the check. Every heading `assemble` writes is in the first language of `lang=`; the second one lives in the `<details>` block. The section sits after the notes and the disclosure line, before the retractions; `assemble_release_body` places it, don't reorder by hand.

Detail: [BASIS.md](BASIS.md) § Step 3; read it before Step 3.

## Step 4 — Assemble and create the release

```bash
python -X utf8 "${CLAUDE_SKILL_DIR}/release.py" assemble --gather <scratch>/gather.json --repo <owner/repo> --notes <scratch>/<repo-slug>-notes.md [--remaining <scratch>/<repo-slug>-remaining.md] [--experiments <scratch>/<repo-slug>-experiments.md] --changelog-url <full_changelog_url> --out <scratch>/<repo-slug>-body.md
```

It builds the retraction section, the window disclosure and the experiments section from the gather result, calls `assemble_release_body` with the bot footer in the release's language, and writes the body to `--out`; that file is the `<path-to-body>` below. Exit 1 means the experiments lines were refused (see Step 3) or the engine has no headings for the release's language, and no body was written; the printed line says which.

`full_changelog_url` = `https://github.com/<repo>/compare/<latest_tag>...<new_version>` (or omit `--changelog-url` when `latest_tag` is `null`, a repo with no published release yet — there is no prior tag to diff against).

Then, via `gh` (write step — the one thing this skill does that the gather module deliberately doesn't):

- **`mode == "auto"`** (implies no pending draft — a pending draft forces `"draft"`) → `gh release create <version> --repo <owner/repo> --target <branch> --title <version> --latest --notes-file <path-to-body>` — published, `status = "published"`.
- **`mode == "draft"`, no existing pending draft** → `gh release create <version> --repo <owner/repo> --target <branch> --title <version> --draft --notes-file <path-to-body>` — `status = "draft"`.
- **`mode == "draft"`, existing pending draft found in Step 2.6** → `gh release edit <existing-tag> --repo <owner/repo> --notes-file <path-to-body>` (update in place, do not create a second draft for the same window) — `status = "draft"`.

Never flip a `"draft"`-mode release to published yourself (`gh release edit --draft=false`) — that stays the owner's call until the ramp says `"auto"`. Report the release URL(s) and their `status` back to the owner. Do not send anything as the owner beyond the release itself.

## Step 4a — Public copy

No `${CLAUDE_SKILL_DIR}/../../publish/README.md` → skip, unmentioned. Else follow its *A release* after Step 4, on a routine run too.

## Step 5 — Notify (routine invocations only, #1658 AC2/AC3, #1761)

Manual invocation skips this step — the URL(s) reported in Step 4's chat output are the notification when the owner is present. On a routine run this step is what reaches the owner.

Run it for each repo Step 4 released or drafted, with the `status` Step 4 set (`"published"` or `"draft"`). A repo skipped in Step 2.1 (no release this week) has no version and gets no `subject` call and no notice; never pass `"draft"`/`"published"` for it, or `release.py subject` would announce a release that doesn't exist. (`"none"` is accepted and prints an empty subject.)

```bash
python -X utf8 "${CLAUDE_SKILL_DIR}/release.py" subject <owner/repo> <new_version> <status>
# non-empty subject -> send it, with the release URL as the body:
python -X utf8 "${CLAUDE_SKILL_DIR}/../../scripts/notify_telegram.py" "<subject>" "<release-url>"
```

An empty subject is the "stay silent" signal (AC3): send nothing for a no-release week, so a quiet week doesn't become weekly spam.

`notify_telegram` exits non-zero with `notify_telegram: FAILED — …` on missing credentials or an API refusal: surface that line verbatim in the run output, never swallow it. Another channel is another script with the same two arguments and the same exit rule in its place.

Detail: [BASIS.md](BASIS.md) § Step 5; read it before Step 5.

## Step 6 — Register the weekly Routine (one-time, routine host only)

Not part of a normal `/weekly-release` invocation — run once to set up the routine (or again to re-register after a device migration), never on every draft run.

**Gate**: the same `release.py gate` check as Step 0 (`is_routine_host` against `config/device.json`). Refuse with the same message pattern as Step 0 if `routine_host` isn't `true` here.

Detail: [REGISTER.md](REGISTER.md) § Registration (the `create_scheduled_task` row); read it before Step 6.

## Failure modes

- `gather()` returns `errors` for a repo → skip that repo, surface the error, do not author a release from an incomplete gather.
- `lint_release_notes` keeps failing after a rewrite attempt → stop for that repo and report the unresolved violation; never ship a release with an uncited quantitative claim.
- Step 5 `notify_telegram` exits non-zero → the release itself stands; report the `FAILED` line in the run output (it is the only trace the owner will get).
- `gh release create`/`edit` fails (auth, branch not found, tag collision) → surface the `gh` error verbatim; do not retry with `--force` or improvise a different tag.
- Repo has `releases=weekly` but zero prior releases and no `first=` token → do not guess a version number; ask the owner to add it (settled once per repo, not invented per run).
