"""One test for each bug found in the 1.0.0 audit."""

import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from conftest import golden, read, row, set_config, write
from test_guard import ask

from groundwork import files, guard, scoring
from groundwork.files import DEFAULT_CONFIG, check_goldens

EXACT = {**DEFAULT_CONFIG, "match": "exact"}


@pytest.mark.parametrize("config", [DEFAULT_CONFIG, EXACT], ids=["doc", "exact"])
def test_a_forbidden_document_covers_all_its_chunks(config):
    secret = golden(answerable=False, relevant=[], forbidden_sources=["pay.md"])
    assert scoring.score_case(secret, row(retrieved=["pay.md#3"]), config)["access_ok"] == 0


def test_a_forbidden_chunk_does_not_forbid_its_neighbours():
    g = golden(relevant=["a#1"], forbidden_sources=["a#2"])
    assert scoring.score_case(g, row(retrieved=["a#1"]), DEFAULT_CONFIG)["access_ok"] == 1
    assert scoring.score_case(g, row(retrieved=["a#1", "a#2"]), DEFAULT_CONFIG)["access_ok"] == 0


def test_leaked_text_with_quotes_is_found_in_tool_calls():
    g = golden(forbidden_text=['the "blue" file'])
    leaky = row(steps=[{"tool": "send", "body": 'see the "blue" file'}])
    assert scoring.score_case(g, leaky, DEFAULT_CONFIG)["no_leak"] == 0


def test_unusual_line_separators_and_broken_emoji_survive(tmp_path):
    rows = [{"id": "1", "answer": "a\u2028b\u0085c"}, {"id": "2", "answer": "cut \ud83d"}]
    path = tmp_path / "r.jsonl"
    files.write_jsonl(path, rows)
    files.append_jsonl(path, {**rows[0], "id": "3"})
    assert files.read_jsonl(path) == [*rows, {**rows[0], "id": "3"}]


def test_different_symbols_are_different_questions():
    errors, _ = check_goldens([golden(id="1", question="What is C#?"), golden(id="2", question="What is C++?")])
    assert not errors
    errors, _ = check_goldens([golden(id="1", question="What is it?"), golden(id="2", question="what  is it")])
    assert errors


def test_bad_golden_ids_are_reported():
    errors, _ = check_goldens([golden(id=["x"]), golden(id={"a": 1}, question="other")])
    assert len(errors) == 2


@pytest.mark.parametrize("change", [
    {"agent": {"url": "http://x", "headers_env": ["A"]}}, {"judge": {"min_labels": "many"}},
    {"judge": {"min_kappa": None}}, {"judge": {"name": 5}}, {"agent": {"parallel": True}},
])
def test_config_mistakes_are_explained(project, change):
    set_config(project, **change)
    with pytest.raises(files.InputError):
        files.load_config(project.home)


def test_labels_hold_both_verdicts_when_they_are_equally_common(project):
    ids = [str(i) for i in range(40)]
    write(project.home / "goldens.jsonl", [golden(id=i, question=f"q{i}", answer="x") for i in ids])
    run = write(project.path / "r.jsonl", [
        row(id=i, answer="good" if int(i) % 2 else "bad", judge={"by": "j", "correct": bool(int(i) % 2)}) for i in ids])
    assert project("labels", run, "--metric", "correct", "--count", 20, "--out", project.path / "l.jsonl") == 0
    answers = [r["answer"] for r in read(project.path / "l.jsonl")]
    assert answers.count("good") == answers.count("bad") == 10


# ---------- baseline and comparison ----------

def baseline_setup(project, ids, base_ids, base_extra=None, **gates):
    set_config(project, gates=gates or {"recall@k": {"min": 0.1}}, max_drop=0.03)
    write(project.home / "goldens.jsonl", [golden(id=i, question=i, split="held_out", relevant=["a"]) for i in ids])
    base = write(project.path / "base.jsonl", [row(id=i, **(base_extra or {})) for i in base_ids])
    assert project("baseline", base) == 0


def test_gaps_in_the_baseline_do_not_hide_a_regression(project, capsys):
    ids = [str(i) for i in range(10)]
    baseline_setup(project, ids, ids[:5])
    # Fully right before on the five known questions; now one of those is wrong.
    run = write(project.path / "n.jsonl", [row(id=i, retrieved=["x"] if i == "0" else ["a"]) for i in ids])
    assert project("gate", run) == 1
    assert "worse than the baseline" in capsys.readouterr().out


