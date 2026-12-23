# Orchestrate: verify detail

Read from SKILL.md § 4. Verify each report, before each report. The section numbers are SKILL.md's.

## 4. Verify each report

1. Read the report, then check it with `gh pr view <PR> --repo <r> --json state,isDraft,headRefOid,statusCheckRollup,labels,body,files` and `gh pr diff <PR> --repo <r>`: the body has `Closes #N`, `## Testing` and a `Risk:` line; each AC in the issue body as it was at dispatch shows in the diff; a fix has its siblings grepped. **Risk floor:** in a repo whose rules define risk tiers by a status on the head ([SELECT.md](SELECT.md) § Risk of a run-filed follow-up), that status's final tier decides, and §5 merges or holds by it: do not raise a LOW or MEDIUM the status reads to HIGH, and do not hold such a PR for a person because it touches a gate or CI script. Elsewhere, a change to a gate, hook, guard, workflow, CI script, merge path, auth or secret handling is HIGH at least, whatever the PR says: relabel it per the repo's rules and hold it.
2. **Fresh review.** A HIGH diff, or one that could fail open, gets a fresh-context review before it reaches the packet: a background `Agent`, `opus`, given only `<owner/repo>#PR` and `<owner/repo>#N`. Send substantive findings back to the worker with `SendMessage`.
3. Write the verified state into the row, with `verified-at`. For each follow-up the report lists under "filed" (and each you filed), add `"$RUN/ledger" row "<owner/repo>#M" --new State=filed "Source=filed by <slug>"`, then put it through §2 (provenance, risk, readiness): it joins as `queued` or goes to the Human queue (invariant 4).
4. **A worker that failed or stopped:** transient or fixable → resume its session once with `SendMessage`: the failure, and "the claim, branch `claude/pm-<slug>` and PR #X are this run's (ledger row <id>); continue on them"; a session that is gone (archived, or will not resume) → a fresh one per §3 with that line as the brief's `Continue:`. `grill_required`, `split_required` or a real question → packet. Otherwise → park it with the reason.

Done when the row's state matches `gh`, not the report.
