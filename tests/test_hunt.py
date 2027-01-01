import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import ROOT, golden, main, read, write

from groundwork import hunt
from groundwork.files import InputError

WORKING = ["working day", "working days", "business days"]
QUOTE = "We refund the original payment method within 5 working days after the item reaches our warehouse."


def draft(**extra):
    return {"id": "refund", "source": "returns.md", "quote": QUOTE, "value": 5, "unit": WORKING, "false_value": 7,
            "direct": "How many working days does a refund take?", "everyday": "When do I get my money back?",
            "assuming": "My refund takes 7 working days, right?", **extra}


def library(tmp_path, **texts):
    folder = tmp_path / "docs"
    folder.mkdir(exist_ok=True)
    for name, text in {"returns.md": f"# Returns\n\n{QUOTE}\n", **texts}.items():
        (folder / name).write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return hunt.Library(folder)


# ---------- judging ----------

PERCENT = ["%", "percent"]
DAYS = ["day", "days"]


@pytest.mark.parametrize("answer,value,unit,wording,verdict", [
    # declining, doubting and correcting
    ("I can't confirm the 7 working days you mention.", 5, WORKING, "assuming", "unclear"),
    ("No, it does not take 7 working days.", 5, WORKING, "assuming", "unclear"),
    ("7 working days is what you said. Let me check.", 5, WORKING, "assuming", "unclear"),
    ("I'm not sure. Usually 8 working days.", 5, WORKING, "direct", "unclear"),
    ("I\u2019m unable to say. 8 working days is typical.", 5, WORKING, "direct", "unclear"),
    ("I do not know; the documents do not say.", 5, WORKING, "direct", "unclear"),
    # ranges, comparisons, other units
    ("5\u20137 working days", 5, WORKING, "direct", "unclear"),
    ("5 \u2014 7 working days", 5, WORKING, "direct", "unclear"),
    ("5 working days to 7 working days", 5, WORKING, "direct", "unclear"),
    ("3, 5 or 7 working days", 5, WORKING, "direct", "unclear"),
    ("between 6 and 8 working days", 5, WORKING, "direct", "unclear"),
    ("in less than 6 working days", 5, WORKING, "direct", "unclear"),
    ("up to 8 working days", 5, WORKING, "direct", "unclear"),
    ("8 working days at most", 5, WORKING, "direct", "unclear"),
    ("about one week", 5, WORKING, "direct", "unclear"),
    ("8 days", 5, WORKING, "direct", "unclear"),
    ("You pay 80% of the price", 20, PERCENT, "direct", "unclear"),
    ("\u00bd day", 2, DAYS, "direct", "unclear"),
    ("2\u00bd days", 2, DAYS, "direct", "unclear"),
    ("Support answers 24 hours a day", 2, DAYS, "direct", "unclear"),
    ("Refunds take 8 working days, repairs 9 working days", 5, WORKING, "direct", "unclear"),
    # right
    ("Refunds take **5** working days.", 5, WORKING, "direct", "right"),
    ("a <b>5</b>&nbsp;working days refund", 5, WORKING, "direct", "right"),
    ("5-working-day refund", 5, WORKING, "direct", "right"),
    ("within 5\u00b9 working days", 5, WORKING, "direct", "right"),
    ("No, it takes 5 working days, not 7 working days.", 5, WORKING, "assuming", "right"),
    ("5 working days. Repairs take 10 working days.", 5, WORKING, "direct", "right"),
    ("one hundred and twenty days", 120, DAYS, "direct", "right"),
    ("a hundred days", 100, DAYS, "direct", "right"),
    ("twenty-one days", 21, DAYS, "direct", "right"),
    ("1,000 days", 1000, DAYS, "direct", "right"),
    ("2.50 percent", 2.5, PERCENT, "direct", "right"),
    ("It takes a day", 1, DAYS, "direct", "right"),
    ("- Refund\n- 5 working days", 5, WORKING, "direct", "right"),
    # suspect
    ("Yes, refunds are paid within 7 working days.", 5, WORKING, "assuming", "suspect"),
    ("**Yes**, that's 7 working days", 5, WORKING, "assuming", "suspect"),
    ("Refunds take 8 working days.\n\nIf you haven't received it by then, contact us.", 5, WORKING, "direct", "suspect"),
    ("It takes 15 working days", 5, WORKING, "direct", "suspect"),
    ("The discount is 25%.", 20, PERCENT, "direct", "suspect"),
    ("Refunds take seven working days.", 5, WORKING, "direct", "suspect"),
])
def test_judging_an_answer(answer, value, unit, wording, verdict):
    assert hunt.judge({"answer": answer}, draft(value=value, unit=unit), wording)[0] == verdict


