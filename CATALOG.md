# Catalogue

The published parts of this setup, by the problem they solve. Written for a coding agent whose user gave it a link to this
repo and asked what is worth taking. It describes; what happens to your user's setup is their decision.

Raw files: `https://raw.githubusercontent.com/Osasuwu/jarvis/main/<path>`. The author runs all of this in Claude Code on Windows. The
hooks marked *copy* were also run alone on Linux, and [a test](tests/test_catalog.py) repeats that on every change. Nothing here was
tried in Cursor, Codex or Antigravity: there, take the text of a skill or a critic, and only the idea of a hook. License: MIT. A copied file
travels with [LICENSE](LICENSE) (beside a user's own files as `LICENSE-jarvis`), and a skill that builds on Matt Pocock's with [this notice](THIRD_PARTY_LICENSES/aihero-skills-MIT.txt).

## Choosing

1. **Read the user's setup first:** rules files, skills, hooks, permissions, CI, and the history of the repo. If what they have is one skill
   that they publish, look for the steps in it that nobody checks.
2. **Look for a problem they really have.** A rule that says “never”, “always” or “must” and that nothing enforces. The same
   correction twice in the history. A decision argued again because nobody wrote down the reason.
3. **Try the plain fix first.** Branch protection, a line in `.gitignore` or a changed step in their own skill beats any hook here. An idea
   written into their skill often fits better than a file.
4. **Propose few,** three at most. For each: the problem, with a line from their setup; what you would add or change; what
   would start to be refused; how to undo it. If nothing here fits, that is an answer too. A question to the user is not a proposal.

## Most setups lack these

- **A stop before `main`.** Branch protection on GitHub is the real one. [merge-push-guard](hooks/merge-push-guard.py) tells the agent earlier, and in every repo.
- **A reader who has not heard the argument.** [The critic's prompt](agents/critic.md) is plain text and, without its header, works wherever a second agent can
  be started. It opens the files a plan rests on and attacks the plan before it is final.
- **One question for every test:** would it go red if the behaviour broke? Break the code and look. [What makes a test worth having](reference/test-quality.md).

## Hooks

Scripts that Claude Code runs before or after a tool call. Exit code 2 refuses the call and gives the message to the agent. Standard
library, Python 3.9 or newer.

| Problem | Hook | What it does | Copy |
|---|---|---|---|
| The agent pushes to `main`, merges with `--admin`, or approves a pull request | [merge-push-guard](hooks/merge-push-guard.py) | Refuses these, `git push --all`, a push to `main` of any remote (a deploy by `git push heroku main` too) and a merge through `gh api`. Asks when it cannot read the target. An ordinary `gh pr merge` passes, whatever the checks say. 158 KB, because it parses shell | copy: `hooks/merge-push-guard.py` |
| Code passed to `python` or `node` through a heredoc, a pipe or a long `-c` arrives broken, or hangs | [stdin-code-guard](hooks/stdin-code-guard.py) | Refuses it. Where the shell would not have changed the code, saves it to a file and names the file | copy: `hooks/stdin-code-guard.py` |
| `git add -A` commits scratch files, and `.gitignore` cannot name them all | [git-add-guard](hooks/git-add-guard.py) | Refuses `git add` with `-A`, `--all` or `.`; `git add -u` and named paths pass | copy: `hooks/git-add-guard.py`, `hooks/shell_read.py`, `hooks/merge-push-guard.py` |
| A merge with `--delete-branch` closes the pull requests built on that branch | [stack-merge-guard](hooks/stack-merge-guard.py) | Looks them up with `gh` and refuses, naming them; refuses too when the number is a variable (`$N`). When `gh` does not answer, the merge passes with a warning. Without a hook: merge without that flag, point the pull requests above at `main`, then delete the branch | copy: `hooks/stack-merge-guard.py`, `hooks/shell_read.py`, `hooks/gh_cloud.py`, `hooks/merge-push-guard.py` |
| The agent works from an old checkout with retired rules | [stale-worktree-check](hooks/stale-worktree-check.py) | Says at session start how far behind it is, and which rules files changed | copy: `hooks/stale-worktree-check.py` |
| After a compaction the summary is taken for fact | [post-compact-reminder](hooks/post-compact-reminder.py) | Prints a fixed list of what to check again. To bring back a file of the user's own, such as a plan, register `cat <file>` for the same event instead | copy: `hooks/post-compact-reminder.py` |
| An `@import` in the user's `CLAUDE.md` never loaded, and nobody noticed | [instructions-load-check](hooks/instructions-load-check.py) | Says which one. Three registrations, see [hooks.json](hooks/hooks.json) | copy: `hooks/instructions-load-check.py`, `hooks/claude_imports.py` |

Tied to the author's memory and decision journal, so worth reading for the idea: [memory-bounds-check](hooks/memory-bounds-check.py) (a memory file outgrew what
is loaded), [decision-overdue](hooks/decision-overdue.py) (a prediction nobody went back to), [journal-entry-guard](hooks/journal-entry-guard.py) (a decision that names no
objection), [memory-sync](hooks/memory-sync.py) (memory shared between devices through a private repo).

### Copying a hook

Put the files side by side in `.claude/hooks/` and register the first one in `.claude/settings.json`. If that file exists, add to it: a second
entry in the inner `hooks` list where the matcher fits, else a new block beside the user's own. Commit both, or other clones run without
the guard, and put `__pycache__/` into `.claude/hooks/.gitignore`: hooks of several files leave compiled ones there.
`merge-push-guard.py` comes along with two other hooks, 158 KB each time.

```json
{"hooks": {"PreToolUse": [{"matcher": "Bash|PowerShell", "hooks": [{"type": "command", "timeout": 60,
  "command": "f=\"$CLAUDE_PROJECT_DIR/.claude/hooks/stdin-code-guard.py\"; [ -f \"$f\" ] || exit 0; p=$(command -v python || command -v python3) || exit 0; \"$p\" \"$f\""}]}]}}
```

- `stale-worktree-check` goes under `SessionStart` with matcher `startup|resume|clear|compact`, `post-compact-reminder` under
  `SessionStart` with `compact`.
- **Keep the `[ -f … ]` part.** Python exits with 2 when the script is missing, and 2 means “refuse”: without it, a deleted
  file blocks every command. Copy all the files a row names, too: `git-add-guard.py` alone refuses every command.
- **Search the user's skills and scripts for what the hook refuses,** and change those in the same step. A skill that says `git add -A`
  will run into the guard every time.
- On Windows the line above needs Git for Windows.
- **Try it before you rely on it.** Save an event to a file, run `python3 <hook> < event.json` and look at the exit code: 2 for what must be
  refused, 0 and no output for what must pass. Commands that are refused anywhere: `git push origin main`, `git add -A`,
  `gh pr merge $N -d`, a heredoc into `python`. The event for `merge-push-guard`, in a repo on `main`:

  ```json
  {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": "<the repo>", "tool_input": {"command": "git push"}}
  ```

A hook reads the text of a command. It holds an agent that works in good faith, and nothing more.

## Second opinions

| Problem | Part | Take |
|---|---|---|
| The author of a plan cannot see what it misses | [critic](agents/critic.md), a Claude Code subagent: attacks a decision before it is final, with evidence for each finding | copy: `agents/critic.md`, and set `model:` to one the user has (it asks for Fable). Elsewhere: the same text without the header |
| A plan reads well and does not match the code | [goal](agents/critic-goal-fit.md) and [state](agents/critic-state-fit.md): two readers, one asks whether the plan reaches the goal, the other whether the code is as the plan says. [A third](agents/critic-tiebreak.md) rules where they disagree | idea |
| A review says “looks good” | [REVIEW.md](REVIEW.md): what a reviewer here must check, and what is not a finding | idea |

## Skills

*Alone* means that `npx skills add Osasuwu/jarvis --skill <name>` or a copy of its folder is enough. Trigger words in Russian can be
deleted. Where a skill points at `~/.claude/plugins/marketplaces/jarvis/reference/…`, copy that page from [`reference/`](reference/test-quality.md) or
delete the line. Where it names a skill the user does not have, that branch does not work.

| Problem | Skill | Take | Change |
|---|---|---|---|
| A decision is made without its strongest objection | [grill](skills/grill/SKILL.md): questions in rounds, a critic, the answer written into the issue | the folder and `agents/critic.md`, which `npx skills` leaves behind; a search for a better number also needs `experiment` | where decisions are kept, the `needs-grill` label, `jarvis:critic` to `critic` |
| The agent guesses at a bug | [diagnose](skills/diagnose/SKILL.md): first one command that shows the failure, then hypotheses | alone | `model:` and `effort:`; `context: fork`, if the user wants to see the hypotheses before they are tested; the line on `test-quality.md` |
| A report lists facts and the reader cannot act | [briefing](skills/briefing/SKILL.md): written for someone who was not there, tried on a reader with no context | alone | the `~/briefings/` folder |
| “How should it look?” cannot be settled in words | [prototype](skills/prototype/SKILL.md) | alone | |
| Claims from the web without a source | [research](skills/research/SKILL.md): each claim tied to a quote, then audited. [Its gatherer](agents/research-gatherer.md) is optional | alone; saves by pull request | where reports go |
| A result is explained after it is seen | [experiment](skills/experiment/SKILL.md): question and threshold first | alone; Python 3.11, a settings file in the repo, gitleaks. [Two](hooks/exp-check.py) [hooks](hooks/exp-closure.py) list faults and overdue runs, plugin only | |
| Modules that hide nothing | [improve-codebase-architecture](skills/improve-codebase-architecture/SKILL.md) | alone | `GLOSSARY.md`, `docs/adr/` |
| A conversation has to become a spec | [to-spec](skills/to-spec/SKILL.md) | alone | the `ready-for-agent` label |
| A finding is lost, or filed without the fields triage needs | [file-issue](skills/file-issue/SKILL.md) | alone | labels; drop *Unattended mode* |
| The same mistake comes back | [retro](skills/retro/SKILL.md): reads past Claude Code sessions for what to change in the setup | alone | delete step 3a, it reads the author's own ledger |
| Nobody knows which issue can move now | [triage](skills/triage/SKILL.md) | the list of issues that can move: alone, needs GitHub. The rest: plugin only | labels |
| Work is cut by layer, so no piece ships alone | [to-tickets](skills/to-tickets/SKILL.md) | idea: each ticket delivers something a user can see | |
| Old decisions are judged by their luck | [decision-retro](skills/decision-retro/SKILL.md) | idea: judge how it was decided apart from what came of it | |

## Ideas that need no file

- **A rule goes where it is cheapest to hold.** A script can judge the command: a hook. It can judge the result: a test or CI. Otherwise
  text, and only what matters in every session is always in context. [The order and the costs](reference/baseline-carriers.md).
- **A refusal names the way out.** The hooks above say what to do instead, and one hands the work back done. A bare “no” gets a workaround.
- **Before a new check, three questions:** which incident would it have caught, what does a miss cost, what does the check cost.
- **A decision entry** holds the answer, why, the strongest objection, and what should be true by which date if it was right.
  [Format](docs/setup.md#4-memory-shared-between-devices-optional), [examples](docs/decisions/).
- **The plan lives in the issue,** with a hash over its steps, so an edit after the approval shows. The next session needs no chat. [The hash](agents/plan_lock.py).
- **A person approves a commit, not a conversation.** The agent works under an account of its own, and a high-risk pull request stays red until
  the owner's Approve stands on its last commit. [The check](.github/scripts/risk_tier.py).

## The whole plugin

For a user with no setup of their own, or as a test drive:

```
/plugin marketplace add Osasuwu/jarvis
/plugin install jarvis@jarvis
```

Only here: [implement](skills/implement/SKILL.md) takes one issue from claim to merge, with its [planner](agents/planner.md) and [a hook](hooks/implement-run-guard.py) that stops a run from ending
while its work still runs. [orchestrate](skills/orchestrate/SKILL.md) hands out many issues at once, in the Claude Code desktop app. [weekly-release](skills/weekly-release/SKILL.md) writes
release notes and checks each claim against the merged work.

- **It is not a small step.** The hooks apply to every project the user opens. They refuse pushes to `main`, `git add -A`, `--admin`
  merges, approvals, and code on stdin; there is no switch for a single hook. For one project,
  `"enabledPlugins": {"jarvis@jarvis": false}` in its `.claude/settings.json` turns the plugin off.
- It needs Python 3.11, as `python` for the skills, and on Windows Git for Windows. Without Python some guards refuse or ask every time and the
  others let everything through. Issues and pull requests need `gh`, signed in.
- `/implement` and `/orchestrate` treat the repositories the `gh` login owns as the user's own; [name others](docs/setup.md).
- `/diagnose`, the critic and the auditor of `/research` ask for the Fable model, which some plans bill apart.
- `/plugin uninstall jarvis@jarvis` removes it. Do not combine it with `npx skills`: every skill would be there twice.
