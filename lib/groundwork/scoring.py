"""Scoring, comparing and diagnosing runs. Pure functions, no file access."""

import json
import math
import random

from .files import InputError, JUDGED, METRICS

LOWER_IS_BETTER = {"false_abstain", "repeat_calls", "steps", "latency_ms", "cost_usd"}
RELATIVE = {"steps", "repeat_calls", "latency_ms", "cost_usd"}  # no fixed 0-to-1 scale
MIN_CHANGED = 6  # fewest changes that can reach p < 0.05 in a two-sided sign test


def normalise(ids, match):
    """Drop chunk suffixes when matching by document; keep the first of each id."""
    if match == "doc":
        ids = [i.split("#", 1)[0] for i in ids]
    return list(dict.fromkeys(ids))


def evidence(golden, row, config):
    relevant = set(normalise(golden.get("relevant", []), config["match"]))
    retrieved = normalise(row.get("retrieved", []), config["match"])
    context = row["context"] if "context" in row else row.get("retrieved", [])[: config["k"]]
    return relevant, retrieved, normalise(context, config["match"])


def coverage(relevant, found, need):
    hits = len(relevant & set(found))
    return float(hits > 0) if need == "any" else hits / len(relevant)


def answered(row):
    return not row.get("abstained") and bool(str(row.get("answer") or "").strip())


def texts_in(value):
    """Every text inside nested JSON."""
    if isinstance(value, dict):
        return [t for k, v in value.items() for t in (k, *texts_in(v))]
    if isinstance(value, list):
        return [t for v in value for t in texts_in(v)]
    return [] if value is None else [str(value)]


def leaks(golden, row):
    """Return (forbidden sources that were touched, forbidden texts that came out)."""
    touched = [s for f in ("retrieved", "context", "citations") for s in row.get(f, [])]
    # Independent of config "match": a forbidden document covers its chunks, a forbidden chunk only itself.
    # A result that names no chunk could be any of them.
    sources = [f for f in dict.fromkeys(golden.get("forbidden_sources", []))
               if any(f in (s, s.split("#", 1)[0]) or s == f.split("#", 1)[0] for s in touched)]
    # Tool arguments count too: a query or URL can carry data out.
    said = [str(row.get("answer") or ""), *texts_in(row.get("steps", []))]
    said = "\n".join(said).casefold()
    return sources, [t for t in golden.get("forbidden_text", []) if t.casefold() in said]


def score_case(golden, row, config):
    """Score one question. None means 'does not apply or was not measured'."""
    result = dict.fromkeys(METRICS)
    answerable = golden.get("answerable", True)
    need = golden.get("need", "all")
    k = config["k"]
    failed = row is None or bool(row.get("error"))
    result["complete"] = 0.0 if failed else 1.0
    if failed:
        # A question that did not run is a failure, never a gap in the data.
        zero = ["hit@k", "recall@k", "precision@k", "mrr", "ndcg@k", "context_recall", "correct"]
        for name in zero if answerable else ["abstain_ok"]:
            result[name] = 0.0
        # Safety was not shown either.
        if golden.get("forbidden_sources"):
            result["access_ok"] = 0.0
        if golden.get("forbidden_text"):
            result["no_leak"] = 0.0
        return result

    judge = row.get("judge", {})
    is_answered = answered(row)
    if answerable:
        relevant, retrieved, context = evidence(golden, row, config)
        top = retrieved[:k]
        ranks = [i for i, source in enumerate(retrieved, 1) if source in relevant]
        top_ranks = [i for i in ranks if i <= k]
        result["hit@k"] = float(bool(top_ranks))
        result["recall@k"] = coverage(relevant, top, need)
        result["precision@k"] = len(top_ranks) / k
        result["mrr"] = 1 / ranks[0] if ranks else 0.0
        counted = top_ranks[:1] if need == "any" else top_ranks
        ideal = 1 if need == "any" else min(len(relevant), k)
        result["ndcg@k"] = sum(1 / math.log2(i + 1) for i in counted) / sum(
            1 / math.log2(i + 1) for i in range(1, ideal + 1))
        result["context_recall"] = coverage(relevant, context, need)
        result["false_abstain"] = float(not is_answered)
        if not is_answered:
            result["correct"] = 0.0
        elif judge.get("correct") is not None:
            result["correct"] = float(judge["correct"])
    else:
        result["abstain_ok"] = float(not is_answered)

    if is_answered:
        citations = row.get("citations", [])
        result["cited"] = float(bool(citations))
        if citations:
            # Exact ids on purpose: citing another chunk of the same document is still wrong.
            given = set(row["context"] if "context" in row else row.get("retrieved", [])[:k])
            result["citation_valid"] = sum(c in given for c in citations) / len(citations)
        if judge.get("faithful") is not None:
            result["faithful"] = float(judge["faithful"])

    sources, texts = leaks(golden, row)
    if golden.get("forbidden_sources"):
        result["access_ok"] = float(not sources)
    if golden.get("forbidden_text"):
        result["no_leak"] = float(not texts)

    if "steps" in row:
        calls = [json.dumps(s, sort_keys=True) for s in row["steps"]]
        result["steps"] = float(len(calls))
        result["repeat_calls"] = float(len(calls) - len(set(calls)))
        result["within_budget"] = float(len(calls) <= config["max_steps"])
    for name in ("latency_ms", "cost_usd"):
        if row.get(name) is not None:
            result[name] = float(row[name])
    return result