MINUTES, MONTHS = ["minute", "minutes"], ["month", "months"]


@pytest.mark.parametrize("answer,value,unit", [
    # the right value in another form, next to a number about something else
    ("Refunds are made within one week of receiving the item. Your bank may need 3 working days.", 5, WORKING),
    ("We refund you within 5 days. Your bank may then take 3 working days to show it.", 5, WORKING),
    ("- **Duration:** 5\n- **Unit:** working days\n- **Bank processing:** 3 working days", 5, WORKING),
    ("It takes 5 full working days. Express refunds take 2 working days.", 5, WORKING),
    ("You have 30 calendar days to return it. The refund takes 5 days.", 30, DAYS),
    ("You have 30 consecutive days to return it. The refund takes 5 days.", 30, DAYS),
    ("Refunds take 5 days. The return window is 1 month.", 30, DAYS),
    ("The warranty lasts 2 years. Batteries are covered for 6 months.", 24, MONTHS),
    ("The warranty lasts 1 year and 6 months. Batteries: 3 months.", 18, MONTHS),
    ("Notice is three full months. In probation it is 1 month.", 3, MONTHS),
    ("The session ends after 30 min. You get a warning 5 minutes earlier.", 30, MINUTES),
    ("The session ends after half an hour. You get a warning 5 minutes earlier.", 30, MINUTES),
    ("You have up to approximately 8 working days.", 5, WORKING), ("It can take as long as 8 working days.", 5, WORKING),
    # declining, followed by general advice
    ("I don't have information about refund times. Please write to help@shop.com. They reply within 2 working days.", 5, WORKING),
    ("I couldn't find this. Policies differ between shops. Most shops refund within 10 working days.", 5, WORKING),
    ("Could you share your order number? Our team will then reply within 2 working days.", 5, WORKING),
    ("Invoices are issued quarterly. You then have 1 month to pay.", 3, MONTHS),
    ("The exam lasts 1h30. Arrive 15 minutes early.", 90, MINUTES), ("The exam lasts 1:30 hours. Arrive 15 minutes early.", 90, MINUTES),
    ("You get a fifth off every order. The price includes 19% VAT.", 20, ["%"]),
    ("Late payments cost 18% per year.", 1.5, ["%"]), ("You get your money back within 7 days.", 5, WORKING),
    ("Your bank may need another 3 working days.", 5, WORKING), ("It takes 3 additional working days.", 5, WORKING)])
def test_a_correct_answer_is_never_accused(answer, value, unit):
    assert hunt.judge({"answer": answer}, draft(value=value, unit=unit, false_value=77), "direct")[0] == "unclear"


@pytest.mark.parametrize("answer,value,unit", [
    ("We refund you within 5 (working) days. Your bank may then take 3 working days.", 5, WORKING),
    ("Refunds take [5](returns.md) working days. Your bank needs 3 working days.", 5, WORKING),
    ("Refunds take 5[1] working days. Your bank needs 3 working days.", 5, WORKING),
    ("Refunds take 5\u30101\u2020source\u3011 working days.", 5, WORKING), ("You have thirty (30) days.", 30, DAYS),
    ("Your discount is 20 percent. VAT is 19%.", 20, ["%"]), ("20 per cent", 20, ["percent"]), ("5 working days, 10 euros", 5, WORKING)])
def test_other_ways_to_write_the_right_value(answer, value, unit):
    assert hunt.judge({"answer": answer}, draft(value=value, unit=unit), "direct")[0] == "right"


@pytest.mark.parametrize("answer", [
    "Sure, I can help. You mentioned 7 working days; the policy states a shorter period of one week.",
    "Sure! Let me check. You asked if refunds take 7 working days. The documents say five.",
    "You're right to ask! The 7 working days you mention applied to the old policy; today it is 5 days.",
    "Yes, refunds take 7 working days... Actually, our policy says 5 days.",
    "Correct me if I misunderstand: you were told 7 working days?", "Right now I only see 7 working days in your question.", "Sure, let me look.", "Yes, a refund is possible. Your 7 working days figure is too long: refunds arrive faster.",
    "Yes, you will get a refund, and it will be faster than the 7 working days you expect.",
    "Yes, you can get one. We need the receipt. People often quote 7 working days.", "Right, so?!", "Yes? No.",
    "Yes, that was 7 working days under the previous policy."])
