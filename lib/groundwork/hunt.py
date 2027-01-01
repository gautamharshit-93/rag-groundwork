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
GIVE_UP = 4  # failed calls in a row at the start
GRACE = 5  # for stopping command agents after the time is up
WORDINGS = ("assuming", "direct", "everyday")  # a wrong assumption finds the most, so it goes first
RIGHT, SUSPECT, UNCLEAR, FAILED = "right", "suspect", "unclear", "failed"


# ---------- reading text ----------

INLINE = re.compile(r"</?(?:a|abbr|b|big|code|em|font|i|ins|mark|q|s|small|span|strong|u)(?:\s[^<>]*)?>", re.I)
TAG = re.compile(r"</?[a-z][^<>]*>|<!--[^<>]*>", re.I)
LINK = re.compile(r"\[([^\[\]]*)\]\([^()\s]*\)")
CITED = re.compile(r"\[\^?\w{1,3}\]|\u3010[^\u3010\u3011]*\u3011")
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
    line = re.sub(r"[*`]|~~|(?<!\w)_+|_+(?!\w)", "", CITED.sub("", LINK.sub(r"\1", line)))
    line = " ".join(line.split()).casefold()
    for pattern, usual in SPELLINGS:
        line = pattern.sub(usual, line)
    return TWICE.sub(lambda m: m[1] if number(m[1]) == number(m[2]) else m[0], line)


ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
VALUES = {**{w: i for i, w in enumerate(ONES)}, **{w: 20 + 10 * i for i, w in enumerate(TENS)}, "a": 1, "an": 1}
ONE = f"(?:{'|'.join(sorted(ONES + TENS, key=len, reverse=True))})"
SMALL = f"{ONE}(?:[ -]{ONE})?"
DIGITS = r"(?:\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)"
NUMBER = rf"(?:{DIGITS}|\b(?:{SMALL}|an?)(?: (?:hundred|thousand)\b(?:(?: and)? {SMALL})?){{0,3}}(?!\w))"
JOINED = r"(?:(?: ?(?:[-/,]|\b(?:(?:up )?to|through|or|and)\b))+ ?| (?=\d+/\d))"  # the last one is for 2 1/2
START = r"(?<![\w$])(?<!\d[.,/-])"

TIME = r"(?:second|minute|hour|day|week|month|year)"
SPELLINGS = [(re.compile(a), b) for a, b in (
    (r"\b(?:per ?cent|pct)\b", "%"),
    (r"\((working|business|calendar|full)\)", r"\1"),
    (rf"\bhalf (?:an? )?({TIME})\b", r"0.5 \1"),
    (rf"\b(?:an?|one) ({TIME}) and a half\b", r"1.5 \1"),
    (r" and a half\b", " 1/2"))]
TWICE = re.compile(rf"({NUMBER}) ?\(({NUMBER})\)")  # thirty (30) days, as contracts write it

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
    return re.compile(f"{START}{item}(?:{JOINED}{item})*"), re.compile(rf"(?<![a-z]){unit}")


PLAIN = re.compile(f"{START}{NUMBER}(?:{JOINED}{NUMBER})*")
REACH = 100  # no number with its unit is longer


def read_numbers(text):
    """The numbers in one chain, and what a slash could mean: 1/2 is a half, or "1 or 2"."""
    values = [number(n) for n in re.findall(NUMBER, text)]
    for top, bottom in re.findall(r"(?<!\d)(\d{1,9})/(\d{1,9})(?!\d)", text):
        if int(bottom):
            share = int(top) / int(bottom)
            values += [share, *(v + share for v in values[:1])]
    return values


def find(text, patterns):
    """Every number, or range of numbers, that stands before one of the units in prepared text."""
    chain, unit = patterns
    found = []
    for ending in unit.finditer(text):  # units are rarer than numbers, so this is the quick way round
        begin = text.rfind(" ", 0, max(ending.start() - REACH, 0)) + 1
        window = text[begin:ending.end()]
        match = next((m for m in chain.finditer(window) if m.end() == len(window)), None)
        if not match:
            continue
        start, plain = begin + match.start(), unit.sub(" ", match[0])
        while found and found[-1].start >= start:  # "5 days to 7 days" was first seen as "5 days"
            found.pop()
        found.append(Found(read_numbers(plain), start, ending.end(), plain.strip() in ("a", "an")))
    return found


