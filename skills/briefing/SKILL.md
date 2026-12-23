---
name: briefing
description: "Briefing: any text for a reader who was not in the conversation — a collaborator, a reviewer, the user a week later — so they can act without it. Branches: compressing a body of work (research, sessions, a run of PRs) into one file; a PR or issue comment, review request or message that hands findings to another person; grill prep. Trigger: 'выжимка', 'сводка', 'отчёт о работе', 'объясни для коллеги', 'отправь ему', 'чтобы я потом вспомнил'."
---

# Briefing

A briefing is written for a reader who was not there. It carries the work's findings, and it
also tells the reader why the work happened and what each piece is for. Without that, the reader
cannot tell which fact bears on which question.

Every briefing has this reader, whoever reads it:
- a collaborator joining a grill;
- someone the findings are shared with;
- the user a week later, who has forgotten what was studied and what came of it.

One process serves all of them. Only the reader's **job** changes: decide, understand, continue
or recall.

The failure this skill exists for: a **dump**. A dump lists findings and numbers in the order the
work produced them. Each line is true, and none says what it is for. The author reads a dump
fine, because the purpose is in the author's head. Everyone else, the author included a week
later, has to rebuild that purpose and usually cannot.

## Steps

### 1. Pin the reader and the job

At the top of the file, write two lines:

- **Reader.** Name them and say what they already know: the project, the codebase, the people.
  Then say what they do not know: the conversation, the terms coined in it, why the work started,
  what the numbers are measured against. "The user in a week" is a reader too. They know the
  project and have lost the thread.
- **Job.** Say what the reader must be able to do once they finish reading. For example: argue
  each option at the grill, decide whether to adopt X, or pick the work up where it stopped.

Done when both lines are in the file and the job names something the reader does, not something
they "understand".

### 2. Map every finding to a question

List the questions the work answers or the decisions it feeds. Each question gets one line, worded
the way the reader would ask it. Then go through the source material, finding by finding, and give
each finding one of these:

- **a question it serves**. The finding stays and is filed under that question.
- **context the reader needs to read the others**. It goes to *How things are now* or *Words*.
- **neither**. Cut it, or leave it behind a link to the full source.

To compress, drop findings. Shortening every finding instead produces a smaller dump.

The baseline in step 3 often needs sources beyond the work itself: the project's rules, its
decisions, its own measurements. Read them too; they count as sources.

Done when every finding in the source has one of the three outcomes. The cut list, grouped with
one reason per group, and the list of sources you read go into the delivery message (step 5), not
into the briefing.

### 3. Write in this order

1. **The short version.** What this is about, in plain words, and why it exists now. What the
   reader should read and what they can skip. What came out of it: the conclusions, stated as
   conclusions, not as a list of topics.
2. **The questions.** One row per question from step 2. Each row says where in the file the data
   for it lives.
3. **How things are now.** The baseline the reader needs before any finding makes sense:
   - the current rules and setup;
   - who decides what;
   - the numbers our own side measures.

   This section answers the question "compared to what?" for every number below it. If the
   reader already lives inside the baseline, keep the section short; never drop it.
4. **Words.** Every term the reader could not know, defined in a line. A term that sounds like
   one of the reader's own terms but means something else is marked as such ("X is not our Y").
5. **Sections.** One per topic. Each opens with a **Why** line: which question the section
   serves, and what it changes for the reader. Findings follow.
6. **Open and where to dig.** What stayed unresolved, and links to the full sources and to the
   claim or line each number came from.

Three rules hold across every section:

- **Numbers.** A number appears with its baseline and its direction: what it is compared with,
  and which option it argues for or against. "9 % of checkouts fail" alone is a dump line. "9 %
  of checkouts fail, against 3 % last month; most stop at the card form, so a faster page would
  not have saved them" is a briefing line. A count that illustrates a finding takes the
  finding's direction. A number that cannot be given a direction is cut or moved behind a link.
- **Voice.** Write to the reader in their language and in their project's words. Keep the
  author's working vocabulary out of it; where a coined term is unavoidable, it goes in *Words*.
- **Whose claim.** "What this means for us" is the point of a *Why* line, and the author writes it.
  Where it goes past what the sources say, mark it as the author's inference.

Done when the file follows the order above and every section has its *Why* line.

### 4. Cold read

Dispatch a fresh subagent with an explicit `model` (`sonnet` reads the way an outsider does). It
gets the file path and the reader line from step 1, nothing else: no conversation, no summary, no
hint of what the file is meant to say. Ask it to answer, from the file alone:

1. What is this about, and why was it written now?
2. What am I, the reader, supposed to do with it?
3. For each section: what is it for?
4. For each number: what is it compared with, and what does it argue?
5. Which words or references did you not understand?

Compare the answers with what you meant. Wherever an answer is wrong or empty, or the reader
reports an unknown word, the section behind it is a gap. Fix the section, then run the cold read
again with a new subagent: the old one has already read the previous version.

A strict reader always lists some words under 5. Sort each one:
- **Blocking.** The reader needs the word for the job, or to read a *Why* line or a number. Define it,
  or rewrite the passage without it.
- **Detail.** It is a name inside a finding that the job does not depend on, such as a tool, a
  vendor or a source behind a link. It may stay.

Done when a fresh reader answers questions 1–4 correctly and nothing under 5 is blocking. Stop
after three rounds. If gaps remain, list them in the delivery message rather than shipping them
silently. In the delivery message, also report the cold read: how many rounds it took and what
changed.

### 5. Deliver

A briefing is a **message** to a person. It is read once, by the reader named in step 1. It is
not a project artifact, so it stays outside every git checkout and goes through no commit or PR.
Write it to `~/briefings/<project>/<date>-<topic>.md`, or to the place the user names. Then hand
it over with `SendUserFile`, and the user forwards it. A subagent that wrote the briefing returns
the path to the agent that dispatched it, and that agent sends the file.

When the reader gets it as a PR or issue comment, posting the comment is the delivery: the file in
`~/briefings/` stays its source, and a revision edits the same comment from the revised file.

The **delivery message** goes with the file, to the user or to the dispatching agent. It holds the
sources read, the cut list from step 2 and the cold-read result from step 4.

The repo keeps the sources the briefing was compressed from: reports, plans, decisions. A plan in the
repo points at those sources, not at the briefing. A start prompt for another session is a one-off
message too: it stays outside git and points at the sources. The briefing was written for a person and drops what an agent would need to check a claim.

When the job is the user's own recall, the conclusions go into memory by the usual memory rules.
The briefing file is the long read behind them.

Revising a briefing means revising the file outside git and sending it again.