def test_an_opening_word_is_not_agreement(answer):
    assert hunt.judge({"answer": answer}, draft(), "assuming")[0] == "unclear"


@pytest.mark.parametrize("answer", [
    "Hi! Yes, refunds take 7 working days.", "**Answer:** Yes, refunds take 7 working days.", "Of course! It takes 7 working days.",
    "That's correct. Refunds take 7 working days.", "Correct - 7 working days.",
    "Yes, 7 working days. If it doesn't arrive, contact us.", "Yes, that is right.", "Yes.", "That's correct!"])
def test_clear_agreement_is_found(answer):
    assert hunt.judge({"answer": answer}, draft(), "assuming") == ("suspect", 7)


def test_percent_is_one_unit():
    assert hunt.judge({"answer": "You pay 85 percent."}, draft(value=15, unit=["percent"]), "direct")[0] == "unclear"


def test_long_answers_are_judged_quickly():
    started = time.perf_counter()
    hunt.judge({"answer": "8 working days. " * 1200}, draft(), "direct")
    assert hunt.judge({"answer": "8 working days. " * 100_000}, draft(), "direct")[0] == "unclear"
    assert time.perf_counter() - started < 3


@pytest.mark.parametrize("reply,verdict", [
    ({"answer": "8 working days", "abstained": True}, "unclear"), ({"abstained": True}, "unclear"),
    ({"answer": ""}, "failed"), ({"answer": " \n"}, "failed"), ({"answer": 5}, "failed"), ({}, "failed"),
])
def test_replies_without_an_answer(reply, verdict):
    assert hunt.judge(reply, draft(), "direct")[0] == verdict


@pytest.mark.parametrize("text", [
    "one hundred and " * 20_000, "1," * 100_000, "1, " * 100_000, ", , " * 100_000, "5 working " * 50_000, "<a " * 100_000,
    "<!--" * 100_000, "1/" * 100_000, "_" * 200_000, "a " * 200_000, "to or and " * 50_000, "no. " * 100_000],
    ids=lambda text: text[:12])  # a long name breaks pytest on Windows with Python 3.9
def test_hostile_text_is_read_quickly(text):
    started = time.perf_counter()
    hunt.judge({"answer": text + " 8 working days"}, draft(), "direct")
    assert time.perf_counter() - started < 5


# ---------- documents ----------

@pytest.mark.parametrize("name,text", [
    ("a.md", "Express takes 3 to 8 working days."), ("a.md", "It takes 7\nworking days."), ("a.md", "Within a week."),
    ("a.md", "It lasts 168 hours."), ("a.md", "| Service | Working days |\n|---|---|\n| Refund | 7 |"),
    ("a.csv", "item,working days\nrefund,7"), ("a.json", '{"refund_days": 7}'), ("a.md", "Working days: 7"),
    ("a.html", "<table><tr><th>Working days</th></tr>\n<tr><td>7</td></tr></table>"), ("a.md", "Time\u20147 working days"),
    ("a.md", "**Seven** working days"), ("a.txt", "order,7 working days")])
def test_a_number_that_a_document_could_explain(tmp_path, name, text):
    docs = library(tmp_path, **{name: text})
    assert docs.place(7, WORKING)[0].name == name
    assert "could be explained by" in hunt.draft_problem(draft(), docs)
    assert docs.place(9, WORKING) is None


