"""SessionStart hook that lists decision-journal predictions past their by-date (Osasuwu/jarvis#2130).

`decisions.md` entries carry `predicts: ... by YYYY-MM-DD` (user-level CLAUDE.md § Memory), and
`/decision-retro` is hand-invoked only, so nothing surfaced a prediction once its date had passed.
The end-to-end tests run the real `hooks/decision-overdue.py` (and, for the registration test, the
real command from `hooks/hooks.json`) against a synthetic journal under a temp HOME: never the
developer's real memory. Dates sit in 2020 (due) or 2099 (not yet due) so the real clock cannot
move a case; the today-boundary is tested in process with an explicit date.
"""

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
HOOK = REPO_ROOT / "hooks" / "decision-overdue.py"
HOOKS = REPO_ROOT / "hooks" / "hooks.json"
BASH = shutil.which("bash")
GIT = shutil.which("git")


def load_hook():
    spec = importlib.util.spec_from_file_location("decision_overdue", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def put(path: Path, text: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))


def project(tmp_path: Path, journal: str | bytes | None) -> tuple[Path, Path, Path]:
    """(home, project dir, memory dir): the project's local settings point its auto memory at
    the memory dir, as scripts/setup_memory_sync.py does for a synced project."""
    home, proj, memdir = tmp_path / "home", tmp_path / "proj", tmp_path / "mem"
    home.mkdir()
    memdir.mkdir()
    put(proj / ".claude" / "settings.local.json", json.dumps({"autoMemoryDirectory": str(memdir)}))
    if journal is not None:
        put(memdir / "decisions.md", journal)
    return home, proj, memdir


def env_for(home: Path) -> dict:
    """The hook runs in Claude Code's environment, where nothing sets UTF-8 mode: on Windows its
    stdout is then the ANSI code page, which cannot encode the `…` and `—` of journal text."""
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    return {**env, "HOME": str(home), "USERPROFILE": str(home)}


def run_hook(
    home: Path, payload: dict | str, cwd: Path | None = None
) -> subprocess.CompletedProcess:
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(
        [sys.executable, str(HOOK)],
        input=stdin.encode(),
        capture_output=True,
        env=env_for(home),
        cwd=str(cwd or home),
        timeout=30,
    )


def start(proj: Path) -> dict:
    return {
        "session_id": "s",
        "hook_event_name": "SessionStart",
        "source": "startup",
        "cwd": str(proj),
    }


def notice(proc: subprocess.CompletedProcess) -> str:
    """The text the hook shows: "" when silent. The user and the agent get the same text."""
    assert proc.returncode == 0, proc.stderr.decode()
    out = proc.stdout.decode("utf-8")
    if not out.strip():
        return ""
    body = json.loads(out)
    assert body["hookSpecificOutput"]["hookEventName"] == "SessionStart"
    assert body["hookSpecificOutput"]["additionalContext"] == body["systemMessage"]
    return body["systemMessage"]


def header(count: str, memdir: Path) -> str:
    """`count` is the literal the user reads: "1 prediction", "7 predictions". "that no follow-up
    names": an entry whose revisit could not be tied to it is listed, so "with no revisit" would
    be false for it."""
    return (
        f"Decision journal: {count} past the by-date that no follow-up names, in {memdir}. "
        "Run /decision-retro to judge them."
    )


UNDATED = "with a passed date not written `by YYYY-MM-DD`, not listed, in"

JOURNAL = """\
# Decisions
- 2020-01-05 — adopt X · why: none given · counter: agent, at journaling — none raised · predicts: X is used in two repos by 2020-02-01 · reversible · confidence 0.7 · session aaaaaaaa
- 2020-01-06 — adopt Y · why: speed · counter: user, before lock — cost → accepted · predicts: Y ships by 2099-01-01 · reversible · confidence 0.6 · session bbbbbbbb
- 2020-01-07 — adopt Z · why: safety · counter: agent, at journaling — none raised · predicts: Z blocks one bad merge by 2020-03-01 · hard · confidence 0.8 · session cccccccc
- 2020-01-08 — adopt W · why: taste · counter: agent, at journaling — none raised · predicts: none (no observable result by 2020-02-01) · reversible · confidence 0.5 · session dddddddd
- 2020-01-09 — claim: implement #12 on feat/12 — first slice — o/r#12
- 2020-04-01 — keep Z · why: it held · counter: agent, at journaling — none raised · predicts: none (follow-up) · reversible · confidence 0.9 · revisits 2020-01-07: held · session eeeeeeee
"""


