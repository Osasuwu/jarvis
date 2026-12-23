"""Structural tests for how /grill dispatches its subagents.

The contract under test:
- every grill subagent is the `grill-subagent` agent definition, whose frontmatter pins the model;
- no grill file restates the model in prose or dispatches `general-purpose`;
- subagents write their verdict to a file and return only the path and an ID count;
- a missing or empty verdict file means re-dispatch, never a reconstruction;
- no relative link in the grill files points at a file that does not exist;
- SKILL.md reads large inputs by section, never whole.
"""

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
GRILL = REPO / "skills" / "grill"
AGENT = REPO / "agents" / "grill-subagent.md"
DISPATCH = GRILL / "DISPATCH.md"
TEMPLATES = ["CRITIC.md", "CRITIC-COVERAGE.md", "GROUNDING.md", "TRIAGE.md"]


def frontmatter(text: str) -> dict:
    match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
    assert match, "file must start with a --- frontmatter block"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def grill_files() -> list[Path]:
    return sorted(GRILL.glob("*.md"))


class TestAgentDefinition:
    def test_agent_pins_fable_in_frontmatter(self):
        fields = frontmatter(AGENT.read_text(encoding="utf-8"))
        assert fields["name"] == "grill-subagent"
        assert fields["model"] == "fable"

    def test_agent_skips_rules_files(self):
        fields = frontmatter(AGENT.read_text(encoding="utf-8"))
        assert fields["omitClaudeMd"] == "true"

    def test_agent_can_write_its_output_file(self):
        fields = frontmatter(AGENT.read_text(encoding="utf-8"))
        tools = [t.strip() for t in fields["tools"].split(",")]
        assert "Write" in tools

    def test_agent_returns_only_path_and_id_count(self):
        body = AGENT.read_text(encoding="utf-8")
        assert "`<Output path> — <N> IDs`" in body
        assert "Never put the result itself in your reply." in body


class TestNoProseModel:
    @pytest.mark.parametrize(
        "name", ["SKILL.md", "DISPATCH.md", "BASIS.md", "CHECKS.md", "DOMAIN.md", *TEMPLATES]
    )
    def test_no_prose_model_or_general_purpose(self, name):
        text = (GRILL / name).read_text(encoding="utf-8")
        assert 'model: "fable"' not in text
        assert "general-purpose" not in text

    def test_dispatch_names_the_agent_and_forbids_model_override(self):
        text = DISPATCH.read_text(encoding="utf-8")
        assert 'subagent_type: "jarvis:grill-subagent"' in text
        assert "**Do not pass `model`.**" in text

    @pytest.mark.parametrize(
        "name,output",
        [
            ("CRITIC.md", "sampling.md"),
            ("CRITIC-COVERAGE.md", "coverage.md"),
            ("GROUNDING.md", "grounding.md"),
            ("TRIAGE.md", "triage.md"),
        ],
    )
    def test_each_template_dispatches_itself_by_path(self, name, output):
        text = (GRILL / name).read_text(encoding="utf-8")
        assert f"this file's path as the template, `{output}` as the output" in text


class TestVerdictFiles:
    def test_templates_are_passed_as_paths(self):
        text = DISPATCH.read_text(encoding="utf-8")
        assert "Template: <SKILL_DIR>/<TEMPLATE>.md" in text
        assert "**Never Read a template's System block into the main context.**" in text

    def test_skill_dir_is_named_where_it_expands(self):
        # ${CLAUDE_SKILL_DIR} expands only in SKILL.md's own content; in a sibling
        # file the operator Reads later it would reach the subagent unexpanded.
        skill = (GRILL / "SKILL.md").read_text(encoding="utf-8")
        assert "This skill's directory is `${CLAUDE_SKILL_DIR}`" in skill
        for path in grill_files():
            assert "Template: ${CLAUDE_SKILL_DIR}" not in path.read_text(encoding="utf-8"), (
                path.name
            )

    def test_missing_or_empty_file_means_redispatch(self):
        text = DISPATCH.read_text(encoding="utf-8")
        assert "If it is missing or empty, stop and re-dispatch with the same inputs." in text
        assert (
            "Never write the verdict yourself from the reply, from memory, or from a compaction summary."
            in text
        )

    def test_each_role_has_its_own_output_file(self):
        text = DISPATCH.read_text(encoding="utf-8")
        for row in [
            "| Sampling critic | `CRITIC.md` | `sampling.md` |",
            "| Coverage critic | `CRITIC-COVERAGE.md` | `coverage.md` |",
            "| Grounding | `GROUNDING.md` | `grounding.md` |",
            "| Triage | `TRIAGE.md` | `triage.md` |",
        ]:
            assert row in text


class TestPaths:
    @pytest.mark.parametrize("path", grill_files(), ids=lambda p: p.name)
    def test_relative_links_resolve(self, path):
        # Fenced blocks are format examples for the user's project (GLOSSARY-FORMAT.md), not links.
        text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)
        # Every link target that is not a URL, an absolute or home path or an in-page anchor is
        # relative, with or without a leading ./ ([BASIS.md](BASIS.md) as much as ./BASIS.md).
        for target in re.findall(r"\]\((?![A-Za-z][A-Za-z0-9+.-]*:|/|#|~)([^)#\s]+)", text):
            assert (path.parent / target).resolve().exists(), (
                f"{path.name} links to missing {target}"
            )

    @pytest.mark.parametrize("path", grill_files(), ids=lambda p: p.name)
    def test_no_example_design_dir(self, path):
        assert "docs/design/" not in path.read_text(encoding="utf-8")


class TestLargeInputsBySection:
    def test_skill_reads_large_inputs_by_section(self):
        text = (GRILL / "SKILL.md").read_text(encoding="utf-8")
        assert "**Large inputs are read by section.** Any input over 20 KB" in text
        assert "is never Read whole" in text
        assert 'Get its headings first (`Grep "^#" -n`)' in text