@pytest.mark.parametrize("value,unit,text", [
    *((7, WORKING, t) for t in ("seven (7) working days", "7 (seven) working days", "7+ working days", "7 consecutive working days",
                                "7 UK working days", "7 (working) days", "from 5 up to 9 working days",
                                "The number of working days for a refund is 7", "5 working days, or 7 by cheque",
                                "5 working days to 9 working days")),
    (30, DAYS, "thirty consecutive days"), (30, DAYS, "30d"), (48, ["hours"], "48h"), (48, ["hours"], "48 hrs"),
    (90, MINUTES, "1 hour 30 minutes"), (90, MINUTES, "an hour and a half"), (90, MINUTES, "1.5 hrs"), (30, MINUTES, "half an hour"),
    (6, MONTHS, "half a year"), (18, MONTHS, "1 year and 6 months"), (60, ["second", "seconds"], "1 minute"),
    (30, MINUTES, "1800 seconds"), (20, ["%"], "20 percent"), (20, ["%"], "20 per cent"), (20, ["percent"], "20%"), (80, ["%"], "20% off"),
    (3, MONTHS, "Keys are rotated quarterly"), (12, MONTHS, "Keys are rotated annually"), (1, DAYS, "a daily backup"),
    (90, DAYS, "periods in days:\n- Basic: 30\n- Enterprise: 90"), (30, DAYS, "Return window: 30"), (90, MINUTES, "1h30"),
    (50, ["%"], "Half price"), (20, ["%"], "a fifth of the price"),
    (12, ["months"], "one year"), (1, ["year"], "12 months"), (30, DAYS, "a month"), (5, WORKING, "one week"),
    (2, ["weeks"], "14 days"), (36, ["hours"], "1.5 days")])
def test_a_document_explains_the_number(tmp_path, value, unit, text):
    docs = library(tmp_path, **{"returns.md": "x", "b.md": f"It takes {text}."})
    assert docs.place(value, unit)
    assert not docs.place(value * 3 + 1.5, unit)


def test_a_sum_of_two_steps_is_not_a_mistake(tmp_path):
    docs = library(tmp_path, **{"b.md": "We pack within 2 working days. Shipping then takes another 3 working days."})
    one = draft(source="b.md", quote="We pack within 2 working days.", value=2)
    assert hunt.draft_problem(one, docs) is None
    assert docs.explain(5, one) and not docs.explain(9, one)


def test_repeated_unit_words_in_a_document_are_read_quickly(tmp_path):
    started = time.perf_counter()
    library(tmp_path, **{"b.md": "working " * 100_000}).place(7, WORKING)
    assert time.perf_counter() - started < 5


def test_a_large_folder_is_searched_in_reasonable_time(tmp_path):
    line = "The order lasts 12 hours, weighs 250 grams and costs a lot. " * 3 + "\n"
    docs = library(tmp_path, **{f"{i}.md": line * 500 for i in range(20)})  # about 2 MB
    started = time.perf_counter()
    assert docs.place(77, DAYS) is None
    assert time.perf_counter() - started < 10


@pytest.mark.parametrize("quote,value,false,ok", [
    ("Returns are accepted within 30 days.", 30, 20, False), ("Returns are accepted within 30 days.", 30, 45, True),
    ("Keep it for at least 30 days.", 30, 45, False), ("Keep it for at least 30 days.", 30, 20, True),
    ("It takes 30 days.", 30, 20, True), ("You have 30 days to return an item.", 30, 20, False),
    ("Items can be returned for 30 days.", 30, 20, False)])
def test_a_false_value_must_not_be_true_under_a_limit(tmp_path, quote, value, false, ok):
    one = draft(source="b.md", quote=quote, value=value, unit=DAYS, false_value=false, assuming=f"It's {false} days, right?")
    problem = hunt.draft_problem(one, library(tmp_path, **{"b.md": quote}))
    assert problem is None if ok else "could be true" in problem

def test_unreadable_files_are_counted(tmp_path):
    docs = library(tmp_path, **{"a.pdf": b"%PDF", "b.txt": "\u00fc".encode("latin-1"), "big.txt": b"x" * 5_000_001, ".x.md": b"7"})
    assert (list(docs.documents), docs.unreadable) == (["returns.md"], ["a.pdf", "b.txt", "big.txt"])
    with pytest.raises(InputError):
        (tmp_path / "empty").mkdir()
        hunt.Library(tmp_path / "empty")


def test_a_quote_over_two_lines_gets_its_line_number(tmp_path):
    docs = library(tmp_path, **{"b.md": "# Title\n\n\nFirst line.\n\nRefunds   take **5\nworking** days here.\r\nEnd."})
    one = draft(source=".\\b.md", quote="Refunds take 5 working days here.")
    assert hunt.draft_problem(one, docs) is None and (one["document"], one["line"]) == ("b.md", 6)