def test_lists_due_entry_and_skips_not_yet_due_revisited_and_none(tmp_path):
    home, proj, memdir = project(tmp_path, JOURNAL)
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [header("1 prediction", memdir), "- 2020-01-05 (due 2020-02-01): adopt X"]
    )


def test_silent_when_nothing_is_due(tmp_path):
    journal = "\n".join(
        line for line in JOURNAL.splitlines() if not line.startswith("- 2020-01-05")
    )
    home, proj, _ = project(tmp_path, journal + "\n")
    assert notice(run_hook(home, start(proj))) == ""


def test_due_is_strictly_before_today():
    hook = load_hook()
    lines = [
        "- 2026-01-01 — adopt A · predicts: A lands by 2026-03-10 · reversible · confidence 0.7"
    ]
    assert hook.overdue(lines, date(2026, 3, 10)) == []
    assert hook.overdue(lines, date(2026, 3, 11)) == [("2026-01-01", "2026-03-10", "adopt A")]


def test_a_prediction_with_two_by_dates_is_due_after_the_last():
    lines = [
        "- 2026-01-01 — adopt A · predicts: a draft by 2026-02-01, merged by 2026-03-10 · reversible"
    ]
    hook = load_hook()
    assert hook.overdue(lines, date(2026, 3, 1)) == []
    assert hook.overdue(lines, date(2026, 3, 11)) == [("2026-01-01", "2026-03-10", "adopt A")]


@pytest.mark.parametrize("dash", ["—", "–", "-"])
def test_entry_dash_may_be_em_en_or_hyphen(dash):
    lines = [f"- 2026-01-01 {dash} adopt A · predicts: A lands by 2026-02-01 · reversible"]
    assert load_hook().overdue(lines, date(2026, 3, 1)) == [("2026-01-01", "2026-02-01", "adopt A")]


def test_listed_clause_ends_at_the_first_separator_and_is_cut_at_120_characters():
    """/implement's `- DATE — <decision> — <why> — <ref>` ends its first clause at ` — `; the
    canonical journal form ends it at ` · `. A clause past 120 characters is cut, `…` included."""
    long = "adopt " + "x" * 130
    lines = [
        "- 2026-01-01 — adopt G — it is cheaper — o/r#5 · predicts: G lands by 2026-02-01",
        f"- 2026-01-02 — {long} · predicts: it lands by 2026-02-01 · reversible",
    ]
    assert load_hook().overdue(lines, date(2026, 3, 1)) == [
        ("2026-01-01", "2026-02-01", "adopt G"),
        ("2026-01-02", "2026-02-01", long[:119] + "…"),
    ]


def test_a_shortened_clause_names_an_entry_only_with_its_parts_in_order():
    """/decision-retro shortens a clause by cutting a middle out, so the parts keep their order."""
    lines = [
        "- 2020-01-14 — adopt B · predicts: B lands by 2020-02-01 · reversible",
        "- 2020-01-14 — adopt C for the long run · predicts: C lands by 2020-02-01 · reversible",
        '- 2020-05-02 — review of 2020-01-14 "long run … adopt C" — process sound · outcome held · by user',
    ]
    assert load_hook().overdue(lines, date(2020, 6, 1)) == [
        ("2020-01-14", "2020-02-01", "adopt B"),
        ("2020-01-14", "2020-02-01", "adopt C for the long run"),
    ]


def test_a_follow_up_dated_the_day_it_revisits_still_resolves_that_days_one_entry():
    """The follow-up line is itself an entry of that date; it is not one of the entries it can
    name, so the date still holds one entry and a bare `revisits <date>:` resolves it."""
    lines = [
        "- 2020-01-20 — adopt F · predicts: F lands by 2020-02-01 · reversible",
        "- 2020-01-20 — drop F · predicts: none (reversal) · revisits 2020-01-20: reversed",
    ]
    hook = load_hook()
    assert hook.overdue(lines, date(2020, 6, 1)) == []
    # A follow-up whose own text holds its label does not resolve its own prediction.
    lines = [
        "- 2020-01-20 — adopt F · predicts: F lands by 2020-02-01 · reversible",
        "- 2020-01-20 — adopt G, replacing adopt F · predicts: G lands by 2020-02-01"
        " · revisits 2020-01-20 adopt F: reversed",
        "- 2020-01-20 — adopt H · predicts: H lands by 2020-02-01 · reversible",
    ]
    assert hook.overdue(lines, date(2020, 6, 1)) == [
        ("2020-01-20", "2020-02-01", "adopt G, replacing adopt F"),
        ("2020-01-20", "2020-02-01", "adopt H"),
    ]