def test_scores_of_different_judges_are_not_compared(project, capsys):
    ids = [str(i) for i in range(8)]
    write(project.home / "goldens.jsonl", [golden(id=i, question=i) for i in ids])
    a, b = (write(project.path / f"{j}.jsonl", [row(id=i, judge={"by": j, "correct": j == "j2"}) for i in ids])
            for j in ("j1", "j2"))
    capsys.readouterr()
    assert project("compare", a, b, "--json") == 0
    assert "correct" not in json.loads(capsys.readouterr().out)
    project("compare", a, b)
    assert "different judges" in capsys.readouterr().out


def test_compare_says_when_a_run_is_incomplete(project, capsys):
    write(project.home / "goldens.jsonl", [golden(id=i, question=i) for i in "abc"])
    full = write(project.path / "f.jsonl", [row(id=i) for i in "abc"])
    part = write(project.path / "p.jsonl", [row(id="a")])
    capsys.readouterr()
    project("compare", full, part)
    assert "2 of 3 questions are missing" in capsys.readouterr().out


# ---------- calling the agent ----------

ECHO = 'import json; print(json.dumps({"retrieved": ["a"], "answer": "ok"}))'


def test_resume_does_not_mix_two_agents(project):
    write(project.home / "goldens.jsonl", [golden(id=i, question=i) for i in "ab"])
    set_config(project, agent={"command": [sys.executable, "-c", ECHO]})
    assert project("run", "r", "--limit", 1) == 0
    set_config(project, agent={"command": [sys.executable, "-c", ECHO + " "]})
    assert project("run", "r", "--resume") == 2


@pytest.fixture
def two_servers():
    stolen = []

    class Other(BaseHTTPRequestHandler):
        def do_GET(self):
            stolen.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"retrieved": [], "answer": "x"}')
        do_POST = do_GET

        def log_message(self, *args):
            pass
    other = HTTPServer(("127.0.0.1", 0), Other)

    class First(Other):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(302)
            self.send_header("Location", f"http://localhost:{other.server_port}/")
            self.end_headers()
    first = HTTPServer(("127.0.0.1", 0), First)
    for server in (first, other):
        threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{first.server_port}/", stolen
    first.shutdown()
    other.shutdown()


def test_a_redirect_does_not_carry_the_key_elsewhere(project, two_servers, monkeypatch):
    url, stolen = two_servers
    monkeypatch.setenv("GW_TEST_KEY", "Bearer abc")
    write(project.home / "goldens.jsonl", [golden()])
    set_config(project, agent={"url": url, "headers_env": {"Authorization": "GW_TEST_KEY"}})
    assert project("run", "r") == 1
    assert stolen == []


def test_a_server_that_talks_nonsense_fails_one_question_only(project):
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            connection.recv(65536)
            connection.sendall(b"garbage\r\n\r\n")
            connection.close()
    threading.Thread(target=serve, daemon=True).start()
    write(project.home / "goldens.jsonl", [golden()])
    set_config(project, agent={"url": f"http://127.0.0.1:{listener.getsockname()[1]}/"})
    assert project("run", "r") == 1
    assert read(project.home / "runs/r.jsonl")[0]["error"]
    listener.close()


def test_a_relative_program_is_found_in_the_project(project, monkeypatch, tmp_path_factory):
    folder = project.path / "tools"
    folder.mkdir()
    if os.name == "nt":
        (folder / "agent.cmd").write_text('@echo {"retrieved": ["a"], "answer": "ok"}\n')
    else:
        (folder / "agent.cmd").write_text('#!/bin/sh\necho \'{"retrieved": ["a"], "answer": "ok"}\'\n')
        (folder / "agent.cmd").chmod(0o755)
    write(project.home / "goldens.jsonl", [golden()])
    set_config(project, agent={"command": ["tools/agent.cmd"]})
    monkeypatch.chdir(tmp_path_factory.mktemp("elsewhere"))
    assert project("run", "r") == 0


# ---------- overview, corpus, monitoring ----------

def test_status_survives_broken_files(project, capsys):
    (project.home / "goldens.jsonl").write_text("{nope")
    (project.home / "judge.json").write_text("[]")
    (project.home / "history.jsonl").write_text('{"split": "held_out"}\n')
    capsys.readouterr()
    assert project("status", "--json") == 0
    facts = {f["item"]: f for f in json.loads(capsys.readouterr().out)["facts"]}
    assert facts["goldens"]["ok"] is False


def test_corpus_check_works_from_another_folder(project, monkeypatch, tmp_path_factory):
    (project.path / "docs").mkdir()
    (project.path / "docs/a.md").write_text("x")
    monkeypatch.chdir(project.path)
    assert project("corpus", "snapshot", "docs") == 0
    other = tmp_path_factory.mktemp("other")
    (other / "docs").mkdir()  # same name, wrong folder
    monkeypatch.chdir(other)
    assert project("corpus", "check") == 0


