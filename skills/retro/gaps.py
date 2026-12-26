"""The workaround sweep's write path into the gap ledger.

The ledger is `<store>/memory/gaps.md`, store-wide and append-only; its
header fixes the line format. The sweep appends a `gap` line with source `sweep` per manual workaround
it finds, and only through `append`, which checks every field: a line that drifts from the format, or
quotes transcript content into a synced file, is refused rather than written.

    python gaps.py status [--store DIR]
    python gaps.py append --transcript PATH --project OWNER/REPO|- --key KEY --sentence TEXT
                          [--store DIR] [--date YYYY-MM-DD] [--device NAME]
    python gaps.py digest <transcript.jsonl> <out.txt>
    python gaps.py clean <folder>
    python gaps.py check [--store DIR]

`clean` deletes the digests of one sweep: the `<number>.txt` files in the folder, then the folder. It
deletes nothing when the folder holds anything else (the unattended guard refuses `rm -r`, and
the digests stayed on disk).

`check` reads every entry, whoever wrote it, a session's own `gap` line included:
the kind and field count, the date, the source, a session id that is one
word and not an unexpanded `$CLAUDE_CODE_SESSION_ID` (a quoted heredoc leaves the name), and `append`'s own key, project and sentence rules. A line that starts like an entry and gets the
separator wrong is named rather than skipped. A `proposed` line names an issue in the config repo
(`scripts/operator_conf.py`), or in any repo when no config repo is named.

A line a session appended and then ended without a Stop stays in the store's working tree,
uncommitted: the memory-sync hook commits it at the next sync on that device, any session's start or
any turn's end there, and the next Stop pushes it. It is late, not lost, unless the store is deleted
first.

Output, tab-separated:
    ledger ok <path> <n> entries         status; then one line per capability key:
    key <key> <n> gap lines <m> sessions <open|proposed|declined|built>
    appended <line>                      append, exit 0
    duplicate <key> <session>            append, exit 0: a sweep line for this key and session exists
    refused <field>: <reason>            append, exit 2: nothing written
    malformed <line number> <field>: <reason>   check, one per malformed entry
    ledger checked <path> <n> entries <m> malformed   check, exit 0, or 2 when m > 0
    digest                               prints nothing; lines it cannot parse are counted on stderr, and a
                                         transcript with no user or assistant content is exit 1, no file
    ledger absent <path>                 exit 3: nothing written, the file is not created
    ledger unreadable <path> <error>     exit 3: nothing written

The ledger is never created here. An absent one means that the device has no store, that its store has
not synced the file yet, or that nobody started one; a second file, created while the first is on its
way, would conflict with it on the next pull. To start one, once, in a store set up by
`scripts/setup_memory_sync.py`: write `memory/gaps.md` with the heading `# Gap ledger` and these lines
below it, indented as here so that none is read as an entry, and add `memory/gaps.md merge=union` to
the store repo's `.gitattributes`, so that two devices' appends both survive.

    - gap · <YYYY-MM-DD> · <session|sweep> · <session id> · <device> · <project> · <capability key> · <one sentence>
    - proposed · <capability key> · <issue>
    - declined · <capability key> · <reason>
    - built · <capability key> · <skill> · <usage signal> · <removal condition>
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import socket
import sys
from datetime import date
from pathlib import Path

SEP = " · "
KINDS = ("gap", "proposed", "declined", "built")
ENTRY = re.compile(r"^- (gap|proposed|declined|built) · ")
KEY = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PROJECT = re.compile(r"^(?:-|[^/\s·]+/[^/\s·]+)$")
MAX_SENTENCE = 300
OPERATOR_CONF = Path(__file__).resolve().parents[2] / "scripts" / "operator_conf.py"


class LedgerError(Exception):
    def __init__(self, state: str, path: Path, detail: str = ""):
        super().__init__(state)
        self.state, self.path, self.detail = state, path, detail

    def line(self) -> str:
        tail = f"\t{self.detail}" if self.detail else ""
        return f"ledger\t{self.state}\t{self.path}{tail}"


def default_store() -> Path:
    env = os.environ.get("JARVIS_MEMORY_STORE")
    return Path(env).expanduser() if env else Path.home() / ".claude" / "memory-store"


def ledger_path(store: Path) -> Path:
    return store / "memory" / "gaps.md"


def read_ledger(path: Path) -> str:
    if not path.exists():
        raise LedgerError("absent", path)
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise LedgerError("unreadable", path, " ".join(str(e).split())) from e


def entries(text: str) -> list[list[str]]:
    """Each entry line split into its fields; a line not starting `- <kind> · ` is not an entry."""
    return [line[2:].split(SEP) for line in text.splitlines() if ENTRY.match(line)]


def session_id(transcript: Path) -> str:
    """The session a transcript belongs to.

    A session's own transcript is `<project>/<session>.jsonl`; a subagent's sits under
    `<project>/<session>/subagents/…`, and its finds are its parent session's.
    """
    parts = transcript.parts
    if "subagents" in parts:
        return parts[parts.index("subagents") - 1]
    return transcript.stem


# Secret-shaped strings: a digest goes to a subagent, a sentence into a synced file.
SECRETS = [
    (
        re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
        "[REDACTED-GH-TOKEN]",
    ),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"), "[REDACTED-KEY]"),
    (re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), "[REDACTED-SLACK]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED-AWS]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"), "[REDACTED-JWT]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{16,}"), r"\1[REDACTED]"),
    (
        re.compile(
            r"(?i)\b([A-Z0-9_]*(?:TOKEN|SECRET|API_KEY|APIKEY|PASSWORD|PASSWD|CREDENTIAL)[A-Z0-9_]*)"
            r"(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|\S+)"
        ),
        r"\1\2[REDACTED]",
    ),
    (re.compile(r"[A-Za-z0-9+/_-]{48,}={0,2}"), "[REDACTED-BLOB]"),
]


def redact(text: str) -> str:
    for rx, repl in SECRETS:
        text = rx.sub(repl, text)
    return text


# The sentence is the writer's own words (ledger header): no quoted content, no path, secret or
# personal data. Checked in this order; the first hit is the reason.
SENTENCE_RULES = [
    ("line break", re.compile(r"[\r\n]")),
    ("separator", re.compile(r"·")),
    ("quote", re.compile(r"[\"`“”„«»‘’]|(?<![A-Za-z])'|'(?![A-Za-z])")),
    ("url", re.compile(r"(?i)\bhttps?:|\bwww\.")),
    ("email", re.compile(r"\S@\S")),
    ("path", re.compile(r"[/\\]")),
]


def check(sentence: str, key: str, project: str) -> str | None:
    if not sentence.strip():
        return "sentence: empty"
    if len(sentence) > MAX_SENTENCE:
        return f"sentence: longer than {MAX_SENTENCE} characters"
    for reason, rx in SENTENCE_RULES:
        if rx.search(sentence):
            return f"sentence: {reason}"
    if redact(sentence) != sentence:
        return "sentence: secret"
    if not KEY.match(key):
        return "key: not lowercase words joined by -"
    if not PROJECT.match(project):
        return "project: not owner/repo or -"
    return None


def append(
    store: Path, transcript: Path, project: str, key: str, sentence: str, day: date, device: str
) -> tuple[int, str]:
    reason = check(sentence, key, project)
    if reason:
        return 2, f"refused\t{reason}"
    path = ledger_path(store)
    text = read_ledger(path)
    session = session_id(transcript)
    for fields in entries(text):
        if (
            fields[0] == "gap"
            and len(fields) == 8
            and fields[2] == "sweep"
            and fields[3] == session
            and fields[6] == key
        ):
            return 0, f"duplicate\t{key}\t{session}"
    line = "- " + SEP.join(
        ["gap", day.isoformat(), "sweep", session, device, project, key, sentence.strip()]
    )
    lead = "" if not text or text.endswith("\n") else "\n"
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(f"{lead}{line}\n")
    return 0, f"appended\t{line}"


# --- check: every entry against the header's format, whoever wrote it ---------------------------

FIELDS = {"gap": 8, "proposed": 3, "declined": 3, "built": 5}
# A line meant as an entry: `-` and a kind word at column 0, whatever follows. The header's own
# bullets (`- \`gap\`: …`) and indented templates are not; a wrong separator is named, not skipped.
ATTEMPT = re.compile(r"^-\s*(gap|proposed|declined|built)(?![A-Za-z])", re.I)
ANY_ISSUE = re.compile(r"[\w.-]+/[\w.-]+#\d+")
SKILL = re.compile(r"^jarvis:[a-z0-9]+(?:-[a-z0-9]+)*$")


def is_day(text: str) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", text)) and bool(date.fromisoformat(text))
    except ValueError:
        return False


def config_repo() -> str | None:
    """The operator's config repo, where proposals are filed; None when none is named."""
    spec = importlib.util.spec_from_file_location("operator_conf", OPERATOR_CONF)
    conf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(conf)
    try:
        return conf.config_repo()
    except conf.ConfError as e:
        raise ValueError(" ".join(str(e).split())) from e