def test_implement_and_dispatch_lines_are_never_listed():
    """decision-retro/SKILL.md step 1: /implement's claim, plan and outcome lines and dispatch
    lines are evidence, not subjects, so the retro never reviews them. Listing one would be a
    notice that /decision-retro cannot clear. The heads are the forms such lines take in a journal."""
    tail = " · why: none given · predicts: it lands by 2026-02-01 · reversible · confidence 0.7"
    heads = [
        "claim octo-org/service#62 (move the cache), branch claude/service-62",
        "claimed octo-org/service#79 (nightly index rebuild) as orchestrated worker",
        "claim #51: retry limit = the value the config names",
        "#76 plan locked: the pager raises PageLimit at its cap",
        "#62 plan: move the cache into its own module by symbol",
        "planner:68-r1 no consensus on octo-org/service#68",
        "outcome partial — octo-org/service#68 — no PR",
        "octo-org/service#73 outcome: web#71 adds the export page",
        "refused dispatch of #12 — no decision reference — #12",
        "dispatched batch #12, #13 — both AFK-ready — #12",
        "adopt claim routing for #12",
    ]
    lines = [f"- 2026-01-0{i % 9 + 1} — {head}{tail}" for i, head in enumerate(heads)]
    assert load_hook().overdue(lines, date(2026, 3, 1)) == [
        ("2026-01-02", "2026-02-01", "adopt claim routing for #12")
    ]


def test_retro_review_line_resolves_unless_its_recheck_passed(tmp_path):
    journal = """\
- 2020-01-10 — adopt V · predicts: V lands by 2020-02-01 · reversible · confidence 0.7
- 2020-01-11 — adopt U · predicts: U lands by 2020-02-01 · reversible · confidence 0.7
- 2020-01-12 — adopt P · predicts: P lands by 2020-02-01 · reversible · confidence 0.7
- 2020-01-12 — adopt Q · predicts: Q lands by 2020-02-01 · reversible · confidence 0.7
- 2020-05-01 — review of 2020-01-10 "adopt V" — process sound · record sound · outcome held · deserved · lesson: x · by user
- 2020-05-01 — review of 2020-01-11 "adopt U" — process sound · record sound · outcome too-early recheck 2020-06-01 · lesson: x · by user
- 2020-05-01 — review of 2020-01-12 "adopt P" — process sound · record sound · outcome held · deserved · lesson: x · by user
"""
    home, proj, memdir = project(tmp_path, journal)
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [
            header("2 predictions", memdir),
            "- 2020-01-11 (due 2020-02-01): adopt U",
            "- 2020-01-12 (due 2020-02-01): adopt Q",
        ]
    )


def test_too_early_is_read_from_the_reviews_outcome_not_its_lesson():
    """Only `outcome too-early recheck <date>` keeps an entry due; the words in a lesson do not."""
    lines = [
        "- 2020-01-10 — adopt V · predicts: V lands by 2020-02-01 · reversible · confidence 0.7",
        '- 2020-05-01 — review of 2020-01-10 "adopt V" — process sound · record sound · outcome held'
        " · deserved · lesson: calling it too-early would have hidden the recheck 2020-03-01 slip · by user",
    ]
    assert load_hook().overdue(lines, date(2020, 6, 1)) == []


def test_too_early_review_keeps_resolving_through_its_recheck_day():
    """`recheck <date>` has passed the day after it, as a by-date is due the day after it."""
    lines = [
        "- 2026-01-10 — adopt V · predicts: V lands by 2026-02-01 · reversible · confidence 0.7",
        '- 2026-02-05 — review of 2026-01-10 "adopt V" — process sound · record sound'
        " · outcome too-early recheck 2026-03-10 · lesson: x · by user",
    ]
    hook = load_hook()
    assert hook.overdue(lines, date(2026, 3, 10)) == []
    assert hook.overdue(lines, date(2026, 3, 11)) == [("2026-01-10", "2026-02-01", "adopt V")]


