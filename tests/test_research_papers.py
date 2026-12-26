"""Tests for skills/research/papers.py, the /research literature-mode helper.

No test opens a network connection: `urlopen`, the clock and `sleep` are passed in. The API
responses are the hand-built files in tests/fixtures/research_papers/ (README there says what
they were built from).
"""

from __future__ import annotations

import http.client
import importlib.util
import io
import json
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PAPERS_PATH = REPO_ROOT / "skills" / "research" / "papers.py"
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "research_papers"

S2 = "https://api.semanticscholar.org/graph/v1/"
ARXIV = "https://export.arxiv.org/api/query"  # https, never http
KEY = "sekret-key-value-384"


def _load():
    spec = importlib.util.spec_from_file_location("research_papers", PAPERS_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def papers():
    return _load()


def fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


class FakeClock:
    def __init__(self):
        self.t = 1000.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


class FakeResponse:
    def __init__(self, status: int, body: bytes):
        self.status = status
        self._body = body
        self.headers = {"Content-Type": "application/json"}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self) -> bytes:
        if self._body is None:  # the connection dropped mid-body
            raise http.client.IncompleteRead(b'{"data": [', 4096)
        return self._body


class FakeNet:
    """A scripted network: each call takes the next (URL prefix, status, body) step."""

    def __init__(self, *script, clock: FakeClock | None = None):
        self.script = list(script)
        self.clock = clock
        self.requests: list[dict] = []

    def __call__(self, request, timeout=None):
        url = request.full_url
        headers = {name.lower(): value for name, value in request.header_items()}
        self.requests.append(
            {"url": url, "headers": headers, "at": self.clock.now() if self.clock else None}
        )
        assert self.script, f"unexpected request: {url}"
        prefix, status, body = self.script.pop(0)
        assert url.startswith(prefix), f"{url} does not start with {prefix}"
        if status == "network":
            raise urllib.error.URLError("connection refused")
        if status == "incomplete":
            return FakeResponse(200, None)
        if status != 200:
            raise urllib.error.HTTPError(url, status, "error", {}, io.BytesIO(body))
        return FakeResponse(status, body)


def run(papers, net, *argv, env=None, clock=None):
    clock = clock or FakeClock()
    out, err = io.StringIO(), io.StringIO()
    code = papers.main(
        list(argv),
        urlopen=net,
        env=env or {},
        clock=clock.now,
        sleep=clock.sleep,
        now=lambda: "2026-12-21T00:00:00+00:00",
        stdout=out,
        stderr=err,
    )
    return code, out.getvalue(), err.getvalue()


def records(log: Path, kind: str | None = None) -> list[dict]:
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    found = [json.loads(line) for line in lines if line.strip()]
    return [r for r in found if kind is None or r.get("kind") == kind]


def query_of(url: str) -> dict[str, str]:
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))


# --- search: the query log, the key, the fields, the fallback ---------------------------


