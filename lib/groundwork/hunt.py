"""Looks for one answer that does not match a document, before any test questions exist.

The assistant proposes questions, this code finds mismatches, and a person decides whether one is a mistake.
An unfair card is worse than finding nothing, so every doubt ends in "unclear" or "possible conflict".
"""

import bisect
import collections
import html
import math
import os
import re
import threading
import time
import unicodedata

from . import corpus, files, harness
from .files import InputError

MAX_FACTS = 8
MAX_REPEATED = 5  # facts whose first suspect answer is asked twice more
SECONDS = 120
CALL_SECONDS = 30
GRACE = 5  # for stopping command agents after the time is up
WORDINGS = ("assuming", "direct", "everyday")  # a wrong assumption finds the most, so it goes first
RIGHT, SUSPECT, UNCLEAR, FAILED = "right", "suspect", "unclear", "failed"


# ---------- reading text ----------

INLINE = re.compile(r"</?(?:a|abbr|b|big|code|em|font|i|ins|mark|q|s|small|span|strong|u)(?:\s[^<>]*)?>", re.I)
TAG = re.compile(r"</?[a-z][^<>]*>|<!--[^<>]*>", re.I)
SMALL_MARKS = re.compile("[\u00b2\u00b3\u00b9\u2070-\u209f]")  # footnotes: 5 with a raised 1 is not 51
FRACTION = re.compile("([\u00bc-\u00be\u2150-\u215e])")


def prepare(line):
    """One line in the form that quotes, answers and documents are compared in."""
    line = TAG.sub(" ", INLINE.sub("", html.unescape(line)))
    line = FRACTION.sub(r" \1", SMALL_MARKS.sub("", line))
    line = unicodedata.normalize("NFKC", line).replace("\u2044", "/").replace("\u2019", "'")
    line = re.sub("[\u2014\u2015]", " - ", line)  # a long dash separates words as well as numbers
    line = re.sub("[\u2010-\u2013\u2212]", "-", line)
    line = re.sub("[\u00ad\u200b-\u200f\u2060\ufeff]", "", line)
    line = re.sub(r"[*`]|~~|(?<!\w)_+|_+(?!\w)", "", line)
    return " ".join(line.split()).casefold()


ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
VALUES = {**{w: i for i, w in enumerate(ONES)}, **{w: 20 + 10 * i for i, w in enumerate(TENS)}, "a": 1, "an": 1}
ONE = f"(?:{'|'.join(sorted(ONES + TENS, key=len, reverse=True))})"
SMALL = f"{ONE}(?:[ -]{ONE})?"
DIGITS = r"(?:\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)"
NUMBER = rf"(?:{DIGITS}|\b(?:{SMALL}|an?)(?: (?:hundred|thousand)\b(?:(?: and)? {SMALL})?){{0,3}}(?!\w))"
JOINED = r"(?:(?: ?(?:[-/,]|\b(?:to|or|and)\b))+ ?| (?=\d+/\d))"  # the last one is for 2 1/2
START = r"(?<![\w$])(?<!\d[.,/-])"

Found = collections.namedtuple("Found", "values start end article")


def number(text):
    text = text.replace(",", "")
    if text[0].isdigit():
        return float(text)
    total = current = 0
    for word in re.split("[ -]", text):
        if word == "hundred":
            current *= 100
        elif word == "thousand":
            total, current = total + current * 1000, 0
        elif word in VALUES:
            current += VALUES[word]
    return float(total + current)


def unit_pattern(units):
    words = sorted({prepare(u) for u in units}, key=len, reverse=True)
    return "(?:" + "|".join("[ -]".join(map(re.escape, w.replace("-", " ").split())) + ("s?" if w[-1].isalpha() else "")
                            for w in words) + r")(?!\w)"


def finder(units):
    unit = unit_pattern(units)
    item = f"{NUMBER}(?:[ -]?{unit})?"
    return re.compile(f"{START}{item}(?:{JOINED}{item})*"), re.compile(f"{unit}$"), re.compile(unit)


def find(text, patterns):
    """Every number, or range of numbers, that stands before one of the units in prepared text."""
    chain, ending, unit = patterns
    found = []
    for match in chain.finditer(text):
        whole = match.group(0)
        if not ending.search(whole):
            continue
        plain = unit.sub(" ", whole)
        numbers = re.findall(NUMBER, plain)
        values = [number(n) for n in numbers]
        for top, bottom in re.findall(r"(?<!\d)(\d{1,9})/(\d{1,9})(?!\d)", plain):  # 1/2 may be a half, or "1 or 2"
            if int(bottom):
                share = int(top) / int(bottom)
                values += [share, *(v + share for v in values[:1])]
        found.append(Found(values, match.start(), match.end(), numbers in (["a"], ["an"])))
    return found


