# Research — report template

Read from [SKILL.md](SKILL.md): § Report skeleton before writing the draft (§ Draft),
§ Coverage channels before choosing sources (§ Coverage channels), and § Disposition
skeleton before filling `## Disposition` (§ Save).

## Report skeleton

```markdown
---
topic: <topic-slug>
tags: area:<area-tag>, research
source_provenance: <issue URL, /research invocation, or scheduled run>
status: <answered | open>
audit: pending
---

## Question

<the question, verbatim>
<Asked X, answering X′ because … — only when narrowed>
Sub-questions: Q1 …; Q2 …

## Summary

<The answer. Recommendation first when it is a decision. Every factual sentence cites the
claims it rests on: [C1], [C3].>

## Recommendations

| # | Recommendation | State | Decided by |
|---|---|---|---|
| R1 | <one thing the reader is told to do, in the Summary's words> | pending | |

## Findings

### Q1 — <sub-question> — <answered | answered with a gap | open>

- **C1** [quoted] <claim> — "<verbatim quote>" — [S1], <section, comment id or page>
- **C2** [snippet] <claim> — "<snippet text>" — [S2], search snippet
- **C3** [inference] <claim> — from [C1], [C2]
- **C4** [prior] <claim> — not fetched in this run
- **C5** [measured] <claim> — Own measurements, M1

## Disconfirming evidence

- [C1] — query: `<query>` — <what was found against it, as its own claim ID; or: nothing found against>

## Coverage

| Channel | Read | Gap |
|---|---|---|
| Users | [S2] | |
| Specialists | [S1] | |
| Data | | not searched: the question is about one tool's behaviour |
| Adversarial | | two searches, nothing relevant |

<declared overruns of the ceiling; tools that failed and what was used instead>

## Search log

<literature mode only: the output of `papers.py report` over the run's papers logs>

## Own measurements

### M1 — <what was tested>

Command: `<command>`
Output: <verbatim, trimmed>

## Open questions

- Q2 — <ceiling | no new information | blocked: what> — <what would settle it>

## Sources

- [S1] <title> — <URL; version for a paper> — <read in full | passage | abstract only | snippet only>
```

## Disposition skeleton

```markdown
## Disposition

| Recommendation | State | Where |
|---|---|---|
| <recommendation, in the Summary's words> | landed | <the carrier it went into, and why that one> |
| <recommendation> | deferred | <owner/repo#N, or `unfiled: <why>`> |
| <recommendation> | dropped | <the reason> |
```

## Coverage channels

| Channel | What it tells you | Where to look |
|---|---|---|
| Users | how it goes in real use, what people trip over | Hacker News threads, GitHub Discussions and issue threads, Stack Overflow, dev blogs |
| Specialists | what people who build or maintain it say | official docs first when the topic is a library, framework or CLI; practitioner and lab engineering blogs; maintainer RFC threads; conference talks |
| Data | numbers with a method behind them | arXiv and conference papers, benchmarks that state their methodology |
| Adversarial | how it fails | post-mortems, issue threads, "considered harmful" pieces, "why we moved off" write-ups |
