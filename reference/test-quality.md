# Test quality

Pull-only. Lives at `~/.claude/plugins/marketplaces/jarvis/reference/test-quality.md`, **not** `@import`ed. Read it
before you add, change or delete a test, and before you review one. `/implement` makes that
read a step (step 3, gate in its `TESTING.md`) and `/diagnose` Phase 5 points here. A headless worker
has no user-level layer, so a repo with one carries its own short copy in its rules file.

Written 2026-09-30 from an audit of existing tests. Every rule below has a defect class behind it
that a green CI and a review had let through.

One question decides every case: **would this test go red if the behaviour it is named after
broke?** A test that stays green in that case is worse than no test — it is counted as coverage.

The examples are pytest's. The rules hold in every runner: `skip:` in Dart, `@Ignore` in
Kotlin and `it.skip` in vitest are `skipif`; `throwsA(isA<X>())` with no `.having(...)` is a
bare `pytest.raises(X)`.

## Before adding a test

- **Find the neighbour first.** If an existing test already goes red, for the same claim, on
  the mutation you are about to guard, do not add a second one (the probe below is where
  this shows: run the whole test file under your mutation, not the one test). If yours would
  also catch a mutation the older one survives, put that assertion into the older test
  instead. An invariant over a set of files (every workflow
  pins its actions, every migration declares its index) is one test that walks the set, not a
  copy per file — copies leave the files nobody copied it for unguarded.
- **Not every acceptance criterion is a test.** Some are verified by a command's output. A
  one-off static fact (a symbol removed, a file renamed, a value changed once) can be
  verified by reading; behaviour cannot, and neither can a property that has to keep holding
  after this PR (every future file obeys it) — that one needs a check that stays, a lint
  over the set. Say which in the PR. Writing a test so that the bullet "has one" produces
  the tests listed in the next line.
- **Never write** (the two bullets after this one are the exceptions): a test that a file
  exists or a symbol imports (every neighbour already fails with the same cause); a
  constructor-or-getter echo; a constant compared with the expression that defines it; a pin
  on the wording of prose, on the source text of one production function, or on an artifact
  that can no longer change (an applied migration); a test whose only claim is that a call
  does not raise; a test added to reach a count or because "every source file has a test
  file".
- **A literal pin is a real test when the literal is the contract**: a URL, a header, a
  message another program parses, a string the user reads, a default or limit a recorded
  decision fixed, the canonical member list of a closed set. Cite the issue, or the external
  spec the literal comes from.
- **Two more that are real tests.** A lint that bans or requires a construct across the whole
  tree (no call site bypasses the safety wrapper) — it walks the set and goes red on a
  planted violation. A "does not raise" test when raising is what the broken behaviour does
  (a second `stop()`, a load of every configured key) — the probe shows it — or when it is
  the accepting half of a limit with its rejecting half next to it.
- **One data-lint is one test.** A schema rule over N entries is a loop that collects every
  failing entry and reports them in one failure, not N parametrized items.

## The oracle

- **The expected value is independent of the code under test.** A literal you worked out, not
  a constant imported from the module, and not the production code's steps written out again
  inside the test file. For a workflow, SQL policy or shell script this means: execute or
  parse the real artifact. A Python re-creation of it tests the re-creation. The one case
  where both sides come from production is parity between two artifacts that must agree (a
  client and its fake, a default and the example file that documents it).
- **Which members to check goes the other way: take it from production.** When a test walks
  a set (the route table, the list of sources, the registered gates), the membership is read
  from the real code, never kept as a hand-written list — the list stops matching the day
  someone adds an entry. This is about which members, not about values: what each member
  must equal (a URL, a limit, a message) stays a literal, per the bullet above. A closed set
  whose membership is itself the contract (the protected paths, the required checks) keeps
  its literal member list next to the walk — read from production alone, a dropped member
  just shortens the walk.