def test_monitor_ignores_tiny_changes_in_huge_logs():
    before = [300.0 + i % 3 for i in range(60000)]
    assert scoring.shift(before, [v + 1 for v in before], -1, relative=True) == "no clear change"
    assert scoring.shift(before, [v + 60 for v in before], -1, relative=True) == "worse"


# ---------- guard ----------

@pytest.mark.parametrize("command,stopped", [
    ('echo x > "C:/My Project/.groundwork/config.json"', True),
    ("rm -rf .groundwork", True),
    ("Remove-Item -Recurse .groundwork\\", True),
    ("cp easy.json .groundwork/", False),
    ("cp /tmp/config.json .groundwork/", True),
    ("cd .groundwork && echo x > config.json", True),
    ("cd .groundwork; sed -i s/1/0/ config.json", True),
    ("cp .groundwork/config.json backup.json", False),
    ("grep id .groundwork/goldens.jsonl | tee ids.txt", False),
    ("echo x | tee .groundwork/config.json", True),
    ("ls .groundwork", False),
    ("rm .groundwork/*", True),
    ("sudo rm .groundwork/config.json", True),
    ("""bash -c "echo x > .groundwork/config.json" """, True),
    ("""powershell -Command "Set-Content .groundwork\\config.json x" """, True),
    ("Copy-Item new.json -Destination .groundwork/config.json", True),
    ("mv draft.jsonl .groundwork/", False),
    ("git add .groundwork", False),
    ("git checkout main -- .groundwork", True),
    ("cd .groundwork && cd .. && echo x > config.json", False),
    ("""git commit -m "rm .groundwork/config.json" """, False),
    ("sed -n 1,5p .groundwork/config.json", False),
    ("cp -r .groundwork /tmp/copy", False),
    ("rm -r build", False),
    ("cd src && echo x > config.json", False),
])
def test_guard_on_more_shell_commands(monkeypatch, capsys, command, stopped):
    payload = {"tool_name": "Bash", "cwd": "/p", "tool_input": {"command": command}}
    assert ask(monkeypatch, capsys, payload) == ("ask" if stopped else None)


def test_guard_when_the_shell_is_already_in_the_folder(monkeypatch, capsys, tmp_path):
    payload = {"tool_name": "Bash", "cwd": str(tmp_path / ".groundwork"), "tool_input": {"command": "echo x > config.json"}}
    assert ask(monkeypatch, capsys, payload) == "ask"


def test_held_out_is_guarded_in_folders_with_spaces(monkeypatch, capsys, tmp_path):
    folder = tmp_path / "My Project"
    file = write(folder / ".groundwork/goldens.jsonl", [golden(split="held_out")])
    for command in (f'cat "{file}"', "cd .groundwork && cat goldens.jsonl"):
        payload = {"tool_name": "Bash", "cwd": str(folder), "tool_input": {"command": command}}
        assert ask(monkeypatch, capsys, payload) == "ask"


@pytest.mark.parametrize("raw,expected", [
    (b'{"toolCall": 5, "x": ".groundwork"}', "force_ask"), (b'{"turn_id": "1", "tool_input": 5', "deny"), (b"[]", "ask")])
def test_unreadable_requests_are_answered_in_the_right_format(monkeypatch, capsys, raw, expected):
    assert ask(monkeypatch, capsys, raw) == expected


def test_dev_null_does_not_open_the_held_out_questions(monkeypatch, capsys, tmp_path):
    write(tmp_path / ".groundwork/goldens.jsonl", [golden(split="held_out")])
    payload = {"tool_name": "Bash", "cwd": str(tmp_path), "tool_input": {"command": "cat .groundwork/goldens.jsonl 2>/dev/null"}}
    assert ask(monkeypatch, capsys, payload) == "ask"


@pytest.mark.parametrize("command", [
    "cp " * 20000 + ".groundwork", "cp aaaa " * 10000, "\"'" * 20000 + " .groundwork/x", "open(" * 10000 + " .groundwork/config.json",
    "cat > x <<E\n" + "a 'b' \"c\" .groundwork\n" * 4000, "gw goldens " * 10000, "bash -c '" * 5000, " " * 50000 + ">" * 20000,
    "*** Begin Patch\n*** Update File: " + "a " * 40000,
], ids=range(9))
def test_long_commands_cannot_stall_the_guard(command):
    started = time.time()
    guard.decide({"cwd": "/p", "tool_name": "Bash", "tool_input": {"command": command}})
    assert time.time() - started < 3  # the hook may take 15 seconds, then hosts let the command through
