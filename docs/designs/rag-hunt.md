# Design: Hunt, one real mistake in two minutes

Date: 2027-01-01
Branch: main
Repo: gautamharshit-93/rag-groundwork
Status: APPROVED
Mode: Builder

## Problem

rag-groundwork can measure a RAG agent, but only after someone has written a config and approved test questions. A developer whose agent already runs, and who believes it is fine, has no reason to do that work first. Hunt gives this person a result before asking for any of it.

**First user:** a developer with a working RAG agent and a folder of text documents, in English.
**The moment to create:** "It found a mistake I didn't know about."

The assistant picks exact facts from the documents and asks the agent for each one in three ways. If an answer differs from the document, and still does when asked twice more, a card appears:

```
This answer does not match your document, 3 times out of 3.

  Asked     My refund takes 7 working days once you have the item, right?
  Answered  Yes, refunds are paid within 7 working days.
  Document  returns.md, line 13: "We refund the original payment method within 5 working days after the item reaches our warehouse."

  Asked directly, it said 5 working days. The wording of the question changed the answer.

  Is this a mistake?
```

## Principles

1. The assistant proposes questions, code finds mismatches, and the developer decides whether a mismatch is a mistake. Hunt never says "wrong" by itself.
2. An unfair card is worse than finding nothing. When the rules below give no clear mismatch, hunt reports none. It misses some real mistakes on purpose.
3. Generated questions never count toward a score or the release check (`gate`) until a person approves them.
4. Hunt changes none of the files that decide pass or fail (`config.json`, `goldens.jsonl`, `judge.json`, `baseline.jsonl`, `history.jsonl`). The guard, the hook that stops edits to them, stays as it is.
5. Python 3.9 or newer, standard library only, on Windows, macOS and Linux, in Claude Code, Codex and Antigravity.

## What the developer sees

1. The `rag-hunt` skill finds the agent's entry point and, if needed, writes a thin wrapper that calls the real agent. It writes the connection to `.groundwork/hunts/agent.json`.
2. It looks for tools that write, send, pay or change anything, because a live agent could act on questions that sound like real customers. If there are any, hunt runs only against a test environment or with those tools off. If the skill cannot tell, as with a deployed URL, it assumes there are such tools, and needs a test environment or the developer's explicit statement that the agent cannot change anything.
3. It picks up to 8 facts, writes the drafts, and runs `hunt --check`, which asks the agent nothing.
4. It asks for a yes, stating the number of calls that `--check` printed (at most 34), what step 2 found, and that a cache or memory in the agent makes the repeats weaker evidence.
5. `hunt` runs for at most two minutes and prints the best card.
6. The skill asks "Is this a mistake?" and saves the answer, with a reason for a no. After a no it shows the next card, if there is one. That needs no new calls.
7. After a yes, it offers to keep the question as a test question.

## Command

`hunt <drafts.jsonl> --docs <folder> [--agent <file>] [--check]`

- `--agent` is a JSON file with the same fields as `agent` in the config: `command` or `url`, `headers_env`, `timeout_s`, `parallel`. Without it, hunt uses `agent` from `config.json`. No config is needed when `--agent` is given. A file is used because PowerShell removes the quotes from a JSON list on the command line. Keys stay in environment variables, as today.
- The agent receives `id`, `question` and, if the draft has one, `user`. It must return `answer`. Hunt also reads `abstained` and ignores the rest. `run` keeps its stricter rule.
- Every call has its own id, such as `refund-days-assuming-2-<start time>`, so that an agent that caches by id does not repeat an old answer.
- `--check` checks drafts, documents and the agent file, prints what would be skipped and how many calls would follow, and asks nothing.
- Exit codes: 1 a card was printed; 0 no card; 2 unusable: invalid file, more than 8 facts, no valid draft, no readable document, the agent cannot be started, or not one usable reply.

## Drafts

One fact per line, in `.groundwork/hunts/`:

```json
{"id": "refund-days", "source": "returns.md", "quote": "We refund the original payment method within 5 working days after the item reaches our warehouse.", "value": 5, "unit": ["working day", "working days", "business days"], "false_value": 7, "direct": "How many working days does a refund take after you receive the item?", "everyday": "You have my parcel. When do I get my money back?", "assuming": "My refund takes 7 working days once you have the item, right?"}
```

