# Frontier mode

A read-only map of a repo's open work: what can move now, what waits on what, and which nodes need a decision before anyone implements them. It answers "what's next", "what's blocked on what" and "what's the critical path" for a whole repo, milestone-less issues included. It replaced a separate frontier skill (Osasuwu/jarvis#2073). That skill's report was mostly label filters run in a 41-call shell loop, and its vocabulary did not match the repo's labels.

## Run it

```bash
python -X utf8 <this skill's dir>/frontier.py <owner>/<repo>          # markdown report
python -X utf8 <this skill's dir>/frontier.py <owner>/<repo> --json   # the same data as JSON
```

The script makes one paginated GraphQL query, sent through `gh api graphql`, for all open issues. Each issue comes with its labels, body, milestone, native `blockedBy` edges and open closing PRs. It needs no shell loop and runs on Git Bash for Windows. In a cloud session (`CLAUDE_CODE_REMOTE=true`), where GitHub refuses GraphQL, it reads the same nodes with REST GETs instead (`fetch_rest()`: the open issues, each one's `dependencies/blocked_by`, and the open PRs), and says so in a warning: there an open closing PR is one whose body names the issue with a closing keyword, so a PR linked only in the sidebar is missed. Exit 0 means the full report was printed. Exit 2 means a usage error or a `gh`/GraphQL failure, printed to stderr; the script never prints a partial report.

Present the report as printed. If the maintainer picks a node, name the next step: `/implement` for a frontier issue, or the routed skill for a decision node. Do not invoke it (Osasuwu/jarvis ADR-0001: no skill-to-skill calls).

## Read-only

Frontier mode never writes to GitHub. It changes no labels, milestones, comments or edges. `run_query()` refuses any GraphQL document that is not a `query`, and it does so before `gh` runs. The skill does not post the triage disclaimer either, because nothing is posted. If the report shows stale state (for example a prose blocker with no edge), it names the problem. Fixing it is a separate, ordinary triage action that the maintainer confirms.

## Buckets

Every open issue lands in exactly one bucket. The rules are checked in this order, and the first match wins:

| # | Bucket | Rule | Reason shown |
|---|---|---|---|
| 1 | **in-flight** | `status:in-progress`, `status:review` or `status:rework-in-progress`, or an **open** PR that closes it | the status, and/or `open PR #N` |
| 2 | **decision** | any `needs-*` label other than `needs-human` | `<label> → <route>`, plus the blocker if it has one |
| 3 | **needs-human** | the `needs-human` label, or `unsafe-for-AFK` (a `/to-tickets` Q4 "yes": no class, for the user) | the label |
| 4 | **blocked** | at least one **open** native `blockedBy` edge | `blocked on #A; chain head #H` |
| 5 | **not-ready** | no `status:ready`, or a second `status:` label beside it. In a repo where no open issue carries any `status:` label: the body is not startable (below) | the other status, `no status:ready`, or `no acceptance-criteria checkbox, no Repro + Expected` |
| 6 | **prose-blocked** | ready, with **no** native edge (open or closed), but the body states a blocker | the quoted line |
| 7 | **needs-human** | ready and unblocked, but class 3: `afk:3-human`, or an `AFK class: 3` body line | `afk:3-human: ready, but for a human` (or `AFK class: 3: …`) |
| 8 | **unclassified** | ready and unblocked, but no class 1 or 2, or two different classes | `no AFK class → /triage §1a`, or `conflicting AFK classes 1/2 → /triage §1a` |
| 9 | **frontier** | everything else: ready, unblocked, no open closing PR, class 1 or 2 | — |

**The class** is the one `/triage` §1a and `/to-tickets` §3a write: the label `afk:1-auto`, `afk:2-plan` or `afk:3-human`, or, in a repo that lacks the label, a body line that starts `AFK class: N` (list, quote or bold markers allowed in front; a mid-sentence mention, the digit on the next line, or a line inside a code fence does not count). Without one an issue is unclassified (Osasuwu/jarvis `docs/decisions/2026-Q4.md` → D6), and an unclassified issue is never frontier: the frontier is what an unattended agent may take.

**A repo without the state labels.** When no open issue carries any `status:` label, the repo is read as not using them. There an issue is ready when its body is startable, `/file-issue` step 5's test: an `## Acceptance criteria` section with a checkbox line (`- [ ]`, `- [x]` or a `*` bullet; the section runs to the next heading of its level or higher), or a filled `## Repro` and `## Expected` pair, the form `/file-issue` writes for a bug (an HTML comment, on one line or several, fills nothing). Text inside a code fence does not count, a fence indented inside a list item included. The report's warning names the rule. A repo whose last ready issue went in flight still carries `status:in-progress` or `status:review`, so it keeps the label rule; only a repo with no open status label at all, in flight included, is read this way.

The **chain head** is where a blocked issue's wait ends. The script follows open edges upward until it reaches an issue with no open blocker of its own. A blocker in another repo, or one outside the fetched set, counts as a head.

**Critical path** is the longest open chain from each head that holds at least one issue, together with how many open issues that head holds in total. The report also lists **milestone-less** issues in their own group, with their bucket, so they are never dropped.

### Prose blockers

Native edges are the single source of blocked state (#1657). The script counts a body as stating a blocker in two cases:

- a line that starts with `Blocked by` / `Blocked on`, with list, quote or bold markers allowed in front;
- a `## Blocked by` heading with something under it.

"None", "nothing" or "n/a" in either place does not count, and neither does a mid-sentence "blocked by". The prose check only runs when the issue has no native edge at all, so an issue whose prose repeats a real edge is judged by the edge. A prose blocker on an issue that lands in a bucket other than prose-blocked shows up as a flag on its line.

## Vocabulary

The repo's rules file defines its labels. The script reads the names below and no others: they are the defaults these skills share. A repo whose `status:` labels are named otherwise shows its issues as not-ready, with the label it found as the reason.

| Label | Meaning here |
|---|---|
| `status:ready` | ready to start. Without it an issue is never frontier |
| `status:in-progress`, `status:review`, `status:rework-in-progress` | in flight |
| `afk:1-auto`, `afk:2-plan` | class 1 or 2: an unattended agent may take it once ready and unblocked |
| `afk:3-human` | class 3: not agent-ready, even when ready and unblocked |
| `AFK class: N` body line | the class, in a repo without that label |
| `needs-human`, `unsafe-for-AFK` | routes to the human |
| other `needs-*` | decision node, routed below |

If no open issue carries a `status:` label, the report warns that the repo may not use the state labels and that ready was read from the body. It also warns when an issue has more labels, edges or closing PRs than the query read (50, 50 and 10).

## Decision nodes — route, never dispatch

A decision node is scoped to producing a decision, not shippable code. **Never dispatch one as-is**, and never recommend it to an agent as implementation work. This is a documented upstream failure mode (mattpocock/skills #625, #518): agents ignored a `needs-*` label and "resolved" a decision ticket with code. The report ends with this guard. A decision node with an open edge stays a decision node first.

| Label | Route | Removed by |
|---|---|---|
| `needs-grill` | `/grill` | `/grill`, by the script that writes its result into the issue |
| `needs-research` | `/research` | `/research`, on completion |
| `needs-prd` | `/to-spec` | `/to-spec`, on completion |
| `needs-prototype` | a `/prototype` session | the operator, by hand, once the prototype yields a decision (`/prototype` manages no labels, #1154); the route is for a project that defines the label |
| `needs-plan` | the planner (`/implement` step 2a) | no writer today (the drain, #1691, is retired) |
| `needs-triage`, `needs-info` | this skill / the reporter | triage |

Frontier mode removes none of these. It would otherwise become a second writer for state that another skill owns.

## Known limits

- **Cross-repo work is visible only through native links.** A PR in another repo that says `Refs owner/repo#N` instead of `Closes` is not a closing PR. An issue tracked that way looks like frontier unless it carries an in-flight `status:` label.
- **Epics and sub-issues have no bucket.** A parent issue is bucketed like any other.
- **Repo scope only.** There is no milestone filter. Read the milestone in parentheses on each line.

## Triage state downstream

Moved out of [SKILL.md](SKILL.md) § Downstream to keep it under the re-attach size bound; the frontier-only dispatch rule and "`ready-for-agent` is a state, not a trigger" stay there.

**Label names.** `ready-for-agent` and `ready-for-human` are canonical *role* names, not labels. The repo's rules file says how it spells them; the default, which these skills' scripts read, is `status:ready` plus the class label (`afk:1-auto` / `afk:2-plan` for the agent role; `afk:3-human` or `needs-human` for the human role). The reactive-core event substrate and drain that once consumed these states were retired (#1793, #1802). A repo with no `status:` labels has the state as a startable body: an `## Acceptance criteria` checkbox, or a filled Repro + Expected pair (§ Buckets, *A repo without the state labels*).

A repo can carry no part of this vocabulary: it has no `status:*` and no `afk:*` labels, `/file-issue` writes no class, and [SKILL.md](SKILL.md) §1a never ran on its issues, so none has a class and an agent asked for the next one picks it by its own reading. Frontier mode reads such a repo as § Buckets, *A repo without the state labels*, says: ready is a startable body, and the class is the `AFK class:` body line SKILL.md §1a writes there (`/implement` reads `AFK class: 2` as `afk:2-plan`).

**`ready-for-agent` is a state, not a trigger.** `ready-for-agent` is the triage **state role** set here: it means "fully specified, an unattended agent may act on this" and says nothing about *how* the work gets picked up — inline `/implement` in a session, or a worker of an `/orchestrate` run. An issue can sit in `ready-for-agent` for a long time before anyone picks it up.
