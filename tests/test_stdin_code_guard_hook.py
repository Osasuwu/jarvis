"""PreToolUse stdin-code-guard: code runs from a file, not from stdin or a multi-line `python -c`.

Runs the real `hooks/stdin-code-guard.py` as a subprocess with PreToolUse payloads (shape:
code.claude.com/docs/en/hooks.md), and the real `hooks/hooks.json` registration through bash.
Exit 2 is the harness's "block this call" contract; the deny message is what the agent reads, so
its prefix, its reason and its pointer to Write-then-run are asserted as literals.
"""

import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "hooks" / "stdin-code-guard.py"
HOOKS = REPO_ROOT / "hooks" / "hooks.json"
BASH = shutil.which("bash")

PREFIX = "BLOCKED (stdin-code-guard): "
STDIN = "reads its program from stdin"
MULTILINE = "spans more than one line"
# The write-a-file alternative the message must name (AC1).
ALTERNATIVE = "Write the code to a file with the Write tool, then run the file"


# The other advice: the program is already in a file.
SAVED = re.compile(r"The program is saved as `([^`]+)`: run that file")


@pytest.fixture(autouse=True)
def temp_folder(tmp_path, monkeypatch):
    """The refusal saves the program under the temp folder."""
    for name in ("TMPDIR", "TEMP", "TMP"):
        monkeypatch.setenv(name, str(tmp_path))


def run_hook(command: str, tool: str = "Bash") -> subprocess.CompletedProcess:
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": {"command": command},
    }
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        input=json.dumps(payload).encode(),
        capture_output=True,
        timeout=30,
    )


# (tool, command, the reason the deny must give)
DENIED = [
    # AC1: an interpreter reading its program from a heredoc, a here-string or a pipe
    ("Bash", "python - <<'EOF'\nimport sys\nprint(sys.argv)\nEOF", STDIN),
    ("Bash", "python3 - <<EOF\nprint(1)\nEOF", STDIN),
    ("Bash", "python -X utf8 - <<'PY'\nprint('x')\nPY", STDIN),
    ("Bash", "python -I - 2>&1 <<-'EOF'\n\tprint(1)\n\tEOF", STDIN),
    ("Bash", "cd repo && python - <<'EOF'\nprint(1)\nEOF\necho done", STDIN),
    ("Bash", "PYTHONUTF8=1 python - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "uv run python - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "uv run --with pandas python - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "uv run -p 3.12 python - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "timeout 60 python - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "timeout -k 5 60 python3 - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "env PYTHONUTF8=1 python - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "env -u FOO python - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "python3.13t - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "/usr/bin/python3.12 - <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "python <<'EOF'\nprint(1)\nEOF", STDIN),
    ("Bash", "python - <<< 'print(1)'", STDIN),
    ("Bash", "cat x | python -", STDIN),
    ("Bash", "cat x.py | python3", STDIN),
    ("Bash", "node - <<'EOF'\nconsole.log(1)\nEOF", STDIN),
    ("Bash", "echo 'console.log(1)' | node -", STDIN),
    ("PowerShell", "@'\nimport sys\nprint(sys.argv)\n'@ | python -", STDIN),
    ("PowerShell", "Get-Content x.py | py -3 -", STDIN),
    ("PowerShell", "$code | & 'C:\\Python312\\python.exe' -", STDIN),
    # AC2: a `python -c` program on more than one line
    ("Bash", 'python -c "import sys\nprint(sys.argv)"', MULTILINE),
    ("Bash", "python3 -c 'a = 1\nprint(a)'", MULTILINE),
    ("Bash", 'python -X utf8 -c "\nprint(1)\n"', MULTILINE),
    ("Bash", "python -Ic 'import os\nprint(os.sep)'", MULTILINE),
    ("Bash", "python -c $'import os\\nprint(os.sep)'", MULTILINE),
    ("Bash", "cd repo; python -c \"$(cat <<'EOF'\nprint(1)\nEOF\n)\"", MULTILINE),
    ("PowerShell", 'python -c "import sys\nprint(sys.version)"', MULTILINE),
    ("PowerShell", 'python -c "import sys`nprint(sys.version)"', MULTILINE),
]

