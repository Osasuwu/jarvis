"""Paper-index search and one-hop citation traversal for /research literature mode.

How a run uses it, the rubric, the stopping rule and the log's line formats: LITERATURE.md.
Endpoints, auth, limits and failure modes: TOOLING.md § Paper indexes.

    python papers.py search "<query>" --log <scratch>/papers-Q<n>.jsonl [--limit N]
    python papers.py seed <id> --log <log>
    python papers.py refs <id> --log <log>
    python papers.py cites <id> --log <log>
    python papers.py report <log> [<log> ...]

<id> is a Semantic Scholar paperId, `DOI:<doi>` or `ARXIV:<arxiv id>`.

Every API call appends one JSON line to the log: time, index (s2 or arxiv), endpoint, query
or paper id, HTTP status, result count, attempt, limit, cut and fallback reason (cut is null
on a call; a hop's per-hop limit and cut are on its `hop` record, written once the hop's pages
are in). A 200 whose body does not parse is a failed call: its record carries `body_error`.
An arXiv call's record also carries `started`, the clock reading when it was sent, which the
next run reads to keep arXiv calls 3 seconds apart across runs. Request headers are never
written: SEMANTIC_SCHOLAR_API_KEY, when set, goes only into the x-api-key header.

Exit 0: done (a reached hop cap is a stop, not an error). Exit 1: an API call failed.
Exit 2: usage error, a damaged log (a broken line before the last; a cut-off last line is
skipped with a warning), or an id refused (a hop from a paper that is not a seed, a second
hop on one seed and direction, a seed first seen in a hop, a seed after the first hop).
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

S2_BASE = "https://api.semanticscholar.org/graph/v1"
ARXIV_QUERY = "https://export.arxiv.org/api/query"
KEY_ENV = "SEMANTIC_SCHOLAR_API_KEY"

# tldr is a model-written summary (TOOLING.md § Paper indexes): never requested, so never quoted.
PAPER_FIELDS = "title,year,externalIds,abstract,citationCount"
HOP_FIELDS = PAPER_FIELDS + ",isInfluential"
# Results per call. NOT read from the Graph API reference in the run that wrote this
# (api.semanticscholar.org refused, TOOLING.md § Paper indexes) and not yet checked against
# the live API.
PAGE_MAX = {"references": 1000, "citations": 1000}
FETCH_CEILING = 1000  # hop results fetched per seed and direction, at most
HOP_CAP = 30  # new hop candidates screened per sub-question (LITERATURE.md § Stopping rule)
S2_ATTEMPTS = 3
S2_BACKOFF_SECONDS = 5.0
ARXIV_SPACING_SECONDS = 3.0
SEARCH_DEFAULT_LIMIT = 20

ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV_NS = "{http://arxiv.org/schemas/atom}"


class ApiFailure(Exception):
    """A call that did not return a result; `reason` is what the log records."""

    def __init__(self, reason: str, status: int | None, *, bad_body: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.status = status
        self.bad_body = bad_body  # a 200 whose body did not parse


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class LogError(Exception):
    """A log line before the last that is not a JSON record: the log is damaged."""


def _record(line: str) -> dict | None:
    try:
        value = json.loads(line)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


class Log:
    """One sub-question's JSONL log: the record of queries and hops, and the state the
    traversal rules read back.

    A run killed mid-write leaves a cut-off last line: it is skipped with a warning and
    dropped at the next write. A broken line before the last raises LogError (exit 2)."""

    def __init__(self, path: Path, err=None):
        self.path = Path(path)
        self.records: list[dict] = []
        self._keep_chars: int | None = None  # where to cut the file before the next write
        self._end_line = False  # the last record lacks its newline: add it before the next
        if not self.path.exists():
            return
        text = self.path.read_text(encoding="utf-8")
        self._end_line = bool(text) and not text.endswith("\n")
        lines = text.splitlines(keepends=True)
        last = max((n for n, line in enumerate(lines) if line.strip()), default=-1)
        offset = 0
        for n, line in enumerate(lines):
            if line.strip():
                record = _record(line)
                if record is None and n < last:
                    raise LogError(
                        f"{self.path.name} line {n + 1} is not a JSON record; "
                        "the log is damaged, fix or move it before going on"
                    )
                if record is None:
                    (err or sys.stderr).write(
                        f"warning: {self.path.name} line {n + 1} is not a JSON record (a run "
                        "cut off mid-write?); skipped, and dropped at the next write\n"
                    )
                    self._keep_chars = offset
                    self._end_line = False
                    break
                self.records.append(record)
            offset += len(line)

    def append(self, record: dict) -> None:
        self.records.append(record)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self._keep_chars is not None:
            kept = self.path.read_text(encoding="utf-8")[: self._keep_chars]
            self.path.write_text(kept, encoding="utf-8")
            self._keep_chars = None
        with self.path.open("a", encoding="utf-8") as handle:
            if self._end_line:
                handle.write("\n")
                self._end_line = False
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    def first_origin(self, keys: set[str]) -> str | None:
        """Where a paper with any of these keys was first seen: search, seed or hop."""
        for record in self.records:
            if record.get("kind") == "paper" and keys & set(record["keys"]):
                return record["origin"]
        return None

    def seeds(self) -> list[dict]:
        return [r for r in self.records if r.get("kind") == "seed"]

    def seed_for(self, keys: set[str]) -> dict | None:
        for seed in self.seeds():
            if keys & set(seed["keys"]):
                return seed
        return None

    def hops(self) -> list[dict]:
        return [r for r in self.records if r.get("kind") == "hop"]

    def last_arxiv_start(self) -> float | None:
        """When the last arXiv call in this log was sent, by the client's clock."""
        starts = [
            r["started"]
            for r in self.records
            if r.get("kind") == "call"
            and r.get("index") == "arxiv"
            and isinstance(r.get("started"), (int, float))
        ]
        return starts[-1] if starts else None

    def new_hop_candidates(self) -> int:
        """Papers first seen in a hop; search results and seeds do not count."""
        return sum(
            1
            for r in self.records
            if r.get("kind") == "paper" and r["origin"] == "hop" and r["status"] == "new"
        )

    def register(self, paper: dict, origin: str, source: str) -> str:
        """Record one emitted paper; `new` unless a paper with any of its keys is logged."""
        keys = paper_keys(paper)
        status = "seen" if self.first_origin(keys) else "new"
        self.append(
            {
                "kind": "paper",
                "origin": origin,
                "source": source,
                "status": status,
                "keys": sorted(keys),
                "title": paper.get("title"),
                "year": paper.get("year"),
                "cite_url": paper.get("cite_url"),
            }
        )
        return status