def check_issue(issue: str) -> str | None:
    try:
        repo = config_repo()
    except ValueError as e:
        return f"issue: the config repo cannot be read: {e}"
    if repo is None:
        return None if ANY_ISSUE.fullmatch(issue) else "issue: not OWNER/REPO#N"
    return None if re.fullmatch(re.escape(repo) + r"#\d+", issue) else f"issue: not {repo}#N"


def check_entry(line: str) -> str | None:
    """The first field of an entry line that breaks the header's format, as `<field>: <reason>`."""
    kind = next((k for k in KINDS if line.startswith(f"- {k}{SEP}")), None)
    if kind is None:
        return "kind: not `- <kind> · ` with ` · ` between fields"
    fields = line[2:].split(SEP)
    if len(fields) != FIELDS[kind]:
        return f"fields: {len(fields)}, a {kind} line has {FIELDS[kind]}"
    if any(not f.strip() for f in fields):
        return f"field {next(i for i, f in enumerate(fields) if not f.strip()) + 1}: empty"
    if kind == "gap":
        _, day, source, session, device, project, key, sentence = fields
        if not is_day(day):
            return "date: not YYYY-MM-DD"
        if source not in ("session", "sweep"):
            return "source: not session or sweep"
        if "$" in session or re.search(r"\s", session):
            return "session id: an unexpanded variable or not one word"
        if re.search(r"\s", device):
            return "device: not one word"
        return check(sentence, key, project)
    if not KEY.match(fields[1]):
        return "key: not lowercase words joined by -"
    if kind == "proposed":
        return check_issue(fields[2])
    if kind == "built" and not SKILL.match(fields[2]):
        return "skill: not jarvis:<name>"
    return None


