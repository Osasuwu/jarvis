# Orchestrate: end-of-run and recovery detail

Read from SKILL.md § 7. End of run and § 8. Compaction recovery, before the step they name. The section numbers are SKILL.md's.

## 7. End of run

The run ends when the selection is empty after a fresh §2 (the `filed` and `queued` rows of run-filed follow-ups count as part of it) and no worker runs and no PR is watched; when the budget gate holds and nothing is in flight; after 24 hours idle with no change; at `back-at`; or when the user says stop.

**Waiting is not an end.** Before idling or ending, run §5 on every verified row whose PR the repo lets an agent merge: a row that waits only on the PM's merge does not wait on a person. When every remaining row waits on a person (a packet item, a watched PR), idle with only the waker armed. In `away`, send step 3's message once, on the turn idling starts; steps 1, 2 and 4 wait for the real end. In `present`, ask the top item (§ Modes). A merge or an answer resumes the run from §5 or §2; a wake that changes nothing ends its turn without a message.

Then:

1. Run the archive sweep (§5), `TaskStop` the waker, and write HANDOFF: each worker session (id, branch) as archived, or why not (PR open, post-merge check red, open packet item, archive refused, or *archive later*: the permission mode would have prompted), and each PR still watched, for a later `resume`. Archive nothing outside the sweep, delete nothing.
2. Write the end marker §1.3 looks for: `"$RUN/ledger" event "run ended"`.
3. Send one message: `$RUN`; merged (PR links); open and why; the packet in order; decisions taken while unattended. In `away`, also one `PushNotification` (merged count, packet count, `$RUN`), unless one went since the user's last turn.
4. Append to the project's `decisions.md` only what meets the bar of the user-level CLAUDE.md § Memory (where it sets none: a decision with consequences past this run).

## 8. Compaction recovery

Step 4 stays in SKILL.md § 8, since it copies by §1.2's `cp`, which names the skill directory. An app restart leaves none running; an extra waker costs only a wake.

1. `$RUN` comes from the argument, the summary or the last message that named it; `ls -td ~/pm-runs/*/` only confirms it. Read its `LEDGER.md` in full: Mandate, then HANDOFF, then the rows.
2. Reload §1.6's tools (KICKOFF.md § 6) with `ToolSearch`.
3. For each row not final, re-read the report file, `gh pr view … --json state,headRefOid,statusCheckRollup,labels` and `get_session <session id>` (`list_sessions` with `linked: true` lists them all). Leave a working session alone; `SendMessage` an idle one, which resumes it, only when it has no report and no interim notice since the previous wake says it waits on background work (§3 step 8). Fix rows that disagree and stamp them.
4. Arm the waker: SKILL.md § 8 step 4, before step 5.
5. Re-read each in-flight row's step section in its sibling (KICKOFF.md, SELECT.md, DISPATCH.md, VERIFY.md, MERGE.md), then continue from that step, in the mode of the latest `mode:` event, else the Mandate's.
