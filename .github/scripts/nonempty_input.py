"""Fail a required check whose tool had nothing to check (#2222, failure-class row 5).

ruff exits 0, with a warning, on a tree where it finds no Python files (an `exclude` that
matches everything, a checkout that brought nothing), and gitleaks reports no leaks on a
commit range that holds no commit it scans. Both read as a clean result. Each subcommand
reads the input set its tool is about to check and exits 1 when that set is empty.

  ruff-files            stdin: `ruff check --show-files` output, one path per line.
  ruff-format           stdin: `ruff format --check` output. Echoed to stdout, then its
                        summary line is read for the number of files ruff looked at; a
                        summary this script cannot read counts as none (fail closed).
  git-range BASE HEAD   the commits the gitleaks job scans on a pull_request: the non-merge
                        commits in BASE..HEAD, second parents' included (#2253).

In the workflows the tool's output is piped in under `set -o pipefail`, so the tool's own
failure still fails the step. Stdlib only.
"""

import argparse
import re
import subprocess
import sys

# ruff format --check's last stdout line: "N file(s) would be reformatted", "M file(s)
# already formatted", or both joined by ", ". Pinned by tests that run the locked ruff.
_FORMAT_PART = re.compile(r"(\d+) files? (?:would be reformatted|already formatted)")


def _error(message):
    print(f"::error::{message}; an empty input is not a pass", file=sys.stderr)
    return 1


def count_listed_files(text):
    """Paths in a `ruff check --show-files` listing."""
    return sum(1 for line in text.splitlines() if line.strip())


def count_format_files(text):
    """Files a `ruff format --check` report covers, from its summary line; 0 when the last
    line is not a summary."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return 0
    total = 0
    for part in lines[-1].split(", "):
        m = _FORMAT_PART.fullmatch(part)
        if not m:
            return 0
        total += int(m.group(1))
    return total


def count_scanned_commits(base, head):
    """Commits in `base..head` that `--no-merges` keeps: the range the PR scan reads."""
    out = subprocess.run(
        ["git", "rev-list", "--count", "--no-merges", f"{base}..{head}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return int(out.strip())


def cmd_ruff_files(_args):
    n = count_listed_files(sys.stdin.read())
    if n == 0:
        return _error("ruff check found no Python files to check")
    print(f"ruff check: {n} files")
    return 0


def cmd_ruff_format(_args):
    text = sys.stdin.read()
    sys.stdout.write(text)
    if count_format_files(text) == 0:
        return _error("ruff format --check reported no files")
    return 0


def cmd_git_range(args):
    span = f"{args.base}..{args.head}"
    try:
        n = count_scanned_commits(args.base, args.head)
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or "").strip().replace("\n", " ")
        print(f"::error::git rev-list {span} failed: {detail}", file=sys.stderr)
        return 1
    if n == 0:
        return _error(f"no non-merge commit in {span} for gitleaks to scan")
    print(f"gitleaks: {n} commit{'' if n == 1 else 's'} to scan")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("ruff-files").set_defaults(fn=cmd_ruff_files)
    sub.add_parser("ruff-format").set_defaults(fn=cmd_ruff_format)
    p = sub.add_parser("git-range")
    p.add_argument("base")
    p.add_argument("head")
    p.set_defaults(fn=cmd_git_range)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