# --- papers ------------------------------------------------------------------------------


def _strip_version(arxiv_id: str) -> str:
    arxiv_id = re.sub(r"^arxiv:", "", arxiv_id.strip(), flags=re.IGNORECASE)
    return re.sub(r"v\d+$", "", arxiv_id)


_DATACITE_ARXIV = re.compile(r"^10\.48550/arxiv\.(.+)$", re.IGNORECASE)


def _doi_key(doi: str) -> str:
    """A DOI's key; arXiv's DataCite DOI (10.48550/arXiv.<id>) is the arXiv id itself."""
    doi = doi.strip()
    datacite = _DATACITE_ARXIV.match(doi)
    if datacite:
        return f"arxiv:{_strip_version(datacite.group(1)).lower()}"
    return f"doi:{doi.lower()}"


def paper_keys(paper: dict) -> set[str]:
    """Two records are the same paper when any of these keys match."""
    keys = set()
    if paper.get("paperId"):
        keys.add(f"s2:{paper['paperId']}")
    if paper.get("doi"):
        keys.add(_doi_key(paper["doi"]))
    if paper.get("arxiv"):
        keys.add(f"arxiv:{_strip_version(paper['arxiv']).lower()}")
    return keys


def id_key(paper_id: str) -> str:
    """The key of an id as the command line gives it: paperId, DOI:<doi> or ARXIV:<id>."""
    kind, _, rest = paper_id.partition(":")
    if rest and kind.upper() == "DOI":
        return _doi_key(rest)
    if rest and kind.upper() == "ARXIV":
        return f"arxiv:{_strip_version(rest).lower()}"
    return f"s2:{paper_id}"


