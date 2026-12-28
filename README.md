# Jarvis

**Agents skip written rules. Here scripts hold the rules a script can check, and a second agent looks at the rest.**

This is the published part of the setup one developer works with: skills, hooks, critics and a record of decisions. You probably have
a setup of your own, so take the parts that fix something in yours.

## Give it to your agent

```text
Read https://github.com/Osasuwu/jarvis/blob/main/CATALOG.md and compare it with my setup. Tell me what is worth
taking, which problem of mine it solves, and what it would change. Change nothing yet.
```

**If you are that agent:** start with [`CATALOG.md`](CATALOG.md). It lists every part by the problem it solves, with the files that have
to travel together, what to rename, and what is better taken as an idea than as a file.

## How the work goes

One piece of work, start to end, with a real case for each step:

1. **Decide.** A decision that is expensive to undo goes through [`/grill`](skills/grill/SKILL.md): questions, then a [critic](agents/critic.md), a second agent
   that has not heard the conversation. The answer is written into the GitHub issue, where the build reads it. *A loop that improves
   this setup was to be judged by the issues it closed. The critic: [the loop can close its own
   issues](docs/decisions/2026-Q4.md#backtest-the-search-chain-before-setting-any-threshold-the-loops-prediction-counts-only-what-it-cannot-grant-itself). Now a person's verdict counts, and an issue only when it was done, not dropped.*
2. **Plan.** For a risky or unclear issue an agent writes a plan, two critics check it, and the agreed plan goes into the issue
   before any code. The author approves on GitHub, not in a chat.
3. **Build.** [`/implement`](skills/implement/SKILL.md) takes one issue. A change in behaviour starts with a failing test. [Hooks](CATALOG.md#hooks), scripts that run before
   each command, refuse what must not happen. *Three times a merge deleted a branch that another pull request was built on,
   and that pull request was closed ([#207](https://github.com/Osasuwu/jarvis/pull/207), [#373](https://github.com/Osasuwu/jarvis/pull/373), [#489](https://github.com/Osasuwu/jarvis/pull/489)). Now [a hook](hooks/stack-merge-guard.py) refuses such a merge.*
4. **Review.** An agent that did not write the change reads it, before the pull request and again on it. *The README sent people
   to a deleted script. The fix sent them to another page, and that page sent them to the same script. The reviewer wrote: “[The
   fix relocates the problem instead of resolving it](https://github.com/Osasuwu/jarvis/pull/1851#issuecomment-5581360881)”.*
5. **Merge.** Low and medium risk merges by itself when the checks pass. High risk, and changes to the rules or hooks,
   wait for a person's Approve on GitHub. [A hook](hooks/merge-push-guard.py) refuses an Approve by the agent.
6. **Look back.** [`/retro`](skills/retro/SKILL.md), once a week here, reads past sessions for what to change in the setup itself, and a person decides what is
   taken. *An early run found that a hook had stopped `git add -A` and `git add .` seven times in one night. The habit came from [a line in the author's own
   skill](https://github.com/Osasuwu/jarvis/issues/2072). That line was changed.*

What is always in context, what is read on demand and what runs outside the model: [how the files fit together](docs/file-hierarchy.md).

## One hook up close

![An agent pipes code into python. The hook refuses, saves the code to a file and names it. The agent runs the file](docs/images/hook.svg)

<sub>The hook's real answer, without its last sentence. The agent's code is shortened.</sub>

Code passed to Python through the shell can lose backslashes, and a waiting interpreter can hang the session. In one session an agent
did it 47 times, although it had written “avoid heredocs” into its own summary. So a hook now holds the rule:
[`stdin-code-guard.py`](hooks/stdin-code-guard.py), one file, no dependencies. It is the published hook that refuses most often here, and
where it can it hands the code back as a file, so that nothing is written twice.

A hook sees only what a script can judge, and an agent that looks for a way around will find one. It is a seatbelt, not a lock.

## Take it by hand

| | |
|---|---|
| One skill | `npx skills add Osasuwu/jarvis --skill diagnose`, or `briefing`, `prototype`, `research`. `/grill` also needs [its critic](CATALOG.md#second-opinions) |
| One hook | copy the file and register it: [how, and which files go together](CATALOG.md#copying-a-hook) |
| Everything published here, in Claude Code | `/plugin marketplace add Osasuwu/jarvis`, then `/plugin install jarvis@jarvis`. Its hooks then apply to every project you open: [read this first](CATALOG.md#the-whole-plugin) |
| Why agents fail, with sources | [ai-dev-kit](https://github.com/Osasuwu/ai-dev-kit), by the same author |

## Where it comes from

The setup is built in a private repo, used there first, and published here once a week. The files listed in
[`PUBLISHED.json`](PUBLISHED.json) are not edited here, but pull requests to them are welcome: the change is made at the
source, credited to you, and comes back with the next release.

`/grill`, `/diagnose`, `/prototype`, `/to-spec`, `/to-tickets`, `/triage`, `/retro` and
`/improve-codebase-architecture` build on [Matt Pocock's skills](https://github.com/mattpocock/skills)
(MIT, [notice](THIRD_PARTY_LICENSES/aihero-skills-MIT.txt)). The author also uses his `teach`, `wizard` and `writing-for-agents`; they are
not in this repo, so take them from him. MIT, see [LICENSE](LICENSE).
