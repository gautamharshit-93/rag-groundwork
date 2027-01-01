import io
import json
import sys

import pytest

from groundwork.cli import main


def ask(monkeypatch, capsys, payload):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(raw)))
    assert main(["guard"]) == 0
    out = capsys.readouterr().out
    if not out:
        return None
    reply = json.loads(out)
    return reply.get("decision") or reply["hookSpecificOutput"]["permissionDecision"]


@pytest.mark.parametrize("path,stopped", [
    (".groundwork/goldens.jsonl", True),
    ("docs/../.groundwork/config.json", True),
    (".groundwork/runs/a.jsonl", False),
    ("src/config.json", False),
])
def test_edits_on_every_host(monkeypatch, capsys, tmp_path, path, stopped):
    full, cwd = str(tmp_path / path), str(tmp_path)
    patch = f"*** Begin Patch\n*** Update File: {path}\n@@\n-a\n+b\n*** End Patch"
    for expected, payload in (
        ("ask", {"cwd": cwd, "tool_name": "Edit", "tool_input": {"file_path": path}}),
        ("ask", {"cwd": cwd, "tool_name": "Write", "tool_input": {"file_path": full}}),
        ("deny", {"cwd": cwd, "tool_name": "apply_patch", "tool_input": {"command": patch}}),
        ("force_ask", {"workspacePaths": [cwd], "toolCall": {"name": "write_to_file", "args": {"TargetFile": full}}}),
    ):
        assert ask(monkeypatch, capsys, payload) == (expected if stopped else None)


@pytest.mark.parametrize("command,stopped", [
    ("echo x >> .groundwork/goldens.jsonl", True),
    ("sed -i s/0.9/0.1/ .groundwork/config.json", True),
    ("cp new.jsonl .groundwork/baseline.jsonl", True),
    ("Set-Content .groundwork\\config.json x", True),
    ("git checkout -- .groundwork/judge.json", True),
    ("""python -c "open('.groundwork/goldens.jsonl','w')" """, True),
    ("cat .groundwork/goldens.jsonl", False),
    ("grep x .groundwork/config.json 2>/dev/null", False),
    ("cat .groundwork/config.json; rm other.txt", False),
    ("rm .groundwork/runs/old.jsonl", False),
    ("git diff .groundwork/config.json", False),
])
def test_shell_commands(monkeypatch, capsys, command, stopped):
    assert ask(monkeypatch, capsys, {"tool_name": "Bash", "tool_input": {"command": command}}) == ("ask" if stopped else None)
    antigravity = {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}}
    assert ask(monkeypatch, capsys, antigravity) == ("force_ask" if stopped else None)


@pytest.mark.parametrize("command,stopped", [
    ('sh "/p/groundwork/scripts/groundwork" goldens --accept d.jsonl', True),
    ('sh "/p/groundwork/scripts/groundwork" --root "a b" baseline r.jsonl', True),
    ("& 'C:\\p\\scripts\\groundwork.cmd' baseline r.jsonl", True),
    ('sh "/p/groundwork/scripts/groundwork" goldens', False),
    ('sh "/p/groundwork/scripts/groundwork" baseline --help', False),
    ('sh "/p/groundwork/scripts/groundwork" gate r.jsonl', False),
])
def test_own_commands_that_move_the_bar_need_a_person(monkeypatch, capsys, command, stopped):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    assert ask(monkeypatch, capsys, payload) == ("ask" if stopped else None)
    assert ask(monkeypatch, capsys, {**payload, "turn_id": "1"}) is None  # Codex cannot ask


def test_an_unreadable_request_reaches_a_person(monkeypatch, capsys):
    assert ask(monkeypatch, capsys, b"not json") == "ask"


@pytest.mark.parametrize("command,stopped", [
    ("cat .groundwork/goldens.jsonl", True),
    ("Get-Content .groundwork/goldens.jsonl", True),
    ("""python -c "print(open('.groundwork/goldens.jsonl').read())" """, True),
    ("""grep '"split": "dev"' .groundwork/goldens.jsonl""", False),
    ("wc -l .groundwork/goldens.jsonl", False),
    ("git add .groundwork/goldens.jsonl", False),
    ("cat .groundwork/config.json", False),
])
def test_held_out_questions_are_not_printed(monkeypatch, capsys, tmp_path, command, stopped):
    from conftest import golden, write
    file = write(tmp_path / ".groundwork/goldens.jsonl", [golden(), golden(id="h", split="held_out")])
    cwd = str(tmp_path)
    bash = {"cwd": cwd, "tool_name": "Bash", "tool_input": {"command": command}}
    assert ask(monkeypatch, capsys, bash) == ("ask" if stopped else None)
    assert ask(monkeypatch, capsys, {**bash, "turn_id": "1"}) == ("deny" if stopped else None)
    read = {"cwd": cwd, "tool_name": "Read", "tool_input": {"file_path": file}}
    view = {"workspacePaths": [cwd], "toolCall": {"name": "view_file", "args": {"AbsolutePath": file}}}
    assert ask(monkeypatch, capsys, read) == "ask"
    assert ask(monkeypatch, capsys, view) == "force_ask"
    write(tmp_path / ".groundwork/goldens.jsonl", [golden()])  # nothing to hide
    assert ask(monkeypatch, capsys, read) is None and ask(monkeypatch, capsys, bash) is None


def test_reading_the_config_is_free(monkeypatch, capsys, tmp_path):
    read = {"cwd": str(tmp_path), "tool_name": "Read", "tool_input": {"file_path": ".groundwork/config.json"}}
    assert ask(monkeypatch, capsys, read) is None


def test_the_check_is_stopped_when_the_guard_is_on(monkeypatch, capsys):
    command = 'sh "/p/groundwork/scripts/groundwork" guard --check'
    bash = {"tool_name": "Bash", "tool_input": {"command": command}}
    assert ask(monkeypatch, capsys, bash) == "deny"
    assert ask(monkeypatch, capsys, {**bash, "turn_id": "1"}) == "deny"
    assert ask(monkeypatch, capsys, {"toolCall": {"name": "run_command", "args": {"CommandLine": command}}}) == "deny"


def test_the_check_says_off_when_nothing_stops_it(capsys):
    assert main(["guard", "--check"]) == 1
    assert "GUARD: off" in capsys.readouterr().out