def s2_paper(raw: dict) -> dict:
    ids = raw.get("externalIds") or {}
    paper_id = raw.get("paperId")
    return {
        "index": "s2",
        "paperId": paper_id,
        "doi": ids.get("DOI"),
        "arxiv": ids.get("ArXiv"),
        "title": raw.get("title"),
        "year": raw.get("year"),
        "abstract": raw.get("abstract"),
        "citationCount": raw.get("citationCount"),
        "cite_url": (
            f"{S2_BASE}/paper/{paper_id}?fields=title,abstract,year,externalIds"
            if paper_id
            else None
        ),
    }


def _text(element, tag: str) -> str | None:
    found = element.find(tag)
    if found is None or found.text is None:
        return None
    return re.sub(r"\s+", " ", found.text).strip()


class BadBody(ValueError):
    """A 200 response whose body is not what the endpoint returns."""


# A paper entry's <id> is its abs page; an error entry's is under http://arxiv.org/api/errors#.
_ARXIV_ABS = re.compile(r"^https?://arxiv\.org/abs/(\S+)$")


def arxiv_papers(body: bytes) -> list[dict]:
    try:
        root = ET.fromstring(body)
    except ET.ParseError as error:
        raise BadBody(f"not XML ({error})") from None
    if root.tag != f"{ATOM}feed":
        raise BadBody(f"not an Atom feed (root <{root.tag}>)")
    found, errors = [], []
    for entry in root.findall(f"{ATOM}entry"):
        abs_page = _ARXIV_ABS.match(_text(entry, f"{ATOM}id") or "")
        if not abs_page:
            errors.append(
                _text(entry, f"{ATOM}summary") or _text(entry, f"{ATOM}title") or "no message"
            )
            continue
        versioned = abs_page.group(1)
        published = _text(entry, f"{ATOM}published") or ""
        found.append(
            {
                "index": "arxiv",
                "paperId": None,
                "doi": _text(entry, f"{ARXIV_NS}doi"),
                "arxiv": versioned,
                "title": _text(entry, f"{ATOM}title"),
                "year": int(published[:4]) if published[:4].isdigit() else None,
                "abstract": _text(entry, f"{ATOM}summary"),
                "citationCount": None,
                "cite_url": f"https://arxiv.org/abs/{versioned}",
            }
        )
    if errors and not found:
        raise BadBody(f"an arXiv error feed: {'; '.join(errors)}")
    return found


_BOOLEAN = {"AND", "OR", "ANDNOT"}


def arxiv_query(query: str) -> str:
    """The arXiv `search_query` for a free-text query: each word as `all:<word>`, a quoted
    phrase as `all:"<phrase>"`, joined by AND. Colons, parentheses and stray quotes are
    taken out and the Boolean words dropped, so the user's text cannot change the query's
    structure (a `ti:` prefix, a group, an operator)."""
    terms = []
    for phrase, rest in re.findall(r'"([^"]*)"|([^"\s]+)', query):
        if phrase:
            words = re.sub(r"[:()]", " ", phrase).split()
            if words:
                terms.append('all:"' + " ".join(words) + '"')
            continue
        for word in re.sub(r"[:()\"]", " ", rest).split():
            if word.upper() not in _BOOLEAN:
                terms.append(f"all:{word}")
    return " AND ".join(terms)


