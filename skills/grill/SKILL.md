---
name: grill
description: "Before a decision that is costly to undo, that only the user can answer, or that overturns one they recorded: questions to the user, a critic, a recorded answer. Or to stress-test a plan. Trigger: 'грилл'. A search task (only a measure and a target, no criteria for the solution) ends in a search plan, not a design."
effort: xhigh
---

# Grill

The conversation in which the user makes a decision. What holds for every decision, with a grill or without one, is `CONDUCT.md` § Decisions: the search for earlier decisions, the premise check, how a question to the user is put, the measurement that comes first when a number is unknown. Where that section is not loaded, these four still hold: search the project's decision records first; open the file or run the command behind each claim; a recommendation about a gate, a permission, a credential or a live system is shown with its strongest objection and the fact that would turn it; when the choice turns on an unknown number, lock only its measurement and the threshold that says go or stop.

1. **Prepare.** Search and check as that section says; read a file over 20 KB by its sections, not whole. Already decided → show where, and end here.
2. **The pain first.** What hurts, what happens if this is never done, and is it the problem itself or a number standing in for it? Within one branch of the design, no *how* question goes out beside an unanswered *why*.
3. **Ask in rounds**, not one by one: up to four numbered questions whose answers do not wait on each other. Options stand in neutral order with none marked as recommended, and one of them is "I don't know, dig into it", in the user's language. Your recommendation comes after the answer; where it differs, say why in one sentence and let them revise. Journal what a round settled as it closes, by `CLAUDE.md` § Memory or in the decision record the project keeps: a long grill gets compacted, and what was not written is lost. What only refines a settled shape you decide yourself and list in step 7.
4. **On "I don't know"**, work a solution out yourself, send it through step 6, and show the user the solution with the objections to it.
5. **A second round** only when an answer changed the frame or opened a new large question. An answer that contradicts an earlier one reopens it: say so, and settle which holds.
6. **The critic.** Send the decision to the `jarvis:critic` agent, as its description says, with the paths of sibling repos on this disk that hold the same rule or gap, and an `Output:` path: the project's place for design records, or outside the checkout when the repo is public. File missing or empty → send it again; never rebuild a verdict from the chat. Show the user every finding it marks `main`, unfiltered: you wrote what it criticises. Nothing is locked until they have answered each of those; for every other finding, say in a few words what you did with it.
   - **«полный»** (or "full") from the user, and only from the user: the same call with `Mode: full`. The critic goes through the plan part by part, by the grid in [FULL-PASS.md](FULL-PASS.md), and returns up to twelve causes; show the whole list. On a plan that takes weeks, say once, beside your last question, that this pass exists.
7. **Close in one message**: what the user decided, what you decided for them to overturn, the acceptance criteria. After their yes, journal what is not yet journalled, then write the result into the issue. The file holds `## Decisions` and `## Acceptance criteria`; the script updates those sections of the issue and takes `needs-grill` off:

   ```bash
   python "${CLAUDE_SKILL_DIR}/close_issue.py" --repo <owner/repo> --issue <N> --file <result.md>
   ```

   The user left before the yes → journal what they did decide, and do not run the script: the label stays.

**A search task** has a measure and a target, and nobody can write acceptance criteria for the solution: "improve X", "find a solution to X". It ends in a search plan, written by [SEARCH-PLAN.md](../experiment/SEARCH-PLAN.md), which stands where the criteria stand: the critic sees it, and it goes into the issue as `## Search plan`.

**A plan that rests on an empirical run** (a measurement, a benchmark, a field trial) sends the run through the [`experiment`](../experiment/SKILL.md) skill; its axes, thresholds and sample size are not asked here.

**Nobody there to answer**, or no Agent tool to call the critic with (a grill inside a subagent): prepare the questions, the proposal and, where you can, the critique, and hand them back. Never answer for the user, and never lock a decision the critic has not seen.