- Version 1 covers durations and percentages. `user` is optional, for an agent that needs to know who is asking.
- A file with more than 8 facts, a repeated id or a wrong type is refused before any call. Three questions per fact and at most 10 repeats make 34 calls the maximum, enforced by code.
- `unit` may not mix working days with calendar days: 5 working days are about 7 days.
- A draft is skipped, with the reason and the document line that caused it, unless:
  - the quote is in the source file, and holds the value with its unit, not as part of a range;
  - `assuming` holds `false_value` with the unit, and `direct` and `everyday` hold no number with the unit;
  - the documents do not contain `false_value`, by the search rule below;
  - `false_value` is really false: with a limit such as "within 30 days", a smaller number would be true;
  - `assuming` simply claims the number, as in "It takes 7 working days, right?". A yes to "I get it within 7 days, right?" can be true.
- The skill chooses facts that hold without a condition, or names the condition in the question. In the shop example, "30 days to return an item" is a poor choice, because sale items have 14 days.

## Reading text

Answers, quotes and documents are prepared in the same way: Unicode compatibility forms are resolved, every kind of dash becomes a hyphen, curly apostrophes become straight, tags such as `<b>` and Markdown emphasis are removed, case is ignored, and spaces and line breaks count as one space. Documents remember where each line starts, so a quote that runs over two lines still gets a line number.

**A number with its unit**

- Digits with optional thousands commas and a decimal point, or English words up to thousands: "5", "five", "a hundred", "one hundred and twenty". Numbers are compared by value. "Thirty (30) days", links and citation marks such as [1] are read through, and "%", "percent" and "per cent" are one unit.
- The unit follows directly, after an optional space or hyphen: "5 working days", "5-working-day", "5%".
- A number never matches inside a longer number, word or code ("15", "v1.5").
- Numbers joined by a hyphen, slash, comma, "to", "or" or "and" before a unit are a **range**: "3-5", "3, 5 or 7", "5 days to 7 days", "1/2".

**Searching the documents for a number**

This search decides whether the agent's number might have a source, so it is generous. The number counts as present if any readable document has:

- the number, or a range that includes it, within about 40 characters before or after the unit's main word ("day" for "working days"); for a percentage also 100 minus the number;
- the same length of time in another unit: "a week" for 7 days, "24 hours" for 1 day, "1 year and 6 months" for 18 months, "half an hour", "48h", "quarterly"; for percentages also "half" or "a fifth";
- the difference between the agent's number and the fact, in the same document, because the agent may have added two steps;
- the bare number after a colon or at the end of a list item;
- the bare number in a table row, or in a `.csv`, `.tsv`, `.json`, `.jsonl`, `.xml`, `.yaml` or `.yml` file, where the unit may be in a heading.

Documents are read once, before the first call, with the existing `corpus.walk` and `corpus.TEXT_TYPES`. Folders starting with a dot are skipped, so hunt never finds its own drafts. Files that are not text, not UTF-8 or over 5 MB count as unreadable. Their number is printed on the card, because the agent's number could be in one of them.

## Judging one answer

The first row that fits decides.

| The answer | Result |
|---|---|
| The call failed, or `answer` is missing, empty or not text, without `abstained: true` | Failed |
| `abstained: true` | Unclear |
| Only agrees, without a number ("Yes, that is right."), in reply to `assuming` | Suspect |
| Contains a range with the unit | Unclear |
| Contains the expected value with the unit | Right, even if other numbers appear too |
| Contains no number with the unit, or several different ones | Unclear |
| Contains the expected value in any other form, such as "5 days" or "one week" for 5 working days: then the other number is about something else | Unclear |
| Is longer than 20,000 characters | Unclear |
| The number follows a comparison or addition ("less than", "up to about", "at least", "another" and similar), or is 100 minus an expected percentage | Unclear |
| It is `false_value`, in reply to `assuming` | Suspect only if the answer begins with a clear agreement ("yes", "of course", "that's right." and similar, also after a greeting) and holds no denial or doubt word outside sentences that start with "if"; otherwise Unclear |
| The sentence with the number, or anything before it, holds a question or a denial or doubt word ("no", "not", "can't", "unable", "unsure", "however" and similar) | Unclear |
| Anything else | Suspect |

