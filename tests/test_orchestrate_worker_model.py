"""Contract fixture: /orchestrate's worker model and merge step.

A PM run rooted inside a repo worktree used to fall back, without saying so, to one serial worker
slot in the PM's own worktree; runs pushed to one repo without announcing each other; and PRs the
repo's rules let an agent merge waited for the user. The redesign: every worker is a `start_session` in its own worktree, the kickoff looks for another live run on
the same repo, the PM merges what the repo's rules allow and archives a worker session only after
its post-merge check.

Each rule is checked inside the section that carries it, so the same words elsewhere in the file
do not satisfy it. The literals are the contract: tool names and arguments the PM calls, the
`run ended` marker one step writes and another reads, the placeholders the PM fills.
"""

from __future__ import annotations

import re
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1] / "skills" / "orchestrate"
SKILL = SKILL_DIR / "SKILL.md"
WORKER_RULES = SKILL_DIR / "WORKER-RULES.md"
LEDGER = SKILL_DIR / "LEDGER.md"
# Detail moved out of SKILL.md: § 1's steps to KICKOFF.md, § 3's vehicle to DISPATCH.md.
KICKOFF = SKILL_DIR / "KICKOFF.md"
DISPATCH = SKILL_DIR / "DISPATCH.md"
# § 5's post-merge check and archive sweep moved to MERGE.md, invariant 7 to STANDING.md.
MERGE = SKILL_DIR / "MERGE.md"
STANDING = SKILL_DIR / "STANDING.md"
# § 7's marker detail is END.md § 7's.
END = SKILL_DIR / "END.md"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    start = text.find(heading)
    assert start != -1, f"section missing: {heading}"
    level = len(heading) - len(heading.lstrip("#"))
    rest = text[start + len(heading) :]
    nxt = re.search(rf"^#{{1,{level}}} ", rest, re.MULTILINE)
    return rest[: nxt.start()] if nxt else rest


def _flat(block: str) -> str:
    return " ".join(block.split())


def test_dispatch_starts_every_worker_as_a_session_in_its_own_worktree() -> None:
    block = _flat(_section(_text(SKILL), "## 3. Dispatch"))
    vehicle = _flat(_section(_text(DISPATCH), "## 3. Vehicle"))
    assert "[DISPATCH.md](DISPATCH.md) § 3. Vehicle" in block, (
        "§3 must point at the vehicle's arguments"
    )
    assert re.search(r"`start_session`.*`use_worktree: true`", vehicle), (
        "§3 must start each worker with start_session in its own worktree"
    )
    assert "`initiation: user_asked`" in vehicle, (
        "a card (offer/own_initiative) waits for a click; the mandate is the user's ask"
    )
    # The old vehicle's call: an Agent of subagent_type general-purpose. The section may still
    # say that no Agent is a vehicle; it may not give the arguments to start one.
    assert "`general-purpose`" not in block + vehicle, (
        "§3 still specifies a background Agent as a worker vehicle: two worker models"
    )
    # The app refuses a start on a turn an automated event started; such turns propose instead.
    assert "`<side-sessions-event>`" in block, "§3 must name the only non-user turn that may start"
    assert "`initiation: own_initiative`" in block, "§3 must say what a refused-turn wake does"


def test_the_one_waker_rule_stays_in_skill_md() -> None:
    # The waker command and the wake checklist live in DISPATCH.md § 6, but the rules that
    # bind between wakes must load with the skill: after a compaction or on §8's "Arm the waker
    # (§3.6)" the PM may act from SKILL.md alone.
    dispatch = _section(_text(SKILL), "## 3. Dispatch")
    start = dispatch.find("6. **Wakes.**")
    end = dispatch.find("7. **", start)
    assert start != -1 and end != -1, "§3 has no step 6 Wakes"
    step = _flat(dispatch[start:end])
    for rule in (
        "Keep exactly one, fresh: at the start of every wake `TaskStop` the running one",
        # Which clocks, and why not them, stay beside the rule.
        "No other clock: `ScheduleWakeup` belongs to `/loop` and `Monitor` dies every 30 minutes.",
        "CI is never polled;",
    ):
        assert rule in step, f"§3.6 lost a waker rule: {rule}"


def test_no_same_repo_serial_fallback_is_left() -> None:
    for path in (SKILL, WORKER_RULES):
        text = _text(path)
        leftovers = [
            s
            for s in ("<pm-worktree>", "<pm-repo>", "Repo-rooted fallback", "single slot")
            if s in text
        ]
        assert leftovers == [], f"{path.name} keeps the serial same-repo mode: {leftovers}"