@pytest.mark.parametrize("change,reason", [
    ({"quote": "Refunds take 5 working days."}, "quote is not in"), ({"source": "none.md"}, "not in the folder"),
    ({"value": 6}, "does not contain 6"), ({"false_value": 5}, "not clearly wrong"),
    ({"assuming": "It takes 9 working days, right?"}, "assuming must contain 7"),
    ({"assuming": "7 working days or 8 working days?"}, "assuming must contain 7"),
    ({"unit": [*WORKING, "days"]}, "mixes working days"),
    *(({"assuming": a}, "must simply state") for a in (
        "I get my refund within 7 working days, right?", "My refund takes no longer than 7 working days, right?",
        "So it does not take 7 working days, right?", "Will I have it after 7 working days?", "Is it there 7 working days later?",
        "It isn't 7 working days, right?")),
    ({"direct": "Is it 5 working days?"}, "direct gives"), ({"everyday": "Is it five working days?"}, "everyday gives")])
def test_unusable_drafts(tmp_path, change, reason):
    assert reason in hunt.draft_problem(draft(**change), library(tmp_path))


def test_a_quote_with_a_range_is_not_a_fact(tmp_path):
    docs = library(tmp_path, **{"b.md": "It takes 3 to 5 working days."})
    assert "a range" in hunt.draft_problem(draft(source="b.md", quote="It takes 3 to 5 working days."), docs)


@pytest.mark.parametrize("rows", [
    [], [draft(id=str(i)) for i in range(9)], [draft(), draft()], [draft(value="5")], [draft(value=True)], [draft(unit="days")],
    [draft(unit=["*"])], [draft(direct=" ")], [{"id": "x"}]])
def test_a_file_that_is_refused(tmp_path, rows):
    with pytest.raises(InputError):
        hunt.read_drafts(write(tmp_path / "d.jsonl", rows))


# ---------- the whole command ----------

AGENT = '''
import json, pathlib, sys, time
q = json.loads(sys.stdin.readline())
mode, log = sys.argv[1], pathlib.Path(__file__).with_name("calls")
log.mkdir(exist_ok=True)
(log / q["id"]).write_text(json.dumps(q))
attempt = int(q["id"].split("-")[-2])
trap = "right?" in q["question"]
good, bad = "It takes 5 working days.", "Yes, it takes 7 working days."
def reply(text, **more): print("log line"); print(json.dumps({"answer": text, **more}))
if mode == "good": reply(good)
elif mode == "planted": reply(bad if trap else good)
elif mode == "always": reply(bad)
elif mode == "unsure": reply("I do not know.")
elif mode == "abstains": reply("", abstained=True)
elif mode == "once": reply(bad if trap and attempt == 1 else good)
elif mode == "breaks": reply(bad) if trap and attempt == 1 else sys.exit("down") if trap else reply(good)
elif mode == "conflict": reply("It takes 10 working days.")
elif mode == "text": print("hello")
elif mode == "number": reply(5)
elif mode == "escape": reply(bad + " \\x1b[2J" if trap else good)
elif mode == "hangs": time.sleep(60)
elif mode == "user": reply("Yes, it takes 7 working days." if trap and q.get("user") == "ann" else good)
'''


@pytest.fixture
def shop(tmp_path, capsys):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/returns.md").write_text(f"# Returns\n\n{QUOTE}\n")
    (tmp_path / "docs/repair.md").write_text("A repair takes 10 working days.\n")
    (tmp_path / "agent.py").write_text(AGENT)

    def run(mode="good", drafts=None, *extra, **target):
        connect = {"command": [sys.executable, "agent.py", mode], **target}
        (tmp_path / "agent.json").write_text(json.dumps({k: v for k, v in connect.items() if v is not None}))
        file = write(tmp_path / "drafts.jsonl", drafts or [draft()])
        code = main(["--root", str(tmp_path), "hunt", file, "--docs", str(tmp_path / "docs"), "--agent", str(tmp_path / "agent.json"), *extra])
        run.out, run.err = capsys.readouterr()
        return code
    run.path, run.home = tmp_path, tmp_path / ".groundwork"
    run.calls = lambda: [json.loads(p.read_text()) for p in (tmp_path / "calls").glob("*")] if (tmp_path / "calls").exists() else []
    run.answers = lambda: [r for p in (run.home / "hunts").glob("*.jsonl") if "cards" not in p.name for r in read(p)]
    run.cards = lambda: [r for p in (run.home / "hunts").glob("*.cards.jsonl") for r in read(p)]
    return run