- **It must fail when the code under test does nothing, or does the nearest wrong thing.**
  As the test's claim, `>= 1`, `is not None`, `isinstance`, `len(x) > 0`, a bare return
  code, `result is True` from a canned reply, `a or b`, and an `in` / `startswith` /
  `match=` whose substring another outcome also produces are true in more than one outcome.
  Assert the value. (The same checks are right as a guard in front of a loop — see *No
  assertion that may never run*.)
- **The tolerance is narrower than the effect.** `approx(abs=5)` on a quantity the behaviour
  moves by 2 asserts nothing.
- **A substring of a whole file is not an oracle** when the string can occur somewhere else
  in the file (a comment, another job, another statement). Parse, then look at the node.
- **Everything the test's name claims is asserted.** If the body checks less, finish the
  body. Renaming the test down to what the body checks is allowed only if the renamed test
  still passes the one question.
- **No assertion that may never run.** An `assert` under `if`, inside a `for`, or in a
  callback needs an unconditional assertion before it that the branch is taken, the
  collection is non-empty, the callback was called.
- **A rejection test trips exactly one limit and names it.** `pytest.raises(X, match=...)` or
  the error code — a bare exception type is satisfied by the wrong rejection. Every other
  input stays inside its limits.
- **Do not seed with the answer.** A solver started at the expected result, a fixture that
  already holds the output, a mock whose canned return is the expected value: the code under
  test can be a no-op.
- **Exercise production code.** A test that only calls its own fake tests the fake.
- **Hermetic.** No dependence on the developer's environment variables, home directory,
  clock or network unless that is what is under test.
- **It must run in CI.** No `importorskip` / `skipif` on something CI does not install (a
  skip whose condition is false in the CI job — a platform the job does not run on — is
  fine), no fixture that turns a setup failure into a skip, no non-strict `xfail` (it passes
  silently once fixed). An exception in a thread or subprocess must reach the test. A suite
  no CI job runs is not a suite.

## Mutation probe

- **Every new or changed test, in every mode** — not only TDD, not only one per acceptance
  criterion.
- **Mutate the production artifact.** Not the test, not a copy of the logic that lives in the
  test file. If the logic exists in two places (twin suites in two languages, a workflow and
  the script it calls), probe each. For a data-lint the artifact is the data: plant one
  violating entry. For an artifact that cannot run locally (a workflow, a policy on a hosted
  database), mutate the file the test reads; a test that does not read the real file has no
  probe, and that is the finding.
- **Red-before-the-change counts as the probe only when the red was the test's own assertion
  seeing the wrong value.** A regression test that failed that way before a fix has its
  probe. One that failed on an exception the bug threw on the way, an import or a missing
  symbol has proved nothing about its assertion: it gets a probe once the code runs. Where
  raising is itself the behaviour in the test's name (a does-not-raise test, a crash bug, a
  rejection), that exception is the wrong value, and the mutation is the edit that brings
  it back or takes it away.
- **The mutation is the smallest edit that breaks the behaviour in the test's name while the
  code still runs**: a wrong value, a flipped condition, a swapped order, a dropped branch.
  Deleting the function, adding a `raise` or breaking an import turns every test red,
  including the ones that assert nothing — it does not count. One mutation per claim in the
  name.
- **Record it:** `<production file>:<line> <mutation> → <test> red`. One line per distinct
  mutation, listing the tests it turns red, is enough; one mutation offered for tests that
  claim different behaviours is not. For a probe that is not a line edit (an environment
  variable, a missing file) write the change in place of the line. A pass count is not
  evidence of anything; do not offer one as such.
