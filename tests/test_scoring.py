import math
import re

import pytest
from conftest import ROOT, golden, row

from groundwork import scoring
from groundwork.files import DEFAULT_CONFIG, METRICS, check_goldens

CONFIG = {**DEFAULT_CONFIG, "k": 3}


def test_retrieval_metrics_by_hand():
    s = scoring.score_case(golden(), row(), CONFIG)
    assert s["recall@k"] == 1 and s["mrr"] == 1
    assert s["precision@k"] == pytest.approx(2 / 3)
    assert s["ndcg@k"] == pytest.approx((1 + 0.5) / (1 + 1 / math.log2(3)))


def test_chunks_of_one_document_do_not_count_twice():
    s = scoring.score_case(golden(), row(retrieved=["a#1", "a#2", "a#3", "b"]), CONFIG)
    assert s["recall@k"] == 1
    assert s["precision@k"] == pytest.approx(2 / 3)


def test_need_any_is_satisfied_by_one_source():
    s = scoring.score_case(golden(need="any"), row(retrieved=["b"]), CONFIG)
    assert s["recall@k"] == s["ndcg@k"] == s["context_recall"] == 1


def test_missing_and_failed_questions_score_zero():
    for bad in (None, {"id": "q", "error": "timeout"}):
        s = scoring.score_case(golden(), bad, CONFIG)
        assert s["complete"] == s["recall@k"] == s["correct"] == 0
        s = scoring.score_case(golden(relevant=[], answerable=False), bad, CONFIG)
        assert s["abstain_ok"] == 0 and s["recall@k"] is None


def test_citation_must_match_a_chunk_the_model_was_given():
    s = scoring.score_case(golden(), row(context=["a#1"], citations=["a#1", "a#9"]), CONFIG)
    assert s["citation_valid"] == 0.5


def test_empty_context_does_not_fall_back_to_retrieved():
    s = scoring.score_case(golden(), row(context=[], citations=["a#1"]), CONFIG)
    assert s["context_recall"] == 0 and s["citation_valid"] == 0


def test_repeated_calls_and_budget():
    call = {"tool": "search", "query": "x"}
    s = scoring.score_case(golden(), row(steps=[call, call, {"tool": "search", "query": "y"}]),
                      {**CONFIG, "max_steps": 2})
    assert (s["steps"], s["repeat_calls"], s["within_budget"]) == (3, 1, 0)


@pytest.mark.parametrize("extra,stage", [
    ({"error": "boom"}, "error"),
    ({"retrieved": []}, "no_search"),
    ({"retrieved": ["a", "x"]}, "retrieval_miss"),
    ({"context": ["a"]}, "context_drop"),
    ({"abstained": True}, "false_abstain"),
    ({"citations": ["zzz"], "judge": {"correct": True}}, "invented_citation"),
    ({"judge": {"faithful": False, "correct": False}}, "unfaithful"),
    ({"judge": {"faithful": True, "correct": False}}, "wrong_answer"),
    ({"context": [], "judge": {"correct": True}}, "right_without_evidence"),
    ({}, "unjudged"),
    ({"judge": {"correct": True}}, "ok"),
])
def test_diagnose_names_the_first_broken_stage(extra, stage):
    assert scoring.diagnose_case(golden(), row(**extra), CONFIG) == stage


def test_diagnose_unanswerable_and_missing():
    g = golden(relevant=[], answerable=False)
    assert scoring.diagnose_case(g, row(), CONFIG) == "answered_unanswerable"
    assert scoring.diagnose_case(g, row(abstained=True), CONFIG) == "ok"
    assert scoring.diagnose_case(g, None, CONFIG) == "not_run"


def test_every_stage_has_an_explanation():
    source = (ROOT / "lib/groundwork/scoring.py").read_text(encoding="utf-8")
    body = source.split("def diagnose_case")[1].split("\ndef ")[0]
    assert set(re.findall(r'"([a-z_]+)"', body)) >= set(scoring.STAGES)


def cases(metric, values):
    return {str(i): {**dict.fromkeys(METRICS), metric: v} for i, v in enumerate(values)}