ALLOWED = [
    # AC2: one-line -c, a `\n` escape inside a one-line string included
    ("Bash", 'python -c "print(1)"'),
    ("Bash", 'python -c "import json; print(json.dumps({}))"'),
    ("Bash", "python -c \"print('a\\nb')\""),
    ("PowerShell", 'python -c "print(1)"'),
    # AC3: a script file, a module, data piped into either
    ("Bash", "python script.py"),
    ("Bash", "python -m pytest -q tests"),
    ("Bash", "python -X utf8 -m pytest tests/test_x.py -q"),
    ("Bash", "cat data.json | python script.py"),
    ("Bash", "cat data.json | python -m json.tool"),
    ("Bash", "python script.py - <<'EOF'\ninput line\nEOF"),
    ("Bash", "python script.py -c 'a\nb'"),
    ("Bash", 'python -c "print(1)" | python script.py'),
    ("Bash", "node script.js"),
    ("PowerShell", "python -m pytest tests -q"),
    # an interpreter with no script whose stdin is not fed: a file redirect, `||`, a comment
    ("Bash", "python --version"),
    ("Bash", "py --list"),
    ("Bash", "python - < script.py"),
    ("Bash", "cat x || python - < script.py"),
    ("Bash", "git log | head # cat x | python -"),
    # AC3: a heredoc into anything that is not an interpreter, its body naming one included
    ("Bash", "cat >> decisions.md <<'EOF'\n- 2026-11-10 — ran python - <<'X' once\nEOF"),
    ("Bash", "git commit -F - <<'EOF'\nfix: x\n\ncat x | python -\nEOF"),
    ("Bash", "git commit -m \"$(cat <<'EOF'\nfix: don't pipe into python -\nEOF\n)\""),
    ("Bash", 'echo "python - <<EOF" > notes.txt'),
    ("Bash", "cat f | grep python -"),
    ("PowerShell", "@'\npython - <<EOF\n'@ | Set-Content notes.txt"),
    # an apostrophe in the body: read as a plain '...' string, the next line would be a command
    ("PowerShell", "@'\nit's data\ncat x | python -\n'@ | Set-Content notes.txt"),
]


@pytest.mark.parametrize("tool,command,reason", DENIED)
def test_code_from_stdin_or_a_multi_line_c_is_denied_with_a_file_to_run_or_to_write(
    tool, command, reason
):
    proc = run_hook(command, tool)
    stderr = proc.stderr.decode("utf-8")
    assert proc.returncode == 2, (command, stderr)
    assert stderr.startswith(PREFIX), stderr
    assert reason in stderr, stderr
    assert (ALTERNATIVE in stderr) != bool(SAVED.search(stderr)), stderr


BODY = "import re\nprint(re.sub(r'\\d+', \"$x `y`\", 'a1'))"
HANDED_BACK = [
    ("Bash", f"cd repo && python - a.txt <<'EOF' | head\n{BODY}\nEOF\necho done", BODY),
    ("Bash", f'python <<"EOF"\n{BODY}\nEOF', BODY),
    ("Bash", f"cat <<'EOF' | python3 -\n{BODY}\nEOF", BODY),
    ("Bash", "python - <<-'EOF'\n\tprint(1)\n\tEOF", "print(1)"),
    ("Bash", "python -c 'a = 1\nprint(a)'", "a = 1\nprint(a)"),
    ("PowerShell", f"@'\n{BODY}\n'@ | python -", BODY),
    ("PowerShell", f"@'\r\n{BODY}\r\n'@ | & 'C:\\Python312\\python.exe' -", BODY),
]


@pytest.mark.parametrize("tool,command,program", HANDED_BACK)
def test_the_refused_program_comes_back_as_a_file_word_for_word(tool, command, program):
    stderr = run_hook(command, tool).stderr.decode("utf-8")
    path = Path(SAVED.search(stderr)[1])
    assert path.suffix == ".py"
    assert path.read_text(encoding="utf-8") == program + "\n"
    assert ALTERNATIVE not in stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="runs the saved file")
