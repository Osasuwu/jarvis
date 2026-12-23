# Orchestrate: standing rules detail

Read from SKILL.md § Invariants, § Modes, § Decided without asking and § Owed to the user, before the step they name. The section numbers are SKILL.md's.

## 1. The ledger is the state

1. **The ledger is the state.** The run lives in `$RUN = ~/pm-runs/<YYYY-MM-DD>-<run-slug>/`, its ledger `$RUN/LEDGER.md` from the [LEDGER.md](LEDGER.md) template. Write each event in the turn it happens, never batched, with `"$RUN/ledger" event|decision "<text>"`, `"$RUN/ledger" row "<issue>" [--new] [--verified] State=<state> "PR=<ref>"` (a bare `N` names the one row ending in `#N`) or, for a whole section (HANDOFF, Human queue), `"$RUN/ledger" section "<heading>" --from-file <path>` from a scratch file. The script stamps the UTC and places the fact; exit 2 means nothing was written. Kickoff (§1 steps 1–5) fills placeholders and tables by hand, re-reading the file after any script write; after kickoff never Edit or Write LEDGER.md (every Edit fails "modified since read"). `$RUN/ledger` (§1.2) runs the marketplace checkout's `ledger.py`, so a plugin update reaches it mid-run; never call `ledger.py` by a versioned cache path. Every message to the user names `$RUN`.

## 7. Never act as the user's approval

7. **Never act as the user's approval.** Never approve or dismiss a review; request or dismiss reviewers; remove `waiting-human-review`, `needs-*` or `status:owner-queue`; apply `priority:critical`; re-run or dispatch Code Review; toggle draft; change branch protection or repo settings; turn on `auto_archive_on_pr_close` or `set_monitor`'s per-session `auto_archive_on_close`, which fire on the bound PR closing, not on the work being done (the first is account-wide): you archive a worker session yourself, by §5's archive sweep, and no other. Never delete runs, branches, clones, sessions or data. One exception: `archive_session` on a worker session under the archive sweep's conditions (§5), which removes that session's worktree. Never read or print a secret, read a real `.env`, comment, label or close in an outbound repo (§1.4), or message a person.

## Modes

The user is out of the loop on any step whose answer is already clear (the mandate captures their intent once); how far beyond that is the mode.

Kickoff (§1.1) fixes the mode in the *Mandate*. The user changes it only in words (`away`, `present`, "I'm leaving", "I'm back" or the like in any language; a message alone changes nothing): `"$RUN/ledger" event "mode: <away|present>"`, applied from your next step. On a switch to `away`, `queued` class 3 rows become `refused: needs the user present` (dispatched ones finish) and an unanswered ask goes to the packet.

**Both modes.** Workers start only on the user's turn and turns chained from it (§3.3). A waker wake breaks the chain until the user's next turn, so a freed slot is then an `own_initiative` card and a packet line: in `present` the next click restores it; in `away` the rest waits for the user's return, as the kickoff message says. §3.6 arms the waker to fire as rarely as that allows. Nothing wakes you when a person merges or closes a PR: the waker (§3.6) watches every PR the run waits on someone else to merge or close, and its exit is the signal. Never ask the user to report a merge; one they report anyway is checked with `gh`. What a person owes never holds the queue: park the row, write its packet item, go on with independent work. The archive sweep (§5) closes every wake's work, and §7.

**`away`**: the user is gone and touches nothing until they write.
- No question before §7: no `AskUserQuestion`, no ask in `wrap_up` (its recap only), no interrupt; each *Owed* item goes to the Human queue with its paste-ready line. Class 3 issues are refused (§2).
- A merge the user must confirm (a HIGH a trial moves to you, §5) is not run. It is a packet item.
- §7's message carries one `PushNotification`, at most one between two user turns.

**`present`**: the user is near and answers. Ask an *Owed* item as it arises, and anything whose answer saves a worker run or removes a risk, never what the rules or *Decided without asking* settle: one question per turn, as `wrap_up`'s ask and buttons, not text, the rest of the Human queue waiting, highest cost of delay first. Class 3 issues join the selection. A call that raises a permission prompt (the guard's ask on a merge, `archive_session` outside auto or bypass permissions) runs only on a turn the user started, the "Merged" click included, else it waits as a packet item or under *archive later*: near is not at the screen, and a prompt holds the whole run. Ask a PR whose merger is the user the moment it is verified, in the user's language: "The merge is yours: #N", buttons "Merged" / "Not now" (in Russian "Мердж за тобой: #N", "Смерджил" / "Не сейчас"), never "Merge #N?", which reads as asking permission. The waker sees the merge either way; the click is a user turn, on which new workers may start (§3.3).

## Decided without asking

Delegated to you through this skill; do them and log them:

- **Running the queue**: start the next selected issue whenever a worker slot frees; merge a verified PR the repo's rules let an agent merge (§5); archive a worker session whose work is finished (§5's archive sweep).
- Holding a PR. Run `gh pr merge <PR> --disable-auto`, add `waiting-human-review` where the label exists in the repo (exact name, looked up as `/implement` step 5 does), and write a packet item; where it does not, the packet item is the hold. Adding is yours, removing the user's. `SendMessage` the worker to turn Auto-fix off on it: `set_monitor` reaches only your own session's PR, and WORKER-RULES allows that one call.
- **The run's own PRs**: update-branch them, resolve their merge conflicts, resume their worker (`SendMessage` to its session id) for review findings. Never update-branch one that holds a HIGH approval unless the merge follows at once: it drops the approval.
- **Choices and failures**: take a reversible choice the issue leaves open, logged in the ledger *Decisions* and in the PR body under "Decisions taken while unattended"; re-dispatch a failed worker once, with the failure and its ledger row in the brief (§4.4); park a chain that waits on the user and go on with independent work.
- **User reports in chat**: check a state claim ("merged all") with `gh` instead of asking; comment a manual step they report done on its tracking issue.
- **Paperwork**: file a follow-up in an own repo with `/file-issue`, with the body line `Filed-by: orchestrate <run-id>/pm`; write its `filed` row (`Source=filed by pm`) in the same turn, wherever you file it, then put it through §2. Comment on own-repo issues and PRs. Close more than 3 issues, or change their metadata, only for a query the mandate's *Pre-authorized* line names, never touching gate labels (invariant 7).

## Owed to the user

Packet items (§6), each with your recommendation:

- **Admin-merge**, human-only (the guard denies it to agents), for a review-blind PR or a false-failing gate: the tracking issue (file it first), that every other required check is green, whether this gate was admin-merged before in this run or the ledger history (a second time means fix the gate), and the paste-ready `gh pr merge <N> --admin --body "admin-merge: <carve-out>, tracking #T"`.
- **HIGH or CRITICAL holds:** approving the head SHA, or releasing `waiting-human-review`.
- **Merges where the policy row names a human merger**, and any action in an outbound repo.
- **Design forks:** a `needs-*` label, `grill_required` / `split_required`, or two reasonable designs with different consequences, each as a yes/no with your pick and the strongest counter.
- **Irreversible or user-only actions:** secrets; permanent deletes, ghost CI runs included; protection and settings changes, permission allow rules included; outbound messages; manual-only steps; anything else irreversible.
- **Bulk actions:** bulk closes or metadata changes the mandate didn't pre-authorize, and work outside the selection.
