"""The operator's own config repo: where it is and what its config/repos.conf says.

Skills run in many repos and need one list of repos that is not in the repo at hand. `operator.json` names
the repo that holds it:

    {"config_repo": "OWNER/REPO"}

Copy `config/operator.example.json` to `~/.claude/operator.json`: a plugin update replaces the plugin's own
folder, and that file stays. Without one there, `config/operator.json` of the plugin is read, for a plugin
that ships its owner's. Without either there is no list: only the repos your own `gh` login owns count as
yours.

    python -X utf8 operator_conf.py config-repo    # prints OWNER/REPO; exit 3 when none is named
    python -X utf8 operator_conf.py repos-conf     # prints that repo's config/repos.conf; exit 3 the same

Any other failure (a broken operator.json, a read GitHub refused) exits 1 with the reason: an unread list
is not an empty one. Stdlib only.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

PLUGIN_FILE = Path(__file__).resolve().parents[1] / "config" / "operator.json"
NONE_NAMED = 3


class ConfError(Exception):
    """The config cannot be read; the message says why."""


def operator_file() -> Path:
    """The user's own operator.json when there is one, else the plugin's."""
    own = Path.home() / ".claude" / "operator.json"
    return own if own.exists() else PLUGIN_FILE


def config_repo(path: Path | None = None) -> str | None:
    """OWNER/REPO of the operator's config repo, or None when no operator.json exists."""
    path = path or operator_file()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfError(f"{path}: {exc}") from exc
    try:
        repo = json.loads(text)["config_repo"]
    except (ValueError, KeyError, TypeError) as exc:
        raise ConfError(f"{path}: needs a JSON object with a config_repo") from exc
    if not isinstance(repo, str) or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ConfError(f"{path}: config_repo must be OWNER/REPO, is {repo!r}")
    return repo


def repos_conf(repo: str) -> str:
    """The text of `config/repos.conf` on the default branch of `repo`."""
    proc = subprocess.run(
        [
            "gh",
            "api",
            f"repos/{repo}/contents/config/repos.conf",
            "-H",
            "Accept: application/vnd.github.raw",
        ],
        capture_output=True,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", "replace").strip()
        raise ConfError(f"reading {repo} config/repos.conf failed (exit {proc.returncode}): {err}")
    return proc.stdout.decode("utf-8")


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] not in ("config-repo", "repos-conf"):
        print("usage: operator_conf.py config-repo | repos-conf", file=sys.stderr)
        return 2
    try:
        repo = config_repo()
        if repo is None:
            print(
                "operator_conf: no ~/.claude/operator.json, so no config repo is named",
                file=sys.stderr,
            )
            return NONE_NAMED
        sys.stdout.write(repo + "\n" if argv[0] == "config-repo" else repos_conf(repo))
    except (ConfError, OSError, UnicodeDecodeError) as exc:
        print(f"operator_conf: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
