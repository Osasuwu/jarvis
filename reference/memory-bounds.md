# Memory bounds — measured sizes, rationale, rotation commands

Pull-only. Read it when rotating `decisions.md`, shrinking a topic file, or arguing that one of
the bounds in the user-level `CLAUDE.md` § Memory should move. The bounds themselves live there;
this file carries the evidence and the commands.

Every bound is in **bytes**, measured with `wc -c < <file>` — never a character count (Cyrillic
is 2 bytes per character, so characters under-read the size the load cost follows).

## Measured sizes (five projects, 2026-10-07)

`decisions.md` — whole file, and entry sizes (one entry = one dated line; in journal 4, one
`## <date>` block):

| Journal | File | Entry median | Entry p90 | Entry max | Entries > 1 500 B |
|---|---|---|---|---|---|
| 1 | 193 952 | 180 | 1 010 | 3 502 | 29 |
| 2 | 104 342 | 524 | 1 358 | 3 617 | 10 |
| 3 | 101 704 | 515 | 2 110 | 7 336 | 17 |
| 4 | 54 141 | 1 682 | 2 973 | 5 593 | 16 |
| 5 | 7 704 | 259 | 885 | 1 073 | 0 |

Topic files (everything in `memory/` except `MEMORY.md` and `decisions.md`), 37 files: median
2 231, p75 3 942, p90 16 434. The largest still-live file is 5 604. All seven over 8 000 hold the
state of finished threads: 8 243, 14 573, 16 434, 17 023, 28 753, 41 178, 43 696.

The cost these sizes caused: agents read the tail of `decisions.md` again
before each append, and re-read finished-thread state files of 40 KB+ after compactions.

## Why these numbers

- **Entry ≤ 1 500 B.** The full template (answer, why, alternatives, reversibility, confidence,
  revisits) fits with room to spare: in the four one-line journals medians run 180–524 B. 1 500 B
  cuts only the tail (p90 there is 885–2 110 B), the entries that were carrying detail the
  linked issue or PR already holds.
- **Rotate past 50 000 B, keep ≤ 20 000 B live.** Four of five journals are over 50 000 B; one
  full read of a 100 KB journal is ~25–30k tokens. 20 000 B matches the `MEMORY.md` byte cap —
  the recent window stays readable in one `Read`.
- **Topic file ≤ 8 000 B.** ~40% headroom over the largest live file (5 604 B); every file over
  it is finished-thread state that should already have shrunk. Two files are exempt, and
  `hooks/memory-bounds-check.py` skips them: `decisions-archive.md` (grepped, never read whole)
  and `delegate-shadow.md`, a closed log kept as a record, which nothing loads. The hook also checks nothing under
  `<store>/memory/weekly-retro/`: that is the weekly routine's own directory, where the plugin has
  one, not a project's memory dir, and its `route/backlog.md` only grows by design.
- **Finished thread ≤ 1 000 B.** Outcome in a few lines plus the pointer — the same scale as a
  journal entry. The full history lives in the issue, PR or doc it points at.

## Appending a decision without reading the file

```sh
cd <the project's memory directory>   # CLAUDE.md § Memory
[ -z "$(tail -c 1 decisions.md)" ] || echo >> decisions.md   # file must end in a newline
cat >> decisions.md <<'EOF'
- 2026-10-07 — <answer> · why: <user's reason> · counter: <user|agent|critic>, <before lock|at journaling> — <objection> → <answer> · rejected: <alt> (<reason>) · predicts: <observable result> by 2026-11-07 · reversible · confidence 0.8
EOF
tail -n 1 decisions.md | wc -c   # ≤ 1500
```

The newline guard matters: without it a file missing its final newline glues the new entry onto
the previous one. Edit and Write on an existing file both require a full `Read` first — that
read is the cost the heredoc avoids. To revisit an earlier entry, `grep -n '<its date>'` it.

## Rotating `decisions.md`

Run in the project's memory directory. It moves the oldest entries to
`decisions-archive.md` (appended, so the archive stays chronological), cuts on an entry
boundary (a line starting with a date, optionally after `- `, `## ` or `**`), keeps the live
file ≤ 20 000 B including the pointer line, and drops the previous pointer line instead of
archiving it.

```sh
f=decisions.md; a=decisions-archive.md
p="Older entries: $a — grep it for anything before the first entry below."
[ "$(wc -c < "$f")" -gt 50000 ] || { echo "under 50000, no rotation"; exit 0; }
cut=$(LC_ALL=C awk -v p="$p" '{len[NR]=length($0)+1}
  /^(- |## |\*\*)?\[?[0-9]{4}-[0-9]{2}-[0-9]{2}/{start[NR]=1}
  END{b=length(p)+1; c=0; for(i=NR;i>=1;i--){b+=len[i]; if(b>20000) break; if(start[i]) c=i} print c}' "$f")
[ "$cut" -gt 1 ] || { echo "no entry boundary under 20000 bytes; rotate by hand"; exit 1; }
head -n $((cut-1)) "$f" | grep -v '^Older entries: ' >> "$a"
{ echo "$p"; tail -n +"$cut" "$f"; } > "$f.new" && mv "$f.new" "$f"
```

Then check: `wc -c < decisions.md` is ≤ 20 000, and the archive's last entry is the one just
before the live file's first entry. The file's `# Decisions` header, if any, goes to the archive with the oldest
entries. The archive is never read whole — grep it.

## Shrinking a finished topic file

A thread is finished when its issue or PR is closed, its doc is published, or the work is
abandoned. The file becomes:

```markdown
# <topic> — finished <YYYY-MM-DD>

Outcome: <what was decided or shipped, two or three lines>.
Full history: <owner/repo#N | PR URL | doc path>.
```

Check with `wc -c < <file>.md` (≤ 1 000). Update its `MEMORY.md` line in the same pass, or drop
the line if nothing still leans on the outcome — `CLAUDE.md` § Memory already says a finished
thread leaves the index.