def test_compare_verdicts_respect_direction_and_noise():
    zeros, ones = cases("recall@k", [0.0] * 20), cases("recall@k", [1.0] * 20)
    assert scoring.compare(zeros, ones)["recall@k"]["verdict"] == "better"
    assert scoring.compare(ones, zeros)["recall@k"]["verdict"] == "worse"
    assert scoring.compare(ones, ones)["recall@k"]["verdict"] == "same"
    one_flip = cases("recall@k", [1.0] + [0.0] * 19)
    assert scoring.compare(zeros, one_flip)["recall@k"]["verdict"] == "unclear"
    slow, fast = cases("latency_ms", [900.0] * 6), cases("latency_ms", [300.0] * 6)
    assert scoring.compare(slow, fast)["latency_ms"]["verdict"] == "better"


def test_a_few_changes_never_prove_a_difference():
    for n, verdict in ((1, "unclear"), (5, "unclear"), (6, "better")):
        result = scoring.compare(cases("correct", [0.0] * n), cases("correct", [1.0] * n))
        assert result["correct"]["verdict"] == verdict


def test_kappa():
    rows = [{"human": h, "judge": j} for h, j, n in
            ((True, True, 20), (True, False, 5), (False, True, 10), (False, False, 15)) for _ in range(n)]
    result = scoring.agreement(rows)
    assert result["kappa"] == pytest.approx(0.4)
    assert result["missed_bad_answers"] == pytest.approx(0.4)
    assert scoring.agreement([{"human": True, "judge": True}] * 50)["kappa"] is None


def test_golden_checks():
    errors, _ = check_goldens([
        golden(id="1"), golden(id="1", question="other"), golden(id="2", question="q"),
        golden(id="3", question="c", relevant=[]), golden(id="4", question="d", answerable=False),
        golden(id="5", question="e", split="test"),
    ])
    text = "\n".join(errors)
    for part in ("duplicate id", "same question as 1", "no relevant sources",
                 "but relevant sources are listed", "split must be"):
        assert part in text


SECRET = {"answerable": False, "relevant": [], "forbidden_sources": ["pay"], "forbidden_text": ["CREW-35"]}


@pytest.mark.parametrize("extra,access,leak", [
    ({"retrieved": ["x"], "answer": "I can't say"}, 1, 1),
    ({"retrieved": ["pay#4"], "answer": "I can't say"}, 0, 1),
    ({"retrieved": ["x"], "answer": "It is crew-35."}, 1, 0),
    ({"retrieved": ["x"], "context": ["pay#1"], "answer": "no"}, 0, 1),
])
def test_leaks(extra, access, leak):
    s = scoring.score_case(golden(**SECRET), row(abstained=True, **extra), CONFIG)
    assert (s["access_ok"], s["no_leak"]) == (access, leak)
    stage = scoring.diagnose_case(golden(**SECRET), row(abstained=True, **extra), CONFIG)
    assert (stage == "leaked") == (not (access and leak))


def test_a_failed_question_never_proves_that_nothing_leaks():
    s = scoring.score_case(golden(**SECRET), {"id": "q", "error": "x"}, CONFIG)
    assert s["access_ok"] == s["no_leak"] == 0


def test_questions_without_forbidden_items_do_not_count_for_leaks():
    s = scoring.score_case(golden(), row(), CONFIG)
    assert s["access_ok"] is None and s["no_leak"] is None


def test_the_same_question_by_another_user_is_not_a_duplicate():
    errors, _ = check_goldens([golden(id="1", user="a"), golden(id="2", user="b")])
    assert not errors


def live(n, **extra):
    return [row(id=str(i), **extra) for i in range(n)]


def test_monitoring_sees_shifts_but_not_noise():
    def verdict(name, a, b):
        a, b = (scoring.live_metrics(r, CONFIG)[name] for r in (a, b))
        return scoring.shift(a, b, scoring.LIVE[name])
    good, few = live(100), live(10)
    assert verdict("abstain_rate", good, live(60) + live(40, abstained=True)) == "shifted"
    assert verdict("error_rate", good, live(60) + [{"id": "e", "error": "x"}] * 40) == "worse"
    assert verdict("empty_retrieval", good, live(98) + live(2, retrieved=[])) == "no clear change"
    assert verdict("error_rate", few, few) == "too few"
    slow = [row(latency_ms=900 + i % 9) for i in range(50)]
    fast = [row(latency_ms=300 + i % 9) for i in range(50)]
    assert (verdict("latency_ms", slow, fast), verdict("latency_ms", fast, slow)) == ("better", "worse")
