# Subagent dispatch — how `/grill` runs its subagents

Every `/grill` subagent goes through this contract. That covers the sampling critic ([`CRITIC.md`](./CRITIC.md)), the coverage critic ([`CRITIC-COVERAGE.md`](./CRITIC-COVERAGE.md)), the grounding pass ([`GROUNDING.md`](./GROUNDING.md)) and triage ([`TRIAGE.md`](./TRIAGE.md)).

Why this exists. The verdicts used to come back through chat. The operator copied them into the raw file, and each template was read into the main context so its System block could be pasted into the prompt. A long session then got compacted, and verdicts were rebuilt from the compaction summary. A record rebuilt from a summary is the operator's paraphrase of critique of its own proposal, which is the filter the subagents exist to remove.

## The agent

All four roles use one agent definition, [`grill-subagent`](../../agents/grill-subagent.md), shipped by the `jarvis` plugin, so its agent type is `jarvis:grill-subagent`. That file pins the model in its frontmatter, so the operator never names one. It also sets `omitClaudeMd: true`, so the subagent starts without the user and project rules files, CONDUCT.md and `principal/profile.md` included.

## Dispatch shape

Call the `Agent` tool with `subagent_type: "jarvis:grill-subagent"` and a prompt in this shape:

```
Template: <SKILL_DIR>/<TEMPLATE>.md
Output: <absolute path of this role's file in the raw directory>
IDs: <this role's line from the table below>

<the stripped payload the template's Usage section describes>
```

- **`<SKILL_DIR>` is the absolute directory SKILL.md names** in its Context scrubbing section. Claude Code expands `${CLAUDE_SKILL_DIR}` only inside SKILL.md, not in a file Read later, so write the real path into the prompt; an unexpanded variable reaches the subagent as a path that does not exist.
- **Do not pass `model`.** A per-call `model` overrides the agent's frontmatter.
- **Do not pass `isolation: "worktree"`.** The subagent needs Read access to the whole codebase.
- **Never Read a template's System block into the main context.** Pass the file's path. The subagent reads the System block itself. When you need a template's own sections for the operator (Usage, node or prerequisite enumeration, Presentation), get its headings with `Grep "^#" -n` and Read only those sections, with `offset` and `limit`.

| Role | Template | Output file | `IDs:` line |
|---|---|---|---|
| Sampling critic | `CRITIC.md` | `sampling.md` | `S1… on each risk, each alternative and the challenged assumption` |
| Coverage critic | `CRITIC-COVERAGE.md` | `coverage.md` | `C1… on each FINDING cell and each LOW appendix entry; A1… on each assumption; P1 on the premortem` |
| Grounding | `GROUNDING.md` | `grounding.md` | `G1… on each DRIFT, MISSING and UNVERIFIABLE row, in both tables; MATCH rows get none` |
| Triage | `TRIAGE.md` | `triage.md` | `no new IDs; the coverage map lists every raw ID` |

Triage also gets the paths of the raw files it covers, in its payload.

## The raw directory

Make one raw directory per AC-lock. Put it in a directory the project already uses for design artefacts. In a public repo that is never a tracked directory: the raw record quotes the user and names private paths, so it goes to the user's private config repo or stays in the session scratchpad. If the project has none, use the session scratchpad. Record the directory path in the decision-log entry.

The files in it are the unedited record. The operator never edits them, and every triage entry traces back to them by ID.

## Checks after each subagent returns

The subagent replies with one line: `<path> — <N> IDs`.

1. **The file exists and is not empty.** If it is missing or empty, stop and re-dispatch with the same inputs. Never write the verdict yourself from the reply, from memory, or from a compaction summary. After a compaction, the files are the record.
2. **The counts match.** Grep the file for its IDs and compare the number with N. If they differ, re-dispatch.
3. **Triage coverage.** Every ID in the raw files appears exactly once in the coverage map in `triage.md`. Check this with Grep, not by reading. If an ID is missing or duplicated, re-dispatch triage. Do not patch the map by hand.

## What the operator reads

The operator reads `triage.md` to present the result. When the sampling tier runs alone and triage is skipped, it reads `sampling.md`. It does not read the critic or grounding files in full. Grep for one ID when the user asks about it.

## Loopback

The operator's three steps for the loopback. The gate itself, what blocks the AC-lock, stays in SKILL.md Phase 3 loopback; the triage contract is [`TRIAGE.md`](./TRIAGE.md).

1. **Raw to file, not to chat.** Each critic and the grounding pass write their own verdict to a file in the raw directory, with a stable ID on each item, and return only the path and an ID count. A missing or empty file means re-dispatch, never a verdict rebuilt from chat or a summary.
2. **Fresh-context triage.** A separate subagent, not the grill operator, puts every raw ID into exactly one of three buckets:
   - **F**: fact corrections with a single obvious fix.
   - **D**: decision clusters grouped by root cause.
   - **L**: LOW-only follow-ups that would not change the design.

   The operator is the proposer, and it does not cluster critique of its own proposal. The operator mechanically checks that the ID coverage map is complete. If any ID is missing or duplicated, it re-dispatches triage and does not patch the map by hand.
3. **One decision round.** The user sees the three buckets:
   - **D clusters.** Each cluster is one numbered question, with options and the operator's recommendation. Each cluster gets its own `accept` (with the chosen option), `reject` (with a rationale) or `defer` (goes into the follow-up issue).
   - **F corrections.** These are applied unless the user vetoes them by number.
   - **L items.** One line each. They are filed as a single follow-up issue, and the user can promote any of them to D.