def test_follow_up_on_a_shared_date_resolves_only_the_entry_it_names(tmp_path):
    """A follow-up names an entry by date plus a label (`revisits <date> <label>:`) or the quoted
    first clause (`review of <date> "<clause>"`, `…` where /decision-retro shortened it). A
    journal can hold many entries on one date, so a bare date resolves an entry only when it is the
    only one of that date."""
    journal = """\
- 2020-01-14 — adopt A per #12 · predicts: A lands by 2020-02-01 · reversible
- 2020-01-14 — adopt B · predicts: B lands by 2020-02-01 · reversible
- 2020-01-14 — adopt C for the long run · predicts: C lands by 2020-02-01 · reversible
- 2020-01-15 — adopt D · predicts: D lands by 2020-02-01 · reversible
- 2020-01-15 — adopt E · predicts: E lands by 2020-02-01 · reversible
- 2020-05-01 — keep A · predicts: none (follow-up) · revisits 2020-01-14 (per #12): held
- 2020-05-01 — keep D · predicts: none (follow-up) · revisits 2020-01-15: held
- 2020-05-02 — review of 2020-01-14 "adopt C … long run" — process sound · record sound · outcome held · by user
"""
    home, proj, memdir = project(tmp_path, journal)
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [
            header("3 predictions", memdir),
            "- 2020-01-14 (due 2020-02-01): adopt B",
            "- 2020-01-15 (due 2020-02-01): adopt D",
            "- 2020-01-15 (due 2020-02-01): adopt E",
        ]
    )


def test_quoted_revisit_resolves_only_the_entry_whose_answer_starts_with_the_clause():
    """`revisits <date> "<first clause>": held|reversed` (Osasuwu/jarvis#2160) names one entry of
    a shared date: the one whose answer starts with the clause, case ignored. A clause may hold a
    `:` of its own (a ref-prefixed answer), and one that only occurs later in another entry's text
    does not name that entry, so the quote is a unique prefix, not an ambiguous one."""
    lines = [
        "- 2020-01-14 — adopt B now · predicts: B lands by 2020-02-01 · reversible",
        "- 2020-01-14 — drop C, unlike adopt B · predicts: C goes by 2020-02-01 · reversible",
        "- 2020-01-14 — octo-org/service#48: rewrite D · predicts: D lands by 2020-02-01 · reversible",
        "- 2020-01-14 — adopt E · predicts: E lands by 2020-02-01 · reversible",
        '- 2020-05-01 — keep B · predicts: none (follow-up) · revisits 2020-01-14 "Adopt B": held',
        "- 2020-05-01 — keep D · predicts: none (follow-up)"
        ' · revisits 2020-01-14 "Octo-Org/service#48: rewrite D": held',
    ]
    assert load_hook().overdue(lines, date(2020, 6, 1)) == [
        ("2020-01-14", "2020-02-01", "drop C, unlike adopt B"),
        ("2020-01-14", "2020-02-01", "adopt E"),
    ]


ADOPT_B_AND_B_FOR_HOOKS = [
    "- 2020-01-14 — adopt B · predicts: B lands by 2020-02-01 · reversible",
    "- 2020-01-14 — adopt B for hooks · predicts: hooks land by 2020-02-01 · reversible",
]


@pytest.mark.parametrize(
    ("quote", "listed"),
    [
        ("adopt B", ["adopt B for hooks"]),
        ("adopt", ["adopt B", "adopt B for hooks"]),
        ("adopt B for", ["adopt B"]),
    ],
    ids=["equal-first-clause-wins", "ambiguous-prefix-resolves-none", "unique-prefix-resolves-it"],
)
def test_quoted_revisit_resolves_one_entry_or_none_when_its_quote_is_ambiguous(quote, listed):
    """An entry whose first clause equals the quote wins over one the quote is only a prefix of;
    a prefix counts only when one entry has it, and two or more resolve none, so one revisit never
    clears a neighbour that shares its head (Osasuwu/jarvis#2160)."""
    lines = [
        *ADOPT_B_AND_B_FOR_HOOKS,
        f'- 2020-05-01 — keep · predicts: none · revisits 2020-01-14 "{quote}": held',
    ]
    assert load_hook().overdue(lines, date(2020, 6, 1)) == [
        ("2020-01-14", "2020-02-01", c) for c in listed
    ]


def test_quoted_revisit_clause_runs_to_the_quote_before_the_outcome_colon():
    """A `"` inside the quoted clause does not end it: the clause runs to the `"` that precedes
    the outcome's colon, so `"adopt "foo" mode"` does not shrink to `adopt` and clear `adopt bar`.
    Two quoted revisits on one line each resolve their own entry."""
    lines = [
        '- 2020-01-14 — adopt "foo" mode · predicts: foo lands by 2020-02-01 · reversible',
        "- 2020-01-14 — adopt bar · predicts: bar lands by 2020-02-01 · reversible",
        "- 2020-01-14 — keep baz · predicts: baz stays by 2020-02-01 · reversible",
        "- 2020-01-14 — keep qux · predicts: qux stays by 2020-02-01 · reversible",
        '- 2020-05-01 — keep · predicts: none · revisits 2020-01-14 "adopt "foo" mode": held'
        ' · revisits 2020-01-14 "keep baz": reversed',
    ]
    assert load_hook().overdue(lines, date(2020, 6, 1)) == [
        ("2020-01-14", "2020-02-01", "adopt bar"),
        ("2020-01-14", "2020-02-01", "keep qux"),
    ]