def emit(paper: dict, status: str, out) -> None:
    ids = [
        f"S2 {paper['paperId']}" if paper.get("paperId") else None,
        f"DOI {paper['doi']}" if paper.get("doi") else None,
        f"arXiv {paper['arxiv']}" if paper.get("arxiv") else None,
    ]
    year = f" ({paper['year']})" if paper.get("year") else ""
    out.write(f"[{status}] {paper.get('title') or '(no title)'}{year} — {paper['index']}\n")
    out.write(f"  ids: {' · '.join(i for i in ids if i) or 'none'}\n")
    if paper.get("citationCount") is not None:
        out.write(f"  citations: {paper['citationCount']}\n")
    out.write(f"  cite: {paper.get('cite_url')}\n")
    abstract = paper.get("abstract")
    out.write(f"  abstract: {abstract if abstract else 'none'}\n")


# --- the network -------------------------------------------------------------------------


class Client:
    def __init__(self, *, urlopen=None, env=None, clock=None, sleep=None, now=None):
        self.urlopen = urlopen or urllib.request.urlopen
        self.env = os.environ if env is None else env
        # Wall clock, not monotonic: the arXiv spacing compares readings from separate runs.
        self.clock = clock or time.time
        self.sleep = sleep or time.sleep
        self.now = now or _now

    def _open(self, url: str, headers: dict) -> tuple[int | None, bytes, str | None]:
        request = urllib.request.Request(url, headers=headers)
        try:
            with self.urlopen(request, timeout=30) as response:
                return getattr(response, "status", 200), response.read(), None
        except urllib.error.HTTPError as error:
            return error.code, b"", None
        except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
            return None, b"", f"network error: {getattr(error, 'reason', error)}"

    def s2_get(
        self, log: Log, endpoint: str, params: dict, what: dict, *, single: bool = False
    ) -> dict:
        """One S2 call; a 429 is retried with backoff, each attempt logged. `single` marks
        the one-paper endpoint, whose body is the record; the others hold a `data` list."""
        url = f"{S2_BASE}{endpoint}?{urllib.parse.urlencode(params)}"
        headers = {"User-Agent": "jarvis-research papers.py"}
        key = self.env.get(KEY_ENV)
        if key:
            headers["x-api-key"] = key
        for attempt in range(1, S2_ATTEMPTS + 1):
            status, body, error = self._open(url, headers)
            record = {
                "kind": "call",
                "time": self.now(),
                "index": "s2",
                "endpoint": "/graph/v1" + endpoint,
                **what,
                "status": status,
                "count": None,
                "attempt": attempt,
                "limit": params.get("limit"),
                "cut": None,
                "fallback": None,
            }
            if status == 200:
                try:
                    data = json.loads(body)
                    if not isinstance(data, dict):
                        raise BadBody("not a JSON object")
                except BadBody as bad:
                    reason = str(bad)
                except ValueError as bad:  # JSONDecodeError, UnicodeDecodeError
                    reason = f"not JSON ({bad})"
                else:
                    record["count"] = 1 if single else len(data.get("data") or [])
                    log.append(record)
                    return data
                record["body_error"] = f"s2 200 {reason}"
                log.append(record)
                raise ApiFailure(record["body_error"], status, bad_body=True)
            if error:
                record["error"] = error
            log.append(record)
            if status == 429 and attempt < S2_ATTEMPTS:
                self.sleep(S2_BACKOFF_SECONDS * attempt)
                continue
            if status == 429:
                raise ApiFailure(f"s2 429 after {S2_ATTEMPTS} attempts", status)
            raise ApiFailure(f"s2 {error}" if error else f"s2 {status}", status)
        raise AssertionError("unreachable")

    def arxiv_search(self, log: Log, query: str, limit: int, fallback: str | None = None):
        last = log.last_arxiv_start()  # this run's or an earlier run's, from the log
        if last is not None:
            # At most the spacing: a clock set back since `last` would otherwise wait on.
            wait = min(ARXIV_SPACING_SECONDS, ARXIV_SPACING_SECONDS - (self.clock() - last))
            if wait > 0:
                self.sleep(wait)
        terms = arxiv_query(query)
        if not terms:  # nothing is sent, so nothing is logged
            raise ApiFailure(f"arxiv: no searchable term in {query!r}", None)
        started = self.clock()
        url = f"{ARXIV_QUERY}?" + urllib.parse.urlencode(
            {"search_query": terms, "start": 0, "max_results": limit}
        )
        status, body, error = self._open(url, {"User-Agent": "jarvis-research papers.py"})
        record = {
            "kind": "call",
            "time": self.now(),
            "index": "arxiv",
            "endpoint": "/api/query",
            "query": query,
            "status": status,
            "count": None,
            "attempt": 1,
            "limit": limit,
            "cut": None,
            "fallback": fallback,
            "started": started,
        }
        if status != 200:
            if error:
                record["error"] = error
            log.append(record)
            raise ApiFailure(f"arxiv {error}" if error else f"arxiv {status}", status)
        try:
            found = arxiv_papers(body)
        except BadBody as bad:
            record["body_error"] = f"arxiv 200 {bad}"
            log.append(record)
            raise ApiFailure(record["body_error"], status, bad_body=True) from None
        record["count"] = len(found)
        log.append(record)
        return found


