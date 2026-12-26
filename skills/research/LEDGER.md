# Gathering: ledgers, stopping, the cap and the claims index

Read by the main thread before gathering, and by every gathering subagent — its prompt
points here. SKILL.md states the rules, except the claim labels (§ Labels, a rule held
here); this file has the format, the labels and the reasons.

## The ledger

One scratch file per sub-question (session scratchpad or OS temp directory, never the repo).
One line per claim, starting at the ID:

```
C204 | quoted | <claim> | "<verbatim quote>" | <URL, with version for a paper> | <section, comment id or page>
C205 | snippet | <claim> | "<snippet text>" | <URL> | search snippet
C206 | inference | <claim> | from [C201], [C204]
C207 | prior | <claim> | not fetched in this run
C208 | measured | <claim> | Own measurements, M1
```

- **ID block per sub-question**: Q<n> numbers its claims C<n>01, C<n>02, … (Q2 → C201). IDs
  never collide across ledgers, and the report keeps them as they are.
- **The label is the claim's verdict at gathering time** (§ Labels). The auditor
  gives the second verdict later, on the draft.
- No `|` inside the claim text: the claim is the third field, and a pipe there cuts it. A
  quote may hold one.
- Headings and notes ("searched X, nothing new") may sit between lines. A line that starts
  with a claim ID must be a claim line — the index builder reports any it cannot read.
- **A paper** (literature mode, LITERATURE.md): the URL field is the `cite:` URL `papers.py`
  printed, with the version for an arXiv URL (`https://arxiv.org/abs/<id>v<n>`); the locator
  is `abstract` or `body, <section>`, so an abstract quote and a body quote stay apart. The
  ledger holds one pointer line, `Papers log: <path>`, naming the sub-question's papers log;
  the queries and hops are in that log, not in ledger lines.

A subagent writes its ledger to the path its prompt names and returns only: the path, the
entry count, the sub-question's proposed status, and its gaps. Not the entries — returning
them puts the whole ledger into the main thread, which is what the index exists to avoid.

## Labels

| Label | Meaning |
|---|---|
| `quoted` | the quote was copied from the page's own text in this run (`page_text.py` beside this file prints it, PDFs included); a paper's abstract counts as its own text only when read in this run, from the API response or the abs page |
| `snippet` | it comes from a search snippet or a model-written summary; the page was not read |
| `inference` | it follows from other claims, named as `from [C1], [C2]` |
| `prior` | you know it but did not fetch it in this run |
| `measured` | you ran a command; command and output are under Own measurements |

## When to stop

- Two consecutive searches that bring nothing new: stop. What is still missing is a stated gap.
- Ceiling: four searches and three full page reads per sub-question. These numbers are a
  judgement, not a measurement — earlier runs often exceeded the old budget without
  saying so. You may exceed them; say so under Coverage, with the reason.
- The ceiling is reached while each search still brings new information: continue once, up to
  the same ceiling again. In an interactive run ask first — "continue now or leave it open?" —
  with continuing as the default; in an unattended run take the default. What cannot be found
  now will rarely be found later, so "later" needs a reason.
- The ledger reaches the cap (next section): stop, whatever the ceiling says.
- Literature mode: a citation-traversal sub-question stops by LITERATURE.md § Stopping rule
  instead of the ceiling above; the cap still holds.
- A source is blocked from outside — paywall, login, a site that refuses fetching: the
  sub-question stays open as `blocked: <what>`. This is the only case where "later" is the
  right answer by itself.

## The cap: 20,000 characters per ledger

Measure with `wc -m <ledger>`. At the cap the sub-question stops gathering, as at the search
ceiling; what is still missing is a stated gap (`ledger cap`). A ledger over the cap is an
overrun: `claims_index.py` warns, and Coverage declares it.

How 20,000 was chosen (one run, so a judgement, not a measurement):

- The run behind jarvis#1958 read five ledgers of 39–57K characters whole in the main thread
  — 195–285K in all. The session compacted many times, and the harness reported that
  autocompact was thrashing.
- Its report kept 376 claims after the audit, 68–119 per sub-question, with nine topics
  folded into four sub-questions. That is at most ~520–760 characters per ledger entry (the
  pre-audit count was not recorded; more entries would mean fewer characters each).
- 20,000 is about half the smallest ledger of that run: ~26–38 entries, roughly ten per full
  page read under the ceiling of three. A sub-question that needs more is two sub-questions.
- That run's report is 203 KB; a `/grill` session that read a 202 KB research doc whole
  compacted repeatedly after it. Four ledgers at the cap make a report of at most ~150 claims.

## Splitting a run: more than 4 sub-questions

A question with more than four sub-questions becomes several runs of at most four, each with
its own report and audit, each in a fresh session. Why four: four ledgers at the cap are at
most 80K characters, under half of the 195–285K that thrashed. Four was already this
skill's limit; the failing run kept to it by folding nine topics into four sub-questions.
The cap is what stops that folding — without it any N can be met by packing.

This run takes the four sub-questions the answer rests on most. The rest go under
`## Open questions` and in the final message as the next runs, with their sub-questions
written out. On an issue, the comment names them too.

## The claims index

```bash
python "<this skill's directory>/claims_index.py" <ledger> [<ledger> ...] > "<scratch>/claims-index.txt"
```

One line per claim, in ledger order: `<id> | <label> | <source> | <claim>` — the source is
the URL, or for a claim without one the last field (`from [C201], [C204]`, `Own measurements,
M1`). No quotes: they are what makes a ledger large.

- **Exit 0** — every claim line was read. Warnings (`over-cap`) are on stderr.
- **Exit 1** — stderr lists `unreadable-claim` (a line starting with a claim ID that is not
  in ledger format, has an unknown label, or is a `quoted`/`snippet` claim with no URL) or
  `duplicate-id`. The index is incomplete. Fix the ledger line, rebuild.
- **Exit 2** — a ledger could not be read. No index.

The main thread reads the index, never a whole ledger. For each claim the draft cites, it
pulls that one line for its quote and locator: `grep -h "C204 |" <ledgers>`.