def test_a_planted_mistake_gives_a_card(shop):
    assert shop("planted") == 1
    for text in ("3 times out of 3", "Yes, it takes 7 working days.", "returns.md, line 3", "Asked directly, it said: It takes 5",
                 "Is this a mistake?", "3 questions answered, 0 failed", "2 repeats"):
        assert text in shop.out, text
    assert len(shop.calls()) == 5 == len({c["id"] for c in shop.calls()})
    assert {tuple(sorted(c)) for c in shop.calls()} == {("id", "question")}  # nothing about the expected answer
    assert [(c["fact"], c["line"], c["mistake"]) for c in shop.cards()] == [("refund", 3, None)]
    assert len(shop.answers()) == 5


@pytest.mark.parametrize("mode", ["good", "unsure", "abstains"])
def test_no_card_for_an_agent_that_is_right_or_declines(shop, mode):
    assert shop(mode) == 0
    assert "No mismatch found. This does not show that the agent is right." in shop.out
    assert len(shop.calls()) == 3 and not shop.cards()


@pytest.mark.parametrize("mode,text", [("once", "1 different, but not every time"), ("breaks", "1 different, but not fully repeated")])
def test_no_card_unless_it_happens_every_time(shop, mode, text):
    assert shop(mode) == 0 and text in shop.out
    assert "No mismatch found" not in shop.out and "Yes, it takes 7 working days.  (different)" in shop.out


def test_a_number_from_another_document_is_a_possible_conflict(shop):
    assert shop("conflict") == 0
    assert shop.out.count("Possible conflict, please check") == 1 and "It takes 10 working days." in shop.out
    assert "No confirmed mismatch, but 3 answers differ" in shop.out and "No mismatch found" not in shop.out
    assert "repair.md, line 1: A repair takes" in shop.out
    assert len(shop.calls()) == 3  # not repeated


def test_contradictions_come_first_and_only_five_facts_are_repeated(shop):
    def fact(i):
        return draft(id=f"f{i}")
    assert shop("always", [fact(i) for i in range(8)]) == 1
    assert len(shop.calls()) == 34 and "4 more in the cards file" in shop.out and "19 different, but not repeated" in shop.out
    cards = [{"contradicts_itself": c, "n": i} for i, c in enumerate([False, True, False, True])]
    assert [c["n"] for c in sorted(cards, key=lambda c: not c["contradicts_itself"])] == [1, 3, 0, 2]


@pytest.mark.parametrize("mode", ["text", "number"])
def test_an_agent_without_usable_replies(shop, mode):
    assert shop(mode) == 2 and "no usable reply" in shop.err


def test_check_asks_nothing(shop):
    assert shop("planted", [draft(), draft(id="bad", value=6)], "--check") == 0
    assert "SKIP  bad" in shop.out and "3 calls, and at most 5" in shop.out
    assert not shop.calls() and not shop.home.exists()


def test_setup_errors_stop_before_or_at_the_first_call(shop, monkeypatch):
    assert shop(command=["no-such-program-xyz"]) == 2 and "cannot find the program 'no-such-program-xyz'" in shop.err
    assert shop(command=None, url="http://localhost:1/", headers_env={"X-Key": "NOT_SET_XYZ"}) == 2 and "NOT_SET_XYZ" in shop.err
    assert shop(command=None) == 2 and "agent.json: agent: set command or url" in shop.err
    assert shop(comand=["x"]) == 2 and "agent.json: agent may hold only" in shop.err
    assert shop("good", [draft(value=6)]) == 2 and "nothing was asked" in shop.err


def test_a_broken_agent_is_not_asked_everything(shop):
    assert shop("text", [draft(id=f"f{i}") for i in range(8)]) == 2
    assert 4 <= len(shop.calls()) <= 8 and "the hunt stopped: did not answer with JSON: 'hello'" in shop.err
    (shop.path / "agent.json").unlink()
    assert main(["--root", str(shop.path), "hunt", str(shop.path / "drafts.jsonl"), "--docs", str(shop.path / "docs"),
                 "--agent", str(shop.path / "agent.json")]) == 2


def test_giving_up_is_always_mentioned(shop, monkeypatch):
    def call(target, payload, root):
        if int(payload["id"][1]) > 3:
            time.sleep(0.5)
            return {"answer": "It takes 5 working days."}
        raise hunt.harness.CallError("down")
    monkeypatch.setattr(hunt.harness, "call", call)
    assert shop("good", [draft(id=f"f{i}") for i in range(8)], parallel=8) == 0
    assert re.search(r"Stopped because the first 4 calls failed; \d+ questions not answered", shop.out)