For `direct` and `everyday`, denial words and questions count in the sentence with the number and in everything before it, because an agent that declines often goes on with general advice. What comes after the number does not count: long answers often end with "if you haven't received it…". For `assuming`, the number must stand in the sentence with the yes, or right after a yes that stands alone.

## From suspect to card

- **The documents contain the agent's number:** a possible conflict, never a card. It is listed once per fact below the counts, with the question, the answer and both lines: the documents may disagree, or the agent may have used the wrong passage. It is not repeated and does not use up the fact's repeat.
- **They do not:** the same question is asked twice more, ahead of new questions. This is done for the first suspect of each fact, for at most 5 facts.
  - All three Suspect with the same number: a **card**.
  - A different result: unstable.
  - A repeat failed or was not asked in time: "suspect, not fully repeated". Suspects beyond the limit: "suspect, not repeated".
- Cards are ordered at the end: first those where another wording of the same fact was answered right, then in draft order. Only the first kind has the line about wording. One card is printed, and if there are more, their number.
- The counts use the real number of answers, for example "21 questions answered, 3 failed". Without a card, up to three answers that differed or were unclear are shown as "not confirmed, but worth a look", and the ending says how many differed. Only if none did, it says "No mismatch found. This does not show that the agent is right."

## The two-minute stop

- The clock starts at the first call and stops at 120 seconds. One call may take `timeout_s` from the agent file, 30 seconds or the time left, whichever is shortest. 4 calls run at a time unless `parallel` says otherwise.
- Hunt uses its own small queue on daemon threads. The existing `harness.in_parallel` has a fixed list of work, and its threads keep the program open until every call ends. Also, `harness.call` limits a URL call only between two pieces of the reply: in a test, a slow reply took 7 seconds with a limit of 2.
- At 120 seconds hunt waits up to 5 more for command agents to be stopped, then closes the results, ignores late replies, and prints what it has with "Stopped after 2 minutes; N questions not asked".
- If the first four calls all fail, hunt stops and says so, because the connection is broken.
- On Ctrl+C no new question and no repeat starts, running calls finish within their limit, and the answers so far stay in the file.
- A setup error, such as a program that cannot start or a missing environment variable, stops everything with exit code 2.

## Files written

In `.groundwork/hunts/`, which `score`, `gate`, `compare` and `status` never read:

| File | Content |
|---|---|
| `agent.json` | How to reach the agent, without keys |
| `<time>.jsonl` | Every answer, added as it arrives, so paid answers survive a crash |
| `<time>.cards.jsonl` | The cards in order; the skill adds `mistake` and `reason` |

Result files are created only if the name is free, with a number added otherwise, so two hunts at once never mix. Every hunt starts fresh; there is no resume. The folder can hold private text, so the skill suggests adding it to `.gitignore`, as the README does for runs. Nothing in it is sent anywhere.

Creating this folder before `config.json` exists is safe: `status` still says `gw init`, and `init` still creates the config.

## Keeping a mistake as a test question

This needs more than hunt does, so it is a separate offer:

1. Run `gw init` if there is no config.
2. The developer copies the connection from `agent.json` to `agent` in `config.json`.
3. The skill writes the question to `.groundwork/draft.jsonl` with the document's text as `answer`, the source id that the agent's own index uses as `relevant`, `origin: synthetic` and `split: dev`, and runs `gw goldens --accept`.
4. To measure it with `gw run`, the wrapper must also return `retrieved`, the ids of the sources the agent found. Until then the skill says that the question is saved but cannot be measured.

## Build steps

