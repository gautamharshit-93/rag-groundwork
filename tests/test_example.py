import json
import shutil

import pytest
from conftest import ROOT

from groundwork.cli import main


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    """Both versions of the example agent, really run on the dev questions and judged."""
    folder = tmp_path_factory.mktemp("shop") / "shop"
    shutil.copytree(ROOT / "examples/shop", folder, ignore=shutil.ignore_patterns("runs", "reports", "__pycache__"))

    def gw(*args):
        return main(["--root", str(folder), *map(str, args)])
    config = folder / ".groundwork/config.json"
    better = json.loads(config.read_text())
    for name, extra in (("simple", ["--simple"]), ("better", [])):
        config.write_text(json.dumps({**better, "agent": {**better["agent"], "command": ["python", "agent.py", *extra]}}))
        assert gw("run", name) == 0
        assert gw("judge", folder / f".groundwork/runs/{name}.jsonl", "--metric", "correct") == 0
    gw.runs = folder / ".groundwork/runs"
    gw.folder = folder
    return gw


def test_the_simple_agent_leaks_and_the_better_one_does_not(shop, capsys):
    capsys.readouterr()
    shop("diagnose", shop.runs / "simple.jsonl", "--json")
    assert json.loads(capsys.readouterr().out)["leaked"] == ["staff-code-customer"]
    shop("diagnose", shop.runs / "better.jsonl", "--json")
    groups = json.loads(capsys.readouterr().out)
    assert set(groups) == {"ok", "wrong_answer"} and len(groups["wrong_answer"]) == 2


def test_the_change_is_a_measured_improvement(shop, capsys):
    capsys.readouterr()
    shop("compare", shop.runs / "simple.jsonl", shop.runs / "better.jsonl", "--json")
    assert json.loads(capsys.readouterr().out)["correct"]["verdict"] == "better"


def test_the_gate_tells_them_apart(shop):
    assert shop("gate", shop.runs / "simple.jsonl", "--split", "dev") == 1
    assert shop("gate", shop.runs / "better.jsonl", "--split", "dev") == 0


def test_the_other_commands_work_on_it(shop):
    assert shop("goldens") == 0
    assert shop("corpus", "lint", shop.folder / "docs") == 0
    assert shop("report", shop.runs / "better.jsonl", "--base", shop.runs / "simple.jsonl") == 0
