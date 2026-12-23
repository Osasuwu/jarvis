# Out-of-Scope Knowledge Base

The `.out-of-scope/` directory in a repo stores persistent records of rejected feature requests. It serves two purposes:

1. **Institutional memory** — why a feature was rejected, so the reasoning isn't lost when the issue is closed
2. **Deduplication** — when a new issue comes in that matches a prior rejection, the skill can surface the previous decision instead of re-litigating it

## Directory structure

```
.out-of-scope/
├── dark-mode.md
├── plugin-system.md
└── graphql-api.md
```

One file per **concept**, not per issue. Multiple issues requesting the same thing are grouped under one file.

## File format

The file should be written in a relaxed, readable style — more like a short design document than a database entry. Use paragraphs, code samples, and examples to make the reasoning clear and useful to someone encountering it for the first time.

```markdown
# Dark Mode

This project does not support dark mode or user-facing theming.

## Why this is out of scope

The rendering pipeline assumes a single color palette defined in
`ThemeConfig`. Supporting multiple themes would require:

- A theme context provider wrapping the entire component tree
- Per-component theme-aware style resolution
- A persistence layer for user theme preferences

This is a significant architectural change that doesn't align with the
project's focus on content authoring. Theming is a concern for downstream
consumers who embed or redistribute the output.

```ts
// The current ThemeConfig interface is not designed for runtime switching:
interface ThemeConfig {
  colors: ColorPalette; // single palette, resolved at build time
  fonts: FontStack;
}
```

## Prior requests

- #42 — "Add dark mode support"
- #87 — "Night theme for accessibility"
- #134 — "Dark theme option"
```

### Stating the re-entry condition

A rejection that is not permanent should say what would reopen it, as a testable sentence: a named signal, a count, a date, or "a concrete regression that X missed". Put it under a `## Re-entry condition` heading so the milestone sweep finds it. A record with no such sentence is reported by the sweep as `no re-entry condition`, which is a legitimate answer for a rejection that is final.

### Naming the file

Use a short, descriptive kebab-case name for the concept: `dark-mode.md`, `plugin-system.md`, `graphql-api.md`. The name should be recognizable enough that someone browsing the directory understands what was rejected without opening the file.

### Writing the reason

The reason should be substantive — not "we don't want this" but why. Good reasons reference:

- Project scope or philosophy ("This project focuses on X; theming is a downstream concern")
- Technical constraints ("Supporting this would require Y, which conflicts with our Z architecture")
- Strategic decisions ("We chose to use A instead of B because...")

The reason should be durable. Avoid referencing temporary circumstances ("we're too busy right now") — those aren't real rejections, they're deferrals.

## When to check `.out-of-scope/`

During triage (Step 1: Gather context), read all files in `.out-of-scope/`. When evaluating a new issue:

- Check if the request matches an existing out-of-scope concept
- Matching is by concept similarity, not keyword — "night theme" matches `dark-mode.md`
- If there's a match, surface it to the maintainer: "This is similar to `.out-of-scope/dark-mode.md` — we rejected this before because [reason]. Do you still feel the same way?"

The maintainer may:

- **Confirm** — the new issue gets added to the existing file's "Prior requests" list, then closed
- **Reconsider** — the out-of-scope file gets deleted or updated, and the issue proceeds through normal triage
- **Disagree** — the issues are related but distinct, proceed with normal triage

The records are also read on every milestone sweep, to check whether a record's re-entry condition has fired: "Out-of-scope re-entry check" in [SKILL.md](SKILL.md) runs it, by the steps in § Re-entry check below. That check proposes a reopen; it never reopens or edits a record itself.

## When to write to `.out-of-scope/`

Only when an **enhancement** (not a bug) is rejected as `wontfix`. The flow:

1. Maintainer decides a feature request is out of scope
2. Check if a matching `.out-of-scope/` file already exists
3. If yes: append the new issue to the "Prior requests" list
4. If no: create a new file with the concept name, decision, reason, and first prior request
5. Post a comment on the issue explaining the decision and mentioning the `.out-of-scope/` file
6. Close the issue with the `wontfix` label

## Updating or removing out-of-scope files

If the maintainer changes their mind about a previously rejected concept:

- Delete the `.out-of-scope/` file
- The skill does not need to reopen old issues — they're historical records
- The new issue that triggered the reconsideration proceeds through normal triage

## Re-entry check

The steps of [SKILL.md](SKILL.md)'s "Out-of-scope re-entry check", which every milestone sweep runs, moved here to keep SKILL.md under the re-attach size bound.

An `.out-of-scope/` record usually says when its rejection should be revisited ("start from a concrete regression those signals missed", "once enough revisited decisions exist", "the arrival of a second role with a real work item"). Nothing fires such a condition on its own, so the sweep evaluates each one against current state.

1. **List the records.** Every `.out-of-scope/*.md` file at the top level, one row each. A record that is not a rejection (an audit, a log) still gets a row.
2. **Find the condition.** Read the record's "Why this is out of scope" section (or a `## Re-entry condition` section, which § Stating the re-entry condition above recommends for new records) and quote the sentence that says when to revisit.
3. **Check it against current state.** Run the search the condition implies: issues and PRs (`gh search issues` / `gh pr list`), the decision journal, the files or symbols it names, a date it sets. Record what you actually checked; a verdict with no evidence is not allowed.
4. **Give one verdict per record:**
   - `fired` — the evidence shows the condition now holds.
   - `not fired` — you checked, and it does not hold yet.
   - `cannot tell` — the condition is a judgement or needs data you cannot reach; say what would settle it.
   - `no re-entry condition` — the record states none, or states it too vaguely to test. Report this; never skip the record silently.
5. **Report the table**, in this shape:

   ```markdown
   | Record | Condition | Verdict | Evidence checked |
   |---|---|---|---|
   ```

6. **A `fired` record gets a proposed reopen, never an automatic one.** Give the evidence and either an existing issue to link or a ready-to-use `/file-issue` suggestion, then wait for the maintainer. The sweep never opens or reopens an issue, and never edits or deletes the record; the maintainer's decision starts the "Reconsider" flow in § When to check `.out-of-scope/` above.