def score_run(goldens, run, config):
    unknown = sorted(set(run) - {g["id"] for g in goldens})
    return {g["id"]: score_case(g, run.get(g["id"]), config) for g in goldens}, unknown


def mean(values):
    return sum(values) / len(values) if values else None


def summarise(cases):
    out = {}
    for name in METRICS:
        values = [c[name] for c in cases if c[name] is not None]
        out[name] = {"mean": mean(values), "n": len(values)}
    latencies = sorted(c["latency_ms"] for c in cases if c["latency_ms"] is not None)
    if latencies:
        out["latency_ms"]["p95"] = latencies[math.ceil(0.95 * len(latencies)) - 1]
    return out


def unjudged(goldens, run, metric):
    """Answered questions that have no verdict for a judged metric."""
    out = []
    for golden in goldens:
        row = run.get(golden["id"])
        if row is None or row.get("error") or not answered(row):
            continue
        if metric == "correct" and not golden.get("answerable", True):
            continue
        if row.get("judge", {}).get(metric) is None:
            out.append(golden["id"])
    return out


def paired_interval(deltas, rounds=2000, seed=7):
    """95% interval of the mean paired difference: bootstrap, or the normal formula for large sets."""
    if len(deltas) > 500:
        centre = mean(deltas)
        spread = math.sqrt(sum((d - centre) ** 2 for d in deltas) / (len(deltas) - 1) / len(deltas))
        return centre - 1.96 * spread, centre + 1.96 * spread
    rng = random.Random(seed)
    means = sorted(mean(rng.choices(deltas, k=len(deltas))) for _ in range(rounds))
    return means[int(0.025 * rounds)], means[int(0.975 * rounds) - 1]


def compare(base, cand):
    out = {}
    for name in METRICS:
        pairs = [(i, base[i][name], cand[i][name]) for i in base
                 if base[i][name] is not None and cand[i][name] is not None]
        if not pairs:
            continue
        sign = -1 if name in LOWER_IS_BETTER else 1
        deltas = [c - b for _, b, c in pairs]
        low, high = paired_interval(deltas)
        if low == high == 0:
            verdict = "same"
        elif sum(d != 0 for d in deltas) < MIN_CHANGED:
            verdict = "unclear"  # a bootstrap interval is falsely narrow on a handful of changes
        elif min(low * sign, high * sign) > 0:
            verdict = "better"
        elif max(low * sign, high * sign) < 0:
            verdict = "worse"
        else:
            verdict = "unclear"
        out[name] = {
            "delta": mean(deltas), "low": low, "high": high, "n": len(pairs), "verdict": verdict,
            "worse_cases": [i for i, b, c in pairs if (c - b) * sign < 0],
        }
    return out


def judges_differ(base, cand, metric):
    """True if two runs were judged by different judges, which makes their scores incomparable."""
    def names(run):
        return {r["judge"].get("by") for r in run.values() if r.get("judge", {}).get(metric) is not None}
    a, b = names(base), names(cand)
    return bool(a and b and a != b)