def test_quoted_revisit_that_names_no_entry_leaves_its_date_listed(tmp_path):
    """A quoted clause no entry of its date starts with resolves nothing, not even a date's only
    entry, which a bare `revisits <date>:` would resolve: the clause was meant to name one entry
    exactly, so a typo in it stays visible (Osasuwu/jarvis#2160). The hook still exits 0."""
    journal = """\
- 2020-01-14 — adopt B · predicts: B lands by 2020-02-01 · reversible
- 2020-01-14 — adopt C · predicts: C lands by 2020-02-01 · reversible
- 2020-01-15 — adopt D · predicts: D lands by 2020-02-01 · reversible
- 2020-05-01 — keep B · predicts: none (follow-up) · revisits 2020-01-14 "adopt Bee": held
- 2020-05-01 — keep D · predicts: none (follow-up) · revisits 2020-01-15 "adopt X": held
"""
    home, proj, memdir = project(tmp_path, journal)
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [
            header("3 predictions", memdir),
            "- 2020-01-14 (due 2020-02-01): adopt B",
            "- 2020-01-14 (due 2020-02-01): adopt C",
            "- 2020-01-15 (due 2020-02-01): adopt D",
        ]
    )


OWN = "- 2026-10-13 — adopt R · why: w · counter: agent, at journaling — none raised · predicts: R lands by 2026-11-15 · reversible · confidence 0.7"


@pytest.mark.parametrize(
    ("answer", "clause"),
    [
        ("adopt R", "adopt R"),
        # The answer names the field it adds, in a code span.
        (
            "adopt R, with `predicts: … by <date>` added",
            "adopt R, with `predicts: … by <date>` added",
        ),
        ("adopt R, with `predicts: none` allowed", "adopt R, with `predicts: none` allowed"),
        (
            "adopt R, replacing `· predicts: R lands by 2020-01-01`",
            "adopt R, replacing `· predicts: R lands by 2020-01-01`",
        ),
        # The listed clause still ends at the first ` · `, quoted or not.
        ("adopt R, replacing ` · predicts: none`", "adopt R, replacing `"),
        ('adopt R, replacing " · predicts: R lands by 2020-01-01"', 'adopt R, replacing "'),
    ],
    ids=[
        "plain",
        "placeholder-in-code-span",
        "none-in-code-span",
        "date-in-code-span",
        "field-shaped-none-in-code-span",
        "field-shaped-date-in-quotes",
    ],
)
def test_entry_is_listed_by_its_own_predicts_field_whatever_its_answer_quotes(answer, clause):
    """Osasuwu/jarvis#2168: a `predicts:` the answer quotes is not the entry's field, so it changes
    neither whether the entry is listed nor its due date."""
    line = OWN.replace("adopt R", answer, 1)
    hook = load_hook()
    assert hook.overdue([line], date(2026, 11, 15)) == []
    assert hook.overdue([line], date(2026, 12, 1)) == [("2026-10-13", "2026-11-15", clause)]


@pytest.mark.parametrize(
    "answer",
    [
        "adopt R, whose predicts: field gains a date by 2020-02-01",
        "adopt R, with `predicts: R by 2020-02-01` added",
        # Field-shaped, with the space before `·`, but inside a closed quote or code span.
        'adopt R, replacing " · predicts: R by 2020-01-01"',
        "adopt R, replacing ` · predicts: R by 2020-01-01`",
        # Glued to the text before it, a `·predicts:` is that text's, not a field.
        "adopt R, written x · see x·predicts: R by 2020-02-01",
    ],
    ids=[
        "prose",
        "code-span",
        "field-shaped-in-quotes",
        "field-shaped-in-code-span",
        "glued-to-text",
    ],
)
def test_an_entry_without_its_own_predicts_is_not_listed_for_one_its_answer_names(answer):
    line = OWN.replace("adopt R", answer, 1).replace(" · predicts: R lands by 2026-11-15", "")
    assert load_hook().overdue([line], date(2026, 12, 1)) == []


