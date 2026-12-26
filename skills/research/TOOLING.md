# /research — tooling notes

Pull-only. `SKILL.md` names the capabilities a research run needs; this file records what the
tools a run actually uses do — limits and traps that were measured, each with its date. Read it
when you are about to use a connector tool, when a tool call fails, or when the tool list in
your session does not match what you expected. § Paper indexes also holds a rule: the `tldr`
cap.

Everything here goes stale. When a tool named below is not in your session's tool list, it is
gone or renamed: use the built-in floor and go on, do not guess a replacement name. When you
measure something that contradicts this file, fix the file in the same PR as the report.

## The floor: built-in `WebSearch` and `WebFetch`

This is the default and the only supported path (since 2026-10-07; see "Retired: the Firecrawl
connector" below). No connector is needed to finish a run.

- **`WebFetch` answers through a model.** It returns what a small model says about the page
  under your `prompt`, not the page. A sentence it returns is not a verbatim quote until it has
  been found in the page's own text. For a page's own words, and to look for a quote in them, run
  `python "<this directory>/page_text.py" "<url>" [--find "<quote>"]`. It reads web pages, PDFs,
  Word files, GitHub files and threads, and files on disk, and looks for a quote the way the
  audit's check does. Exit 3 names why a source gave no text. Write no script and no `curl | sed`
  for this: 12 sessions each wrote their own.
- **`WebFetch` cannot read PDFs** (runs of 2026-07-28 and 2026-07-30: three failures). For
  arXiv use `https://arxiv.org/abs/<id>` for the abstract and `https://arxiv.org/html/<id>v<n>`
  for the body, or give `page_text.py` the PDF's address.
- Give `WebFetch` a narrow `prompt` — the question you need answered from that page, not
  "summarise".
- **Oversized tool results land in a file**, `…/tool-results/*.txt`, not in context. Slice it:
  `python -c 'print(open(P, encoding="utf-8").read()[A:B])'`, or give the file to a
  subagent. Reading the whole file back defeats the cap.

## Plain HTTP sources that need no tool

- **Hacker News** — the Algolia API returns the whole comment tree as JSON, no auth:
  ```bash
  curl -s "https://hn.algolia.com/api/v1/search?query=<q>&tags=story&hitsPerPage=5"
  curl -s "https://hn.algolia.com/api/v1/items/<objectID>"
  ```
- **GitHub issues and PRs** — `gh issue view <N> --repo <owner/repo> --comments` returns the
  full thread; search indexes return excerpts.
- **arXiv** — cite and read a specific version (`v1`, `v2`). Versions differ: in the
  2026-09-30 test an audit rated four quotes from one paper as supported although no single
  version contained all four.

## Paper indexes

Used by literature mode (LITERATURE.md) through `papers.py` in this directory.

**A paper-index API is plain HTTP, not an answer tool, and needs no connector**: Semantic Scholar's
(api.semanticscholar.org) and arXiv's (export.arxiv.org) return records the run reads itself.
Semantic Scholar's `tldr` is model-written: a claim resting on it is `snippet` at most.

**Endpoints and fields.**

- Semantic Scholar Graph API, base `https://api.semanticscholar.org/graph/v1`:
  `GET /paper/search` (`query`, `fields`, `limit`), `GET /paper/{id}` (a seed's record),
  `GET /paper/{id}/references` and `GET /paper/{id}/citations` (`fields`, `limit`, `offset`;
  each item holds `citedPaper` or `citingPaper` and `isInfluential`). `{id}` is a paperId,
  `DOI:<doi>` or `ARXIV:<id>`. Fields requested: `title,year,externalIds,abstract,citationCount`,
  plus `isInfluential` on a hop. `tldr` is never requested: it is a model-written summary.
- arXiv API: `https://export.arxiv.org/api/query` (`search_query`, `start`, `max_results`),
  answering an Atom XML feed whose `<entry>` holds `<id>` (the abs page URL with its version),
  `<title>`, `<summary>` (the abstract), `<published>` and `<arxiv:doi>` when the authors gave
  one. Search only: arXiv has no citation graph.

**Auth.** None needed. When `SEMANTIC_SCHOLAR_API_KEY` is set, `papers.py` sends it as the
`x-api-key` header and writes it nowhere else (not the log, not stdout or stderr). Where the
user's rules file (CLAUDE.md § Secrets) gives a command that runs a program with its secrets as
env vars, run `papers.py` through it, naming the project that holds the key, so the key never
appears in a command line. A gatherer does not load that rules file: its prompt gives the command.

**Rate limits — from the docs, read 2026-12-21, unmeasured.** Each was read through
`WebFetch` (a model's answer about a stored copy of the page; `curl` to every host below was
refused by the proxy of the cloud session that read them), so the wording is not confirmed
against the page text.

- Semantic Scholar, https://www.semanticscholar.org/product/api (stored copy of 2026-12-20):
  unauthenticated requests are "rate-limited to 1000 requests per second shared among all
  unauthenticated users" and "may also be further throttled during periods of heavy use";
  "The introductory rate limit for an API key is 1 RPS on all endpoints." Unmeasured.
- Semantic Scholar, https://www.semanticscholar.org/product/api/tutorial (stored copy of
  2026-12-18): a 429 means "You've hit the rate limit, slow down your requests". It states no
  per-endpoint maximum. Unmeasured.
- Semantic Scholar Graph API reference, https://api.semanticscholar.org/api-docs/graph:
  not read: api.semanticscholar.org refused (`curl`); `WebFetch` returned only the page's
  navigation, the reference itself is built by scripts. So the per-call maximum of each
  endpoint is not quoted here, and `papers.py`'s `PAGE_MAX` (1000 for references and
  citations) is unverified.
