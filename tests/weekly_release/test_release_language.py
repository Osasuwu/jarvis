"""The words the release formatters write themselves follow the first language of repos.conf `lang=`."""

from __future__ import annotations

import pytest

from scripts.weekly_release_engine import (
    RELEASE_TEXT,
    format_experiments_section,
    format_goal_section,
    format_retraction_section,
    format_window_disclosure,
    primary_lang,
)


@pytest.mark.parametrize(
    "token, lang", [("", "en"), ("en", "en"), ("ru", "ru"), ("ru,en", "ru"), ("en,ru", "en")]
)
def test_primary_language_is_the_first_one_and_english_without_a_token(token, lang):
    assert primary_lang(token) == lang


def test_a_language_without_headings_is_refused():
    with pytest.raises(ValueError, match="unsupported release language 'de'"):
        primary_lang("de")


def test_an_english_release_has_no_russian_heading():
    one, two = {"title": "a", "progress_note": "n"}, {"title": "b"}
    sections = [
        format_retraction_section(
            [{"original_ref": "1", "revert_ref": "2", "title": "t"}], lang="en"
        ),
        format_window_disclosure("2026-07-21", "2026-08-20", True, lang="en"),
        format_experiments_section(["- h (#1)"], {"1"}, lang="en"),
        format_goal_section([one], lang="en"),
        format_goal_section([one, two], lang="en"),
    ]
    assert sections == [
        "## ⏪ Retracted\n- #1 retracted in #2: t",
        "_Covers 2026-07-21 to 2026-08-20._",
        "## 🧪 Experiments this week\n- h (#1)",
        "Focus of the week — **a**: n",
        "## 🎯 Goals\n- 🎯 **a** — n\n- 🎯 **b**",
    ]


def test_every_language_has_the_same_texts():
    assert {frozenset(text) for text in RELEASE_TEXT.values()} == {frozenset(RELEASE_TEXT["en"])}
