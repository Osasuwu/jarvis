---
name: retro
description: "Retrospective on coding sessions: candidate improvements to the agent's environment. Invoke only when the user typed /retro, or a scheduled task or the weekly routine asks for it, never on your own initiative."
---

A **retrospective** suggests improvements to the coding agent's **environment** to improve future runs.

## Modes

- **Attended**: the user typed `/retro`. It covers the session the user names, default the current one, and ends on candidates in chat. Its sweep (step 3a) still appends that session's `gap` lines to the ledger and writes a sweep report, without asking: the ledger counts finds, and a count the user can veto per line is not one.
- **Unattended**: a scheduled task started it, the weekly routine where the plugin has one. The prompt sits in a `<scheduled-task>` block. Nobody is at the keyboard. It covers what this device has not read yet: from its read-up-to cursor to the end of yesterday (UTC), or to the `--end` its instructions name, and the 7 days ending there when the device has no cursor yet. A `--days` they name asks for a fixed window instead. It ends on one report file per repo and the sweep report (step 3a).
- **Sweep only**: unattended, started by a `retro-sweep` scheduled task on a second device: the unattended run is registered on one device only and cannot read another's transcripts. The prompt asks for the sweep only. It runs step 2's unattended listing, step 3a and step 4's cursor move, and nothing else: no other category, no project report.

**Unattended, the report files, the `gap` lines step 3a appends to the gap ledger, the sweep report, the temporary digests step 3a deletes and the device's cursor are the run's only writes.** It asks nothing: whatever needs the user is a `- [ ]` line under `## Pending` in the report, for the next attended run. It makes no outbound change: no edit to a repo or rules file, no issue, PR, comment, label or message, no commit. The memory-sync hook commits the store at Stop, where the device has a store. The skill carries no `disable-model-invocation` because the scheduler reaches a skill only through the Skill tool, which that flag refuses (see `weekly-release`); the description is what keeps the model from starting it on its own.

**The store** (`<store>` below) is the synced memory: `$JARVIS_MEMORY_STORE` when set, else `~/.claude/memory-store`, set up by the plugin's `scripts/setup_memory_sync.py`. **A device without one** runs every mode on Claude Code's own machine-local memory: `sessions.py` prints each report path under `~/.claude/projects/<project>/memory/`, the sweep report goes to `gap-sweep/<run date>.md` in this session's own memory directory, and there is no ledger. Create nothing at `<store>` yourself: the setup script clones into that path and refuses one that is not a clone.

## Steps

1. Call the Skill tool with `writing-for-agents`, where it is installed, for the writing style guide.

2. **Pick the sessions.**
   - Attended: read the primary sources for the session the user specifies. This may mean searching through session logs on this machine. Before the candidates, open the pending items earlier unattended runs left for this project: `grep -n "^- \[ \]" <memory dir>/retro/*.md`, where the memory dir is the project's (user-level CLAUDE.md § Memory). They go to the user with this run's candidates.
   - Unattended: run `python -X utf8 "${CLAUDE_SKILL_DIR}/sessions.py" [--end YYYY-MM-DD] [--days N]`. It prints a `window` line (start, stop), one `project` line per repo (key, report path, session count), then that repo's `session` lines (transcript path, first and last timestamp in the window, bytes, and `main` for a session's own transcript or `subagent` for a subagent's), a `no-repo` line followed by the session lines outside any repo, and a final `cursor` line (the newest timestamp listed, or `-`, and the cursor's path). Those sessions are the whole input: read no transcript it did not list. The `no-repo` sessions have no project and no report: only the sweep (step 3a) reads them.

   Done when every session to read is named, per project in unattended mode.