@pytest.mark.parametrize(
    "suffix",
    [
        ' · revisits 2026-09-01 "adopt Q · predicts: none": held',
        " · lesson: the old ` · predicts: R by 2027-06-01` stays",
    ],
    ids=["none-in-revisited-clause", "date-in-code-span-in-lesson"],
)
def test_a_field_shaped_predicts_quoted_in_a_later_field_is_not_the_entrys(suffix):
    """A ` · predicts:` quoted after the entry's own field neither drops the entry nor re-dates it."""
    hook = load_hook()
    line = OWN + suffix
    assert hook.overdue([line], date(2026, 11, 15)) == []
    assert hook.overdue([line], date(2026, 12, 1)) == [("2026-10-13", "2026-11-15", "adopt R")]


def test_a_stray_quote_does_not_hide_the_entrys_own_predicts():
    """An opening quote that never closes would run over the entry's own `predicts:` if quotes
    were consulted; the field is read all the same, so the entry stays listed, not silent."""
    line = OWN.replace("adopt R", 'adopt R for the "big pipe', 1)
    assert load_hook().overdue([line], date(2026, 12, 1)) == [
        ("2026-10-13", "2026-11-15", 'adopt R for the "big pipe')
    ]


@pytest.mark.parametrize(
    "mention",
    [
        'the `revisits 2026-10-13 "adopt R": held` form',
        'the ` · revisits 2026-10-13 "adopt R": held` form',
        "a line that revisits 2026-10-13 adopt R: held",
    ],
    ids=["in-code-span", "field-shaped-in-code-span", "prose"],
)
def test_a_revisit_quoted_or_written_in_prose_resolves_nothing(mention):
    """Osasuwu/jarvis#2168: only a `· revisits` field follows an entry up; the same words quoted
    in an answer, or in its prose, leave the entry listed."""
    lines = [
        OWN,
        f"- 2026-11-20 — document {mention} · why: w · predicts: none · reversible · confidence 0.9",
    ]
    hook = load_hook()
    assert hook.overdue(lines, date(2026, 12, 1)) == [("2026-10-13", "2026-11-15", "adopt R")]
    # The field itself still resolves it.
    lines.append(
        '- 2026-11-21 — keep R · why: w · predicts: none · revisits 2026-10-13 "adopt R": held'
    )
    assert hook.overdue(lines, date(2026, 12, 1)) == []


@pytest.mark.parametrize(
    ("left_open", "closed"),
    [('"old R', '"old" R'), ("“old R", "“old” R")],
    ids=["straight-quote-runs-to-the-revisits-quote", "curly-quote-runs-to-the-end"],
)
def test_a_revisit_inside_a_quote_left_open_leaves_the_entry_listed(left_open, closed):
    """The open quote may be what holds the revisit, so the entry stays listed: a false alarm
    the writer clears by closing the quote, never a prediction cleared in silence."""
    revisit = f'- 2026-11-21 — keep R · why: the {left_open} · predicts: none · revisits 2026-10-13 "adopt R": held'
    hook = load_hook()
    assert hook.overdue([OWN, revisit], date(2026, 12, 1)) == [
        ("2026-10-13", "2026-11-15", "adopt R")
    ]
    assert hook.overdue([OWN, revisit.replace(left_open, closed)], date(2026, 12, 1)) == []


def test_output_is_a_count_plus_the_five_oldest(tmp_path):
    journal = "".join(
        f"- 2020-01-0{i} — adopt N{i} · predicts: N{i} lands by 2020-0{9 - i}-01 · reversible\n"
        for i in range(1, 8)
    )
    home, proj, memdir = project(tmp_path, journal)
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [
            header("7 predictions", memdir),
            "- 2020-01-07 (due 2020-02-01): adopt N7",
            "- 2020-01-06 (due 2020-03-01): adopt N6",
            "- 2020-01-05 (due 2020-04-01): adopt N5",
            "- 2020-01-04 (due 2020-05-01): adopt N4",
            "- 2020-01-03 (due 2020-06-01): adopt N3",
            "- … and 2 more",
        ]
    )


def test_archive_entries_count_and_live_revisits_resolve_them(tmp_path):
    home, proj, memdir = project(
        tmp_path, "- 2020-03-01 — keep R · predicts: none (follow-up) · revisits 2020-01-02: held\n"
    )
    put(
        memdir / "decisions-archive.md",
        "- 2020-01-02 — adopt R · predicts: R lands by 2020-02-01 · reversible\n"
        "- 2020-01-03 — adopt S · predicts: S lands by 2020-02-01 · reversible\n",
    )
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [header("1 prediction", memdir), "- 2020-01-03 (due 2020-02-01): adopt S"]
    )