def test_worker_rules_isolate_each_worker_in_its_session_worktree() -> None:
    block = _flat(_section(_text(WORKER_RULES), "## Isolation"))
    assert "`start_session`" in block
    assert "git switch -c claude/pm-<slug> origin/<default-branch>" in block
    assert "gh repo clone" not in block, "a worker no longer clones its target repo"


def test_kickoff_checks_for_a_live_run_on_the_same_repo_before_dispatching() -> None:
    text = _text(SKILL)
    kickoff = _section(text, "## 1. Kickoff")
    live = kickoff.find("**Live runs.**")
    say = kickoff.find("**Say it once and go.**")
    assert live != -1, "§1 has no live-run step"
    assert say != -1
    assert live < say, "the live-run check must come before the kickoff message and dispatch"
    step = _flat(_section(_text(KICKOFF), "## 3. Live runs"))
    assert "[KICKOFF.md](KICKOFF.md) § 3. Live runs" in kickoff[live:say], (
        "§1.3 must point at its detail"
    )
    # Two signals: this device's ledgers that never wrote the end marker, and open PM branches
    # on GitHub, which other devices' runs push too.
    assert "run ended" in step and "claude/pm-" in step
    assert "KICKOFF.md § 7" in kickoff[say:], "§1.7 must point at the message's contents"
    message = _flat(_section(_text(KICKOFF), "## 7. Say it once and go"))
    assert re.search(r"live run", message, re.IGNORECASE), (
        "the kickoff message must name another live run"
    )
    end = _flat(_section(text, "## 7. End of run"))
    assert "[END.md](END.md) § 7" in end, "§7 must point at its steps"
    end = _flat(_section(_text(END), "## 7. End of run"))
    assert 'event "run ended"' in end, "§7 must write the marker §1 looks for"


def _between(block: str, start: str, end: str) -> str:
    i = block.find(start)
    assert i != -1, f"missing: {start}"
    j = block.find(end, i + len(start))
    assert j != -1, f"missing after {start}: {end}"
    return block[i:j]


def test_merge_step_merges_what_the_rules_allow_and_packets_the_rest() -> None:
    block = _flat(_section(_text(SKILL), "## 5. Merge"))
    # Each condition is asserted inside the condition list itself: the repo-state table below it
    # repeats some of the same words, so a section-wide match would survive deleting a condition.
    conditions = _between(
        block, "Merge a §4-verified PR yourself when all hold:", "Record each merge"
    )
    for clause in (
        "it is not a draft",
        "every check on `headRefOid` has finished green, and at least one ran",
        "the policy row names you as merger",
        "its risk is LOW or MEDIUM",
        "`waiting-human-review` is not red",
        "no touched path matches the rules file's `## Merge denylist`",
        "read the rules file's whole merge section, and every section it points to",
        "do or verify every step they name",
        "hold the PR",
    ):
        assert clause in conditions, f"§5 merge conditions lost: {clause}"
    # The pre-merge step examples and the record command moved to MERGE.md.
    assert "[MERGE.md](MERGE.md) § Pre-merge steps" in conditions
    steps = _flat(_section(_text(MERGE), "## Pre-merge steps"))
    assert "`gh pr update-branch`, never a rebase or force-push" in steps, (
        "§5 merge conditions lost: `gh pr update-branch`, never a rebase or force-push"
    )
    assert "[MERGE.md](MERGE.md) § Record a merge" in block
    record = _flat(_section(_text(MERGE), "## Record a merge"))
    assert re.search(r"row \"<issue>\" --verified State=merged", record), (
        "a merge is recorded on the ledger row"
    )
    # Within the one sentence about unmerged PRs: "reason" also appears in the archive step.
    assert re.search(r"PR you don't merge[^.]*packet item[^.]*reason", block), (
        "a PR the PM does not merge goes to the packet with the reason"
    )