3. **Look for candidates** in the categories below. Unattended, dispatch one `general-purpose` subagent per project, in parallel. Give each the path of this file, so it reads this step's categories, that project's `session` lines, and the project's settled candidates (`grep -h "^- \[x\]" <its report's folder>/*.md`): one of a class already `taken` or `dropped` there comes back only when it says what changed since, with how often it happened in this window. It returns candidates, each with its category, severity, and the session id plus a quote as evidence, and names every listed session it did not read, with the reason.

- **Navigation**: how easy was it for the agent to find the right files? Are there hidden dependencies between files? Would a **navigation pointer** make it easier? _Use when_ the session took a long time to find a piece of information.
- **Automated checks**: are there automated checks that could catch errors the agent made? Linting, typing, tests, filesystem linters? Read the repo's own check command first (its `package.json`/build-tool `lint`/`check` scripts, its CI workflow), so a check that already exists but sits unwired or silently broken is the finding, not a reinvention. A repo with no **guardrail** (no pre-commit hook and no CI job running its lint/typecheck/test command) is itself a finding: an un-linted repo is a standing missed opportunity, not a neutral default. _Use when_ the agent made a mistake an automated check could have caught, or the repo has no guardrail at all.
- **Coding standards**: should the **reviewer agent** be given a new rule to enforce? Should an existing rule be removed or clarified? Classify the violation first: a **mechanical** one (a fixed syntactic pattern, a banned API, an import shape, a file-location rule) gets a deterministic check, full stop: a custom rule in the repo's own linter, a new pre-commit hook, or a new CI job, whichever the repo's language and existing guardrail make cheapest. Default to building the check over writing the rule. Reserve `CODING_STANDARDS.md` for genuine **judgement calls** (cross-file consistency, "matches the surrounding style," anything no guardrail could ever substitute for). _Use when_ the reviewer agent failed to catch a mistake.
- **Global AGENTS.md**: are there any steering instructions that should be moved to coding standards (or automated checks) instead? _Use when_ the AGENTS.md file is particularly large - in the repo OR the user's global scope.
- **Tool economy**: did the agent make expensive tool calls that could be streamlined? Is there any custom tooling (CLI's, MCP's) that is particularly token-inefficient? _Use when_ the agent made an expensive tool call.
- **No-ops**: look for instructions in steering files that don't modify the agent's behavior. _Use when_ the steering files are large and unwieldy.
- **Information access**: look for opportunities to increase the agent's access to information. Teeing dev server logs, readonly access to third-party services. _Use when_ a crucial piece of information was not available to the agent.
- **Workaround**: a manual workaround for a capability no tool covered, the kind a new skill could take over. It runs as step 3a, never in the per-project subagents: its finds go to the gap ledger, not to `## Pending`.

3a. **Sweep the workarounds**. Every session step 2 listed is read, `no-repo` and `subagent` ones included; attended, the session the user named. The ledger is `<store>/memory/gaps.md`, store-wide; its header fixes the `gap` line format, and every line goes in through `gaps.py`, which refuses a field that breaks the format or quotes content.

   1. Run `python -X utf8 "${CLAUDE_SKILL_DIR}/gaps.py" status`. It prints a `ledger` line, then one `key` line per capability key already in the ledger. A `ledger absent` or `ledger unreadable` line (exit 3) is the ledger's state for the report: sweep anyway, and keep every find under `## Not recorded`. Attended with an absent ledger, the finds also go to the user in step 4, each with its sentence, since nothing else keeps them; the docstring of `gaps.py` says how to start a ledger in a store.
   2. Condense each listed transcript: `python -X utf8 "${CLAUDE_SKILL_DIR}/gaps.py" digest <transcript> <tmp>/<n>.txt`, `<tmp>` a fresh temporary folder, `<n>` a running number. A digest keeps user and assistant text, tool calls and clipped results, redacts secret-shaped strings, and keeps the head and tail of a long transcript. Exit 1 means nothing in it was recognised as user or assistant content (stderr says so): name it under `## Unread` with that reason and give it to no subagent. A stderr count of lines left out goes there too, though the digest is still read.
   3. Dispatch `general-purpose` subagents on Sonnet, at most 10 at a time, each with up to 4 digests: the prompt is [WORKAROUND.md](WORKAROUND.md) verbatim, then one `<n> <digest path>` line per digest. Nothing else from this session goes into it. Each returns one JSON line per digest.
   4. For each find, choose its key: an existing key from step 1 when it names the same capability, else a new one. Append it: `python -X utf8 "${CLAUDE_SKILL_DIR}/gaps.py" append --transcript <transcript path> --project <owner/repo from its project line, or -> --key <key> --sentence "<sentence>"`. `appended` and `duplicate` (a sweep line for that key and session is already there) are done. A `refused` line names the field: rewrite that field once in your own words and retry; refused again, or exit 3, puts the find under `## Not recorded` as `<key> · <session id8> · <reason>`, without its sentence.
   5. Delete `<tmp>`: `python -X utf8 "${CLAUDE_SKILL_DIR}/gaps.py" clean <tmp>`. Write the sweep report to `<store>/memory/gap-sweep/<device>/<run date>.md`, `<device>` the host name (without a store: the path under *The store* above):

   ```
   # Gap sweep <device>, <window start> .. <window stop>

   Run <run date>, <unattended|sweep only|attended>. Transcripts: <n> read, <m> unread.
   Ledger: <ok|absent|unreadable> — <path>[ — <error>]

   ## Appended
   - <key> · <session id8>, one per appended line (the line itself is in the ledger); or none

   ## Duplicates
   - <key> · <session id8>; or none

   ## Not recorded
   - <key> · <session id8> · <reason>; or none

   ## Unread
   - <n> transcripts — <reason> — <the first 5 paths>, one line per reason; or none
   ```

   The date field of a `gap` line is the run's date. The ledger is read whole, never by a date window, so a line whose sync lands after a weekly run is read at the next one.

   Done when every listed transcript is digested and classified or named under `## Unread`, every find is appended, a duplicate or not recorded, and the sweep report is written.

4. **Deliver the candidates**, in order of severity.
   - Attended: present them, and the open pending items, to the user. Mark each pending item the user answers `- [x] <date> taken|dropped — <one clause>` in its report.
   - Unattended: write each project's report at the path its `project` line printed, in the format below. A project with no candidates still gets its file, with `none` under `## Pending`: a missing file means a run that did not happen.

   ```
   # Retro <owner>/<repo>, <start> .. <end>

   Unattended run <run date>. Sessions: <n> read, <m> unread.

   ## Pending
   - [ ] <severity> · <category> · <candidate> · evidence: <session id8> "<quote>"

   ## Unread
   - <transcript path> — <reason>
   ```

   - Sweep only: skip this step up to the cursor move.
   - Unattended, once every report is written, the sweep report included: move the device's cursor with `python -X utf8 "${CLAUDE_SKILL_DIR}/sessions.py" --advance <timestamp>`, the timestamp from step 2's `cursor` line; skip it when that line reads `-`. A run that stops before this reads the same sessions next time.

   Done when, attended, every candidate and pending item has been put to the user; unattended, every `project` line has its file (none in sweep only), the sweep report is written, the cursor is advanced, and the final reply lists the paths, the sweep report's `Ledger:` line and its count of appended lines.

## Reference

### Implementation vs Review

Remember that all work goes through two stages: implementation and review. The implementation agent has the most **context pressure**. They are responsible for exploration, writing code, and debugging failures.

The review agent has the least context pressure - it receives a diff, so no exploration needed. It often does not need to write code or debug.

This means that the review agent should be responsible for imposing coding standards, not the implementation agent.

### Files

You have access to several files in the repo:

- `CLAUDE.md`/`AGENTS.md`: these files are pushed to the context window of any agent working in this repo. They should be used incredibly sparingly, usually only for **navigation pointers** to other files.
- `CODING_STANDARDS.md`: this file is read during review, not implementation. Add **navigation pointers** to docs folders if the standards file gets more than 1,000 lines long.
- Docs: use docs as references files, pointed to by other files. Look for existing docs before writing new ones.
- Skills: use skills for docs (since their description goes into the agent's context window), or for user-invoked commands. Follow the advice in the `writing-for-agents` skill.