def check_ledger(text: str) -> tuple[int, list[tuple[int, str]]]:
    """(well-formed entries, [(line number, reason)] for each malformed one)."""
    good, bad = 0, []
    for n, line in enumerate(text.splitlines(), 1):
        if not ATTEMPT.match(line):
            continue
        reason = check_entry(line)
        if reason is None:
            good += 1
        else:
            bad.append((n, reason))
    return good, bad


def status(store: Path) -> list[str]:
    path = ledger_path(store)
    found = entries(read_ledger(path))
    gaps: dict[str, list[str]] = {}
    state: dict[str, str] = {}
    for fields in found:
        if fields[0] == "gap" and len(fields) == 8:
            gaps.setdefault(fields[6], []).append(fields[3])
        elif fields[0] != "gap" and len(fields) >= 2:
            state[fields[1]] = fields[0]
    out = [f"ledger\tok\t{path}\t{len(found)} entries"]
    for key in sorted(gaps):
        sessions = gaps[key]
        out.append(
            f"key\t{key}\t{len(sessions)} gap lines\t{len(set(sessions))} sessions\t"
            f"{state.get(key, 'open')}"
        )
    return out


# --- digest: a condensed transcript, subagent records kept --------------------------------------

USER, ASSISTANT, TOOL, RESULT = 2000, 800, 400, 300  # characters kept per item
CAP = 120_000  # characters per digest; head and tail kept


def clip(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n] + f" […{len(text) - n} chars]"


def items(record: dict) -> list[str]:
    t = record.get("type")
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    out = []
    for c in content or []:
        if not isinstance(c, dict):
            continue
        ct = c.get("type")
        if ct == "text" and c.get("text", "").strip():
            out.append(
                ("U: " + clip(c["text"], USER))
                if t == "user"
                else ("A: " + clip(c["text"], ASSISTANT))
            )
        elif ct == "tool_use":
            out.append(
                f"T: {c.get('name')} " + clip(json.dumps(c.get("input"), ensure_ascii=False), TOOL)
            )
        elif ct == "tool_result":
            body = c.get("content")
            if isinstance(body, list):
                body = " ".join(x.get("text", "") for x in body if isinstance(x, dict))
            tag = "R(error): " if c.get("is_error") else "R: "
            out.append(tag + clip(str(body or ""), RESULT))
    return out