- arXiv, https://info.arxiv.org/help/api/user-manual.html (stored copy of 2026-12-20): for
  repeated calls "incorporate a 3 second delay in your code"; `max_results` is "limited to
  30000 in slices of at most 2000 at a time". Unmeasured.

**Failure modes.**

- **HTTP 429** from Semantic Scholar: `papers.py` retries up to 3 attempts, waiting 5 s × the
  attempt number (a judgement, not a measured threshold), logging each attempt. A search that
  still fails, or gets a 5xx or no connection, runs the same query on arXiv and logs the
  fallback with its reason. A hop has no fallback: it exits 1.
- **An empty abstract**: some records have `abstract: null`; `papers.py` prints
  `abstract: none`, and stage-1 screening judges the title or reads the abs page.
- **Missing reference lists**: a hop can return few or no references for a paper whose list
  the index does not hold, and some references come back unresolved (no paperId); those are
  dropped and counted as `unresolved` on the hop line. How often: unmeasured.
- **Atom XML**: the arXiv answer is XML, not JSON; `papers.py` parses it with `xml.etree`.
- **An arXiv error feed**: a bad query answers 200 with an entry whose `<id>` is under
  `http://arxiv.org/api/errors#` and whose title is `Error`. `papers.py` emits only entries
  whose `<id>` is an `arxiv.org/abs/` URL; a feed holding only error entries is a failed call
  with `body_error`.
- **A Semantic Scholar list response with no `data`** (key missing or `null`): zero results,
  not an error; a hop's line then says `returned 0 (no data)`.
- **A connection dropped mid-body** (`http.client.IncompleteRead` and the other
  `HTTPException`s): a network error, like a refused connection.
- **3-second arXiv spacing**: `papers.py` reads when the last arXiv call in the same papers
  log was sent and waits until 3 seconds after it, within one run and across runs, never
  longer than 3 seconds (a clock set back since). Runs on different logs do not see each
  other's calls; run them one after another.
- **A 200 with a body that does not parse** (not JSON, or not an Atom feed, as a proxy's or
  an error page's HTML would be): a failed call. Its log record carries `body_error`; a
  Semantic Scholar search then falls back to arXiv, and an arXiv search or a hop exits 1.
- **A cloud session's proxy may refuse both APIs**: `connect_rejected 403` for
  api.semanticscholar.org, export.arxiv.org and api.openalex.org (probed 2026-12-18), and for
  api.semanticscholar.org, www.semanticscholar.org, export.arxiv.org and info.arxiv.org with
  `curl` on 2026-12-21. There literature mode falls back to `WebSearch` and arXiv abs pages
  (LITERATURE.md § When both APIs are blocked).

## Reddit cannot be read

Measured 2026-09-30 (through the Firecrawl connector, since retired): the page fetch refuses
reddit.com ("we do not support this site"), the `.json` endpoints return 403, and
`robots.txt` is `Disallow: /` for every agent. No route reads a thread. A search hit is a
snippet with nothing around it, which is why the skill does not treat Reddit as a source.

## Retired: the Firecrawl connector

This skill was built on the Firecrawl claude.ai Connector and stopped using it on 2026-10-07.
Do not restore it for a run, neither the connector nor the older `npx firecrawl-mcp` registration
with an API key in `.mcp.json`.

- A `firecrawl_*` tool still listed in a session may be a stale snapshot of a connection that is
  gone. Do not call it; use the floor above and say so under Coverage.
- Do not add a `firecrawl_*` tool name to `SKILL.md`; `TestSkillNamesNoConnectorTools` in
  `tests/test_research_skill_structure.py` keeps connector identifiers out of it.
- The Firecrawl-vs-floor comparison (jarvis#1938) was never run. "Firecrawl is better" stayed
  an assumption; the floor is not known to be worse.
- What was measured while it ran (2026-07 → 2026-09): the tool surface changed three times, HTTP
  429 and 500 failures, `scrapeOptions` on a search returning 233 283 characters for 3 results,
  `directQuote` returning verbatim text in one n=1 check, reddit refusals. The brief of the
  redesign that followed: Osasuwu/jarvis `docs/research/research-skill-redesign-2026-09-30.md`.

## Answer-returning research tools

`SKILL.md` bans the whole class: a tool that takes a question and returns an answer without
handing you the page text it read. The one such tool measured was the Firecrawl connector's
`firecrawl_agent`, out of use since 2026-09-30.

- **Why (measured 2026-07-30):** its execution sandbox had no network egress —
  `Network name resolution error` on both `news.ycombinator.com` and `anthropic.com`, 2 of 2
  jobs, `creditsUsed: 0` — while a direct page fetch of the same HN URL had succeeded moments
  earlier. When it could not fetch, it answered from the model's prior knowledge without
  saying so: job 1 returned a complete, schema-conforming report with every requested
  `source_url` field omitted, and admitted the failure only when the prompt ordered it to
  report fetch errors.
- **If a tool of this class is ever connected**, run a seeded-URL probe first and compare the
  returned sentences with the page fetched by `curl`: ask it for two verbatim sentences and
  the exact URL of a known-good page, and to say so if it cannot fetch instead of answering
  from prior knowledge. Even if the probe passes, its output enters a report only as claims
  with a per-item source URL that the run then opens itself.

The bundled deep-research workflow is a separate manual tool, not part of this skill: measured
once (2026-09-30, n=1) at ~7.09 M tokens against ~119 k for this skill, for 96.4% against
93.4% supported claims.