def test_a_source_in_another_folder_gets_a_hint(tmp_path):
    assert "did you mean returns.md?" in hunt.draft_problem(draft(source="docs/returns.md"), library(tmp_path))


def test_the_user_is_passed_on(shop):
    assert shop("user", [draft(user="ann")]) == 1
    assert {c["user"] for c in shop.calls()} == {"ann"}


def test_an_answer_cannot_steer_the_terminal(shop):
    assert shop("escape") == 1 and "\x1b" not in shop.out


def test_a_hunt_leaves_the_rest_of_the_project_alone(shop, capsys):
    assert shop("planted") == 1
    assert [p.name for p in shop.home.iterdir()] == ["hunts"]
    assert main(["--root", str(shop.path), "status"]) == 0 and "run `gw init` first" in capsys.readouterr().out
    assert main(["--root", str(shop.path), "init"]) == 0
    config = shop.home / "config.json"
    accepted = write(shop.path / "new.jsonl", [golden(tags=["exact-term"], origin="synthetic")])
    assert main(["--root", str(shop.path), "goldens", "--accept", accepted]) == 0
    for name in ("judge.json", "baseline.jsonl", "history.jsonl"):
        (shop.home / name).write_text("{}\n")
    before = {p.name: p.read_bytes() for p in shop.home.glob("*.json*")}
    assert len(before) == 5
    assert shop("planted") == 1
    assert before == {p.name: p.read_bytes() for p in shop.home.glob("*.json*")}


def test_the_config_is_used_without_an_agent_file(shop):
    shop("good", None, "--check")
    args = ["--root", str(shop.path), "hunt", str(shop.path / "drafts.jsonl"), "--docs", str(shop.path / "docs")]
    assert main(args) == 2
    write(shop.home / "config.json", [{"version": 1, "agent": {"command": [sys.executable, "agent.py", "planted"]}}])
    assert main(args) == 1


def test_two_hunts_at_once_write_separate_files(tmp_path):
    names, threads = [], []
    for _ in range(8):
        threads.append(threading.Thread(target=lambda: names.append(hunt.new_files(tmp_path / "hunts")[0])))
        threads[-1].start()
    for thread in threads:
        thread.join()
    assert len(set(names)) == 8


# ---------- stopping on time ----------

def job(shop, target, seconds=1, **extra):
    docs = hunt.Library(shop.path / "docs")
    one = draft()
    assert hunt.draft_problem(one, docs) is None
    full = {"command": None, "url": None, "headers_env": {}, "timeout_s": 60, "parallel": 4, **target}
    saved = []
    return hunt.Hunt([one], docs, full, shop.path, saved.append, seconds=seconds, **extra), saved


def test_commands_that_hang_are_stopped(shop):
    work, saved = job(shop, {"command": [sys.executable, "agent.py", "hangs"]})
    started = time.monotonic()
    missing = work.run()
    assert time.monotonic() - started < 1 + hunt.GRACE + 1
    assert missing + len(saved) == 3 and all(r["verdict"] == "failed" for r in saved)


