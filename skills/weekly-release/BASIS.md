# Weekly Release: history and rationale

The slice history, the trust ramp's history, the read/write split, the fields of Step 1's `gather.json` and the reasons behind Steps 0, 3 and 5, moved out of [`SKILL.md`](SKILL.md) to keep it under the re-attach size bound. Every rule stays in SKILL.md at its step; each section here is named after the SKILL.md section it explains.

## Weekly Release

**Slices.** S1 slice (#1572): the vertical to a first **draft**. S2 slice (#1658) adds routine scheduling (Step 0 device gate) and notification delivery (Step 5). #1761 turns on trust-ramp-driven auto-publish and replaces the demolished notify transport.

**Trust ramp history.** The engine's `edited_after_publish` guard is inert — the GitHub releases API has no post-publish-edit signal — so the ramp gates on published status alone; the owner accepted that (Osasuwu/jarvis#1971). Auto-publish was opened by the owner after the routine proved itself across 3+ clean releases per repo (#1761).

**Split.** Decision core (pure functions, no I/O) is [`scripts/weekly_release_engine.py`](../../scripts/weekly_release_engine.py). I/O adapter (repos.conf + `gh` reads, no writes) is [`scripts/weekly_release_gather.py`](../../scripts/weekly_release_gather.py). This skill is the only place that writes (`gh release create`/`edit`, the Step 5 notification) — neither module touches `gh` write paths or notification delivery, mirroring the read/write split the rest of the gather/engine family uses.

## Step 0

Same refusal pattern used elsewhere for routine-gated skills: one device is the sole routine host, every other device refuses rather than double-running the routine. Registering the scheduled task itself is a manual step, not automated by this slice — see SKILL.md Step 6.

## Step 1

It holds a `WeeklyReleaseGatherResult`: one `RepoWindowResult` per `releases=weekly` repos.conf entry, each with `prior_releases` (most-recent-first, `published`/`edited_after_publish` flags), `window_entries` (merged PRs + standalone closed issues, deduped, Dependabot-flagged), `window_refs` (valid PR/issue numbers for the linter), `remaining_issues` (open milestone issues with movement), `remaining_refs` (those issues' own numbers, for linting `remaining_section` — see Step 3), `window_start`/`window_end`/`window_truncated`, `errors` (the sources that could not be read whole; empty on a good gather).

Merged PRs, closed issues and moved open issues are searched by date (`merged:>=`, `closed:>=`, `updated:>=`), not taken from a plain list: that list is ordered by creation, so an old issue closed this week fell past its first 100 rows and out of the notes.

## Step 3

`remaining_section` is linted against `window_refs | remaining_refs`, not `window_refs` alone: it describes `repo_result.remaining_issues` (open milestone issues), whose numbers are never in `window_refs` (built only from merged/closed activity, `weekly_release_gather.py`) — linting it against `window_refs` alone would fail every non-empty `remaining_section` by construction, since its own source-of-truth numbers could never validate. `remaining_refs` (one string set per `RepoWindowResult`, mirroring `window_refs`) exists precisely to make those citations valid — found by an end-to-end run on real data; no unit test had exercised this combination.

**Retraction section.** It is a structural formatter, not prose you write: each bullet is built from `original_ref`/`revert_ref`/`title` already sourced from a real PR body, so it is citation-correct by construction.

## Step 5

**Transport** — [`scripts/notify_telegram.py`](../../scripts/notify_telegram.py) (Telegram Bot API, stdlib only; replaces the `agents/notify.py` demolished in #1802). Put `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ALLOW_USER_ID` in the `.env` of your jarvis checkout; it loads that file itself, walking up from the root of the checkout the session runs in (or `$JARVIS_HOME`) — a scheduled-task session has no `.env` in its environment, which is why every routine notification before #1761 silently no-opped.