def digest(path: Path) -> tuple[str, int]:
    """(user text, assistant text, tool calls and clipped results, secrets redacted; the number of
    lines that are not a JSON object).

    `isSidechain` records are kept: they are all a subagent transcript holds.
    """
    lines, torn = [], 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            if not raw.strip():
                continue
            try:
                r = json.loads(raw)
            except ValueError:
                r = None
            if not isinstance(r, dict):
                torn += 1
                continue
            if r.get("type") not in ("user", "assistant") or r.get("isMeta"):
                continue
            lines += items(r)
    text = redact("\n".join(lines))
    if len(text) > CAP:
        half = CAP // 2
        text = (
            text[:half] + f"\n[… {len(text) - CAP} chars of the middle omitted …]\n" + text[-half:]
        )
    return text, torn


def clean(folder: Path) -> int:
    """Delete a folder of digests; 1, and nothing deleted, when it holds anything else."""
    if folder.is_symlink() or not folder.is_dir():
        sys.stderr.write(f"clean: no folder {folder}\n")
        return 1
    found = list(folder.iterdir())
    other = [
        p.name
        for p in found
        if p.is_symlink() or not p.is_file() or not re.fullmatch(r"\d+\.txt", p.name)
    ]
    if other:
        sys.stderr.write(
            f"clean: nothing deleted, {folder} holds what is no digest: {', '.join(sorted(other)[:5])}\n"
        )
        return 1
    for path in found:
        path.unlink()
    folder.rmdir()
    print(f"cleaned\t{folder}\t{len(found)} digests")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_status = sub.add_parser("status")
    p_status.add_argument("--store", type=Path, default=None)
    p_append = sub.add_parser("append")
    p_append.add_argument("--store", type=Path, default=None)
    p_append.add_argument("--transcript", type=Path, required=True)
    p_append.add_argument("--project", required=True)
    p_append.add_argument("--key", required=True)
    p_append.add_argument("--sentence", required=True)
    p_append.add_argument("--date", type=date.fromisoformat, default=None)
    p_append.add_argument("--device", default=None)
    p_check = sub.add_parser("check")
    p_check.add_argument("--store", type=Path, default=None)
    p_clean = sub.add_parser("clean")
    p_clean.add_argument("folder", type=Path)
    p_digest = sub.add_parser("digest")
    p_digest.add_argument("transcript", type=Path)
    p_digest.add_argument("out", type=Path)
    args = parser.parse_args(argv)
    out = sys.stdout
    if args.cmd == "clean":
        return clean(args.folder)
    if args.cmd == "digest":
        text, torn = digest(args.transcript)
        if torn:
            sys.stderr.write(
                f"digest: {torn} lines are not JSON records and were left out: {args.transcript}\n"
            )
        if not text:
            sys.stderr.write(
                f"digest: no user or assistant content found, nothing written: {args.transcript}\n"
            )
            return 1
        args.out.write_text(text, encoding="utf-8")
        return 0
    store = args.store or default_store()
    try:
        if args.cmd == "status":
            out.write("".join(line + "\n" for line in status(store)))
            return 0
        if args.cmd == "check":
            path = ledger_path(store)
            good, bad = check_ledger(read_ledger(path))
            out.write("".join(f"malformed\t{n}\t{reason}\n" for n, reason in bad))
            out.write(f"ledger\tchecked\t{path}\t{good} entries\t{len(bad)} malformed\n")
            return 2 if bad else 0
        code, line = append(
            store,
            args.transcript,
            args.project,
            args.key,
            args.sentence,
            args.date or date.today(),
            args.device or socket.gethostname(),
        )
    except LedgerError as e:
        out.write(e.line() + "\n")
        if not store.is_dir():
            sys.stderr.write(
                f"no memory store at {store} (scripts/setup_memory_sync.py sets one up), so no gap "
                "is recorded here\n"
            )
        return 3
    out.write(line + "\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