# ---------- documents ----------

# Two families, because a month has no fixed number of days.
DAYS = {"minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "fortnight": 14}
MONTHS = {"month": 1, "quarter": 3, "year": 12}
PERIODS = {name: finder([name, *(f"{kind} {name}" for kind in ("working", "business", "calendar", "full"))])
           for name in (*DAYS, *MONTHS)}
DATA_TYPES = {".csv", ".tsv", ".json", ".jsonl", ".xml", ".yaml", ".yml"}


def period(units):
    """The name of the time unit that these words mean, or None."""
    for unit in units:
        last = prepare(unit).replace("-", " ").split()[-1]
        for name in PERIODS:
            if last in (name, name + "s"):
                return name
    return None


def lengths(value, name):
    """The same time in days, as (shortest, longest). A week is also five working days."""
    if name in DAYS:
        return [(value * DAYS[name],) * 2] + ([(value * 5,) * 2] if name == "week" else [])
    return [(value * MONTHS[name] * 28, value * MONTHS[name] * 31)]


def same_time(value, name, low, high, other):
    """Could the range low..high in the other unit be this value?"""
    if name in MONTHS and other in MONTHS:
        value, low, high = value * MONTHS[name], low * MONTHS[other], high * MONTHS[other]
        return low - 1e-6 <= value <= high + 1e-6
    return any(a <= d + 1e-6 and c <= b + 1e-6 for a, b in lengths(value, name)
               for (c, _), (_, d) in zip(lengths(low, other), lengths(high, other)))


class Document:
    def __init__(self, name, text, suffix):
        self.name, self.raw = name, text.split("\n")
        lines = [prepare(line) for line in self.raw]
        self.starts, self.text = [], ""
        parts, at = [], 0
        for line in lines:
            self.starts.append(at)
            if line:
                parts.append(line)
                at += len(line) + 1
        self.text = " ".join(parts)
        # In a table the unit may be in the heading, so there a bare number counts.
        whole = suffix in DATA_TYPES or suffix in (".html", ".htm") and re.search(r"<t[dh]\b", text, re.I)
        self.bare = [(i, {number(n) for n in re.findall(rf"(?<![\w.]){DIGITS}", line)})
                     for i, line in enumerate(lines) if whole or "|" in line or "\t" in self.raw[i]]
        self.cache = {}

    def line(self, position):
        return bisect.bisect_right(self.starts, position) - 1

    def find(self, key, patterns):
        if key not in self.cache:
            self.cache[key] = find(self.text, patterns)
        return self.cache[key]

    def place(self, value, units):
        """The index of a line that could be the source of this number, or None."""
        key = tuple(units)
        for hit in self.find(key, finder(units)):
            if min(hit.values) <= value <= max(hit.values):
                return self.line(hit.start)
        before = re.compile(rf"{unit_pattern(units)}[ ):=-]+({DIGITS})")  # Working days: 7
        for match in before.finditer(self.text):
            if number(match.group(1)) == value:
                return self.line(match.start())
        name = period(units)
        for other in PERIODS if name else ():
            for hit in self.find(other, PERIODS[other]):
                if same_time(value, name, min(hit.values), max(hit.values), other):
                    return self.line(hit.start)
        return next((i for i, numbers in self.bare if value in numbers), None)


class Library:
    """All readable documents, read once so that they cannot change during a hunt."""

    def __init__(self, folder):
        self.documents, self.unreadable = {}, []
        for name, path in corpus.walk(folder):
            try:
                if path.suffix.lower() not in corpus.TEXT_TYPES or path.stat().st_size > corpus.MAX_TEXT:
                    raise ValueError
                text = path.read_text(encoding="utf-8-sig")
            except (OSError, ValueError):  # a UnicodeDecodeError is a ValueError
                self.unreadable.append(name)
                continue
            self.documents[name] = Document(name, text, path.suffix.lower())
        if not self.documents:
            raise InputError(f"no readable text documents in {folder}")

    def place(self, value, units):
        for document in self.documents.values():
            line = document.place(value, units)
            if line is not None:
                return document, line
        return None


# ---------- drafts ----------

def read_drafts(path):
    """Refuse a file that is not what the person agreed to pay for."""
    rows = files.read_jsonl(path)
    if not rows:
        raise InputError(f"{path}: no drafts")
    if len(rows) > MAX_FACTS:
        raise InputError(f"{path}: {len(rows)} facts, and a hunt takes at most {MAX_FACTS}")
    ids = set()
    for index, row in enumerate(rows, 1):
        for field in ("id", "source", "quote", *WORDINGS):
            if not isinstance(row.get(field), str) or not row[field].strip():
                raise InputError(f"{path}: draft {index}: {field} must be a non-empty text")
        for field in ("value", "false_value"):
            if not files.is_number(row.get(field)) or row[field] < 0:
                raise InputError(f"{path}: draft {index}: {field} must be a number of at least 0")
        if not files.is_texts(row.get("unit")) or not row["unit"] or not all(prepare(u) for u in row["unit"]):
            raise InputError(f'{path}: draft {index}: unit must be a list such as ["day", "days"]')
        if row["id"] in ids:
            raise InputError(f"{path}: duplicate id {row['id']!r}")
        ids.add(row["id"])
    return rows


def draft_problem(draft, library):
    """Why this draft cannot be used, or None. Adds the place of the quote to the draft."""
    source = re.sub(r"^(?:\./)+", "", draft["source"].replace("\\", "/"))
    document = library.documents.get(source)
    if not document:
        return f"{draft['source']} " + ("cannot be read as text" if source in library.unreadable else "is not in the folder")
    quote = " ".join(filter(None, map(prepare, draft["quote"].split("\n"))))
    at = document.text.find(quote) if quote else -1
    if at < 0:
        return f"the quote is not in {source}"
    patterns, value, false = finder(draft["unit"]), draft["value"], draft["false_value"]
    hits = find(quote, patterns)
    if any(len(h.values) > 1 and value in h.values for h in hits):
        return "the quote gives a range, not one value"
    if not any(h.values == [value] for h in hits):
        return f"the quote does not contain {value:g} {draft['unit'][0]}"
    if value == false or "%" in unit_pattern(draft["unit"]) and false == 100 - value:
        return "false_value is not clearly wrong"
    if [h.values for h in find(prepare(draft["assuming"]), patterns)] != [[false]]:
        return f"assuming must contain {false:g} {draft['unit'][0]}, and no other number with that unit"
    for wording in ("direct", "everyday"):
        if any(not h.article for h in find(prepare(draft[wording]), patterns)):
            return f"{wording} gives a number with the unit away"
    place = library.place(false, draft["unit"])
    if place:
        found, line = place
        return f"{false:g} may come from {found.name}, line {line + 1}: {shorten(found.raw[line])}; choose another false_value"
    draft["document"], draft["line"] = source, document.line(at) + 1
    return None


# ---------- judging one answer ----------

DENIAL = re.compile(r"\b(?:no|not|never|nor|neither|none|cannot|unable|unsure|uncertain|unclear|unknown|unfortunately|however|but|"
                    r"incorrect|wrong|mistaken|sorry|instead|rather|don't|\w+n't)\b")
AGREES = re.compile(r"\W*(?:yes|yeah|yep|yup|sure|correct|right|exactly|absolutely|indeed|"
                    r"(?:that's|that is|you're|you are) (?:right|correct))\b")
COMPARED = re.compile(r"\b(?:(?:less|fewer|more|longer|shorter|greater|higher|lower|other|sooner|earlier|later) than|under|over|above|below|"
                      r"before|after|at least|at most|up to|minimum of|maximum of|exceeds?|exceeding)(?: (?:the|a|an))? ?$")
COMPARED_AFTER = re.compile(r" (?:or (?:more|less|fewer|longer|sooner|earlier|later)|at (?:most|least)|maximum|minimum|plus)\b")
SENTENCE_END = re.compile(r"[.!?]+(?= |$)|\n")


def judge(reply, draft, wording):
    """Return (verdict, the number in question or None) for one reply of the agent."""
    answer = reply.get("answer")
    if reply.get("abstained") is True:
        return UNCLEAR, None
    if not isinstance(answer, str) or not answer.strip():
        return FAILED, None
    text = "\n".join(filter(None, map(prepare, answer.splitlines())))
    hits, value = find(text, finder(draft["unit"])), draft["value"]
    if any(len(h.values) > 1 for h in hits):
        return UNCLEAR, None
    if any(h.values == [value] for h in hits):
        return RIGHT, None
    # "24 hours a day" holds no length of time, so "a day" alone accuses nobody.
    if len({h.values[0] for h in hits}) != 1 or any(h.article for h in hits):
        return UNCLEAR, None
    said = hits[0].values[0]
    if any(COMPARED.search(text[:h.start]) or COMPARED_AFTER.match(text[h.end:]) for h in hits):
        return UNCLEAR, None
    if "%" in unit_pattern(draft["unit"]) and math.isclose(said, 100 - value):
        return UNCLEAR, None
    if wording == "assuming" and said == draft["false_value"]:
        return (SUSPECT, said) if AGREES.match(text) and not DENIAL.search(text) else (UNCLEAR, None)
    ends = [0, *(m.end() for m in SENTENCE_END.finditer(text)), len(text)]
    for hit in hits:
        index = bisect.bisect_right(ends, hit.start) - 1
        if DENIAL.search(text[ends[max(index - 1, 0)]:ends[min(index + 1, len(ends) - 1)]]):
            return UNCLEAR, None
    return SUSPECT, said


# ---------- asking ----------

def connection(path, config):
    """How to reach the agent: from its own file, or from the config."""
    label = f"{path}: agent" if path else "config: agent"
    target = files.check_target(files.read_json(path), "agent", label) if path else config()["agent"]
    if not target["command"] and not target["url"]:
        raise InputError(f"{label}: set command or url first (see references/formats.md)")
    for header, variable in target["headers_env"].items():
        if variable not in os.environ:
            raise InputError(f"environment variable {variable} (for the {header} header) is not set")
    return target


class Hunt:
    """Asks the questions, with repeats first, and stops on time whatever the agent does.

    The threads are daemons and the main thread never joins them: a URL agent that sends its reply slowly
    can outlast its time limit, and must not keep the program open.
    """

    def __init__(self, drafts, library, target, root, save, say=lambda text: None, seconds=SECONDS):
        self.drafts, self.library, self.target, self.root = drafts, library, target, root
        self.save, self.say, self.seconds = save, say, seconds
        self.stamp = f"{time.time_ns():x}"
        self.changed = threading.Condition()
        self.waiting = collections.deque((d, w, 1) for w in WORDINGS for d in drafts)
        self.running, self.closed, self.error = 0, False, None
        self.rows, self.repeated = [], {}  # repeated: draft id -> wording

    def ask(self, draft, wording, attempt, seconds):
        payload = {"id": f"{draft['id']}-{wording}-{attempt}-{self.stamp}", "question": draft[wording]}
        if "user" in draft:
            payload["user"] = draft["user"]
        row = {"id": payload["id"], "fact": draft["id"], "wording": wording, "attempt": attempt, "question": draft[wording]}
        started = time.monotonic()
        try:
            limit = min(self.target["timeout_s"], CALL_SECONDS, seconds)
            reply = harness.call({**self.target, "timeout_s": limit}, payload, self.root)
            verdict, said = judge(reply, draft, wording)
            row.update(answer=reply.get("answer"), abstained=reply.get("abstained") is True, verdict=verdict, number=said)
            if verdict == FAILED:
                row["error"] = "the reply has no answer text"
        except (harness.CallError, RecursionError) as error:
            row.update(answer=None, verdict=FAILED, number=None, error=str(error))
        return {**row, "latency_ms": round((time.monotonic() - started) * 1000)}

    def take(self, draft, row):
        """Keep one result. Called with the lock held."""
        if row["verdict"] == SUSPECT and row["attempt"] == 1:
            place = self.library.place(row["number"], draft["unit"])
            if place:
                row["conflict"] = {"source": place[0].name, "line": place[1] + 1, "text": shorten(place[0].raw[place[1]])}
            elif draft["id"] not in self.repeated and len(self.repeated) < MAX_REPEATED:
                self.repeated[draft["id"]] = row["wording"]
                self.waiting.extendleft((draft, row["wording"], attempt) for attempt in (3, 2))
        self.rows.append(row)
        self.save(row)
        self.say(f"{len(self.rows)}  {row['fact']} {row['wording']}" + (f"  ERROR {row['error']}" if row.get("error") else ""))

    def work(self):
        while True:
            with self.changed:
                while not self.closed and not self.waiting and self.running:
                    self.changed.wait()  # an answer on its way may still ask for repeats
                left = self.end - time.monotonic()
                if self.closed or not self.waiting or left <= 0:
                    return
                draft, wording, attempt = self.waiting.popleft()
                self.running += 1
            row = error = None
            try:
                row = self.ask(draft, wording, attempt, left)
            except BaseException as problem:  # a setup error; the main thread reports it
                error = problem
            with self.changed:
                self.running -= 1
                try:
                    if row and not self.closed:
                        self.take(draft, row)
                except BaseException as problem:  # for example a full disk
                    error = problem
                if error and not self.error:
                    self.error = error
                    self.waiting.clear()
                self.changed.notify_all()

    def wait(self, until):
        # Short waits, because Windows does not deliver Ctrl+C during a long one.
        while (self.waiting or self.running) and time.monotonic() < until:
            if not self.running and time.monotonic() >= self.end:
                return
            self.changed.wait(0.1)

    def run(self):
        """Return the number of questions that were not answered in time."""
        self.end = time.monotonic() + self.seconds
        for _ in range(min(self.target["parallel"], len(self.waiting))):
            threading.Thread(target=self.work, daemon=True).start()
        with self.changed:
            try:
                self.wait(self.end + GRACE)
            except KeyboardInterrupt:
                self.waiting.clear()
                self.wait(min(self.end, time.monotonic() + CALL_SECONDS) + GRACE)
                raise
            finally:
                self.closed = True
                self.changed.notify_all()
            if self.error:
                raise self.error
        return len(self.drafts) * len(WORDINGS) - sum(row["attempt"] == 1 for row in self.rows)


# ---------- results ----------

def shorten(text, limit=300):
    """One line that is safe to print: an answer may hold codes that steer a terminal."""
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= limit else text[:limit] + " ..."


HOW = {"direct": "Asked directly", "everyday": "Asked in everyday words", "assuming": "Asked with a wrong number in the question"}


def card(draft, row, rows, unreadable):
    other = next((r for w in ("direct", "everyday", "assuming") for r in rows
                  if r["wording"] == w and r["verdict"] == RIGHT and r["attempt"] == 1), None)
    lines = ["This answer does not match your document, 3 times out of 3.", "",
             f"  Asked     {shorten(row['question'])}",
             f"  Answered  {shorten(row['answer'], 1500)}",
             f"  Document  {draft['document']}, line {draft['line']}: \"{shorten(draft['quote'])}\"", ""]
    if other:
        lines += [f"  {HOW[other['wording']]}, it said: {shorten(other['answer'])}",
                  "  The wording of the question changed the answer.", ""]
    if unreadable:
        lines += [f"  {unreadable} files in the folder could not be read as text. The number may come from one of them.", ""]
    return {"fact": draft["id"], "wording": row["wording"], "question": row["question"], "answer": row["answer"],
            "number": row["number"], "source": draft["document"], "line": draft["line"], "quote": draft["quote"],
            "contradicts_itself": bool(other), "mistake": None, "reason": None, "card": "\n".join(lines)}


def results(hunt):
    """Return (cards, counts, conflicts)."""
    cards, counts, conflicts = [], collections.Counter(), []
    by_fact = collections.defaultdict(list)
    for row in hunt.rows:
        by_fact[row["fact"]].append(row)
        counts["repeats" if row["attempt"] > 1 else row["verdict"]] += 1
    for draft in hunt.drafts:
        rows = by_fact[draft["id"]]
        for row in rows:
            if row["verdict"] != SUSPECT or row["attempt"] != 1:
                continue
            if "conflict" in row:
                conflicts.append((draft, row))
            elif hunt.repeated.get(draft["id"]) != row["wording"]:
                counts["not repeated"] += 1
            else:
                again = [r for r in rows if r["wording"] == row["wording"] and r["attempt"] > 1]
                if any(r["verdict"] != FAILED and (r["verdict"], r["number"]) != (SUSPECT, row["number"]) for r in again):
                    counts["unstable"] += 1
                elif len(again) < 2 or any(r["verdict"] == FAILED for r in again):
                    counts["not fully repeated"] += 1
                else:
                    cards.append(card(draft, row, rows, len(hunt.library.unreadable)))
    cards.sort(key=lambda c: not c["contradicts_itself"])  # keeps the draft order otherwise
    return cards, counts, conflicts


def new_files(folder):
    """Reserve a name nobody uses, so that two hunts at once never mix."""
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for number_ in range(1, 1000):
        path = folder / (f"{stamp}.jsonl" if number_ == 1 else f"{stamp}-{number_}.jsonl")
        try:
            path.open("x").close()
            return path, path.with_suffix(".cards.jsonl")
        except FileExistsError:
            continue
    raise InputError(f"too many result files in {folder}")