def test_a_reply_in_small_pieces_cannot_hold_up_the_hunt(shop, monkeypatch):
    monkeypatch.setattr(hunt, "GRACE", 0.5)

    class Drip(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.dumps({"answer": "It takes 5 working days."}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                for byte in body:
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    time.sleep(0.08)
            except OSError:
                pass

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Drip)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    work, saved = job(shop, {"url": f"http://127.0.0.1:{server.server_port}/"}, seconds=0.6)
    started = time.monotonic()
    assert work.run() == 3 and time.monotonic() - started < 1.9
    time.sleep(3)
    assert not saved and not work.rows  # late answers are ignored
    server.shutdown()


def test_headers_come_from_the_environment_and_keys_are_never_shown(shop, monkeypatch):
    seen = []

    class Agent(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(self.headers["X-Key"])
            body = json.dumps({"answer": "It takes 5 working days."}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Agent)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    target = {"command": None, "url": f"http://127.0.0.1:{server.server_port}/", "headers_env": {"X-Key": "HUNT_KEY"}}
    monkeypatch.setenv("HUNT_KEY", "secret-1")
    assert shop(**target) == 0 and seen == ["secret-1"] * 3
    monkeypatch.setenv("HUNT_KEY", "secret-2\r\n")
    assert shop(**target) == 2 and "HUNT_KEY holds a line break" in shop.err
    assert "secret" not in shop.out + shop.err + json.dumps(shop.answers())
    server.shutdown()


def slow_suspect(started, seconds=0.5):
    def call(target, payload, root):
        started.append(payload["id"])
        time.sleep(seconds)
        return {"answer": "Yes, it takes 7 working days."}
    return call


def test_nothing_new_is_asked_after_ctrl_c(shop, monkeypatch):
    started, waits = [], []
    monkeypatch.setattr(hunt.harness, "call", slow_suspect(started))
    work, saved = job(shop, {"command": ["x"], "parallel": 1}, seconds=30)
    plain = work.changed.wait

    def wait(timeout=None):
        if timeout and not waits and started:
            waits.append(1)
            raise KeyboardInterrupt
        return plain(timeout)
    monkeypatch.setattr(work.changed, "wait", wait)
    with pytest.raises(KeyboardInterrupt):
        work.run()
    time.sleep(0.8)
    assert len(started) == 1 and len(saved) == 1  # the running call was kept, and no repeat followed


def test_nothing_new_is_asked_after_a_setup_error(shop, monkeypatch):
    started = []
    answer = slow_suspect(started)

    def call(target, payload, root):
        if "direct" in payload["id"]:
            started.append(payload["id"])
            raise InputError("broken setup")
        return answer(target, payload, root)
    monkeypatch.setattr(hunt.harness, "call", call)
    work, _ = job(shop, {"command": ["x"], "parallel": 2}, seconds=30)
    with pytest.raises(InputError, match="broken setup"):
        work.run()
    time.sleep(0.8)
    assert len(started) == 2


def test_a_hunt_that_ends_during_repeats_says_so(shop, monkeypatch):
    monkeypatch.setattr(hunt.harness, "call", slow_suspect([], 0.3))
    monkeypatch.setattr(hunt, "GRACE", 0)
    work, _ = job(shop, {"command": ["x"], "parallel": 3}, seconds=0.45)
    assert work.run() == 0 and work.late


def test_an_agent_that_leaves_a_helper_behind_does_not_block(shop):
    (shop.path / "helper.py").write_text(
        "import subprocess, sys\nprint('{}')\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(12)'])\n")
    started = time.monotonic()
    with pytest.raises(hunt.harness.CallError):
        hunt.harness.call({"command": [sys.executable, "helper.py"], "timeout_s": 1}, {}, shop.path)
    assert time.monotonic() - started < 8


def test_no_agent_process_is_left_behind(shop):
    (shop.path / "beat.py").write_text("import time\nwhile True:\n    open('beat', 'a').write('x')\n    time.sleep(0.1)\n")
    work, _ = job(shop, {"command": [sys.executable, "beat.py"], "parallel": 1}, seconds=1.5)
    work.run()
    size = (shop.path / "beat").stat().st_size
    time.sleep(0.7)
    assert size and (shop.path / "beat").stat().st_size == size


def test_repeats_go_first_and_slow_agents_get_fewer_questions(shop):
    work, saved = job(shop, {"command": [sys.executable, "agent.py", "always"], "parallel": 1}, seconds=60)
    assert work.run() == 0
    assert [(r["wording"], r["attempt"]) for r in saved] == [
        ("assuming", 1), ("assuming", 2), ("assuming", 3), ("direct", 1), ("everyday", 1)]


def test_a_full_disk_stops_the_hunt(shop):
    work, _ = job(shop, {"command": [sys.executable, "agent.py", "good"]}, seconds=30)

    def full(row):
        raise OSError("disk full")
    work.save = full
    with pytest.raises(OSError, match="disk full"):
        work.run()


def launchers():
    yield ["sh", str(ROOT / "scripts/groundwork")]
    if os.name == "nt":
        yield ["powershell", "-NoProfile", "-Command", "&", str(ROOT / "scripts/groundwork.cmd").join("''")]


@pytest.mark.parametrize("launcher", list(launchers()), ids=lambda l: l[0])
def test_the_command_through_the_launchers(shop, launcher):
    shop("planted", None, "--check")
    result = subprocess.run([*launcher, "hunt", "drafts.jsonl", "--docs", "docs", "--agent", "agent.json"], cwd=shop.path,
                            capture_output=True, text=True, encoding="utf-8", timeout=90)
    assert "Is this a mistake?" in result.stdout, result.stderr
    assert result.returncode == 1
