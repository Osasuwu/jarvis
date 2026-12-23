# /to-tickets — publishing detail

Read from `SKILL.md` §5 before the first issue is published. The rules (what every issue must carry) stay in `SKILL.md` §5; this file holds the command, the order and the template they use.

## Native dependency command

On GitHub, for each blocked→blocker pair:

```bash
# blocker_id is the blocker's NUMERIC REST database id — NOT the issue number, NOT the GraphQL node_id.
# Fetch it:  gh api repos/<owner>/<repo>/issues/<blockerN> --jq .id
# Then POST the edge on the BLOCKED issue. On Windows/Git-Bash, prefix MSYS_NO_PATHCONV=1 and drop the
# leading slash so the endpoint is not rewritten to a filesystem path.
# Use -F, not -f: -f sends the id as a string and the endpoint rejects it with
# 422 "Invalid property /issue_id: ... is not of type integer".
MSYS_NO_PATHCONV=1 gh api --method POST repos/<owner>/<repo>/issues/<blockedN>/dependencies/blocked_by -F issue_id=<blocker_id>
```

## Decision citation

- If this slice's scope was informed by one or more decision-log entries — from the plan/PRD's own grill trail, or from the decision UUIDs carried over from an upstream `/grill` session — cite every relevant UUID under `## Decisions`, one per line, each with the one-line rationale from the decision (not just the bare UUID — a bare hex string is useless to a human reader later). A decision-log entry is whatever persistent, git-tracked decision record the current project already keeps — its own `GLOSSARY.md` (or legacy `CONTEXT.md`), a `docs/decisions/*.md` shard, or `docs/adr/`; this skill never hardcodes a filename for it.
- If the slice is genuinely mechanical and no architectural decision informed it (a pure rename, a dependency bump, a doc fix), write `[no-decision]` instead of fabricating a UUID. Do not invent or reuse an unrelated UUID just to fill the section — the explicit marker is the answer for this case.
- This applies to every slice, HITL or AFK. No gate enforces it: `/orchestrate`'s selection gate does not check it, so the citation is for the reader.

## Milestone resolution order

1. **Inherit from parent** — if the slice has a `## Parent` reference, read that issue's milestone and apply the same one. The `## Parent` body link is text only; the issue tracker does NOT propagate the milestone, so you must set it explicitly (e.g. `gh issue edit <N> --milestone "<title>"`). If the parent itself is milestone-less, fix the parent first (assign it, then inherit) rather than propagating the gap.
2. **Inherit from source** — if the slices came from an existing issue/PRD passed as the argument, use that source's milestone.
3. **Match by theme** — no parent and no source: pick the open milestone whose theme the slice fits (enumerate the tracker's open milestones first). Fold this into the §4 quiz — show the proposed milestone per slice and let the user correct it.
4. **No fit** — if genuinely nothing matches, surface it in the quiz and ask whether to create a new milestone or leave it orphan by explicit choice. Orphan is only ever a deliberate, stated decision — never a default.

This applies to follow-up / tech-debt slices too: a spin-off inherits the milestone of the issue it spun off from (rule 1), which is the single most common case and the one that was silently dropping issues off the board.

## Milestone sweep fates

Give each open issue in the milestone one fate: **close** as superseded or done (comment naming the decision clause or the commit), **fold** into a named new slice (post the carry-over list on the slice, then close the source), **move** to a later milestone, or **keep**.
Skipping this once left a milestone at 71 issues for a 23-slice plan: half of it was dead scope that nothing marked as dead.

## Issue template

<issue-template>
## Parent

A reference to the parent issue on the issue tracker (if the source was an existing issue, otherwise omit this section).

## What to build

A concise description of this vertical slice. Describe the end-to-end behavior, not layer-by-layer implementation.

Avoid specific file paths or code snippets — they go stale fast. Exception: if a prototype produced a snippet that encodes a decision more precisely than prose can (state machine, reducer, schema, type shape), inline it here and note briefly that it came from a prototype. Trim to the decision-rich parts — not a working demo, just the important bits.

## Acceptance criteria

- [ ] Criterion 1
- [ ] Criterion 2
- [ ] Criterion 3
- [ ] Adoption: `<usage signal>`, checked by `<YYYY-MM-DD>` by `<who or what reads it>` (only on a slice that adds a gate or a discipline, §3c)

Each criterion states an observable outcome — what is true once the slice is done, and how a reader could see it. Do not write "a test for each bullet", do not name test files, and do not ask for the same case in two test files: which tests to write is the implementer's call under `~/.claude/plugins/marketplaces/jarvis/reference/test-quality.md`, and a criterion that prescribes them produces duplicates and filler by instruction.

## Decisions

- `<full-8-4-4-4-12-uuid>` — one-line rationale

Or `[no-decision]` if this slice is purely mechanical and no decision-log entry informed its scope. Required for every slice (#1099).

## Blocked by

- A reference to the blocking ticket (if any)

Or "None - can start immediately" if no blockers.

(This section is the human-readable rationale. It does NOT replace the **native issue dependency** — every edge listed here must also be wired as a native blocked_by edge on the tracker per §5.)

</issue-template>
