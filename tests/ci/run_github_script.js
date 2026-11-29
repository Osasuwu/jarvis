// Runs an actions/github-script body under node with recording stubs, so a test
// exercises the workflow's own JS instead of a Python re-creation of it (#1967, #1944).
//
// stdin:  {"script": str, "repo": {"owner", "repo"}, "payload": {...},
//          "issues": ["owner/repo#N", ...],   — issues.get succeeds only for these
//          "closed": [...], "pulls": [...],  — optional: of those, closed ones / pull requests
//          "outages": [...],                 — optional: issues.get throws a 502 for these
//          "commits": [str, ...],             — optional: the PR's commit messages
//          "events": [{...}, ...],            — optional: the PR's issue events, oldest first
//          "events_outage": bool,             — optional: issues.listEvents throws a 502
//          "closing_reads": [["owner/repo#N", ...], ...],
//                                             — optional: the PR's closingIssuesReferences as
//                                               each successive GraphQL read serves it (the
//                                               last one repeats; absent → always empty)
//          "graphql_outage": bool}            — optional: github.graphql throws a 502
// List endpoints serve `per_page`-sized pages and `paginate` walks them until a short page,
// so a script that reads one page instead of paginating sees only the first `per_page` items.
// stdout: {"failed": [str], "notices": [str], "lookups": ["owner/repo#N"]}
//         plus "warnings": [str] when the script warned (absent otherwise, so callers that
//         never warn keep comparing the three-key shape)
"use strict";

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;

// One page of a list endpoint, as the REST API serves it (page 1 when `page` is absent).
function page(items, { per_page: perPage = 30, page: p = 1 } = {}) {
  return items.slice((p - 1) * perPage, p * perPage);
}

async function main() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const input = JSON.parse(Buffer.concat(chunks).toString("utf8"));

  const result = { failed: [], notices: [], lookups: [] };
  const lower = (xs) => new Set((xs || []).map((s) => s.toLowerCase()));
  const existing = lower(input.issues);
  const closed = lower(input.closed);
  const pulls = lower(input.pulls);
  const outages = lower(input.outages);
  const warnings = [];
  const core = {
    setFailed: (m) => result.failed.push(String(m)),
    notice: (m) => result.notices.push(String(m)),
    info: () => {},
    warning: (m) => warnings.push(String(m)),
  };
  const closingReads = input.closing_reads && input.closing_reads.length ? input.closing_reads : [[]];
  let graphqlReads = 0;
  const github = {
    // Serves only the closingIssuesReferences query require-linked-issue sends.
    graphql: async (query, vars) => {
      if (input.graphql_outage) {
        throw Object.assign(new Error("Bad Gateway"), { status: 502 });
      }
      if (!/closingIssuesReferences/.test(query) || !vars || !vars.number) {
        throw new Error(`stub serves only closingIssuesReferences, got ${query}`);
      }
      const refs = closingReads[Math.min(graphqlReads, closingReads.length - 1)];
      graphqlReads += 1;
      const nodes = refs.map((key) => {
        const [nameWithOwner, number] = key.split("#");
        return { number: parseInt(number, 10), repository: { nameWithOwner } };
      });
      return { repository: { pullRequest: { closingIssuesReferences: { nodes } } } };
    },
    rest: {
      issues: {
        get: async ({ owner, repo, issue_number }) => {
          const key = `${owner}/${repo}#${issue_number}`;
          result.lookups.push(key);
          if (outages.has(key.toLowerCase())) {
            throw Object.assign(new Error("Bad Gateway"), { status: 502 });
          }
          if (!existing.has(key.toLowerCase())) {
            throw Object.assign(new Error("Not Found"), { status: 404 });
          }
          const k = key.toLowerCase();
          const data = { number: issue_number, state: closed.has(k) ? "closed" : "open" };
          if (pulls.has(k)) data.pull_request = { url: "stub" };
          return { data };
        },
        listEvents: async (params) => {
          if (input.events_outage) {
            throw Object.assign(new Error("Bad Gateway"), { status: 502 });
          }
          return { data: page(input.events || [], params) };
        },
      },
      pulls: {
        listCommits: async (params) => ({
          data: page((input.commits || []).map((message) => ({ commit: { message } })), params),
        }),
      },
    },
    paginate: async (method, params) => {
      const perPage = params.per_page || 30;
      const all = [];
      for (let p = 1; ; p++) {
        const { data } = await method({ ...params, page: p });
        all.push(...data);
        if (data.length < perPage) return all;
      }
    },
  };
  const context = { repo: input.repo, payload: input.payload };

  // The script's own console.log must not corrupt the JSON on stdout.
  console.log = () => {};
  await new AsyncFunction("github", "context", "core", input.script)(github, context, core);
  if (warnings.length) result.warnings = warnings;
  process.stdout.write(JSON.stringify(result));
}

main().catch((e) => {
  process.stderr.write(String((e && e.stack) || e));
  process.exit(1);
});
