"""/implement step 0: which decision journal the run writes to (SKILL.md, § 0. Route).

The skill's own block runs in bash with a stand-in `gh`. A failed read must not come out as
`memory`: the decision would go to the private journal while the repo keeps a `docs/decisions/`
its team reads.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1] / "skills" / "implement" / "SKILL.md"

# `gh api repos/o/r/contents/docs/decisions --silent`, then `gh api repos/o/r --jq .permissions.push`.
GH = """#!/bin/sh
case "$2" in
  */contents/docs/decisions) out=$DIR_OUT; code=$DIR_CODE ;;
  *) out=$PUSH_OUT; code=$PUSH_CODE ;;
esac
if [ "$code" = 0 ]; then echo "$out"; else echo "$out" >&2; fi
exit "$code"
"""


def _block() -> str:
    text = SKILL.read_text(encoding="utf-8")
    blocks = re.findall(r"^JOURNAL=\n.*?(?=^```)", text, re.M | re.S)
    assert len(blocks) == 1, "SKILL.md needs one block that sets JOURNAL"
    return blocks[0]


@pytest.mark.skipif(
    sys.platform == "win32", reason="the stand-in gh is a sh script; CI (ubuntu-latest) runs this"
)
@pytest.mark.parametrize(
    "directory, push, expected",
    [
        (("", 0), ("true", 0), "JOURNAL=repo"),
        (("", 0), ("false", 0), "JOURNAL=memory"),
        (("gh: Not Found (HTTP 404)", 1), ("true", 0), "JOURNAL=memory"),
        (
            ("gh: API rate limit exceeded (HTTP 403)", 1),
            ("true", 0),
            "JOURNAL=unread: gh: API rate limit exceeded (HTTP 403)",
        ),
        (
            ("", 0),
            ("error connecting to api.github.com", 1),
            "JOURNAL=unread: error connecting to api.github.com",
        ),
    ],
    ids=["repo", "no-push-rights", "no-directory", "directory-unread", "rights-unread"],
)
def test_the_private_journal_is_chosen_only_on_an_answer(tmp_path, directory, push, expected):
    bash = shutil.which("bash")
    assert bash, "bash is required to run the block"
    gh = tmp_path / "gh"
    gh.write_text(GH, encoding="utf-8", newline="\n")
    gh.chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "REPO": "octo-org/service",
        "DIR_OUT": directory[0],
        "DIR_CODE": str(directory[1]),
        "PUSH_OUT": push[0],
        "PUSH_CODE": str(push[1]),
    }
    done = subprocess.run(
        [bash, "-c", _block()], env=env, capture_output=True, text=True, encoding="utf-8"
    )
    assert done.stdout.splitlines() == [expected], done.stderr