def test_a_node_program_comes_back_as_a_file_node_runs():
    stderr = run_hook(
        "node - <<'EOF'\nconsole.log(typeof require('fs').readFileSync)\nEOF"
    ).stderr.decode("utf-8")
    ran = subprocess.run(
        ["node", SAVED.search(stderr)[1]], capture_output=True, text=True, timeout=30
    )
    assert ran.stdout == "function\n", ran.stderr


# Where the text the interpreter would get is not certain, or is not the text in the command.
@pytest.mark.parametrize(
    "tool,command",
    [
        ("Bash", "python - <<EOF\nprint('$HOME')\nEOF"),
        ("Bash", 'python -c "a = 1\nprint($a)"'),
        ("Bash", "cat > notes.txt <<'EOF'\nnot code\nEOF\ncat x.py | python -"),
        ("Bash", "sed s/a/b/ <<'EOF' | python -\nprint('a')\nEOF"),
        ("Bash", "python - <<'A'\nprint(1)\nA\npython - <<'B'\nprint(2)\nB"),
        ("PowerShell", "@'\nnot code\n'@ | Set-Content n.txt; Get-Content x.py | py -3 -"),
        # data for a script, beside the refused command
        ("Bash", "python tool.py <<'EOF'\n{}\nEOF\ncat x.py | python -"),
        ("Bash", "cat <<'EOF' | python tool.py\n{}\nEOF\ncat x.py | python -"),
        ("Bash", "cat x.py | python - a && python run.py <<'EOF'\ndata\nEOF"),
        ("Bash", "grep -v python - <<'EOF' | python -\nprint(1)\nEOF"),
        ("PowerShell", "@'\n{}\n'@ | python tool.py; Get-Content x.py | python -"),
        # an opener line that is not the whole of it, or whose stdin is something else
        ("Bash", "python - <<'EOF' \\\n  2>&1 | head\nprint(1)\nEOF"),
        ("Bash", "python - <<'EOF' 'a\nb'\nprint(1)\nEOF"),
        ("Bash", "python - <<'EOF' < x.py\nprint(1)\nEOF"),
        ("Bash", "cat x.py | python - 3<<'EOF'\nprint(1)\nEOF"),
        # heredoc text inside a `-c` program, which the splitter drops
        ("Bash", 'python -c \'s = """\ncat <<EOF\nhi\nEOF\n"""\nprint(s)\''),
        # a lone surrogate, which no file can hold
        ("Bash", "python - <<'EOF'\nprint('\ud83d')\nEOF"),
    ],
)
def test_a_program_it_cannot_be_sure_of_is_not_saved(tool, command, tmp_path):
    proc = run_hook(command, tool)
    stderr = proc.stderr.decode("utf-8")
    assert proc.returncode == 2
    assert ALTERNATIVE in stderr and not SAVED.search(stderr)
    assert not list(tmp_path.rglob("*.py"))


def test_a_folder_it_cannot_write_still_refuses(tmp_path):
    (tmp_path / "jarvis-stdin-code").write_text("a file in the way")
    proc = run_hook("python - <<'EOF'\nprint(1)\nEOF")
    assert proc.returncode == 2 and ALTERNATIVE in proc.stderr.decode("utf-8")


# The Terminal-panel tool's command runs in PowerShell on Windows and in the host's sh over SSH, so it
# is read both ways (Osasuwu/jarvis#2145 AC2). Each spelling is `python` to one shell only.
@pytest.mark.parametrize("command", ["echo 'print(1)' | pyth\\on -", "echo 'print(1)' | pyth`on -"])
def test_a_terminal_command_is_read_as_powershell_and_as_posix_shell(command):
    proc = run_hook(command, "mcp__terminal__run_in_terminal")
    stderr = proc.stderr.decode("utf-8")
    assert proc.returncode == 2, stderr
    assert stderr.startswith(PREFIX + "`python` " + STDIN), stderr


@pytest.mark.parametrize("tool,command", ALLOWED)
def test_a_file_a_module_a_one_line_c_and_a_heredoc_into_a_non_interpreter_pass(tool, command):
    proc = run_hook(command, tool)
    assert (proc.returncode, proc.stderr.decode("utf-8")) == (0, ""), command


# --- AC4: fail open, with a note -------------------------------------------------------------


