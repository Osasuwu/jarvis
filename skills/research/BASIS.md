# Research — basis

Why the rules in [SKILL.md](SKILL.md) hold: the evidence and history behind them, by SKILL.md
section. Nothing here is a step a run must follow; the rules themselves stay in SKILL.md.

## Research

An answer that exists only in the chat is not an outcome of this skill: most of the earlier runs
saved no file, and their answers could not be checked or reused by anyone.

Two facts shape everything below. Errors enter a report mostly at synthesis — the agent that
did the searching writes a sentence that says slightly more than the page did — and the
author does not see them on re-reading: in this skill's earlier reports 13 of 197 audited
claims did not match their source. And a quote can be checked against a page, while a
paraphrase cannot. So claims are written down with their quotes at the moment a page is read,
the report is composed only from those, and a fresh-context auditor that has not seen your
reasoning checks each one before the file is saved.

## Before searching

A narrowing is declared, with no confirmation round: the declaration is what lets the
reader reject it.

## Follow-up run

One gatherer, one ledger: a gatherer costs about the same whatever it is asked, so the run's
cost is its count of subagents.

## Tools

Tool names live in TOOLING.md because they change faster than SKILL.md.

A tool that takes a question and returns a finished answer: the one measured here answered
from prior knowledge when its network was down, and said nothing (TOOLING.md).

## Gathering: the claim ledger

Synthesize from the claims index, never from whole ledgers — five ledgers of 39–57K
characters read whole made one run compact again and again.

The `research-gatherer` agent: it starts with 9K tokens of context where `general-purpose`
starts with 59K, and a gatherer re-reads its start at every turn.

## Coverage channels

Four kinds of source answer different questions.

Reddit: no route reads a thread (details in TOOLING.md), and a search hit is a snippet with no
thread around it: no dissent, no corrections, no dates.

## Draft

The draft is not written in `docs/research/`: a file there is an audited file.

`topic:` equals the file name's slug because the research-pass gates of `/to-spec` and
`/improve-codebase-architecture` find a report by that slug; a `topic: foo` in a file named
`bar-<date>.md` is the jarvis#1351 regression.

Each recommendation gets its own state so a reader can act on the rows that hold while the
report as a whole is still `open`.

Decide each row before the audit: an audit once left two rows `open` on a calculation the
auditor ran outside the file; run by the author in the next run, it closed both and showed the
rule's paired form to be under-powered.

There is no confidence score: one number for a whole report hides which claim is the weak
one, and the labels and the audit table show exactly that.

## Audit

The auditor's model is named: an auditor left to inherit a Sonnet session marked down 12 of 18
claims that four Fable audits of the same draft marked down 27 of 32 times.

Nothing else goes into its prompt: the auditor is useful because it has not seen your
reasoning; every hint you add takes some of that away.

## Save

One Disposition row per recommendation, so a recommendation cannot vanish between the report
and the work.

The quote check never holds a report back: a page built by scripts gives a false `NOT FOUND`,
and a report held back for that is a report lost.

A report only in a working tree is not saved: one sat untracked on a never-pushed branch, and
nothing named it.

## The issue and its label

A dead end written down saves the next run from repeating it.

The label comes off only on a full answer: `/orchestrate`'s selection gate trusts an issue
without a `needs-*` label, so removing it on a partial answer sends an agent to build on a
guess.

## Unattended runs

No human is watching, so there is no one to ask and no one to catch an injected instruction.

## Rules

Grounding: the structure of this report is trivially satisfiable from parametric knowledge
alone; the format proves nothing.

Gaps are findings: a short report that is right about what it does not know is worth more
than a complete-looking one.
