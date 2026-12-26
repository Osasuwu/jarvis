# Literature mode: paper indexes, citation traversal, screening

Pull-only, like LEDGER.md. Read by the main thread when a run is in literature mode, and by
every gatherer of such a run: its prompt names this file beside LEDGER.md. SKILL.md
§ Literature mode says when the mode applies; this file has the procedure, the stopping rule
and the formats. Endpoints, limits and failure modes of the two APIs: TOOLING.md § Paper
indexes.

Nothing here changes the claim rules. A paper is a source like any other: its claims go into
the ledger with their quotes, the disconfirming search runs on the claims the Summary rests
on, and the auditor checks every cited paper.

## When it applies

A question about prior work on a topic: a related-work section, "what has been published on
X", "who else does Y", positioning a contribution against the literature. Also any run where
the user asks for it. A question that only needs one known paper read is not literature mode:
read that paper.

One sub-question per topic, not per paper. Ten seed papers on one topic are one sub-question,
one ledger and one papers log.

## The tool

`papers.py` in this directory, stdlib Python, one log per sub-question:

```bash
python "<this skill's directory>/papers.py" search "<query>" --log "<scratch>/papers-Q<n>.jsonl"
python "<this skill's directory>/papers.py" seed <id> --log "<scratch>/papers-Q<n>.jsonl"
python "<this skill's directory>/papers.py" refs <id> --log "<scratch>/papers-Q<n>.jsonl"
python "<this skill's directory>/papers.py" cites <id> --log "<scratch>/papers-Q<n>.jsonl"
python "<this skill's directory>/papers.py" report "<scratch>/papers-Q1.jsonl" "<scratch>/papers-Q2.jsonl"
```

`<id>` is a Semantic Scholar paperId, `DOI:<doi>` or `ARXIV:<arxiv id>`. `search` asks
Semantic Scholar and falls back to arXiv when Semantic Scholar answers 429 after its retries,
a 5xx or no connection; the fallback and its reason are logged. `refs` follows a seed's
references (backward), `cites` the papers citing it (forward). Each paper printed carries
`[new]` or `[seen]`, its title, year, ids, abstract (`abstract: none` when the index has
none) and the `cite:` URL. Exit 2 is a refusal (see § Seeds), a usage error or a damaged
log; exit 1 an API that failed; the reason is on stderr.

The arXiv fallback searches the query's words and quoted phrases (`all:<word>`,
`all:"<phrase>"`, joined by AND): colons, parentheses and stray quotes are taken out and
AND, OR and ANDNOT dropped, so a query cannot carry arXiv field prefixes or operators.

A run killed mid-write can leave the log's last line cut off: the next run skips it with a
warning on stderr and drops it at its first write. A broken line before the last stops every
command on that log (exit 2) until it is fixed by hand.

The log is the record of what ran: one JSON line per API call (time, index, endpoint, query
or paper id, status, result count, attempt, limit, fallback reason), one per paper printed,
one per hop and the cap line. It holds no request headers, so no API key.

The main thread gives each gatherer the papers log path beside its ledger path, the ID block
and the cap. The gatherer writes **one pointer line** into its ledger, `Papers log: <path>`,
not a line per query: the queries and hops are in the log, and the report gets them from
`report`.

## Seeds

A seed is a paper the user names, or one kept at stage-1 screening from a search result. A
paper first seen in a hop result is never a seed: `seed` refuses it (exit 2), and `refs` and
`cites` refuse any id that is not a registered seed. That is what keeps the traversal at one
hop. Each seed gets one `refs` and one `cites`: a second on the same seed and direction is
refused (exit 2), under any of the seed's ids, since it would draw a larger per-hop limit.

Register every seed before the first hop, in the order you will traverse them, the most
central first. The per-hop limit splits the remaining cap among the seeds registered so far,
so a seed added after a hop could find its share spent: once a hop is in the log, `seed`
refuses (exit 2).

## The screening rubric

Before the first screening, write the rubric into the ledger as a note: three to six yes/no
questions, each an inclusion question ("does it measure answers with citations?") or an
exclusion question ("is it only a proposal with no experiment?"). Written after
screening starts, a rubric bends to the papers already seen.