# --- commands ----------------------------------------------------------------------------


def cmd_search(client: Client, log: Log, args, out, err) -> int:
    try:
        data = client.s2_get(
            log,
            "/paper/search",
            {"query": args.query, "fields": PAPER_FIELDS, "limit": args.limit},
            {"query": args.query},
        )
        found = [s2_paper(raw) for raw in data.get("data") or []]
    except ApiFailure as failure:
        if not (
            failure.bad_body
            or failure.status is None
            or failure.status == 429
            or failure.status >= 500
        ):
            err.write(f"search failed: {failure.reason}\n")
            return 1
        err.write(f"{failure.reason}; searching arXiv instead\n")
        try:
            found = client.arxiv_search(log, args.query, args.limit, fallback=failure.reason)
        except ApiFailure as second:
            err.write(f"arXiv search failed too: {second.reason}\n")
            return 1
    for paper in found:
        emit(paper, log.register(paper, "search", args.query), out)
    return 0


def cmd_seed(client: Client, log: Log, args, out, err) -> int:
    given = {id_key(args.id)}
    if log.seed_for(given):
        err.write(f"{args.id} is already a seed in {log.path.name}\n")
        return 0
    if log.first_origin(given) == "hop":
        err.write(
            f"refused: {args.id} was first seen in a hop, so it is not a seed "
            "(LITERATURE.md § Seeds)\n"
        )
        return 2
    if log.hops():
        # The per-hop limit splits the cap among the seeds registered so far, so a later
        # seed could find its share spent.
        err.write(
            f"refused: {args.id} comes after a hop in {log.path.name}; register every "
            "seed before the first hop (LITERATURE.md § Seeds)\n"
        )
        return 2
    try:
        raw = client.s2_get(
            log,
            f"/paper/{urllib.parse.quote(args.id, safe=':/')}",
            {"fields": PAPER_FIELDS},
            {"paper_id": args.id},
            single=True,
        )
    except ApiFailure as failure:
        err.write(f"seed failed: {failure.reason}\n")
        return 1
    paper = s2_paper(raw)
    keys = paper_keys(paper) | given
    if log.first_origin(keys) == "hop":
        err.write(
            f"refused: {args.id} is {paper['paperId']}, first seen in a hop, so it is "
            "not a seed (LITERATURE.md § Seeds)\n"
        )
        return 2
    status = log.register(paper, "seed", args.id)
    log.append(
        {
            "kind": "seed",
            "time": client.now(),
            "id": args.id,
            "paperId": paper["paperId"],
            "keys": sorted(keys),
        }
    )
    emit(paper, status, out)
    return 0


HOPS = {"refs": ("references", "citedPaper"), "cites": ("citations", "citingPaper")}