def test_archive_follows_the_post_merge_check_and_auto_archive_stays_off() -> None:
    text = _text(SKILL)
    merge = _flat(_section(text, "## 5. Merge"))
    assert "[MERGE.md](MERGE.md) § After each merge" in merge
    assert "[MERGE.md](MERGE.md) § Archive sweep" in merge
    assert "Never turn on `auto_archive_on_pr_close`" in merge
    detail = _text(MERGE)
    block = _flat(detail[detail.index("## After each merge") :])
    check = block.find("**Post-merge check.**")
    archive = block.find("`archive_session`")
    assert check != -1 and archive != -1
    assert check < archive, "the session is archived only after its post-merge check"
    post = _between(block, "**Post-merge check.**", "**Archive sweep.**")
    for condition in (
        "reads `MERGED`",
        "`gh run list --repo <r> --commit <sha>",
        "finished green",
        "`git -C <worktree> status --porcelain` prints nothing",
        "`git -C <worktree> log --branches --not --remotes --oneline` prints nothing",
    ):
        assert condition in post, f"post-merge check lost: {condition}"
    step = _between(block, "**Archive sweep.**", "Never turn on `auto_archive_on_pr_close`")
    for condition in (
        'list_sessions {"linked": true}',
        "`startedBy` is this session and its id is on a ledger row",
        "`merged` with its post-merge check passed",
        "`closed` (a person closed the PR)",
        "has no open PR",
        "`gh pr list --repo <r> --state open --json number,headRefName`, any author",  # a worker's PR may be a bot's
        "the post-merge check's two `git -C <worktree>` commands print nothing",
        "`isRunning` is false",
        "no packet item or question in § Human queue names the session",
        "your permission mode is auto or bypass permissions",
        "*archive later*",
    ):
        assert condition in step, f"archive step lost: {condition}"
    never = _flat(_section(_text(STANDING), "## 7. Never act as the user's approval"))
    assert "`auto_archive_on_pr_close`" in never, (
        "invariant 7 must forbid turning on the account-wide auto-archive setting"
    )
    assert re.search(
        r"delete runs, branches, clones, sessions or data\. One exception: `archive_session`", never
    ), "invariant 7 must name archiving as the one exception to deleting sessions"
    states = _flat(_section(_text(LEDGER), "## Dispatch"))
    assert "`archived`" in states


# SKILL.md's condensed summaries are what the PM holds after a compaction, so each must state its
# rule as the sibling does, not a wider or looser one.


def _skill_invariant(n: int) -> str:
    block = _flat(_section(_text(SKILL), "## Invariants"))
    start = block.find(f"{n}. **")
    end = block.find(f"{n + 1}. **", start)
    assert start != -1 and end != -1, f"SKILL.md invariant {n} not found"
    return block[start:end]


def test_skill_md_invariant_7_bans_removing_gate_labels_not_adding_the_hold_label() -> None:
    inv7 = _skill_invariant(7)
    # A hold adds `waiting-human-review` (§ Decided without asking); only a removal is the user's,
    # and each banned label is named, since after a compaction SKILL.md is all the PM holds.
    assert "remove `waiting-human-review`, `needs-*` or `status:owner-queue`" in inv7, (
        "invariant 7 must name the gate labels whose removal is the user's"
    )
    assert "gate-label change" not in inv7, "a ban on any gate-label change forbids the hold label"
    assert "real `.env`" in inv7, "invariant 7 must ban reading a real .env"
    # Reviews: approving or dismissing one is the user's; §4's fresh-context review is not.
    assert "approve or dismiss a review" in inv7, "invariant 7 must name what it bans of reviews"


def test_skill_md_verify_summary_sends_design_stops_to_the_packet() -> None:
    verify = _flat(_section(_text(SKILL), "## 4. Verify each report"))
    assert "`grill_required`, `split_required` or a real question → packet" in verify, (
        "§4 must send a design stop to the packet, not to a resume or restart (VERIFY.md step 4)"
    )
    assert "a fresh session if it is gone" in verify, "a restart is only for a session that is gone"


def test_skill_md_archive_summary_ledgers_only_a_refused_or_held_call() -> None:
    merge = _flat(_section(_text(SKILL), "## 5. Merge"))
    archive = merge[merge.index("**Archive sweep.**") :]
    assert "a refused or held call: ledgered and in HANDOFF" in archive, (
        "only a refused or held archive call is ledgered (MERGE.md § Archive sweep)"
    )
    assert "fails or is refused" not in archive, "a session failing a condition is left alone"


def test_compaction_recovery_arms_the_waker_before_continuing() -> None:
    recovery = _section(_text(END), "## 8. Compaction recovery")
    steps = re.findall(r"^(\d)\. (.*)$", recovery, re.MULTILINE)
    assert [n for n, _ in steps] == ["1", "2", "3", "4", "5"], (
        "END.md § 8 must list steps 1–5 in order"
    )
    assert "SKILL.md § 8" in steps[3][1], (
        "END.md § 8 step 4 must send the PM to SKILL.md § 8's waker step"
    )
    waker = _flat(_section(_text(SKILL), "## 8. Compaction recovery"))
    assert "first copy only it" in waker, (
        "recovery copies only watch.py, never over the run's ledger"
    )
