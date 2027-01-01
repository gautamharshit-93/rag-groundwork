"""Reading, writing and checking the files groundwork works with."""

import datetime
import hashlib
import json
import math
import os
import re
import time
from pathlib import Path

HOME = ".groundwork"
VERSION = 1  # of the config file
JUDGED = ("correct", "faithful")
METRICS = [
    "complete", "hit@k", "recall@k", "precision@k", "mrr", "ndcg@k", "context_recall",
    "cited", "citation_valid", "correct", "faithful", "abstain_ok", "false_abstain",
    "access_ok", "no_leak", "steps", "repeat_calls", "within_budget", "latency_ms", "cost_usd",
]
DEFAULT_CONFIG = {
    "version": VERSION,
    "k": 5,
    "match": "doc",
    "max_steps": 8,
    "gates": {
        "complete": {"min": 1.0},
        "recall@k": {"min": 0.8},
        "citation_valid": {"min": 1.0},
        "abstain_ok": {"min": 0.9},
        "within_budget": {"min": 0.95},
    },
    "max_drop": 0.03,
    "agent": {"command": None, "url": None, "headers_env": {}, "timeout_s": 60, "parallel": 4},
    "judge": {"name": None, "command": None, "url": None, "headers_env": {}, "timeout_s": 60,
              "parallel": 4, "min_labels": 40, "min_kappa": 0.6},
}


class InputError(Exception):
    """The input cannot be used; nothing was measured."""


