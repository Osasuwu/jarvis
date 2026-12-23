"""A stand-in for the gitleaks CLI, for the `exp` tests.

Answers the two calls the wrapper makes, in gitleaks 8's shape:

    fake_gitleaks.py version
    fake_gitleaks.py dir SOURCE --report-format json --report-path REPORT [other flags ignored]

`dir` reports every match of one rule, gitleaks' `github-pat`, in every file under SOURCE, as a
JSON list of findings with gitleaks' field names, and exits 0 (the wrapper passes `--exit-code 0`).
`version` prints FAKE_GITLEAKS_VERSION when set, else 8.24.3.
With FAKE_GITLEAKS_FAIL set it exits 7 and writes no report, as a crashed scanner would. Each
`dir` call appends one line to FAKE_GITLEAKS_LOG, when set: the names of the files it was given.

Like gitleaks, it skips a line that carries an inline `gitleaks:allow`, and it honours a
`.gitleaksignore` in the folder it scans (crudely: one there switches every finding off). With
FAKE_GITLEAKS_LATE set to a folder, its first `dir` call writes `late.txt`, holding
FAKE_GITLEAKS_LATE_TEXT, into every `channels/` folder under it: a process the harness left
behind, writing after the scan.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

RULES = (("github-pat", "GitHub Personal Access Token", re.compile(r"ghp_[0-9A-Za-z]{36}")),)


def scan(source: Path) -> list[dict]:
    findings = []
    if (source / ".gitleaksignore").is_file():
        return findings
    for path in sorted(p for p in source.rglob("*") if p.is_file()):
        text = path.read_text(encoding="utf-8", errors="replace")
        for number, line in enumerate(text.splitlines(), 1):
            if "gitleaks:allow" in line:
                continue
            for rule, description, pattern in RULES:
                for match in pattern.finditer(line):
                    # FAKE_GITLEAKS_BAD_SECRET: report a Secret the file does not hold, so the
                    # wrapper's redaction misses and only its re-scan can catch the finding.
                    secret = (
                        match.group()[::-1]
                        if os.environ.get("FAKE_GITLEAKS_BAD_SECRET")
                        else match.group()
                    )
                    findings.append(
                        {
                            "RuleID": rule,
                            "Description": description,
                            "StartLine": number,
                            "EndLine": number,
                            "StartColumn": match.start() + 1,
                            "EndColumn": match.end(),
                            "Match": match.group(),
                            "Secret": secret,
                            "File": str(path),
                            "SymlinkFile": "",
                            "Commit": "",
                            "Entropy": 4.8,
                            "Author": "",
                            "Email": "",
                            "Date": "",
                            "Message": "",
                            "Tags": [],
                            "Fingerprint": f"{path}:{rule}:{number}",
                        }
                    )
    return findings


def main(argv: list[str]) -> int:
    if argv[:1] == ["version"]:
        print(os.environ.get("FAKE_GITLEAKS_VERSION", "8.24.3"))
        return 0
    if argv[:1] != ["dir"] or "--report-path" not in argv:
        print(f"fake gitleaks: unexpected call {argv}", file=sys.stderr)
        return 2
    source = Path(argv[1])
    log = os.environ.get("FAKE_GITLEAKS_LOG")
    if log:
        with open(log, "a", encoding="utf-8") as out:
            out.write(json.dumps(sorted(p.name for p in source.rglob("*") if p.is_file())) + "\n")
    if os.environ.get("FAKE_GITLEAKS_FAIL"):
        print("fake gitleaks: failing on purpose", file=sys.stderr)
        return 7
    late = os.environ.get("FAKE_GITLEAKS_LATE")
    if late:
        for channels in Path(late).rglob("channels"):
            if not (channels / "late.txt").exists():
                (channels / "late.txt").write_text(
                    os.environ.get("FAKE_GITLEAKS_LATE_TEXT", "late\n"), encoding="utf-8"
                )
    report = Path(argv[argv.index("--report-path") + 1])
    report.write_text(json.dumps(scan(source)), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