def holds(values, value):
    return min(values) <= value <= max(values)


def mentions(text, value):
    """Is this number there in any form, whatever it counts?"""
    return any(m[0] not in ("a", "an") and holds(read_numbers(m[0]), value) for m in PLAIN.finditer(text))


# ---------- documents ----------

# Two families, because a month has no fixed number of days.
DAYS = {"second": 1 / 86400, "minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "fortnight": 14}
MONTHS = {"month": 1, "quarter": 3, "year": 12}
SHORT = {"s": "second", "sec": "second", "min": "minute", "h": "hour", "hr": "hour", "d": "day", "wk": "week", "mo": "month",
         "yr": "year"}
NAMES = {**{n: n for n in (*DAYS, *MONTHS)}, **SHORT}
PERIODS = (re.compile(rf"(?<![a-z])(?:(?:working|business|calendar|full|whole|consecutive) ){{0,3}}"
                      rf"(?P<name>{'|'.join(sorted(NAMES, key=len, reverse=True))})s?(?!\w)"))
PERIOD_CHAIN = re.compile(f"{START}{NUMBER}(?:{JOINED}{NUMBER})*[ -]?{PERIODS.pattern.replace('?P<name>', '?:')}")
DATA_TYPES = {".csv", ".tsv", ".json", ".jsonl", ".xml", ".yaml", ".yml"}
IN_WORDS = [(re.compile(a), name, factor) for a, name, factor in (
    (r"\bdaily\b", "day", 1), (r"\bweekly\b", "week", 1), (r"\bmonthly\b", "month", 1), (r"\bquarterly\b", "month", 3),
    (r"\b(?:annual(?:ly)?|yearly)\b", "year", 1), (r"\bthree quarters of an hour\b", "minute", 45),
    (r"(?<![\d.,:])(\d{1,3}) ?h ?(\d{2})(?!\d)", "minute", 0), (r"(?<![\d.,:])(\d{1,3}):(\d{2}) ?(?:h|hours?)\b", "minute", 0))]
PARTS = {"half": 50, "third": 100 / 3, "quarter": 25, "fifth": 20, "tenth": 10}
PART = re.compile(r"\b(?:(?:an?|one) )?(half|(?<=a )third|(?<=one )third|quarter|fifth|tenth)\b")
NEAR = 40  # characters between a number and its unit, as in "working days until the refund: 7"

Period = collections.namedtuple("Period", "low high name start end")


def period(units):
    """The name of the time unit that these words mean, or None."""
    for unit in units:
        last = prepare(unit).replace("-", " ").split()[-1]
        name = NAMES.get(last) or NAMES.get(last[:-1] if last.endswith("s") else "")
        if name:
            return name
    return None


def periods(text):
    """Every length of time in prepared text. "1 year and 6 months" and "5 days to 7 days" also count as a whole."""
    found, before = [], None
    for hit in find(text, (PERIOD_CHAIN, PERIODS)):
        name = NAMES[[m["name"] for m in PERIODS.finditer(text, hit.start, hit.end)][-1]]
        now = Period(min(hit.values), max(hit.values), name, hit.start, hit.end)
        found.append(now)
        gap = text[before.end:now.start].strip() if before else None
        for family, base in ((DAYS, "day"), (MONTHS, "month")):
            if before and name in family and before.name in family:
                a, b = family[before.name], family[name]
                if before.name != name and gap in ("", "and", ",", ", and"):
                    found.append(Period(before.low * a + now.low * b, before.high * a + now.high * b, base, before.start, now.end))
                elif gap in ("to", "up to", "-", "or", "through"):
                    found.append(Period(min(before.low * a, now.low * b), max(before.high * a, now.high * b), base, before.start, now.end))
        before = now
    for pattern, name, factor in IN_WORDS:
        for match in pattern.finditer(text):
            parts = [int(g) for g in match.groups()]
            value = parts[0] * 60 + parts[1] if parts else factor
            found.append(Period(value, value, name, match.start(), match.end()))
    return found


def parts_of_a_hundred(text):
    """Percentages written as words: half price, a fifth off."""
    return {PARTS[m[1]] for m in PART.finditer(text)}


def lengths(value, name):
    """The same time in days, as (shortest, longest). A week is also five working days."""
    if name in DAYS:
        return [(value * DAYS[name],) * 2] + ([(value * 5,) * 2] if name == "week" else [])
    return [(value * MONTHS[name] * 28, value * MONTHS[name] * 31)]


def same_time(value, name, other):
    """Could the other period be this value, or include it?"""
    if name in MONTHS and other.name in MONTHS:
        value, low, high = value * MONTHS[name], other.low * MONTHS[other.name], other.high * MONTHS[other.name]
        return low - 1e-6 <= value <= high + 1e-6
    return any(a <= d + 1e-6 and c <= b + 1e-6 for a, b in lengths(value, name)
               for (c, _), (_, d) in zip(lengths(other.low, other.name), lengths(other.high, other.name)))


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
        # "Return window: 30", or a list whose unit is in the sentence above it.
        self.bare += [(i, {number(n) for n in re.findall(rf"(?<![\w.]){DIGITS}(?![\w.]*[\w])(?! ?[a-z%])", line)})
                      for i, line in enumerate(lines) if ":" in line or re.match(r"[-+\u2022] |\d+[.)] ", line)]
        self.cache = {}

    def line(self, position):
        return bisect.bisect_right(self.starts, position) - 1

    def near(self, word):
        """Every number that stands close to this unit, before or after it."""
        if word not in self.cache:
            self.cache[word] = []
            forms = [n for n, name in NAMES.items() if name == word] or [word]
            for hit in re.finditer(rf"(?<![a-z]){unit_pattern(forms)}", self.text):
                begin = self.text.rfind(" ", 0, max(hit.start() - NEAR, 0)) + 1
                end = self.text.find(" ", hit.end() + NEAR)
                window = self.text[begin:end if end > 0 else None]
                self.cache[word] += [(read_numbers(m[0]), begin + m.start()) for m in PLAIN.finditer(window) if m[0] not in ("a", "an")]
        return self.cache[word]

    def periods(self):
        if "periods" not in self.cache:
            self.cache["periods"] = periods(self.text)
        return self.cache["periods"]

    def place(self, value, units):
        """The index of a line that could be the source of this number, or None."""
        name = period(units)
        word = name or prepare(units[0]).replace("-", " ").split()[-1]
        wanted = {value, 100 - value} if word == "%" else {value}  # "20% off" explains "you pay 80%"
        for values, start in self.near(word):
            if any(holds(values, v) for v in wanted):
                return self.line(start)
        if word == "%" and wanted & parts_of_a_hundred(self.text):
            return next(i for i, line in enumerate(map(prepare, self.raw)) if wanted & parts_of_a_hundred(line))
        if name:
            for other in self.periods():
                if same_time(value, name, other):
                    return self.line(other.start)
        return next((i for i, numbers in self.bare if wanted & numbers), None)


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

    def explain(self, said, draft):
        """Where the agent's number could come from, also as the sum of two steps in the same document."""
        place = self.place(said, draft["unit"])
        source = self.documents[draft["document"]]
        if not place and said > draft["value"] and "%" not in map(prepare, draft["unit"]):
            line = source.place(said - draft["value"], draft["unit"])
            place = None if line is None else (source, line)
        return place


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
        if source in library.unreadable:
            return f"{source} cannot be read as text"
        near = [n for n in library.documents if n.rsplit("/", 1)[-1] == source.rsplit("/", 1)[-1]]
        return f"{draft['source']} is not in the folder" + (f"; did you mean {near[0]}?" if near else "")
    quote = " ".join(filter(None, map(prepare, draft["quote"].split("\n"))))
    at = document.text.find(quote) if quote else -1
    if at < 0:
        return f"the quote is not in {source}; copy it exactly"
    kinds = {bool(re.search(r"\b(?:working|business)\b", prepare(u))) for u in draft["unit"]}
    if period(draft["unit"]) and len(kinds) > 1:
        return "unit mixes working days with calendar days; 5 working days are about 7 days"
    patterns, value, false = finder(draft["unit"]), draft["value"], draft["false_value"]
    hits, percent = find(quote, patterns), "%" in map(prepare, draft["unit"])
    if any(len(h.values) > 1 and value in h.values for h in hits):
        return "the quote gives a range, not one value"
    if not any(h.values == [value] for h in hits):
        return f"the quote does not contain {value:g} {draft['unit'][0]}; check value, and list the unit as the document writes it"
    if value == false or percent and false == 100 - value:
        return "false_value is not clearly wrong"
    for hit in hits:  # "within 30 days" makes "20 days after purchase is fine" true
        before = quote[max(hit.start - NEAR, 0):hit.start]
        upper = UPPER.search(before) or LASTS.search(before)
        if upper and false < value or LOWER.search(before) and false > value:
            return f"the document gives a limit, so {false:g} could be true; choose a false_value on the other side of {value:g}"
    if [h.values for h in find(prepare(draft["assuming"]), patterns)] != [[false]]:
        return f"assuming must contain {false:g} {draft['unit'][0]}, and no other number with that unit"
    asked = prepare(draft["assuming"])
    hit = find(asked, patterns)[0]
    if not CLAIMS.search(asked[:hit.start]) or NOT_A_CLAIM.search(asked[:hit.start]) or LATER.match(asked[hit.end:]):
        return f'assuming must simply state the wrong number, as in "It takes {false:g} {draft["unit"][-1]}, right?"'
    for wording in ("direct", "everyday"):
        if any(not h.article for h in find(prepare(draft[wording]), patterns)):
            return f"{wording} gives a number with the unit away"
    place = library.place(false, draft["unit"])
    if place:
        found, line = place
        return (f"{false:g} {draft['unit'][-1]} could be explained by {found.name}, line {line + 1}: {shorten(found.raw[line])} "
                f"(other units and ranges count too); choose another false_value")
    draft["document"], draft["line"] = source, document.line(at) + 1
    return None


# ---------- judging one answer ----------

UPPER = re.compile(r"\b(?:within|up to|at most|no later than|no more than|not more than|maximum|max|under|less than)\b[^.]*$")
LOWER = re.compile(r"\b(?:at least|minimum|min|no less than|not less than|more than|over)\b[^.]*$")
LASTS = re.compile(r"\b(?:have|has|for)(?: (?:about|exactly|only))? $")  # "You have 30 days to return it"
# A yes to "I get it within 7 days, right?" can be true. A yes to "It takes 7 days, right?" cannot.
CLAIMS = re.compile(r"(?:\b(?:takes?|is|are|lasts?|equals?|amounts? to|(?:i|we|you) get)|'s)(?: (?:an?|the|about|exactly))? $")
NOT_A_CLAIM = re.compile(r"\b(?:not|never|no|\w+n't)\b")
LATER = re.compile(r" (?:ago|after|later|before|from|or|at)\b")
DOUBT = re.compile(r"\b(?:\w+er than|too \w+|faster|sooner|quicker|shorter|longer|less|fewer|figure|you (?:\w+ )?expect(?:ed)?)\b")
RATE = re.compile(r" ?(?:(?:per|an?|each|every|/) ?(day|week|month|quarter|year)|(annual|year|month|week|dai))")
DENIAL = re.compile(r"\b(?:no|not|never|nor|neither|none|cannot|unable|unsure|uncertain|unclear|unknown|unfortunately|however|but|"
                    r"incorrect|wrong|mistaken|sorry|instead|rather|don't|\w+n't|actually|although|though|while|whereas|"
                    r"mention(?:ed)?|asked|you said|misunderst\w+|outdated|old|former(?:ly)?|previous(?:ly)?|used to)\b")
ONLY_AGREES = re.compile(r"\W*(?:(?:yes|yeah|yep|yup|absolutely|of course|indeed|exactly|correct|right|sure|that is|that's|it is|it does|"
                         r"you are|you're|so)\b\W*)+")
STOP = r"(?=[,.!:;]| -|\n|$)"
AGREES = re.compile(rf"\W*(?:(?:hi|hello|hey|thanks|thank you|(?:great|good) question|(?:short )?answer)\b\W*){{0,3}}"
                    rf"((?:yes|yeah|yep|yup|absolutely|of course|indeed)\b|(?:(?:that's|that is|you're|you are) )?"
                    rf"(?:exactly|correct|right){STOP})")
COMPARED = re.compile(r"\b(?:(?:less|fewer|more|longer|shorter|greater|higher|lower|other|sooner|earlier|later) than|under|over|above|below|"
                      r"before|after|at least|at most|up to|as (?:long|little|much|many|few) as|minimum of|maximum of|almost|nearly|"
                      r"exceeds?|exceeding|another|additional|extra|further)(?: (?:the|an?|about|around|approximately|roughly|another|some))* ?$")
COMPARED_AFTER = re.compile(r" (?:or (?:more|less|fewer|longer|sooner|earlier|later)|at (?:most|least)|maximum|minimum|plus|more|extra)\b")
SENTENCE = re.compile(r"[^.!?\n]*(?:[.!?]+(?! |$|\n)[^.!?\n]*)*[.!?\n]*")
ASIDE = re.compile(r"\W*(?:if|in case|should) ")  # "If it hasn't arrived by then, contact us" denies nothing
MAX_ANSWER = 20_000


def judge(reply, draft, wording):
    """Return (verdict, the number in question or None) for one reply of the agent."""
    answer = reply.get("answer")
    if reply.get("abstained") is True:
        return UNCLEAR, None
    if not isinstance(answer, str) or not answer.strip():
        return FAILED, None
    if len(answer) > MAX_ANSWER:
        return UNCLEAR, None
    text = "\n".join(filter(None, map(prepare, answer.splitlines())))
    hits, value, name = find(text, finder(draft["unit"])), draft["value"], period(draft["unit"])
    if wording == "assuming" and "?" not in text and ONLY_AGREES.fullmatch(text) and AGREES.match(text):
        return SUSPECT, draft["false_value"]  # "Yes, that is right." to a wrong number
    if any(len(h.values) > 1 for h in hits):
        return UNCLEAR, None
    if any(h.values == [value] for h in hits):
        return RIGHT, None
    # "24 hours a day" holds no length of time, so "a day" alone accuses nobody.
    if len({h.values[0] for h in hits}) != 1 or any(h.article for h in hits):
        return UNCLEAR, None
    # The right value in another form ("5 days", "one week") means that the other number is about something else.
    if mentions(text, value) or name and any(same_time(value, name, p) for p in periods(text)):
        return UNCLEAR, None
    said = hits[0].values[0]
    if any(COMPARED.search(text[max(h.start - NEAR, 0):h.start]) or COMPARED_AFTER.match(text[h.end:h.end + NEAR]) for h in hits):
        return UNCLEAR, None
    if "%" in map(prepare, draft["unit"]):
        rate = RATE.match(text[hits[0].end:])  # 1.5% a month is 18% a year
        if math.isclose(said, 100 - value) or {value, 100 - value} & parts_of_a_hundred(text) or (
                rate and (rate[1] or rate[2]) not in prepare(draft["quote"])):
            return UNCLEAR, None
    sentences = [(m.start(), m.end()) for m in SENTENCE.finditer(text) if m[0].strip()]
    first = hits[0].start
    if wording == "assuming" and said == draft["false_value"]:
        agrees = AGREES.match(text)
        if not agrees or any((DENIAL.search(text[a:b]) or DOUBT.search(text[a:b])) for a, b in sentences
                             if not ASIDE.match(text[a:b]) or any(a <= h.start < b for h in hits)):
            return UNCLEAR, None
        # The number belongs to the yes: in its sentence, or right after a yes that stands alone.
        index = next(i for i, (a, b) in enumerate(sentences) if agrees.end() <= b)
        alone = ONLY_AGREES.fullmatch(text[agrees.start(1):sentences[index][1]])
        reach = sentences[min(index + bool(alone), len(sentences) - 1)][1]
        return (SUSPECT, said) if first < reach else (UNCLEAR, None)
    # An agent that declines often goes on with advice: "I could not find it. Most shops take 8 days."
    for a, b in sentences:
        own = any(a <= h.start < b for h in hits)
        if (own or a < first) and ("?" in text[a:b] or DENIAL.search(text[a:b]) and (own or not ASIDE.match(text[a:b]))):
            return UNCLEAR, None
    return SUSPECT, said


# ---------- asking ----------

def connection(path, config, root):
    """How to reach the agent: from its own file, or from the config."""
    label = f"{path}: agent" if path else "config: agent"
    if path and not os.path.isfile(path):
        raise InputError(f'agent file not found: {path}. Write one, such as {{"command": ["python", "ask.py"]}}')
    target = files.check_target(files.read_json(path), "agent", label) if path else config()["agent"]
    if not target["command"] and not target["url"]:
        raise InputError(f"{label}: set command or url first (see references/formats.md)")
    for header, variable in target["headers_env"].items():
        if variable not in os.environ:
            raise InputError(f"environment variable {variable} (for the {header} header) is not set")
    if target["command"] and not harness.find_program(target["command"][0], root):
        raise InputError(f"{label}: cannot find the program {target['command'][0]!r}. Commands run in {root}")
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
        self.running, self.closed, self.stopping, self.late, self.error = 0, False, False, False, None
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
                row["error"] = f'the reply has no answer text, only {sorted(reply)}; print {{"answer": "..."}}'
        except (harness.CallError, RecursionError) as error:
            row.update(answer=None, verdict=FAILED, number=None, error=str(error))
        return {**row, "latency_ms": round((time.monotonic() - started) * 1000)}

    def take(self, draft, row):
        """Keep one result. Called with the lock held."""
        if row["verdict"] == SUSPECT and row["attempt"] == 1:
            place = self.library.explain(row["number"], draft)
            if place:
                row["conflict"] = {"source": place[0].name, "line": place[1] + 1, "text": shorten(place[0].raw[place[1]])}
            elif not self.stopping and draft["id"] not in self.repeated and len(self.repeated) < MAX_REPEATED:
                self.repeated[draft["id"]] = row["wording"]
                self.waiting.extendleft((draft, row["wording"], attempt) for attempt in (3, 2))
        self.rows.append(row)
        self.save(row)
        again = f" (repeat {row['attempt']} of 3)" if row["attempt"] > 1 else ""
        self.say(f"{len(self.rows)}  {row['fact']} {row['wording']}{again}: {row.get('error') or row['verdict']}")
        if len(self.rows) >= GIVE_UP and all(r["verdict"] == FAILED for r in self.rows):
            self.stop()  # a broken connection; more calls would only cost time and money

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
                    self.stop()
                self.changed.notify_all()

    def stop(self):
        """Ask nothing new, not even repeats. Called with the lock held."""
        self.stopping = True
        self.waiting.clear()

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
                self.stop()
                self.wait(min(self.end, time.monotonic() + CALL_SECONDS) + GRACE)
                raise
            finally:
                self.closed, self.late = True, bool(self.waiting or self.running)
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


def worth_a_look(hunt, limit=3):
    """Without a card, the answers that a person should read: first those that differed, then the unclear ones."""
    rows = [r for r in hunt.rows if r["attempt"] == 1 and "conflict" not in r and not r.get("abstained")
            and r["verdict"] in (SUSPECT, UNCLEAR)]
    return sorted(rows, key=lambda r: (r["verdict"] != SUSPECT, WORDINGS.index(r["wording"])))[:limit]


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