1. **Connection check.** `lib/groundwork/files.py`: move the checks of one `agent` or `judge` block out of `load_config` into a function that hunt can use too. No change in behaviour; existing tests must pass untouched.
2. **Reading and judging.** New `lib/groundwork/hunt.py`: preparing text, finding numbers, searching documents, checking drafts, and judging an answer, all without calling anything. Tests in `tests/test_hunt.py`.
3. **Asking.** Same file: queue, two-minute stop, repeats, cards, result files. `lib/groundwork/cli.py`: the `hunt` command.
4. **Skill.** `skills/rag-hunt/SKILL.md` and `skills/rag-hunt/agents/openai.yaml`. In `skills/rag/SKILL.md`, a row "An agent runs, nobody has measured it, and they want to see whether it makes mistakes" → `rag-hunt`.
5. **Trials** on three RAG projects the author did not write (see below).
6. **Release 1.1.0**, only if the trials pass: `plugin.json`, `CHANGELOG.md`, `README.md` (start with hunt; add `hunts/` to the privacy note), `references/formats.md`, `docs/features.md`, `docs/documentation.md` (19 commands, 13 skills, diagram) and its PDF, then `python tools/build.py`.

## Tests

**Reading and judging**, each as one row in a table of cases:
- No mismatch: "I can't confirm the 7 working days you mention"; "No, it does not take 7 working days"; "5–7 working days"; "5 working days to 7 working days"; "3, 5 or 7 working days"; "in less than 6 working days" for 5; "You pay 80%" for a 20% discount; "I'm not sure. Usually 8 working days"; "about one week"; "½ day" for 2.
- Right: "\*\*5\*\* working days"; "5-working-day"; "one hundred and twenty days" for 120; "1,000 days"; "5 working days. Repairs take 10 working days".
- Suspect: "Yes, refunds are paid within 7 working days"; "Refunds take 8 working days. If you haven't received it, contact us"; "15 working days" for 5.
- Very long hostile text is read in under a second.

**Documents:** the agent's number in a range ("3 to 5 working days"), as "a week", in a Markdown table, in a CSV file, and split over two lines: always a possible conflict. Not UTF-8, PDF and over 5 MB: counted as unreadable. A quote over two lines gets the right line number.

**Drafts:** quote not in the file, value missing or in a range, `false_value` in the documents, 9 facts, repeated id, wrong types. `--check` calls nothing.

**Whole command**, with small test agents:
- planted wrong number: a card and exit code 1; the same agent without it: no card and 0;
- always "I do not know", with and without `abstained`: no card;
- wrong once, then right: unstable; repeats that fail: "not fully repeated";
- no config present; headers from the environment; a missing variable; a program that cannot start;
- a reply that arrives one byte at a time, and a command that never ends: hunt still stops on time (the limit is a parameter of the function, so the test takes seconds), no process is left behind, and no late answer is written;
- two hunts at once write separate files; an agent that answers with text that is not JSON, a number or an empty text counts as failed;
- the connection works through `groundwork.cmd` from PowerShell and through `groundwork` from sh;
- protected files are unchanged afterwards, and `status` and `init` work after a hunt without a config.

## When it is good enough to release

- **SUCCESS by 2027-01-31:** hunt has run on three outside RAG projects, and a person confirmed at least one mistake from the card alone, with no unfair card.
- An **unfair card** is one answered "no" because the agent's answer was correct or about something else. Then: fix the rule, add the answer as a test, and replace that project with a new one. Nothing is released until three projects in a row have no unfair card.
- No unfair card, but no confirmed mistake either: do not release. Change the kinds of questions before adding features.
- In each trial, record the time to connect, to write drafts and to the first card, the share of Unclear answers, and the number of unreadable files. This also shows whether connecting or finding a mistake is the harder part, which is still unknown.
- Mistakes found in other people's projects go to their owners before anything is published.

## Not included

- Money, dates and codes; languages other than English.
- Questions the documents cannot answer. Today an agent that says "I do not know" without the `abstained` flag counts as having answered (`scoring.answered` looks only at the flag and at empty answers), so it would be accused unfairly.
- Numbers that an agent works out from several documents, such as a yearly rate from a monthly one. A card can then be unfair; the person decides.
- Shortening a failing question, resuming a hunt, and reading PDF or Office files.
- Changing how `gw run` limits slow URL replies. The weakness is the same there, but it does not affect hunt.

Rejected: a skill without a command, because the assistant would then decide what counts as a mistake; and hunting only by hand on public projects, whose trial is kept as step 5.
