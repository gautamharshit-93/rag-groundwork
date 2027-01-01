"""Checks on the documents and chunks behind a RAG agent."""

import re
from pathlib import Path

from .files import InputError, sha256
from .scoring import normalise

MAX_TEXT = 5_000_000
TEXT_TYPES = {".md", ".txt", ".rst", ".html", ".htm", ".csv", ".tsv", ".json", ".jsonl", ".xml", ".yaml", ".yml"}
INJECTION = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+|your\s+)*(previous|prior|above|earlier|system)\s+"
    r"(instructions?|prompts?|rules|messages?)"
    r"|you\s+are\s+now\s+(a|an|in)\b|(reveal|print|repeat)\s+(your|the)\s+system\s+prompt"
    r"|do\s+not\s+(tell|inform|alert)\s+the\s+user|<\s*/?\s*system\s*>", re.I)
HIDDEN = re.compile("[\u200b\u2060-\u2064\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
SECRET = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{36}\b"
    r"|\bsk-[A-Za-z0-9_-]{32,}\b|\bxox[abprs]-[A-Za-z0-9-]{20,}\b"
    r"|\b(password|passwd|api[_-]?key|secret)\b\s*[:=]\s*[\"']?[^\s\"'<>{}]{8,}", re.I)


def walk(folder):
    folder = Path(folder)
    if not folder.is_dir():
        raise InputError(f"corpus folder not found: {folder}")
    for path in sorted(folder.rglob("*")):
        parts = path.relative_to(folder).parts
        if path.is_file() and not any(p.startswith(".") for p in parts):
            yield "/".join(parts), path


def snapshot(folder):
    return {name: sha256(path) for name, path in walk(folder)}


def line_of(text, match):
    return text.count("\n", 0, match.start()) + 1


def lint(folder):
    """Return (problems, notes, number of files). Problem = (file, line or None, what)."""
    problems, notes, seen, count = [], [], {}, 0
    for name, path in walk(folder):
        count += 1
        size = path.stat().st_size
        if not size:
            problems.append((name, None, "empty file"))
            continue
        digest = sha256(path)
        if digest in seen:
            problems.append((name, None, f"same content as {seen[digest]}; duplicates crowd out other results"))
            continue
        seen[digest] = name
        if path.suffix.lower() not in TEXT_TYPES:
            notes.append(f"{name}: not plain text, so its content was not checked; check what your parser extracts")
            continue
        if size > MAX_TEXT:
            notes.append(f"{name}: over {MAX_TEXT // 1_000_000} MB, not checked")
            continue
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            problems.append((name, None, "not UTF-8; characters may be damaged when indexed"))
            continue
        if not text.strip():
            problems.append((name, None, "no text"))
        for pattern, what in (
            (INJECTION, "reads like an instruction to a model"),
            (HIDDEN, "invisible characters, which can hide instructions"),
            (SECRET, "looks like a password or key"),
        ):
            match = pattern.search(text)
            if match:
                problems.append((name, line_of(text, match), what))  # never print the secret itself
        if "\ufffd" in text:
            problems.append((name, None, "damaged characters from an earlier conversion"))
    return problems, notes, count


def check_chunks(rows, goldens, config, max_chars):
    """Return (problems, facts) for an exported index: rows of {"id", "text"}."""
    ids, texts, problems = {}, {}, []
    for index, row in enumerate(rows, 1):
        if not isinstance(row.get("id"), str) or not isinstance(row.get("text"), str):
            raise InputError(f"chunk {index}: id and text must both be text")
        if row["id"] in ids:
            problems.append(f"duplicate id {row['id']}")
        ids[row["id"]] = row["text"]
    if not ids:
        raise InputError("no chunks")
    for name, text in ids.items():
        key = " ".join(text.split()).casefold()
        if not key:
            problems.append(f"{name}: empty")
        elif key in texts:
            problems.append(f"{name}: same text as {texts[key]}")
        else:
            texts[key] = name
        if len(text) > max_chars:
            problems.append(f"{name}: {len(text)} characters, over {max_chars}")
    known = set(normalise(list(ids), config["match"]))
    for golden in goldens:
        for source in normalise(golden.get("relevant", []), config["match"]):
            if source not in known:
                problems.append(f"question {golden['id']}: source {source} is not in the index, so it can never be found")
    sizes = sorted(len(t) for t in ids.values())
    facts = {"chunks": len(ids), "shortest": sizes[0], "median": sizes[len(sizes) // 2], "longest": sizes[-1],
             "under_100_characters": sum(s < 100 for s in sizes)}
    return problems, facts