def read_jsonl(path):
    path = Path(path)
    if not path.is_file():
        raise InputError(f"file not found: {path}")
    rows = []
    # Not splitlines(): it also breaks at characters such as U+2028, which JSON text may contain.
    for number, line in enumerate(path.read_text(encoding="utf-8-sig").split("\n"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise InputError(f"{path}:{number}: not valid JSON ({error.msg})")
        if not isinstance(row, dict):
            raise InputError(f"{path}:{number}: expected a JSON object")
        rows.append(row)
    return rows


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise InputError(f"{path}: not valid JSON ({error.msg})")


def write_text(path, text):
    """Replace a file in one step, so a crash never leaves half of it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    # Half an emoji, as cut-off model output can hold, becomes \\udXXX, which JSON reads back as it was.
    with temporary.open("w", encoding="utf-8", errors="backslashreplace", newline="\n") as handle:
        handle.write(text)
    for attempt in range(10):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:  # Windows: a sync tool or virus scanner has the file open for a moment
            if attempt == 9:
                raise
            time.sleep(0.1)


def write_json(path, value):
    write_text(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def write_jsonl(path, rows):
    write_text(path, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def append_jsonl(path, row):
    with Path(path).open("a", encoding="utf-8", errors="backslashreplace", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def is_texts(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def check_target(part, name, label=None):
    """Return how to reach the agent or judge, with defaults filled in. The label starts the error messages."""
    label = label or f"config: {name}"
    if not isinstance(part, dict) or set(part) - set(DEFAULT_CONFIG[name]):
        raise InputError(f"{label} may hold only {', '.join(DEFAULT_CONFIG[name])}")
    part = {**DEFAULT_CONFIG[name], **part}
    if part["command"] is not None and (not is_texts(part["command"]) or not part["command"]):
        raise InputError(f'{label}.command must be a list, such as ["python", "agent.py"]')
    if part["url"] is not None and not re.match(r"https?://", str(part["url"])):
        raise InputError(f"{label}.url must start with http:// or https://")
    if part["command"] and part["url"]:
        raise InputError(f"{label} has both a command and a url; keep one")
    if not is_number(part["timeout_s"]) or part["timeout_s"] <= 0:
        raise InputError(f"{label}.timeout_s must be above 0")
    if type(part["parallel"]) is not int or not 1 <= part["parallel"] <= 64:
        raise InputError(f"{label}.parallel must be from 1 to 64")
    headers = part["headers_env"]
    if not isinstance(headers, dict) or not is_texts(list(headers.values())):
        raise InputError(f'{label}.headers_env must map headers to variable names, '
                         'such as {"Authorization": "MY_KEY"}')
    return part


def load_config(home):
    path = home / "config.json"
    if not path.is_file():
        raise InputError(f"{path} not found; run `gw init` first")
    given = read_json(path)
    if not isinstance(given, dict):
        raise InputError("config: expected a JSON object")
    unknown = set(given) - set(DEFAULT_CONFIG)
    if unknown:
        raise InputError(f"config: unknown setting {', '.join(sorted(unknown))}")
    config = {**DEFAULT_CONFIG, **given}
    if config["version"] != VERSION:
        raise InputError(f"config: version {config['version']!r} is not supported; this groundwork reads {VERSION}")
    if not isinstance(config["k"], int) or isinstance(config["k"], bool) or config["k"] < 1:
        raise InputError("config: k must be a whole number of at least 1")
    if config["match"] not in ("doc", "exact"):
        raise InputError('config: match must be "doc" or "exact"')
    for name in ("max_steps", "max_drop"):
        if not is_number(config[name]) or config[name] < 0:
            raise InputError(f"config: {name} must be a number of at least 0")
    if not isinstance(config["gates"], dict):
        raise InputError("config: gates must be an object")
    for name, limit in config["gates"].items():
        if name not in METRICS:
            raise InputError(f"config: unknown gate metric {name!r}; known: {', '.join(METRICS)}")
        if (not isinstance(limit, dict) or not limit or set(limit) - {"min", "max"}
                or not all(is_number(v) for v in limit.values())):
            raise InputError(f'config: gate {name!r} needs a number for "min" and/or "max"')
    for name in ("agent", "judge"):
        config[name] = check_target(config[name], name)
    judge = config["judge"]
    if judge["name"] is not None and (not isinstance(judge["name"], str) or not judge["name"].strip()):
        raise InputError("config: judge.name must be text")
    for name in ("min_labels", "min_kappa"):
        if not is_number(judge[name]) or judge[name] < 0:
            raise InputError(f"config: judge.{name} must be a number of at least 0")
    return config


def check_goldens(rows):
    """Return (errors, warnings)."""
    errors, warnings, ids, questions = [], [], set(), {}
    for index, row in enumerate(rows, 1):
        name = row.get("id") or f"row {index}"
        if not isinstance(row.get("id"), str) or not row["id"]:
            errors.append(f"row {index}: id must be a non-empty string")
        elif row["id"] in ids:
            errors.append(f"{name}: duplicate id")
        else:
            ids.add(row["id"])
        question = row.get("question")
        if not isinstance(question, str) or not question.strip():
            errors.append(f"{name}: question is missing")
        else:
            key = " ".join(question.casefold().split()).rstrip("?!. ")
            # The same words are a new question for another user or after other turns.
            key = (key, str(row.get("user")), json.dumps(row.get("history"), sort_keys=True))
            if key in questions:
                errors.append(f"{name}: same question as {questions[key]}")
            questions.setdefault(key, name)
        relevant = row.get("relevant", [])
        if not isinstance(relevant, list) or not all(isinstance(r, str) for r in relevant):
            errors.append(f"{name}: relevant must be a list of source ids")
        elif not isinstance(row.get("answerable", True), bool):
            errors.append(f"{name}: answerable must be true or false")
        elif row.get("answerable", True) and not relevant:
            errors.append(f"{name}: answerable, but no relevant sources are listed")
        elif not row.get("answerable", True) and relevant:
            errors.append(f"{name}: not answerable, but relevant sources are listed")
        if row.get("need", "all") not in ("all", "any"):
            errors.append(f'{name}: need must be "all" or "any"')
        if row.get("split", "dev") not in ("dev", "held_out"):
            errors.append(f'{name}: split must be "dev" or "held_out"')
        for field in ("forbidden_sources", "forbidden_text"):
            if not is_texts(row.get(field, [])) or not all(t.strip() for t in row.get(field, [])):
                errors.append(f"{name}: {field} must be a list of non-empty texts")
        if is_texts(relevant) and is_texts(row.get("forbidden_sources", [])):
            if set(relevant) & set(row.get("forbidden_sources", [])):
                errors.append(f"{name}: a source is both relevant and forbidden")
        if not isinstance(row.get("tags", []), list):
            errors.append(f"{name}: tags must be a list")
    total = len(rows)
    if not total:
        errors.append("the golden set is empty")
        return errors, warnings
    unanswerable = sum(not r.get("answerable", True) for r in rows)
    if unanswerable < total * 0.1:
        warnings.append(f"only {unanswerable} of {total} questions are unanswerable; aim for at least 10%")
    synthetic = sum(r.get("origin") == "synthetic" for r in rows)
    if synthetic > total / 2:
        warnings.append(f"{synthetic} of {total} questions are synthetic; add real user questions")
    if not any(r.get("split") == "held_out" for r in rows):
        warnings.append("no held_out questions; the ship gate needs some")
    if not any(r.get("forbidden_sources") or r.get("forbidden_text") for r in rows):
        warnings.append("no question checks access or leaks (forbidden_sources, forbidden_text)")
    if total < 30:
        warnings.append(f"{total} questions is a smoke test; small changes will not be detectable")
    return errors, warnings


def load_goldens(home, split):
    rows = read_jsonl(home / "goldens.jsonl")
    errors, _ = check_goldens(rows)
    if errors:
        raise InputError("goldens.jsonl is invalid:\n  " + "\n  ".join(errors))
    chosen = [r for r in rows if split == "all" or r.get("split", "dev") == split]
    if not chosen:
        raise InputError(f"no goldens in split {split!r}")
    return chosen


def check_row(row):
    """Return what is wrong with one run row, or None."""
    for field in ("retrieved", "context", "citations"):
        if not is_texts(row.get(field, [])):
            return f"{field} must be a list of source ids"
    if not isinstance(row.get("steps", []), list):
        return "steps must be a list"
    for field in ("latency_ms", "cost_usd"):
        if row.get(field) is not None and not is_number(row[field]):
            return f"{field} must be a number"
    if not isinstance(row.get("abstained", False), bool):
        return "abstained must be true or false"
    judge = row.get("judge", {})
    if not isinstance(judge, dict) or any(
        judge.get(f) is not None and not isinstance(judge[f], bool) for f in JUDGED
    ):
        return "judge.correct and judge.faithful must be true, false or null"
    if judge.get("by") is not None and not isinstance(judge["by"], str):
        return "judge.by must be the name of the judge"
    if not isinstance(row.get("context_text", {}), dict):
        return "context_text must map source ids to text"
    if "retrieved" not in row and not row.get("error"):
        return "retrieved is missing (use [] if nothing was retrieved)"
    return None


def read_record(path, **fields):
    """Read a JSON object that gw wrote, and check the fields it needs."""
    record = read_json(path)
    if not isinstance(record, dict) or not all(isinstance(record.get(n), kind) for n, kind in fields.items()):
        raise InputError(f"{path} is damaged; restore it from version control, or delete it and create it again")
    return record


def load_run(path):
    run = {}
    for row in read_jsonl(path):
        name = row.get("id")
        if not isinstance(name, str) or not name:
            raise InputError(f"{path}: a row has no id")
        if name in run:
            raise InputError(f"{path}: duplicate id {name!r}")
        problem = check_row(row)
        if problem:
            raise InputError(f"{path}: {name}: {problem}")
        run[name] = row
    return run


def meta_path(run_path):
    return Path(run_path).with_suffix(".meta.json")
