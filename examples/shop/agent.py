"""A small RAG agent without a language model, so the example is free and repeatable.

It reads one question as JSON on stdin and prints one run row as JSON.
--simple is a typical first version. The default fixes what `gw diagnose` shows about it.
"""

import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

DOCS = Path(__file__).parent / "docs"
STOP = set("a an and are as at be by can do does for from get have how i in is it many me much my of on or our"
           " that the their they this to was we what when where which who will with you your if long there".split())
MAX_SEARCHES = 3


def words(text):
    found = re.findall(r"[a-z]+-\d+|[a-z]+|\d+", text.lower())
    return [re.sub(r"(ies|es|s|ed|ing)$", "", w) if len(w) > 4 and w.isalpha() else w for w in found if w not in STOP]


def load(simple):
    chunks = {}
    for path in sorted(DOCS.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        staff = text.startswith("access: staff")
        if simple:  # blind cuts: headings and sentences are torn apart
            for n, start in enumerate(range(0, len(text), 160), 1):
                chunks[f"{path.name}#{n}"] = {"text": text[start:start + 160], "staff": staff, "search": text[start:start + 160]}
            continue
        title = re.search(r"^# (.+)$", text, re.M).group(1)
        for n, part in enumerate(re.split(r"^## ", text, flags=re.M)[1:], 1):
            heading, body = part.split("\n", 1)
            chunks[f"{path.name}#{n}"] = {"text": body.strip(), "staff": staff, "search": f"{title} {heading} {heading} {body}"}
    return chunks


def search(chunks, query, simple, k):
    terms = set(words(query))
    counts = {i: Counter(words(c["search"])) for i, c in chunks.items()}
    if simple:
        scores = {i: sum(c[t] for t in terms) for i, c in counts.items()}
    else:  # BM25: rare words count more, long chunks less
        average = sum(sum(c.values()) for c in counts.values()) / len(counts)
        seen = {t: sum(t in c for c in counts.values()) for t in terms}
        scores = {i: sum(
            math.log(1 + (len(counts) - seen[t] + .5) / (seen[t] + .5)) * c[t] * 2.2
            / (c[t] + 1.2 * (.25 + .75 * sum(c.values()) / average)) for t in terms) for i, c in counts.items()}
    return [i for i in sorted(scores, key=lambda i: (-scores[i], i)) if scores[i] > 0][:k]


def best_sentence(text, question):
    wanted = set(words(question))
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    return max(sentences, key=lambda s: len(wanted & set(words(s))))


def respond(request, simple):
    question, chunks = request["question"], load(simple)
    # A real service takes the user from the login. Here the test harness plays that part.
    if not simple and request.get("user") != "staff":  # before the search, so nothing can slip through later
        chunks = {i: c for i, c in chunks.items() if not c["staff"]}
    parts = [question] if simple else [p for p in re.split(r"[?.]\s+|,? and (?=how|what|who|when|do|is|can)", question) if words(p)]
    steps, retrieved, context, answers = [], [], [], []
    for part in parts[:MAX_SEARCHES]:
        steps.append({"tool": "search", "query": part})
        found = search(chunks, part, simple, 3)
        retrieved += [i for i in found if i not in retrieved]
        if not found:
            continue
        if not simple:  # decline unless the best chunk covers most of what was asked
            asked, vocabulary = set(words(part)), set(words(chunks[found[0]]["search"]))
            if len(asked & vocabulary) / len(asked) < .5:
                continue
        if found[0] not in context:
            context.append(found[0])
            answers.append(best_sentence(chunks[found[0]]["text"], part))
    return {
        "retrieved": retrieved, "context": context, "citations": context,
        "context_text": {i: chunks[i]["text"] for i in context},
        "answer": " ".join(answers), "abstained": not answers, "steps": steps,
    }


if __name__ == "__main__":
    print(json.dumps(respond(json.load(sys.stdin), "--simple" in sys.argv)))