def test_malformed_journal_never_fails_and_still_lists_valid_entries(tmp_path):
    journal = (
        b"\xff\xfe\x00garbage\n"
        b"- 2020-01-04 \xe2\x80\x94 adopt M \xc2\xb7 predicts: M by 2020-13-45 \xc2\xb7 reversible\n"
        b"- not-a-date \xe2\x80\x94 x \xc2\xb7 predicts: y by 2020-01-01\n"
        b"- 2020-01-05 \xe2\x80\x94 adopt K \xc2\xb7 predicts: K lands by 2020-02-01 \xc2\xb7 reversible\n"
    )
    home, proj, memdir = project(tmp_path, journal)
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [
            header("1 prediction", memdir),
            "- 2020-01-05 (due 2020-02-01): adopt K",
            f"Decision journal: 1 prediction {UNDATED} {memdir}.",  # adopt M: 2020-13-45 is no date
        ]
    )


def test_entry_on_the_first_line_of_a_journal_with_a_bom_is_listed(tmp_path):
    """An editor that saves UTF-8 with a BOM puts U+FEFF before the first entry."""
    home, proj, memdir = project(
        tmp_path, "﻿- 2020-01-05 — adopt K · predicts: K lands by 2020-02-01 · reversible\n"
    )
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [header("1 prediction", memdir), "- 2020-01-05 (due 2020-02-01): adopt K"]
    )


@pytest.mark.parametrize("case", ["no journal", "empty journal", "garbage stdin", "no project"])
def test_missing_or_empty_journal_is_silent_and_exits_0(tmp_path, case):
    home, proj, _ = project(tmp_path, "" if case == "empty journal" else None)
    if case == "garbage stdin":
        payload = "{not json"
    elif case == "no project":
        payload = {**start(proj), "cwd": str(tmp_path / "nowhere")}
    else:
        payload = start(proj)
    assert notice(run_hook(home, payload)) == ""


def test_unreadable_payload_falls_back_to_the_process_cwd(tmp_path):
    """Claude Code starts the hook in the session's directory, so a payload that is not JSON still
    finds the project through the process's own cwd."""
    home, proj, memdir = project(tmp_path, JOURNAL)
    assert notice(run_hook(home, "{not json", cwd=proj)) == "\n".join(
        [header("1 prediction", memdir), "- 2020-01-05 (due 2020-02-01): adopt X"]
    )


def test_user_settings_memory_dir_with_a_tilde_is_read(tmp_path):
    """No project setting: the user's ~/.claude/settings.json names the directory, `~` meaning
    the home directory, as Claude Code expands it."""
    home, proj = tmp_path / "home", tmp_path / "proj"
    proj.mkdir()
    put(home / ".claude" / "settings.json", json.dumps({"autoMemoryDirectory": "~/journal-mem"}))
    put(home / "journal-mem" / "decisions.md", JOURNAL)
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [header("1 prediction", home / "journal-mem"), "- 2020-01-05 (due 2020-02-01): adopt X"]
    )


def test_git_that_hangs_falls_back_to_the_session_directory(tmp_path, monkeypatch):
    """git is given GIT_TIMEOUT_S; past it the session's own directory keys the memory."""
    hook = load_hook()

    def hang(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, kwargs.get("timeout"))

    monkeypatch.setattr(hook.subprocess, "run", hang)
    home, cwd = tmp_path / "home", tmp_path / "proj"
    want = home / ".claude" / "projects" / hook.project_key(str(cwd)) / "memory"
    assert hook.memory_dir(str(cwd), home) == want


def test_project_key_matches_claude_codes_projects_dir_name():
    # The directory name Claude Code gives a Windows checkout under ~/.claude/projects, the same rule
    # as scripts/setup_memory_sync.py's project_key.
    assert load_hook().project_key(r"C:\Users\you\GitHub\service") == "C--Users-you-GitHub-service"


@pytest.mark.skipif(GIT is None, reason="needs git")
def test_default_memory_dir_of_a_worktree_is_its_main_checkouts(tmp_path):
    """No autoMemoryDirectory: Claude Code keys auto memory by the repository, so every worktree
    reads the main checkout's ~/.claude/projects/<key>/memory/ (code.claude.com/docs/en/memory)."""
    hook = load_hook()
    main, wt, home = tmp_path / "main", tmp_path / "wt", tmp_path / "home"
    git = lambda *a: subprocess.run([GIT, *a], check=True, capture_output=True)  # noqa: E731
    git("init", "-q", str(main))
    git(
        "-C",
        str(main),
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "i",
    )
    git("-C", str(main), "worktree", "add", "-q", str(wt))
    want = home / ".claude" / "projects" / hook.project_key(str(main.resolve())) / "memory"
    got = hook.memory_dir(str(wt), home)
    assert os.path.normcase(str(got)) == os.path.normcase(str(want))


