"""Contract fixture: /implement reviews a held PR before it hands it over.

Before that, step 6 ran for LOW and MEDIUM only: a HIGH or CRITICAL run went from step 5 straight
to step 8, so the person got the riskiest PRs with no review round behind them, while LOW ones got
two or three. The held PR is the one a person reads, so it must reach them reviewed, with the
round's findings and answers in its body.

Each test reads skills/implement/SKILL.md and goes red when one sentence slips back: step 6 limited
to LOW and MEDIUM again, a hold sentence ending the run before step 6, a HIGH stop sent to step 7,
or the held state line losing the review reason.

A bot can also answer without judging the code (#471): a verdict that is red because of which files
the PR changes and sends it to a person, or no verdict at all. Neither turns green on a fix, so the
last tests here go red when step 6 lets either one start fix rounds, end a held run as not
converged, or send a LOW or MEDIUM run on to a merge.
"""

from __future__ import annotations

import re
from pathlib import Path

IMPLEMENT = Path(__file__).resolve().parents[1] / "skills" / "implement" / "SKILL.md"


def _text() -> str:
    return IMPLEMENT.read_text(encoding="utf-8")


def _section(start: str, end: str) -> str:
    text = _text()
    i = text.index(f"\n{start}\n")
    j = text.index(f"\n{end}\n", i)
    return text[i:j]


def _step5() -> str:
    return _section("## 5. PR", "## 6. Review")


def _step6() -> str:
    return _section("## 6. Review", "## 7. Merge by repo state")


def _item(step: str, head: str) -> str:
    m = re.search(rf"^\d+\. \*\*{re.escape(head)}.*$", step, re.MULTILINE)
    assert m, f"step 6 item {head!r} is missing"
    return m.group(0)


def _sentences(prose: str) -> list[str]:
    return re.split(r"(?<=[.:])\s+(?=[A-Z])", prose)


# A sentence that ends the run on the hold names `held_for_human` or calls the stop the hold.
HOLD_END = re.compile(r"`held_for_human|is the hold\b|ends? (?:the run )?on the hold\b")
# One stop stays outside step 6 by design:
# the local pass meeting a draft someone else holds (that draft is the manual hold, never the
# run's own PR; pinned by tests/test_implement_local_pass.py).
EXEMPT = ("draft held by <login>",)


def test_step_6_runs_at_high_and_critical() -> None:
    step6 = _step6()
    assert "LOW and MEDIUM only" not in step6, "step 6 is limited to LOW and MEDIUM again"
    assert re.search(r"runs on every PR[^.]*HIGH and CRITICAL", step6), (
        "step 6 must say it runs on every PR the run opens, HIGH and CRITICAL included"
    )


def test_no_hold_ends_the_run_before_step_6() -> None:
    text = _text()
    inv6 = re.search(r"^6\. \*\*HIGH or CRITICAL risk is a hold\*\*.*$", text, re.MULTILINE)
    protected = re.search(r"^- \*\*Protected files\*\*.*$", text, re.MULTILINE)
    assert inv6 and protected
    scope = [inv6.group(0), protected.group(0), _step5()]
    checked = 0
    for prose in scope:
        for sentence in _sentences(prose):
            hit = HOLD_END.search(sentence)
            if not hit or any(e in sentence for e in EXEMPT):
                continue
            checked += 1
            assert "step 6" in sentence[: hit.start()], (
                f"this sentence ends a HIGH/CRITICAL run on the hold before step 6: {sentence!r}"
            )
    # invariant 6, the protected-files bullet, the route line, the rules-file hold, "Neither"
    assert checked >= 5, f"expected the hold sentences to be found, checked {checked}"


def test_step_6_limit_counts_high_and_critical_rounds() -> None:
    limit = _item(_step6(), "Limit")
    assert re.search(r"\bHIGH \d+", limit) and re.search(r"\bCRITICAL \d+", limit), limit


def test_round_3_starts_only_on_a_code_fix_and_its_absence_is_no_failed_review() -> None:
    """The limit on round 3. Without the stop's half, every PR that skips round 3
    would end `held_for_human` as not converged and land on the owner."""
    limit, stop = _item(_step6(), "Limit"), _item(_step6(), "Stop")
    assert re.search(r"Round 3 runs only when the commits after round 2 changed code", limit), limit
    assert "neither `.md` text nor a test" in limit, limit
    skipped = re.search(
        r"changed no code by item 4's check[^→]*→ the same stop as a round with nothing open.*",
        stop,
    )
    assert skipped and "not read by a round" in skipped.group(0), stop
    assert re.search(
        r"Any other end with no further round[^→]*code no round has read[^→]*→ fix", stop
    ), "unread code past the limit is held, at LOW too"