def load_hook(monkeypatch):
    spec = importlib.util.spec_from_file_location("stdin_code_guard", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)  # dataclasses look their module up there
    spec.loader.exec_module(module)
    return module


def let_through(stdout: str | bytes) -> str:
    """The note to the user and the agent, with no permission decision."""
    out = json.loads(stdout)
    note = out["systemMessage"]
    assert out == {
        "systemMessage": note,
        "hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note},
    }
    return note


def test_a_guard_that_crashes_lets_the_call_through_and_says_so(monkeypatch, capsys):
    hook = load_hook(monkeypatch)

    def crash(command, tool):
        raise RuntimeError("guard bug")

    monkeypatch.setattr(hook, "verdict", crash)
    event = {"tool_name": "Bash", "tool_input": {"command": "python - <<'EOF'\nprint(1)\nEOF"}}
    monkeypatch.setattr(
        sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(event).encode("utf-8")))
    )
    assert hook.main() == 0
    assert let_through(capsys.readouterr().out) == (
        "stdin-code-guard: hook error, call let through: RuntimeError: guard bug"
    )


@pytest.mark.parametrize(
    "stdin", [b"not json", b"[1, 2]", b'{"tool_name": "Bash", "tool_input": "python -"}']
)
def test_an_event_it_cannot_read_passes_and_says_so(stdin):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT)], input=stdin, capture_output=True, timeout=30
    )
    assert proc.returncode == 0
    assert let_through(proc.stdout).startswith("stdin-code-guard: hook error, call let through: ")


# --- AC4: registered for Bash and PowerShell -------------------------------------------------


def registered(tool: str) -> list[str]:
    entries = json.loads(HOOKS.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    return [
        h["command"]
        for e in entries
        if re.fullmatch(e["matcher"], tool)
        for h in e["hooks"]
        if "stdin-code-guard.py" in h["command"]
    ]


def run_registered(command: str, tool: str, plugin_root: Path) -> subprocess.CompletedProcess:
    [hook] = registered(tool)
    payload = {
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": {"command": command},
    }
    return subprocess.run(
        [BASH, "-c", hook],
        input=json.dumps(payload).encode(),
        capture_output=True,
        env={**os.environ, "PYTHONUTF8": "1", "CLAUDE_PLUGIN_ROOT": plugin_root.as_posix()},
        timeout=30,
    )


@pytest.mark.skipif(BASH is None, reason="hook commands run under bash")
@pytest.mark.parametrize("tool", ["Bash", "PowerShell"])
def test_registered_hook_denies_stdin_code_and_passes_a_script(tool):
    assert len(registered(tool)) == 1, tool
    denied = run_registered("cat x | python -", tool, REPO_ROOT)
    assert denied.returncode == 2, denied.stderr
    assert denied.stderr.decode("utf-8").startswith(PREFIX + "`python` " + STDIN)
    allowed = run_registered("python script.py", tool, REPO_ROOT)
    assert (allowed.returncode, allowed.stderr) == (0, b"")


# The prefilter reads the text with quotes, backticks and backslashes gone, as the git-add, stack-merge
# and journal prefilters do, so a split interpreter name still reaches the guard (Osasuwu/jarvis#2145).
@pytest.mark.skipif(BASH is None, reason="hook commands run under bash")
@pytest.mark.parametrize(
    ("tool", "command"),
    [
        ("Bash", "cat x | p''ython -"),
        ("Bash", "cat x | p\\ython -"),
        ("Bash", 'echo x | n""ode -'),
        ("mcp__terminal__run_in_terminal", "Get-Content x.txt | p`ython -"),
    ],
)
def test_registered_hook_reaches_the_guard_for_a_split_interpreter_name(tool, command):
    denied = run_registered(command, tool, REPO_ROOT)
    assert denied.returncode == 2, denied.stderr
    assert denied.stderr.decode("utf-8").startswith(PREFIX), denied.stderr


@pytest.mark.skipif(BASH is None, reason="hook commands run under bash")
def test_registered_hook_passes_when_the_plugin_lacks_the_script(tmp_path):
    proc = run_registered("cat x | python -", "Bash", tmp_path)
    assert proc.returncode == 0
