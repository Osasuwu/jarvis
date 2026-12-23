# /grill — the Phase 2 checks

The bodies of three Phase 2 checks. SKILL.md Phase 2 keeps one line for each at its step, saying when it fires and that it runs before the lock; read the section here then.

## Decision-time check

**Decision-time check — gate, credential, live system.** When a recommended option touches a gate in the system under discussion (a merge gate, a required check, a guard hook, a review, a permission or tool grant), a credential, or a live system (anything running that people or other systems depend on), the recommendation carries two lines in the same question or option text the user chooses from: a Phase 2 question and a Phase 3 D cluster alike, and the recommended option's `description` when the question goes through `AskUserQuestion`. On a you-first question both lines come with the recommendation shown after the answer, and the user revises or keeps their answer with them in view.

- **Strongest objection**: the steelman of the case against the recommended option, in one sentence. The user reads it before choosing, in addition to the decision-log `counter:` written after the lock.
- **Deciding fact**: the one fact that flips the recommendation if it is false, with its source: `file:line`, a command and its output, or an issue or PR read this turn. A fact carried from earlier in the session or from memory is re-read before the question goes out. One that cannot be read now is marked `unverified`, and the option names the alternative the recommendation flips to if the fact is false.

The question goes out once its recommendation shows both lines, the fact with its source. Basis: a retrospective on past decisions found consequential locks that had gone out without their strongest objection, and recommendations resting on a fact nobody had checked.

## Adoption check

**Adoption check — gate or discipline.** When the decision under discussion introduces a gate or a discipline (a gate is a check, hook, guard, required status or review step that can block work; a discipline is a rule, checklist, skill step or habit that agents or people are expected to follow) and names no adoption signal, ask it as a Phase 2 question: what is the usage signal (something countable that a reader can see in the repo, the tracker or the journal), by what check date is it read, and who reads it. The answer goes into the decision: the log entry's `predicts:` when the signal is checkable from the repo, CI or the journal by its date. The decision does not leave Phase 2 without either an answer or the user's recorded statement that no signal can exist, and why. A gate that nobody can see being used is how a rule becomes shelfware. `/to-tickets` §3c puts the same requirement on the slice that builds it as an adoption AC.

## Predicts check

**Predicts check — at the lock.** Before a decision-log entry is written, ask: if the chosen option is wrong, what in `predicts:` comes out false by its date? Name the observable (a repo state, CI result or journal line the date can check). A prediction that comes true whether or not the choice was right, such as "the PR merged" or "the rule was followed", measures the plan's execution; rewrite it until some observable falsifies it. When nothing can, the entry carries `predicts: none (<why>)`. Start from the Phase 1 answer to "what would change your mind". A repo-journal file carries the prediction in the section its `README.md` gives for it. Basis: a retrospective found entries whose `predicts:` held either way.