def test_step_6_stop_sends_high_and_critical_to_step_8_never_7() -> None:
    stop = _item(_step6(), "Stop")
    to8 = [s for s in _sentences(stop) if "HIGH or CRITICAL" in s and "step 8" in s]
    assert to8, f"step 6's stop must send a HIGH or CRITICAL run to step 8: {stop!r}"
    for sentence in re.split(r"[.;]\s+", stop):
        if "step 7" in sentence and "never step 7" not in sentence:
            assert "LOW or MEDIUM" in sentence and "HIGH" not in sentence, (
                f"only a LOW or MEDIUM run goes on to step 7: {sentence!r}"
            )


def test_step_6_stop_keeps_the_runs_own_hold_reason() -> None:
    stop = _item(_step6(), "Stop")
    assert re.search(r"`risk <(?:HIGH\|CRITICAL|tier)>`", stop), stop
    assert "`protected change`" in stop, stop
    assert "review not converged after <k> rounds" in stop, stop


def test_review_section_is_written_into_the_pr_body() -> None:
    step6 = _step6()
    assert "`gh pr edit" in step6, "step 6 must write `## Review` into the PR body with gh pr edit"
    edit = [s for s in _sentences(step6) if "`gh pr edit" in s]
    assert any("held" in s for s in edit), f"the held PR's body gets the review too: {edit}"


def test_held_state_line_allows_the_review_reason_on_a_hold() -> None:
    states = re.search(r"## Terminal state line.*?```\n(.*?)```", _text(), re.DOTALL)
    assert states, "the terminal state block is missing"
    held = [ln for ln in states.group(1).splitlines() if ln.startswith("STATE: held_for_human ")]
    assert len(held) == 1, held
    hold = re.escape(
        "<risk <HIGH|CRITICAL> | protected change>[ — review not converged after <k> rounds"
    )
    assert re.search(hold + r"[^\]]*\]", held[0]), held[0]
    # step 6's unreadable-findings stop is reachable on a hold too, so it has a slot in both forms
    assert held[0].count("review findings unreadable: <where they are>") == 2, held[0]


# --- a head whose bot verdict names no finding (#471) -----------------------

BOT_KINDS = ("routing verdict", "no verdict", "verdict unread")


def _no_finding() -> str:
    step6 = _step6()
    i = step6.index("**A head whose bot verdict names no finding.**")
    return step6[i : step6.index("\nA **round** is", i)]


def test_a_verdict_that_names_no_finding_gets_an_own_review_and_no_fixes() -> None:
    rule = _no_finding()
    assert "no fix commit is pushed against them" in rule, rule
    for kind in BOT_KINDS:
        assert f"- **{kind.capitalize()}**: " in rule, f"{kind!r} is not defined: {rule}"
    assert re.search(r"as in a repo with no review bot[^\n]*`/code-review`", rule), rule
    assert "items 3 to 5 read the repo as one without a bot" in rule, rule


def test_a_verdict_that_names_no_finding_is_told_from_its_neighbours() -> None:
    """A green verdict, a review still running and a blocking verdict each keep their own path."""
    rule = _no_finding()
    assert "A green verdict is never one of them" in rule, rule
    assert re.search(
        r"still queued or running[^\n]*is waited for first[^\n]*`timeout-minutes`", rule
    ), rule
    assert re.search(
        r"red names no finding for any other reason[^\n]*evidence is missing, expired, invalid",
        rule,
    ), rule
    assert (
        "known to be blocking whose findings cannot be read is the stop above, never this" in rule
    ), rule


def test_such_a_head_is_held_at_every_tier_and_never_reads_as_not_converged() -> None:
    stop = _item(_step6(), "Stop")
    ends = [s for s in _sentences(stop) if s.startswith("On a head with a `Bot:` line")]
    assert len(ends) == 1, stop
    assert "step 8 at every tier, never step 7" in ends[0] and "`held_for_human`" in ends[0], ends[
        0
    ]
    assert "never by the not-converged reason" in ends[0], ends[0]
    unread = re.search(r"Any other end with no further round[^→]*→", stop)
    assert unread and re.search(r"not green \([^)]*`Bot:` line is not that\)", unread.group(0)), (
        stop
    )


def test_the_owner_sees_what_the_bot_left_open() -> None:
    kinds = "<" + " | ".join(BOT_KINDS) + ">"
    assert f"`Bot: {kinds} — <why>`" in _no_finding()
    text = _text()
    held = re.search(r"^STATE: held_for_human .*$", text, re.MULTILINE)
    assert held and held.group(0).count("<bot>") == 2, (
        "alone at LOW or MEDIUM, after the reason at HIGH"
    )
    assert f"`<bot>` is `bot: {kinds}`" in text
    # A verdict that lands late lifts the hold, not the findings of the run's own rounds.
    assert re.search(
        r"takes the `Bot:` line away[^\n]*own rounds, which stay open until answered", _no_finding()
    )
    # An approval must not merge a PR whose verdict nobody read.
    arm = re.search(r"cases skip that call: [^\n]*", _step5())
    assert arm and "a head with a `Bot:` line" in arm.group(0), arm
