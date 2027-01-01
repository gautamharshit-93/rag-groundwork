import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
from groundwork.cli import main  # noqa: E402


def golden(**extra):
    return {"id": "q", "question": "Q?", "relevant": ["a", "b"], **extra}


def row(**extra):
    return {"id": "q", "retrieved": ["a#1", "x", "b#2"], "answer": "yes", **extra}


def write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return str(path)


def read(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


def set_config(project, **changes):
    path = project.home / "config.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), **changes}))


@pytest.fixture
def project(tmp_path):
    def run(*args):
        return main(["--root", str(tmp_path), *map(str, args)])
    run.home = tmp_path / ".groundwork"
    run.path = tmp_path
    run("init")
    return run