def test_every_api_call_is_one_log_record_with_query_endpoint_status_and_count(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json")))
    code, _, _ = run(papers, net, "search", "query expansion", "--log", str(log))
    assert code == 0
    calls = records(log, "call")
    assert [
        (c["index"], c["endpoint"], c["query"], c["status"], c["count"], c["attempt"])
        for c in calls
    ] == [("s2", "/graph/v1/paper/search", "query expansion", 200, 2, 1)]
    assert calls[0]["time"] == "2026-12-21T00:00:00+00:00"


def test_api_key_goes_into_the_request_header_and_nowhere_else(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json")))
    code, out, err = run(
        papers,
        net,
        "search",
        "query expansion",
        "--log",
        str(log),
        env={"SEMANTIC_SCHOLAR_API_KEY": KEY},
    )
    assert code == 0
    assert net.requests[0]["headers"]["x-api-key"] == KEY
    assert KEY not in log.read_text(encoding="utf-8")
    assert KEY not in out
    assert KEY not in err

    unkeyed = FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json")))
    run(papers, unkeyed, "search", "query expansion", "--log", str(tmp_path / "other.jsonl"))
    assert "x-api-key" not in unkeyed.requests[0]["headers"]


def test_search_asks_for_the_abstract_and_never_for_the_model_written_tldr(papers, tmp_path):
    net = FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json")))
    run(papers, net, "search", "query expansion", "--log", str(tmp_path / "papers-Q1.jsonl"))
    fields = query_of(net.requests[0]["url"])["fields"].split(",")
    assert "abstract" in fields
    assert "tldr" not in fields


@pytest.mark.parametrize(
    ("failures", "reason"),
    [
        ([429, 429, 429], "s2 429 after 3 attempts"),
        ([503], "s2 503"),
        (["network"], "s2 network error"),
        (["incomplete"], "s2 network error"),
    ],
    ids=["429 three times", "5xx", "network error", "body cut off (IncompleteRead)"],
)
def test_failed_search_falls_back_to_arxiv_and_logs_why(papers, tmp_path, failures, reason):
    log = tmp_path / "papers-Q1.jsonl"
    clock = FakeClock()
    net = FakeNet(
        *[(S2 + "paper/search?", status, fixture("s2_429.json")) for status in failures],
        (ARXIV + "?", 200, fixture("arxiv_feed.xml")),
        clock=clock,
    )
    code, out, _ = run(papers, net, "search", "query expansion", "--log", str(log), clock=clock)
    assert code == 0
    calls = records(log, "call")
    assert [(c["index"], c["status"], c["attempt"]) for c in calls] == [
        ("s2", status if isinstance(status, int) else None, n)
        for n, status in enumerate(failures, 1)
    ] + [("arxiv", 200, 1)]
    assert calls[-1]["fallback"].startswith(reason)
    assert calls[-1]["count"] == 2
    assert "Gamma: synonym lists by a crowd" in out
    # A 429 waits before the next attempt; nothing else is retried.
    s2_times = [r["at"] for r in net.requests if r["url"].startswith(S2)]
    assert all(later > earlier for earlier, later in zip(s2_times, s2_times[1:], strict=False))
    assert len(s2_times) == len(failures)


def test_consecutive_arxiv_calls_are_three_seconds_apart(papers, tmp_path):
    clock = FakeClock()
    net = FakeNet(
        (ARXIV + "?", 200, fixture("arxiv_feed.xml")),
        (ARXIV + "?", 200, fixture("arxiv_feed.xml")),
        clock=clock,
    )
    client = papers.Client(
        urlopen=net,
        env={},
        clock=clock.now,
        sleep=clock.sleep,
        now=lambda: "2026-12-21T00:00:00+00:00",
    )
    log = papers.Log(tmp_path / "papers-Q1.jsonl")
    client.arxiv_search(log, "query", 5)
    clock.t += 1.0  # the caller did a second of other work in between
    client.arxiv_search(log, "crowd", 5)
    first, second = (r["at"] for r in net.requests)
    assert second - first >= 3.0
    assert second - first < 3.5


def test_arxiv_spacing_holds_across_separate_runs_on_one_log(papers, tmp_path):
    """Each CLI run is a new process; the last arXiv call's time is read from the log."""
    log = tmp_path / "papers-Q1.jsonl"
    clock = FakeClock()
    for query in ("query expansion", "synonym crowd"):
        net = FakeNet(
            (S2 + "paper/search?", 503, b""),
            (ARXIV + "?", 200, fixture("arxiv_feed.xml")),
            clock=clock,
        )
        assert run(papers, net, "search", query, "--log", str(log), clock=clock)[0] == 0
        if query == "query expansion":
            first = net.requests[-1]["at"]
            clock.t += 1.0  # a second of the agent's work between the two runs
    second = net.requests[-1]["at"]
    assert 3.0 <= second - first < 3.5


@pytest.mark.parametrize(
    ("body", "reason"),
    [(b"<html>rate limited</html>", "not JSON"), (b"[1, 2]", "not a JSON object")],
    ids=["non-JSON", "JSON that is not an object"],
)
def test_s2_search_with_an_unparseable_200_body_is_a_failed_call_and_falls_back(
    papers, tmp_path, body, reason
):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet((S2 + "paper/search?", 200, body), (ARXIV + "?", 200, fixture("arxiv_feed.xml")))
    code, out, _ = run(papers, net, "search", "query expansion", "--log", str(log))
    assert code == 0
    s2_call, arxiv_call = records(log, "call")
    assert (s2_call["index"], s2_call["status"], s2_call["count"]) == ("s2", 200, None)
    assert reason in s2_call["body_error"]
    assert reason in arxiv_call["fallback"]
    assert "Gamma: synonym lists by a crowd" in out
    report = run(papers, FakeNet(), "report", str(log))[1]
    assert f"status 200 · no results · attempt 1 · bad body: s2 200 {reason}" in report


@pytest.mark.parametrize(
    ("body", "reason"),
    [(b"<feed><entry>", "not XML"), (b"<html><body>busy</body></html>", "not an Atom feed")],
    ids=["broken XML", "XML that is not Atom"],
)
def test_arxiv_with_an_unparseable_200_body_is_a_failed_call(papers, tmp_path, body, reason):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet((S2 + "paper/search?", 503, b""), (ARXIV + "?", 200, body))
    code, out, err = run(papers, net, "search", "query expansion", "--log", str(log))
    assert code == 1
    assert out == ""
    assert reason in err
    arxiv_call = records(log, "call")[-1]
    assert (arxiv_call["index"], arxiv_call["status"], arxiv_call["count"]) == ("arxiv", 200, None)
    assert reason in arxiv_call["body_error"]


# --- seeds and hops: only a seed is traversed --------------------------------------------


def _paper_record(paper_id: str, **ids) -> bytes:
    """An S2 paper record (the /paper/{id} response shape of s2_paper.json)."""
    return json.dumps(
        {
            "paperId": paper_id,
            "externalIds": ids,
            "title": f"Paper {paper_id}",
            "year": 2020,
            "abstract": f"Abstract of {paper_id}.",
            "citationCount": 1,
        }
    ).encode("utf-8")


def test_hop_is_refused_for_an_id_that_is_not_a_seed(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json")))
    run(papers, net, "search", "query expansion", "--log", str(log))
    for command in ("refs", "cites"):
        code, _, err = run(papers, net, command, "s2alpha", "--log", str(log))
        assert code == 2
        assert "s2alpha" in err
        assert "not a seed" in err
    assert len(net.requests) == 1  # the search; no hop was requested


@pytest.mark.parametrize(
    "hop_id",
    ["s2seed", "DOI:10.1000/SEED.9", "ARXIV:1901.00009v3"],
    ids=["bare paperId", "DOI form", "arXiv form with a version"],
)
def test_hop_is_accepted_for_a_seed_named_under_any_of_its_keys(papers, tmp_path, hop_id):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet(
        (S2 + "paper/DOI:10.1000/seed.9?", 200, fixture("s2_paper.json")),
        (S2 + "paper/s2seed/references?", 200, fixture("s2_references.json")),
    )
    assert run(papers, net, "seed", "DOI:10.1000/seed.9", "--log", str(log))[0] == 0
    code, out, _ = run(papers, net, "refs", hop_id, "--log", str(log))
    assert code == 0
    assert "[new] Ref four (2018)" in out
    assert not net.script


def test_cites_takes_the_citing_paper_of_each_citation(papers, tmp_path):
    """s2_citations.json: each item's paper is under `citingPaper`, the seed's citers."""
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet(
        (S2 + "paper/s2seed?", 200, fixture("s2_paper.json")),
        (S2 + "paper/s2seed/citations?", 200, fixture("s2_citations.json")),
    )
    assert run(papers, net, "seed", "s2seed", "--log", str(log))[0] == 0
    code, out, _ = run(papers, net, "cites", "ARXIV:1901.00009", "--log", str(log))
    assert code == 0
    assert [line for line in out.splitlines() if line.startswith("[")] == [
        "[new] Alpha: expanding short queries with a thesaurus (2020) — s2",
        "[new] Cite one (2023) — s2",
    ]
    (hop,) = records(log, "hop")
    assert (hop["direction"], hop["returned"], hop["unresolved"], hop["new"]) == (
        "citations",
        2,
        0,
        2,
    )


@pytest.mark.parametrize(
    ("command", "again_id"),
    [("refs", "s2seed"), ("cites", "s2seed"), ("refs", "DOI:10.1000/SEED.9")],
    ids=["refs twice", "cites twice", "refs again under another key form"],
)
def test_a_second_hop_on_one_seed_and_direction_is_refused(papers, tmp_path, command, again_id):
    """A repeat would get a larger per-hop limit (fewer directions left) and break the
    one-hop rule; it is refused before any call or log line."""
    log = tmp_path / "papers-Q1.jsonl"
    direction = {"refs": "references", "cites": "citations"}[command]
    body = fixture(f"s2_{direction}.json")
    _seed(papers, log)
    assert (
        run(
            papers,
            FakeNet((S2 + f"paper/s2seed/{direction}?", 200, body)),
            command,
            "s2seed",
            "--log",
            str(log),
        )[0]
        == 0
    )
    before = log.read_text(encoding="utf-8")
    net = FakeNet()
    code, out, err = run(papers, net, command, again_id, "--log", str(log))
    assert code == 2
    assert out == ""
    assert again_id in err
    assert "already" in err
    assert net.requests == []
    assert log.read_text(encoding="utf-8") == before


def test_seed_is_refused_for_a_paper_first_seen_in_a_hop(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet(
        (S2 + "paper/search?", 200, fixture("s2_search.json")),
        (S2 + "paper/s2alpha?", 200, _paper_record("s2alpha", DOI="10.1000/Alpha.1")),
        (S2 + "paper/s2alpha/references?", 200, fixture("s2_references.json")),
    )
    run(papers, net, "search", "query expansion", "--log", str(log))
    # A paper kept from a search may be a seed.
    assert run(papers, net, "seed", "s2alpha", "--log", str(log))[0] == 0
    assert run(papers, net, "refs", "s2alpha", "--log", str(log))[0] == 0
    code, _, err = run(papers, net, "seed", "DOI:10.1000/ref.1", "--log", str(log))
    assert code == 2
    assert "DOI:10.1000/ref.1" in err
    assert "first seen in a hop" in err
    assert not net.script
    assert len(records(log, "seed")) == 1


def test_seed_is_refused_when_only_its_fetched_record_ties_it_to_a_hop_paper(papers, tmp_path):
    """A hop cut off before its `hop` record left its papers in the log; a seed named by a DOI
    the hop paper's record did not hold is caught once its own record is fetched."""
    log_path = tmp_path / "papers-Q1.jsonl"
    papers.Log(log_path).register(
        {"paperId": "s2ref2", "title": "Ref two"}, "hop", "s2alpha references"
    )
    net = FakeNet(
        (S2 + "paper/DOI:10.1000/ref-two?", 200, _paper_record("s2ref2", DOI="10.1000/ref-two"))
    )
    code, _, err = run(papers, net, "seed", "DOI:10.1000/ref-two", "--log", str(log_path))
    assert code == 2
    assert "DOI:10.1000/ref-two is s2ref2, first seen in a hop" in err
    assert not net.script
    assert records(log_path, "seed") == []


def test_seed_is_refused_once_a_hop_is_logged(papers, tmp_path):
    """The per-hop limit splits the cap among the seeds registered so far; a seed added after
    a hop would find its share already spent."""
    log = tmp_path / "papers-Q1.jsonl"
    _seed(papers, log)
    assert (
        run(
            papers,
            FakeNet((S2 + "paper/s2seed/references?", 200, fixture("s2_references.json"))),
            "refs",
            "s2seed",
            "--log",
            str(log),
        )[0]
        == 0
    )
    before = log.read_text(encoding="utf-8")
    net = FakeNet()
    code, out, err = run(papers, net, "seed", "s2late", "--log", str(log))
    assert code == 2
    assert out == ""
    assert "refused: s2late" in err
    assert "register every seed before the first hop" in err
    assert net.requests == []
    assert log.read_text(encoding="utf-8") == before


def test_one_paper_from_two_indexes_is_new_once_then_seen(papers, tmp_path):
    """S2 knows Beta only by its arXiv DataCite DOI; the arXiv feed knows it only by a
    versioned id and no DOI."""
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet(
        (S2 + "paper/search?", 200, fixture("s2_search.json")),
        (S2 + "paper/search?", 503, b""),
        (ARXIV + "?", 200, fixture("arxiv_feed.xml")),
    )
    _, first, _ = run(papers, net, "search", "query expansion", "--log", str(log))
    _, second, _ = run(papers, net, "search", "passage ranking", "--log", str(log))
    assert "[new] Beta: ranking passages over a web crawl (2021) — s2" in first
    assert "[seen] Beta: ranking passages over a web crawl (2021) — arxiv" in second
    assert "[new] Gamma: synonym lists by a crowd (2021) — arxiv" in second


@pytest.mark.parametrize(
    ("paper", "keys"),
    [
        ({"doi": "10.1000/Alpha.1"}, {"doi:10.1000/alpha.1"}),
        ({"doi": "10.48550/arXiv.2101.00002"}, {"arxiv:2101.00002"}),
        ({"arxiv": "2101.00002v2"}, {"arxiv:2101.00002"}),
        ({"arxiv": "hep-th/9901001v1"}, {"arxiv:hep-th/9901001"}),
        ({"paperId": "abc", "doi": "10.1/X", "arxiv": "1"}, {"s2:abc", "doi:10.1/x", "arxiv:1"}),
    ],
    ids=[
        "DOI lowercased",
        "DataCite DOI is the arXiv id",
        "arXiv version stripped",
        "old-style arXiv id",
        "every key a record has",
    ],
)
def test_dedup_keys(papers, paper, keys):
    assert papers.paper_keys(paper) == keys


# --- the stopping rule: page maximum, per-hop limit, cut, cap -----------------------------


def _fill_hop_candidates(papers, log_path: Path, count: int) -> None:
    """`count` new hop candidates already in the log, as earlier hops would have left them."""
    log = papers.Log(log_path)
    for n in range(count):
        log.register(
            {"paperId": f"earlier{n}", "title": f"Earlier {n}"}, "hop", "s2other references"
        )


def _seed(papers, log: Path):
    net = FakeNet((S2 + "paper/s2seed?", 200, fixture("s2_paper.json")))
    assert run(papers, net, "seed", "s2seed", "--log", str(log))[0] == 0


def test_hop_sorts_by_influence_then_citations_before_the_per_hop_limit_and_logs_the_cut(
    papers, tmp_path
):
    log = tmp_path / "papers-Q1.jsonl"
    _fill_hop_candidates(papers, log, 26)  # 4 left under the cap, 2 directions to go: 2 each
    _seed(papers, log)
    net = FakeNet((S2 + "paper/s2seed/references?", 200, fixture("s2_references.json")))
    code, out, _ = run(papers, net, "refs", "s2seed", "--log", str(log))
    assert code == 0
    assert query_of(net.requests[0]["url"])["limit"] == "1000"  # PAGE_MAX, not the hop limit
    assert [line for line in out.splitlines() if line.startswith("[")] == [
        "[new] Ref two (2016) — s2",  # influential, 3 citations
        "[new] Ref three (2017) — s2",  # 40 citations
    ]
    (hop,) = records(log, "hop")
    assert (
        hop["direction"],
        hop["limit"],
        hop["returned"],
        hop["cut"],
        hop["new"],
        hop["seen"],
    ) == ("references", 2, 5, 2, 2, 0)


def test_hop_pages_through_next_and_stops_at_the_fetch_ceiling(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    _seed(papers, log)

    def page(first: int, count: int, nxt: int | None) -> bytes:
        body = {
            "offset": first,
            "data": [
                {
                    "isInfluential": False,
                    "citingPaper": {"paperId": f"c{n}", "title": f"C{n}", "citationCount": n},
                }
                for n in range(first, first + count)
            ],
        }
        if nxt is not None:
            body["next"] = nxt
        return json.dumps(body).encode("utf-8")

    net = FakeNet(
        (S2 + "paper/s2seed/citations?", 200, page(0, 600, 600)),
        (S2 + "paper/s2seed/citations?", 200, page(600, 400, 1000)),
    )
    code, _, err = run(papers, net, "cites", "s2seed", "--log", str(log))
    assert code == 0
    assert [query_of(r["url"])["offset"] for r in net.requests] == ["0", "600"]
    (hop,) = records(log, "hop")
    assert hop["returned"] == 1000
    assert hop["ceiling_hit"] is True
    assert "ceiling" in err


def test_search_results_do_not_count_toward_the_hop_cap(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    _fill_hop_candidates(papers, log, 28)
    net = FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json")))
    run(papers, net, "search", "query expansion", "--log", str(log))  # two new papers
    _seed(papers, log)
    net = FakeNet((S2 + "paper/s2seed/references?", 200, fixture("s2_references.json")))
    code, out, _ = run(papers, net, "refs", "s2seed", "--log", str(log))
    assert code == 0
    assert "[new] Ref two (2016) — s2" in out
    assert records(log, "hop")[0]["new"] == 1


def test_thirty_first_hop_candidate_is_not_emitted_and_the_cap_is_logged(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    _fill_hop_candidates(papers, log, 29)
    _seed(papers, log)
    net = FakeNet((S2 + "paper/s2seed/references?", 200, fixture("s2_references.json")))
    code, out, err = run(papers, net, "refs", "s2seed", "--log", str(log))
    assert code == 0
    assert [line for line in out.splitlines() if line.startswith("[")] == [
        "[new] Ref two (2016) — s2"
    ]
    assert len(records(log, "cap")) == 1
    assert "cap" in err

    code, out, err = run(papers, FakeNet(), "cites", "s2seed", "--log", str(log))
    assert code == 0
    assert out == ""
    assert "cap" in err
    new_hop = [r for r in records(log, "paper") if r["origin"] == "hop" and r["status"] == "new"]
    assert len(new_hop) == 30
    assert len(records(log, "cap")) == 1


# --- report: the ## Search log section ----------------------------------------------------


def test_report_prints_every_query_and_hop_line_grouped_by_sub_question(papers, tmp_path):
    q1 = tmp_path / "papers-Q1.jsonl"
    q2 = tmp_path / "papers-Q2.jsonl"
    run(
        papers,
        FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json"))),
        "search",
        "query expansion",
        "--log",
        str(q1),
    )
    _seed(papers, q1)
    run(
        papers,
        FakeNet((S2 + "paper/s2seed/references?", 200, fixture("s2_references.json"))),
        "refs",
        "s2seed",
        "--log",
        str(q1),
    )
    run(
        papers,
        FakeNet((S2 + "paper/search?", 503, b""), (ARXIV + "?", 200, fixture("arxiv_feed.xml"))),
        "search",
        "synonym crowd",
        "--log",
        str(q2),
    )
    _fill_hop_candidates(papers, q2, 30)
    _seed(papers, q2)
    run(papers, FakeNet(), "cites", "s2seed", "--log", str(q2))

    code, out, _ = run(papers, FakeNet(), "report", str(q1), str(q2))
    assert code == 0
    t = "2026-12-21T00:00:00+00:00"
    assert out == (
        "**Q1** — papers-Q1.jsonl\n"
        "\n"
        f'- query · s2 · "query expansion" · {t} · status 200 · 2 results · attempt 1\n'
        "- hop · s2seed · references · limit 15 · returned 5 · unresolved 1 · cut 0 · new 4 · seen 0\n"
        "\n"
        "**Q2** — papers-Q2.jsonl\n"
        "\n"
        f'- query · s2 · "synonym crowd" · {t} · status 503 · no results · attempt 1\n'
        f'- query · arxiv · "synonym crowd" · {t} · status 200 · 2 results · attempt 1'
        " · fallback: s2 503\n"
        f"- cap · 30 new hop candidates reached · {t}\n"
    )


def test_each_paper_carries_its_ids_abstract_and_the_url_to_cite(papers, tmp_path):
    """An abstract is quoted from the URL printed here (SKILL.md label table)."""
    log = tmp_path / "papers-Q1.jsonl"
    _, s2_out, _ = run(
        papers,
        FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json"))),
        "search",
        "query expansion",
        "--log",
        str(log),
    )
    _, arxiv_out, _ = run(
        papers,
        FakeNet((S2 + "paper/search?", 503, b""), (ARXIV + "?", 200, fixture("arxiv_feed.xml"))),
        "search",
        "synonym crowd",
        "--log",
        str(log),
    )
    assert s2_out.split("[new] Beta")[0] == (
        "[new] Alpha: expanding short queries with a thesaurus (2020) — s2\n"
        "  ids: S2 s2alpha · DOI 10.1000/Alpha.1 · arXiv 2001.00001\n"
        "  citations: 50\n"
        "  cite: https://api.semanticscholar.org/graph/v1/paper/s2alpha"
        "?fields=title,abstract,year,externalIds\n"
        "  abstract: We expand short queries with a thesaurus and report the recall per query.\n"
    )
    assert "  abstract: none\n" in s2_out.split("[new] Beta")[1]
    assert arxiv_out.split("[new] Gamma")[0] == (
        "[seen] Beta: ranking passages over a web crawl (2021) — arxiv\n"
        "  ids: arXiv 2101.00002v2\n"
        "  cite: https://arxiv.org/abs/2101.00002v2\n"
        "  abstract: We rank the passages of a page over a web crawl.\n"
    )


def test_search_log_pasted_into_a_report_passes_the_report_checker(papers, tmp_path):
    """The report's `## Search log` holds what `report` prints; check_artifact.py reads every
    `### Q<n>` line as a sub-question heading, so a group heading must not look like one."""
    checker_spec = importlib.util.spec_from_file_location(
        "research_check_artifact", REPO_ROOT / "skills" / "research" / "check_artifact.py"
    )
    checker = importlib.util.module_from_spec(checker_spec)
    checker_spec.loader.exec_module(checker)
    spec = importlib.util.spec_from_file_location(
        "research_structure", REPO_ROOT / "tests" / "test_research_skill_structure.py"
    )
    structure = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(structure)

    log = tmp_path / "papers-Q1.jsonl"
    run(
        papers,
        FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json"))),
        "search",
        "query expansion",
        "--log",
        str(log),
    )
    _, section, _ = run(papers, FakeNet(), "report", str(log))
    report = structure.VALID_REPORT.replace(
        "## Sources", "## Search log\n\n" + section + "\n## Sources"
    )
    assert "## Search log" in report
    assert checker.check_text(report, structure.FILENAME) == []


# --- response shapes: missing or null `data`, arXiv error feeds, the arXiv query ---------


@pytest.mark.parametrize(
    "body",
    [b'{"total": 0, "offset": 0}', b'{"total": 0, "offset": 0, "data": null}'],
    ids=["no data key", "data null"],
)
def test_search_with_no_data_list_logs_zero_results(papers, tmp_path, body):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet((S2 + "paper/search?", 200, body))
    code, out, _ = run(papers, net, "search", "query expansion", "--log", str(log))
    assert code == 0
    assert out == ""
    (call,) = records(log, "call")
    assert (call["status"], call["count"]) == (200, 0)


def test_hop_with_null_data_logs_zero_results_and_a_seed_call_counts_one(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    _seed(papers, log)
    net = FakeNet((S2 + "paper/s2seed/references?", 200, b'{"offset": 0, "data": null}'))
    code, out, err = run(papers, net, "refs", "s2seed", "--log", str(log))
    assert code == 0
    assert out == ""
    assert "returned 0 (no data), per-hop limit 15, unresolved 0, cut 0, new 0, seen 0\n" in err
    assert (
        "· returned 0 (no data) · unresolved 0 · cut 0 ·"
        in run(papers, FakeNet(), "report", str(log))[1]
    )
    # An empty list is an answer, and carries no such mark.
    net = FakeNet((S2 + "paper/s2seed/citations?", 200, b'{"offset": 0, "data": []}'))
    assert "returned 0, per-hop limit" in run(papers, net, "cites", "s2seed", "--log", str(log))[2]
    seed_call, hop_call, _ = records(log, "call")
    assert seed_call["count"] == 1  # the single-paper endpoint returns one record
    assert hop_call["count"] == 0
    hop, _ = records(log, "hop")
    assert (hop["returned"], hop["new"]) == (0, 0)


ARXIV_ERROR_ENTRY = (
    "<entry><id>http://arxiv.org/api/errors#incorrect_id_format_for_x</id>"
    "<title>Error</title><summary>incorrect id format for x</summary>"
    "<updated>2026-12-21T00:00:00-05:00</updated></entry>"
)
ARXIV_REAL_ENTRY = (
    "<entry><id>http://arxiv.org/abs/2103.00004v1</id><title>Delta</title>"
    "<summary>Delta abstract.</summary><published>2021-03-01T00:00:00Z</published></entry>"
)


def _feed(*entries: str) -> bytes:
    return ('<feed xmlns="http://www.w3.org/2005/Atom">' + "".join(entries) + "</feed>").encode(
        "utf-8"
    )


def test_arxiv_error_entries_are_not_papers(papers):
    found = papers.arxiv_papers(_feed(ARXIV_ERROR_ENTRY, ARXIV_REAL_ENTRY))
    assert [(p["arxiv"], p["title"]) for p in found] == [("2103.00004v1", "Delta")]
    assert papers.arxiv_papers(_feed()) == []  # no results is not an error


def test_arxiv_feed_of_only_error_entries_is_a_failed_call(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet((S2 + "paper/search?", 503, b""), (ARXIV + "?", 200, _feed(ARXIV_ERROR_ENTRY)))
    code, out, err = run(papers, net, "search", "query expansion", "--log", str(log))
    assert code == 1
    assert out == ""
    arxiv_call = records(log, "call")[-1]
    assert (arxiv_call["index"], arxiv_call["status"], arxiv_call["count"]) == ("arxiv", 200, None)
    assert arxiv_call["body_error"] == ("arxiv 200 an arXiv error feed: incorrect id format for x")
    assert "incorrect id format for x" in err
    assert records(log, "paper") == []


@pytest.mark.parametrize(
    ("query", "search_query"),
    [
        ("query expansion", "all:query AND all:expansion"),
        ('"relevance feedback" search', 'all:"relevance feedback" AND all:search'),
        (
            "ti:attention (recall OR precision) ANDNOT latency",
            "all:ti AND all:attention AND all:recall AND all:precision AND all:latency",
        ),
        ('say "it:s (x)" and "', 'all:say AND all:"it s x"'),
    ],
    ids=[
        "plain words",
        "quoted phrase",
        "prefix, parentheses, Boolean words",
        "colon and parentheses inside a phrase, a lone quote",
    ],
)
def test_arxiv_fallback_query_is_built_from_plain_terms(papers, tmp_path, query, search_query):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet((S2 + "paper/search?", 503, b""), (ARXIV + "?", 200, fixture("arxiv_feed.xml")))
    assert run(papers, net, "search", query, "--log", str(log))[0] == 0
    assert query_of(net.requests[-1]["url"])["search_query"] == search_query
    assert records(log, "call")[-1]["query"] == query


def test_arxiv_fallback_with_no_searchable_term_makes_no_call(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    net = FakeNet((S2 + "paper/search?", 503, b""))
    code, out, err = run(papers, net, "search", "( OR )", "--log", str(log))
    assert code == 1
    assert out == ""
    assert "no searchable term" in err
    assert not net.script and len(net.requests) == 1


def test_arxiv_wait_never_exceeds_the_spacing_when_the_clock_went_back(papers, tmp_path):
    clock = FakeClock()
    log = papers.Log(tmp_path / "papers-Q1.jsonl")
    # The last arXiv call's start reads an hour ahead: the clock was set back since.
    log.append({"kind": "call", "index": "arxiv", "started": clock.t + 3600.0})
    client = papers.Client(
        urlopen=FakeNet((ARXIV + "?", 200, fixture("arxiv_feed.xml"))),
        env={},
        clock=clock.now,
        sleep=clock.sleep,
        now=lambda: "2026-12-21T00:00:00+00:00",
    )
    client.arxiv_search(log, "query", 5)
    assert clock.sleeps == [3.0]


# --- the log file: a cut-off last line, a broken line before it ----------------------------


def test_a_cut_off_last_log_line_is_skipped_with_a_warning_and_dropped(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    run(
        papers,
        FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json"))),
        "search",
        "query expansion",
        "--log",
        str(log),
    )
    with log.open("a", encoding="utf-8") as handle:
        handle.write('{"kind": "call", "ind')  # the run was killed mid-write
    lines_before = len(log.read_text(encoding="utf-8").splitlines())
    code, out, err = run(
        papers,
        FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json"))),
        "search",
        "passage ranking",
        "--log",
        str(log),
    )
    assert code == 0
    assert f"warning: {log.name} line {lines_before} is not a JSON record" in err
    assert "[seen] Alpha" in out  # the records before the cut line were read
    # The cut line is gone and the file still parses line by line.
    assert [c["query"] for c in records(log, "call")] == ["query expansion", "passage ranking"]
    code, report, err = run(papers, FakeNet(), "report", str(log))
    assert code == 0
    assert err == ""


def test_a_last_record_cut_just_before_its_newline_is_kept_and_the_next_starts_a_line(
    papers, tmp_path
):
    log = tmp_path / "papers-Q1.jsonl"
    run(
        papers,
        FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json"))),
        "search",
        "query expansion",
        "--log",
        str(log),
    )
    log.write_text(log.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8")
    code, _, err = run(
        papers,
        FakeNet((S2 + "paper/search?", 200, fixture("s2_search.json"))),
        "search",
        "passage ranking",
        "--log",
        str(log),
    )
    assert code == 0
    assert err == ""
    assert [c["query"] for c in records(log, "call")] == ["query expansion", "passage ranking"]


def test_a_broken_log_line_before_the_last_stops_the_run(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    good = json.dumps({"kind": "seed", "id": "s2seed", "paperId": "s2seed", "keys": ["s2:s2seed"]})
    log.write_text(good + "\n" + "not json\n" + good + "\n", encoding="utf-8")
    before = log.read_text(encoding="utf-8")
    net = FakeNet()
    for argv in (("refs", "s2seed", "--log", str(log)), ("report", str(log))):
        code, out, err = run(papers, net, *argv)
        assert code == 2
        assert out == ""
        assert f"{log.name} line 2 is not a JSON record" in err
    assert net.requests == []
    assert log.read_text(encoding="utf-8") == before


# --- report: failed seed and hop calls ------------------------------------------------------


def test_report_prints_each_failed_seed_and_hop_call(papers, tmp_path):
    log = tmp_path / "papers-Q1.jsonl"
    assert (
        run(papers, FakeNet((S2 + "paper/s2seed?", 503, b"")), "seed", "s2seed", "--log", str(log))[
            0
        ]
        == 1
    )
    _seed(papers, log)
    assert (
        run(
            papers,
            FakeNet((S2 + "paper/s2seed/references?", "network", b"")),
            "refs",
            "s2seed",
            "--log",
            str(log),
        )[0]
        == 1
    )
    assert (
        run(
            papers,
            FakeNet((S2 + "paper/s2seed/citations?", 200, b"[1]")),
            "cites",
            "s2seed",
            "--log",
            str(log),
        )[0]
        == 1
    )
    code, out, _ = run(papers, FakeNet(), "report", str(log))
    assert code == 0
    t = "2026-12-21T00:00:00+00:00"
    assert out == (
        "**Q1** — papers-Q1.jsonl\n"
        "\n"
        f"- failed call · s2 · seed s2seed · {t} · status 503 · attempt 1 · reason: s2 503\n"
        f"- failed call · s2 · references of s2seed · {t} · status none (network error)"
        " · attempt 1 · reason: s2 network error: connection refused\n"
        f"- failed call · s2 · citations of s2seed · {t} · status 200 · attempt 1"
        " · reason: s2 200 not a JSON object\n"
    )