@pytest.mark.skipif(BASH is None, reason="hook commands run under bash")
@pytest.mark.parametrize("source", ["startup", "clear"])
def test_registered_session_start_command_lists_due_entries(tmp_path, source):
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    commands = [
        h["command"]
        for entry in entries
        if re.fullmatch(entry.get("matcher", ".*") or ".*", source)
        for h in entry["hooks"]
        if "decision-overdue.py" in h["command"]
    ]
    assert len(commands) == 1
    home, proj, memdir = project(tmp_path, JOURNAL)
    env = {**env_for(home), "CLAUDE_PLUGIN_ROOT": REPO_ROOT.as_posix()}
    env.pop("JARVIS_MEMORY_STORE", None)
    proc = subprocess.run(
        [BASH, "-c", commands[0]],
        input=json.dumps({**start(proj), "source": source}).encode(),
        capture_output=True,
        env=env,
        timeout=30,
    )
    assert notice(proc) == "\n".join(
        [header("1 prediction", memdir), "- 2020-01-05 (due 2020-02-01): adopt X"]
    )


def test_a_passed_date_in_another_form_is_counted_until_it_is_followed_up():
    hook = load_hook()
    lines = [
        "- 2026-10-14 — adopt A · predicts: no retry from merge through 2026-10-24 · confidence 0.7",
        "- 2026-10-15 — adopt B · predicts: B держится к 2027-01-31 · confidence 0.7",
        "- 2026-10-16 — adopt C · predicts: none (nothing to see on 2026-10-20) · confidence 0.7",
    ]
    assert hook.overdue(lines, date(2026, 10, 24)) == []
    assert hook.overdue(lines, date(2026, 10, 25)) == [("2026-10-14", "", "adopt A")]
    revisit = '- 2026-10-26 — keep A · revisits 2026-10-14 "adopt A": held'
    assert hook.overdue([*lines, revisit], date(2026, 10, 27)) == []


def test_undated_predictions_alone_are_one_counting_line(tmp_path):
    home, proj, memdir = project(
        tmp_path,
        "- 2020-01-04 — adopt M · predicts: M through 2020-02-01\n"
        "- 2020-01-05 — adopt N · predicts: N through 2020-02-01\n",
    )
    assert (
        notice(run_hook(home, start(proj)))
        == f"Decision journal: 2 predictions {UNDATED} {memdir}."
    )


SHARD = """\
# 2020 Q1
## 2020-01-10 — the lane
### Freeze the lane
- **Answer:** freeze it
- **Predicts:** no lane run by 2020-02-01
### Keep the shards
- **Answer:** keep
- **Predicts:** one file a quarter by 2099-01-01
### Drop the export
- **Answer:** drop it
- **Predicts:** nobody asks by 2020-02-01
### Ask again
- **Answer:** ask
- **Predicts:** an answer by 2020-02-02
### Ask later
- **Answer:** later
- **Predicts:** an answer by 2020-02-02
## 2020-03-01 — reviews
- review of 2020-01-10 "Drop the export" — process sound · outcome held
- review of 2020-01-10 "Ask again" — process sound · outcome too-early recheck 2020-04-01
- review of 2020-01-10 "Ask later" — process sound · outcome too-early recheck 2099-04-01
"""


def test_a_repo_journal_in_shards_has_its_due_entries_listed(tmp_path):
    home, proj, memdir = project(
        tmp_path, "- 2020-01-05 — adopt K · predicts: K lands by 2020-01-20\n"
    )
    put(proj / "docs" / "decisions" / "2020-Q1.md", SHARD)
    assert notice(run_hook(home, start(proj))) == "\n".join(
        [
            header("3 predictions", f"{memdir} and {proj / 'docs' / 'decisions'}"),
            "- 2020-01-05 (due 2020-01-20): adopt K",
            "- 2020-01-10 (due 2020-02-01): Freeze the lane",
            "- 2020-01-10 (due 2020-02-02): Ask again",
        ]
    )


def test_a_notice_says_that_a_repo_journal_of_single_files_is_not_checked(tmp_path):
    home, proj, memdir = project(
        tmp_path, "- 2020-01-05 — adopt K · predicts: K lands by 2020-01-20\n"
    )
    put(
        proj / "docs" / "decisions" / "2020-01-06-pick-x.md", "## Предсказание\n\nx by 2020-02-01\n"
    )
    assert notice(run_hook(home, start(proj))).splitlines()[1:] == [
        "- 2020-01-05 (due 2020-01-20): adopt K",
        "The decision files in docs/decisions are not checked here: /decision-retro reads them.",
    ]