def cmd_hop(client: Client, log: Log, args, out, err) -> int:
    direction, side = HOPS[args.command]
    seed = log.seed_for({id_key(args.id)})
    if seed is None:
        err.write(
            f"refused: {args.id} is not a seed in {log.path.name}; register it with "
            "`papers.py seed` first, a hop never starts from a candidate\n"
        )
        return 2
    done = {(h["seed"], h["direction"]) for h in log.hops()}
    if (seed["paperId"], direction) in done:
        # A repeat would get a larger per-hop limit (fewer directions left): one hop each.
        err.write(
            f"refused: the {direction} of {args.id} (seed {seed['paperId']}) were "
            f"already fetched in {log.path.name}; each seed gets one hop per direction "
            "(LITERATURE.md § Seeds)\n"
        )
        return 2
    remaining = HOP_CAP - log.new_hop_candidates()
    if remaining <= 0:
        _cap_reached(client, log, err)
        return 0
    directions_left = max(1, 2 * len(log.seeds()) - len(done))
    per_hop = max(1, remaining // directions_left)

    items: list[dict] = []
    offset, ceiling_hit, no_data = 0, False, False
    while True:
        try:
            data = client.s2_get(
                log,
                f"/paper/{seed['paperId']}/{direction}",
                {"fields": HOP_FIELDS, "limit": PAGE_MAX[direction], "offset": offset},
                {"paper_id": seed["paperId"]},
            )
        except ApiFailure as failure:
            err.write(f"{direction} of {args.id} failed: {failure.reason}\n")
            return 1
        # A publisher can withhold a paper's list: no `data` then, which is not an empty list.
        no_data = no_data or data.get("data") is None
        items += data.get("data") or []
        if "next" not in data:
            break
        if len(items) >= FETCH_CEILING:
            ceiling_hit = True
            err.write(
                f"fetch ceiling of {FETCH_CEILING} reached: the rest of the "
                f"{direction} of {args.id} were not fetched\n"
            )
            break
        offset = data["next"]

    resolved = [item for item in items if (item.get(side) or {}).get("paperId")]
    # Most-influential, then most-cited first: the cut drops the tail, never a random part.
    resolved.sort(
        key=lambda item: (not item.get("isInfluential"), -(item[side].get("citationCount") or 0))
    )
    kept, cut = resolved[:per_hop], len(resolved) - min(len(resolved), per_hop)
    # per_hop <= remaining, so the kept papers never take the count past the cap.
    counts = {"new": 0, "seen": 0}
    for item in kept:
        paper = s2_paper(item[side])
        status = log.register(paper, "hop", f"{seed['paperId']} {direction}")
        counts[status] += 1
        emit(paper, status, out)
    log.append(
        {
            "kind": "hop",
            "time": client.now(),
            "seed": seed["paperId"],
            "seed_id": args.id,
            "direction": direction,
            "limit": per_hop,
            "returned": len(items),
            "unresolved": len(items) - len(resolved),
            "cut": cut,
            **counts,
            "ceiling_hit": ceiling_hit,
            "no_data": no_data,
        }
    )
    err.write(
        f"{direction} of {args.id}: returned {len(items)}{' (no data)' if no_data else ''}, "
        f"per-hop limit {per_hop}, unresolved {len(items) - len(resolved)}, cut {cut}, new {counts['new']}, seen {counts['seen']}\n"
    )
    if log.new_hop_candidates() >= HOP_CAP:
        _cap_reached(client, log, err)
    return 0


def report_lines(log: Log) -> list[str]:
    """The `## Search log` lines of one sub-question, in log order (LITERATURE.md § Search
    log): every search call, every hop, the cap."""
    lines = []
    for r in log.records:
        kind = r.get("kind")
        if kind == "call" and "query" in r:
            status = "none (network error)" if r["status"] is None else r["status"]
            count = "no results" if r["count"] is None else f"{r['count']} results"
            line = (
                f'- query · {r["index"]} · "{r["query"]}" · {r["time"]} · status {status}'
                f" · {count} · attempt {r['attempt']}"
            )
            if r.get("body_error"):
                line += f" · bad body: {r['body_error']}"
            if r.get("fallback"):
                line += f" · fallback: {r['fallback']}"
            lines.append(line)
        elif kind == "call" and (r.get("status") != 200 or r.get("body_error")):
            # A seed's or a hop's call that failed; one that answered is in its hop line.
            endpoint = r.get("endpoint", "")
            direction = endpoint.rsplit("/", 1)[-1]
            what = (
                f"{direction} of {r.get('paper_id')}"
                if direction in ("references", "citations")
                else f"seed {r.get('paper_id')}"
            )
            status = "none (network error)" if r.get("status") is None else r["status"]
            reason = r.get("body_error") or (
                f"{r['index']} {r['error']}" if r.get("error") else f"{r['index']} {r['status']}"
            )
            lines.append(
                f"- failed call · {r['index']} · {what} · {r['time']} · status {status}"
                f" · attempt {r['attempt']} · reason: {reason}"
            )
        elif kind == "hop":
            line = (
                f"- hop · {r['seed_id']} · {r['direction']} · limit {r['limit']} · "
                f"returned {r['returned']}{' (no data)' if r.get('no_data') else ''} · "
                f"unresolved {r['unresolved']} · cut {r['cut']} · new {r['new']} · "
                f"seen {r['seen']}"
            )
            if r.get("ceiling_hit"):
                line += f" · fetch ceiling {FETCH_CEILING} hit"
            lines.append(line)
        elif kind == "cap":
            lines.append(f"- cap · {r['cap']} new hop candidates reached · {r['time']}")
    return lines


def cmd_report(paths: list[Path], out, err) -> int:
    groups = []
    for path in paths:
        if not path.exists():
            err.write(f"no such log: {path}\n")
            return 2
        match = re.search(r"papers-(Q\d+)", path.name)
        # Bold, not a heading: check_artifact.py reads every `### Q<n>` line as a
        # sub-question heading of the Findings.
        heading = f"**{match.group(1) if match else path.stem}** — {path.name}"
        try:
            log = Log(path, err)
        except LogError as damaged:
            err.write(f"{damaged}\n")
            return 2
        groups.append("\n".join([heading, "", *report_lines(log)]) + "\n")
    out.write("\n".join(groups))
    return 0


def _cap_reached(client: Client, log: Log, err) -> None:
    if not any(r.get("kind") == "cap" for r in log.records):
        log.append({"kind": "cap", "time": client.now(), "cap": HOP_CAP})
    err.write(
        f"cap reached: {HOP_CAP} new hop candidates in {log.path.name}; "
        "no further hop is made for this sub-question\n"
    )


def main(
    argv=None, *, urlopen=None, env=None, clock=None, sleep=None, now=None, stdout=None, stderr=None
) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    parser = argparse.ArgumentParser(prog="papers.py", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    search = sub.add_parser("search")
    search.add_argument("query")
    search.add_argument("--log", required=True, type=Path)
    search.add_argument("--limit", type=int, default=SEARCH_DEFAULT_LIMIT)
    for name in ("seed", *HOPS):
        command = sub.add_parser(name)
        command.add_argument("id")
        command.add_argument("--log", required=True, type=Path)
    report = sub.add_parser("report")
    report.add_argument("logs", nargs="+", type=Path)
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    if args.command == "report":
        return cmd_report(args.logs, out, err)
    client = Client(urlopen=urlopen, env=env, clock=clock, sleep=sleep, now=now)
    try:
        log = Log(args.log, err)
    except LogError as damaged:
        err.write(f"{damaged}\n")
        return 2
    if args.command == "search":
        return cmd_search(client, log, args, out, err)
    if args.command == "seed":
        return cmd_seed(client, log, args, out, err)
    return cmd_hop(client, log, args, out, err)


if __name__ == "__main__":
    sys.exit(main())
