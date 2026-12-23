# Baseline carrier selection — order, cost table, rationale

Pull-only. Read it when placing a new behavioral baseline, or when arguing that a rule deserves
a more expensive carrier than the selection order gives it.

The carrier is picked by **cost of the rule being violated**, not by how important the rule
feels. Importance without a violation-cost story is how everything ends up in the always-loaded
layer — which then decays into a junk drawer instead of a scarce resource.

## Selection order — pick the first that fits

1. **Checkable at the tool-call boundary** → PreToolUse deny hook.
2. **Checkable on the produced artifact** → test / CI gate.
3. **Not mechanically checkable, always needed, stable** → a file loaded via `@import`
   (user CLAUDE.md, CONDUCT.md, principal/profile.md).
4. **Not checkable, but scoped to a code area** → `.claude/rules/` + `paths:` filter. Delivery
   is 100% when a read matches the glob, 0% otherwise — pull-on-read, not push.
5. **Not checkable, situational** → a pull-only reference file like this one, cited from the
   place that needs it.
6. **Dynamic, device-scoped, or time-bounded** → the memory index (`MEMORY.md` + topic files).
   Never a baseline; it is retrieval.

## Cost table

Ordered worst-case-first:

| Carrier | Delivery | Compliance | Token cost |
|---|---|---|---|
| Code / CI gate | 100% | 100% (mechanical) | 0 |
| PreToolUse deny hook | 100%, incl. subagents/MCP | 100% (mechanical) | 0 |
| File + `@import` (CLAUDE.md, CONDUCT.md) | 100% | probabilistic (prompt-level) | always pays |
| `.claude/rules/` + `paths:` filter | 100% when the file matches and 0% otherwise | probabilistic | 0 when not relevant |
| Hook-inject (SessionStart/UserPromptSubmit) | 100%, but absent headless without `~/.claude/` | probabilistic | always pays |
| `--append-system-prompt` | 100%, headless-only | probabilistic | always pays |
| Pull-only reference file | 100% when actually read, 0% otherwise | probabilistic | pays only when read |
| Memory index / recall | ~50% (situational) | probabilistic | pays only when it fires |

Two properties of this table drive the order above:

- **The two zero-cost carriers are also the two with mechanical compliance.** A rule that can
  be checked at the tool-call boundary or on the produced artifact should never be prose —
  prose is strictly worse on both axes at once, not a trade-off.
- **The always-loaded layer is the one content drifts toward**, because putting it there is the
  cheapest action for the person placing the rule, and the cost lands on every later session
  instead. That asymmetry is why the layer needs a hard budget rather than a guideline: keep the
  memory index at one line per fact, and keep `@import`ed files short enough to reread.

A carrier that "always pays" pays again after every compaction: compaction summarizes the
conversation but re-delivers the whole always-loaded layer, so a session that compacts three
times pays that layer four times. On a fan-out of N subagents it is paid N+1 times, since each
subagent inherits both `CLAUDE.md` levels and every bare `@import` reachable from them.
