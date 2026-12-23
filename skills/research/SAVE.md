# Research — Save detail

Read from [SKILL.md](SKILL.md) § Save: § State to disposition before filling `## Disposition`,
§ Structural check and § Quote check with their checker runs, § Saved before the branch;
from § Final message: § Final message before writing it.

## State to disposition

The auditor's state says where a row that is not acted on now goes:

| State | Disposition |
|---|---|
| `holds` | landed, deferred to an issue for the work, or dropped: nothing in the report stands in its way |
| `needs-experiment` | deferred to an issue that names the run and carries the repo's `experiment` label where it has one |
| `needs-decision` | deferred to an issue that puts the question to its owner |
| `open` | deferred as a next run: the open question becomes that run's question |

## Structural check

`--disposition` makes it require the `## Disposition` section, outside a code fence,
with well-formed rows: a state of landed, deferred or dropped, a Where that is filled in (a
deferred one names an issue or says `unfiled: <why>`), and no recommendation twice. It also
requires `## Recommendations` with the auditor's state in every row.

## Quote check

It fetches each cited page (GitHub through `gh`, a PDF through `pdftotext`, where installed) and looks for the quote of every `quoted` claim,
whatever the audit table says. On a
report audited earlier, `changed` means the quote was in a GitHub file on the audit date and
is not in it now: the claim was sound when written and may no longer describe its source.

## Saved

**Saved — a PR.** Branch `research/<topic-slug>-<date>` off the default branch in a fresh
scratchpad worktree (not your tree); the file copied unchanged to `docs/research/` of the
current repo, committed alone, pushed; an open PR adding it, body per the repo's rules.

**A public repo gets only what a stranger may read.** A report that rests on a private repo's
data, on session transcripts or on the user is saved by such a PR to `docs/research/` of the
user's private config repo instead, and the final message says so. The user's
`operator.json` names that repo:

```bash
python -X utf8 "<this skill's directory>/../../scripts/operator_conf.py" config-repo
```

- **Exit 0** → it prints `OWNER/REPO`. A repo that is itself public does not take the report: go on
  as with exit 3.
- **Exit 3** → none is named. Ask the user for a private repo of theirs; unattended, or with none
  given, the report is not saved: `Not saved: private content, no private repo named. Draft: <path>`.
- **Exit 1** → the name could not be read: not saved, with the error as the reason. Never the
  public repo instead.

## Final message

- Saved: the PR URL and path; `answered` or `open`; each recommendation's state in one line
  and, unless it holds, what it waits on; audit counts; the quote check's summary line, with
  the claim ID and the auditor's note for every `NOT FOUND`; open questions and next runs;
  declared overruns; any verdict you disagree with and why.
- Filed: the issue URL, why no PR, then the rest as for Saved.
