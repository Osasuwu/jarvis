# Shadow review records (#2233)

One section per PR, written from its `shadow-record-pr<N>-<attempt>` artifact and checked
against the code. Procedure and the decision rule: `docs/reference/shadow-review.md`.

Marks: findings and contradicted claims are **real**, **false positive** or **unverifiable**,
each with the `path:line` it was checked at; decision conflicts are **real** or **topic-only**.

## Template

```markdown
## PR #<N> @ <head sha>, <merged|closed> <date>

| variant | verdict | findings / contradicted claims (mark, path:line) | conflicts (mark) | cost USD | turns |
|---|---|---|---|---|---|
| code-gate | blocking / passing | | - | | |
| claims, opus | take / take-fix / hold / close | | | | |
| claims, sonnet | | | | | |

Real defect code-gate missed: <yes: which, path:line | no>.
```

## Records

None yet.