- **A probe that stays green is a finding.** Fix the test or delete it — do not ship it.
  A test that has no probe to run gets a line saying so in place of the probe line, never
  an invented one: `no probe — <test>: <what it cannot catch>` for a test a gate forces
  (*When the repo's own rule disagrees*), `not probed — <why>` where the artifact is
  off-limits to the run or the test is skipped on this platform; that probe falls to
  whoever merges.
- **A fixture edit is probed once, through the fixture.** Mutate the code path the fixture
  exists to reach and list which of its tests go red; the ones that stay green are what to
  look at. The same mechanical edit repeated across tests (a rename, a moved import path)
  is likewise probed once, through the code it points at.
- **The probe has a second half: the test runs in CI.** Before the push, run the touched
  tests with the runner's skip report (`pytest -rs`): none skipped, except a skip whose
  condition is false in the CI job — name it. A skip condition on a dependency means
  checking that the CI job installs it; if it does not, the test is not done. Before the
  merge, read the summary line of the PR's CI run on its current head (`gh run view <id>
  --log`, the line with `N passed`) against the base branch's latest: passed moved by the
  diff's net change in collected items (added minus removed; a parametrized test is one
  item per case), skipped is not above the base's. In a job matrix a named platform skip
  raises skipped in the job where its condition is true; the test must pass in another job.
  A test that by design runs only outside PR CI (a nightly marker) names that job in the PR.
  Whoever cannot see the CI run (an unattended worker, a session that does not merge) writes
  "CI run not checked for skips" in the PR, so the check falls to whoever merges.

## When you change production code

- **Tightened a limit, changed a default, added an early exit, edited a fixture?** Re-run the
  question on the existing tests that reach the changed code — grep the test tree for the
  changed symbol, the limit's name, the fixture's name and the exception type or error code
  the changed limit raises (a test can reach a limit through a bare literal and name
  neither); those are the candidates. A
  rejection test may now be rejected for the new reason and no longer guard the old one; a
  fixture may no longer reach the code path at all. Repairing such a test is in scope of the
  PR that broke it.
- **Moved logic?** Move its tests with it, delete the pins on the place it left, and probe the
  moved tests against the new location — a test still patching the old path passes against
  nothing.
- **Fixed a test in one twin suite?** Fix the other in the same PR.

## Deleting a test

Name the kept neighbour that goes red for the same cause — with the mutation that reddens
it, in the same line format; "covered by X" without one is a claim — or the reason the test
could not fail, or the *Never write* class it falls in (a prose pin does go red, on a
rewording nobody needs caught). A test that records a past regression is not deleted
without one of the three. If the deletion leaves production code with no test at all, say so in the PR: that is
a finding to file, not a reason to keep a test that cannot fail.

## When the repo's own rule disagrees

Where the repo's rule asks for more than this file (a higher bar on the same test), it wins.
Where it asks for something this file rules out (a test file per source file, a copy of the
logic inside the test), that is not a licence. Write the stronger test if one is possible.
If not, and nothing enforces the repo's rule, do not write the filler: say in the PR that
the rule was not followed and why. If a gate enforces it (a convention test that fails
without the file), write the least the gate accepts, state in the PR what that test cannot
catch, and file the gate as a finding.

## What this file cannot do

It reaches the author at write time. These classes are invisible to any authoring rule and
belong to a gate, a review prompt or a periodic audit (carrier order:
`baseline-carriers.md`; jarvis tracks the decisions in jarvis#1948):

| Class | Why prose cannot hold it | Carrier |
|---|---|---|
| Assertion that never executes | the author believes the branch is taken | CI: coverage over `tests/`, fail on unexecuted `assert` lines |
| Test dead in CI (skipped, never collected, path filter misses it, suite wired to no job) | it is green locally | CI: skip budget; strict `xfail`; path-filter test |
| Fixture went dead under a later PR | the later PR's author never opens the old test | the coverage check above; periodic audit |
| Duplicate across PRs | each PR is clean on its own | periodic audit, run with the one question above — "is this test reasonable" rates a mirror KEEP |
| Probe missing, or recorded against the wrong side | looks like evidence | CI check on the PR body: a probe line per added test, naming a non-test file; review prompt reruns one |
| Review bot under-reports test defects | confidence threshold, summarising instead of probing | review prompt |
| PR the review workflow cannot review | the gate did not run | draft + human read (`merge-gates.md`) |