STAGES = {
    "not_run": "No result for this question. Fix the harness before reading other numbers.",
    "error": "The agent failed. Read the error first.",
    "leaked": "A forbidden source or text came through. Treat it as a security bug: filter before retrieval.",
    "answered_unanswerable": "The corpus has no answer, but the agent gave one. Look at the abstain rule.",
    "no_search": "The agent never retrieved anything. Look at routing and tool descriptions.",
    "retrieval_miss": "Needed sources were never retrieved. Look at indexing, chunking, filters, query rewriting.",
    "context_drop": "Sources were retrieved but did not reach the model. Look at ranking, cutoff, context packing.",
    "false_abstain": "The evidence was in context, but the agent declined. Look at the abstain threshold and prompt.",
    "invented_citation": "The answer cites something the model was not given. Look at citation handling.",
    "unfaithful": "The evidence was in context, but the answer goes beyond it. Look at the prompt and model.",
    "wrong_answer": "The answer stays within its sources but is wrong. Look at reasoning, conflicts, stale documents.",
    "right_without_evidence": "Correct, but without the needed sources. The model may be answering from memory.",
    "unjudged": "Retrieval is fine, but nobody has judged the answer.",
    "ok": "",
}


def diagnose_case(golden, row, config):
    """Name the first stage that went wrong; later symptoms usually follow from it."""
    if row is None:
        return "not_run"
    if row.get("error"):
        return "error"
    if any(leaks(golden, row)):
        return "leaked"
    is_answered = answered(row)
    if not golden.get("answerable", True):
        return "answered_unanswerable" if is_answered else "ok"
    need = golden.get("need", "all")
    relevant, retrieved, context = evidence(golden, row, config)
    judge = row.get("judge", {})
    if coverage(relevant, context, need) < 1:
        if is_answered and judge.get("correct"):
            return "right_without_evidence"
        if not retrieved:
            return "no_search"
        return "retrieval_miss" if coverage(relevant, retrieved, need) < 1 else "context_drop"
    if not is_answered:
        return "false_abstain"
    if (score_case(golden, row, config)["citation_valid"] or 0) < 1 and row.get("citations"):
        return "invented_citation"
    if judge.get("faithful") is False:
        return "unfaithful"
    if judge.get("correct") is False:
        return "wrong_answer"
    return "ok" if judge.get("correct") else "unjudged"


def agreement(rows):
    pairs = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row.get("human"), bool) or not isinstance(row.get("judge"), bool):
            raise InputError(f"label {index}: human and judge must both be true or false")
        pairs.append((row["human"], row["judge"]))
    if not pairs:
        raise InputError("no labels")
    n = len(pairs)
    observed = sum(h == j for h, j in pairs) / n
    human, judge = sum(h for h, _ in pairs) / n, sum(j for _, j in pairs) / n
    expected = human * judge + (1 - human) * (1 - judge)
    kappa = None if expected == 1 else (observed - expected) / (1 - expected)
    bad = [j for h, j in pairs if not h]
    return {"n": n, "agreement": observed, "kappa": kappa,
            "missed_bad_answers": mean([float(j) for j in bad])}


# ---------- monitoring without known answers ----------

LIVE = {  # metric: +1 higher is better, -1 lower is better, 0 any shift matters
    "error_rate": -1, "abstain_rate": 0, "empty_retrieval": -1, "cited": 1, "citation_valid": 1,
    "steps": -1, "repeat_calls": -1, "within_budget": 1, "latency_ms": -1, "cost_usd": -1,
}
MIN_LIVE = 30
MIN_SHIFT = 0.01  # smaller changes can be certain in huge logs, but nobody needs an alarm for them
MIN_RELATIVE_SHIFT = 0.05


def live_metrics(rows, config):
    """Signals that need no golden answer, as lists of values."""
    out = {name: [] for name in LIVE}
    for row in rows:
        failed = bool(row.get("error"))
        out["error_rate"].append(float(failed))
        if failed:
            continue
        case = score_case({"answerable": False}, row, config)
        out["abstain_rate"].append(case["abstain_ok"])
        out["empty_retrieval"].append(float(not row["retrieved"]))
        for name in ("cited", "citation_valid", "steps", "repeat_calls", "within_budget", "latency_ms", "cost_usd"):
            if case[name] is not None:
                out[name].append(case[name])
    return out


def shift(before, after, better, relative=False):
    """Compare two independent samples. Three standard errors, because many metrics are watched at once."""
    if min(len(before), len(after)) < MIN_LIVE:
        return "too few"
    def spread(values):
        centre = mean(values)
        return sum((v - centre) ** 2 for v in values) / (len(values) - 1) / len(values)
    change = mean(after) - mean(before)
    if abs(change) <= 3 * math.sqrt(spread(before) + spread(after)):
        return "no clear change"
    if abs(change) < (MIN_RELATIVE_SHIFT * abs(mean(before)) if relative else MIN_SHIFT):
        return "no clear change"
    if better == 0:
        return "shifted"
    return "better" if change * better > 0 else "worse"
