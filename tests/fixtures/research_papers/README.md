# Paper-index fixtures for tests/test_research_papers.py

Every file here was built by hand. None was recorded from a live API call: the cloud session
that wrote them (2026-12-21) could not reach either API (agent proxy,
`connect_rejected 403` for api.semanticscholar.org and export.arxiv.org). The values (ids,
titles, counts) are made up for the tests.

| File | Stands for | Shape taken from |
|---|---|---|
| `s2_search.json` | S2 `GET /graph/v1/paper/search` | not read: api.semanticscholar.org refused. The `data` list is in the S2 API tutorial (www.semanticscholar.org/product/api/tutorial, read 2026-12-21 through WebFetch, a model's answer about a stored copy of 2026-12-18); the record fields are the ones papers.py requests. `s2beta` is a record whose only DOI is arXiv's DataCite DOI (`10.48550/arXiv.<id>`) |
| `s2_paper.json` | S2 `GET /graph/v1/paper/{id}` (a seed's record) | not read: api.semanticscholar.org refused |
| `s2_references.json` | S2 `GET /graph/v1/paper/{id}/references` | not read: api.semanticscholar.org refused. The `citedPaper` / `isInfluential` layout and the unresolved entry (`paperId: null`) are the author's prior knowledge, unchecked |
| `s2_citations.json` | S2 `GET /graph/v1/paper/{id}/citations` | as above, with `citingPaper` |
| `s2_429.json` | the body of an S2 HTTP 429 | not read: api.semanticscholar.org refused. The tutorial (as above) says a 429 means "You've hit the rate limit, slow down your requests"; papers.py reads only the status, never this body |
| `arxiv_feed.xml` | arXiv `GET /api/query` Atom feed | arXiv API user manual (info.arxiv.org/help/api/user-manual.html, read 2026-12-21 through WebFetch, a model's answer about a stored copy of 2026-12-20; curl to info.arxiv.org refused): `<entry>` with `<id>` (the abs page URL), `<title>`, `<summary>` (the abstract), `<published>`, `<arxiv:doi>` only when the authors gave one. The `arxiv` namespace URI is the author's prior knowledge, unchecked. Entry `2101.00002v2` has no DOI and is the same paper as `s2beta` |

To re-record these from the live APIs:
run `papers.py search`, `seed`, `refs` and `cites` on a machine that reaches both, with and
without `SEMANTIC_SCHOLAR_API_KEY`, save the responses here with their ids made up again, and
replace each "not read" above with the page and date the shape was checked against.