- **Stage 1 — title and abstract.** Every `[new]` paper from a search or a hop is judged
  against the rubric on what papers.py printed. Kept or dropped, with the rubric question
  that decided it, in one note line. A paper with `abstract: none` is judged on the title,
  and when the title cannot decide it, its abs page or landing page is read (that read counts
  as stage 2).
- **Stage 2 — the body.** Each paper kept at stage 1 that the answer may rest on is read
  (arXiv `/html/<id>v<n>` or the publisher's page; TOOLING.md), and its claims go into the
  ledger.

A claim may rest on an abstract alone (see § Locators); "abstract only" then goes on its
Sources line.

## Stopping rule

For a traversal sub-question this replaces SKILL.md's "four searches and three full page
reads". The ledger cap (20,000 characters) still bounds it, and the disconfirming search is
still owed.

- **One hop.** Each seed gets one backward hop (`refs`) and one forward hop (`cites`).
  Nothing found in a hop is hopped from.
- **Fetched whole, then cut.** A hop fetches at the endpoint's page maximum and pages on up
  to a fetch ceiling of 1000 results (a hit ceiling is logged). Results are sorted locally,
  influential citations first, then by citation count, and only then cut to the per-hop
  limit: the sub-question's remaining cap split across its remaining seed-directions. Every
  cut is logged.
- **Cap: 30 hop candidates per sub-question.** New papers from hops are counted; search
  results and seeds are not. At 30, papers.py makes no further hop, logs a cap line and says
  so on stderr.
- **Early stop.** Seeds are taken in order. After a seed whose two hops add no paper that
  passes stage 1, stop the traversal: the next seeds are further from the topic.
- Searches in this mode follow the general rule: stop after two in a row bring nothing new.

What the cap or the early stop left out is a stated gap under Coverage.

## Dedup

Two records are the same paper when any key matches: the DOI lowercased (arXiv's DataCite
DOI `10.48550/arXiv.<id>` counts as that arXiv id), the arXiv id without its version, or the
Semantic Scholar paperId. papers.py prints a paper already in the log as `[seen]`; screen it
once.

## Locators and labels

- The ledger's URL for a paper is the `cite:` URL papers.py printed: the Semantic Scholar API
  record for an S2 paper, `https://arxiv.org/abs/<id>v<n>` for an arXiv one. For a body quote,
  the URL of the version read.
- The locator says which text the quote is from: `abstract`, or `body, <section>`.
- A claim quoting an abstract is `quoted` only when that abstract was read in this run, from
  the API response or the abs page. A claim about a paper's results that its abstract does not
  state needs a body quote.
- Semantic Scholar's `tldr` field is a model-written summary. papers.py never requests it; a
  claim resting on a tldr seen anywhere else is `snippet` at most.

## When both APIs are blocked

If Semantic Scholar and arXiv both refuse (a proxy, an outage), search with `WebSearch` and
read `https://arxiv.org/abs/<id>v<n>` pages directly. There is no log then: note the queries
in the ledger as plain lines, and say under Coverage that the paper indexes were not reached
and the traversal was not run.

## Search log

The report's `## Search log` section is what `report` prints over the run's papers logs, one
group per sub-question, in log order. The group name is bold, not a `### Q<n>`
heading, which check_artifact.py would read as a Findings sub-question:

```
**Q1** — papers-Q1.jsonl

- query · s2 · "<query>" · <time> · status <HTTP status> · <n> results · attempt <k>
- query · arxiv · "<query>" · <time> · status 200 · <n> results · attempt 1 · fallback: <why>
- hop · <seed id> · <references | citations> · limit <per-hop limit> · returned <r> · unresolved <u> · cut <c> · new <n> · seen <s>
- failed call · s2 · <seed <id> | references of <id> | citations of <id>> · <time> · status <HTTP status> · attempt <k> · reason: <why>
- cap · 30 new hop candidates reached · <time>
```

A failed attempt has its own query line (`status 429 · no results`). A seed's or a hop's
call that failed has a `failed call` line per attempt; one that answered shows only in its
hop line. A 200 whose body did not parse ends with `· bad body: <why>`. A hop that hit the
fetch ceiling ends with `· fetch ceiling 1000 hit`. `unresolved` counts the returned entries the index
has no paper for: they were dropped. `returned 0 (no data)` is an answer without a list, as when a
publisher withholds it: the paper may have references all the same.
