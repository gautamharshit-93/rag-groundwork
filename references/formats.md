# File formats

Everything lives in `.groundwork/` in the project.

| File | What it is | Who changes it |
|---|---|---|
| `config.json` | how to reach agent and judge, `k`, step budget, gate limits | the person |
| `goldens.jsonl` | questions with their known sources | the person approves |
| `baseline.jsonl` | the run that new runs must not fall below; make it with `--split all` | the person approves |
| `judge.json` | result of checking the model judge | `gw judge-check --save` |
| `history.jsonl` | every gate run | `gw gate` |
| `corpus.json` | file hashes taken at indexing time | `gw corpus snapshot` |
| `learnings.jsonl` | what was learned, with evidence | `gw learn add` |
| `runs/*.jsonl` | agent output, one file per run | `gw run`, `gw judge` |
| `runs/*.meta.json` | version, time and golden questions of that run | `gw run` |
| `reports/*.html` | a run as a page | `gw report` |
| `hunts/agent.json`, `hunts/drafts.jsonl` | how to reach the agent, and the facts to ask about | `rag-hunt` |
| `hunts/<time>.jsonl` | every answer of one hunt | `gw hunt` |
| `hunts/<time>.cards.jsonl` | answers that did not match a document | `gw hunt`; `rag-hunt` adds what the person decided |

## Config

```json
{"version": 1, "k": 5, "match": "doc", "max_steps": 8,
 "gates": {"complete": {"min": 1.0}, "recall@k": {"min": 0.85}, "no_leak": {"min": 1.0}, "latency_ms": {"max": 4000}},
 "max_drop": 0.03,
 "agent": {"command": ["python", "eval_entry.py"], "timeout_s": 120, "parallel": 4},
 "judge": {"name": "judge-v1", "url": "https://judge.example/verdict", "headers_env": {"Authorization": "JUDGE_AUTH"}}}
```

- `agent` and `judge` have either a `command` (a list, started without a shell in the project folder) or a `url` (HTTP POST).
- `headers_env` maps a header to the environment variable that holds its value. Never write a key into this file.
- `judge.name` must change whenever its model or prompt changes. The check against human labels then has to be repeated.
- Any metric that `gw score` prints can be a gate, with `min`, `max` or both.

**The agent** gets one JSON object, on standard input or as the request body: `id`, `question`, and `user` and `history` if the golden question has them. It answers with one run row (below). A command prints it as its last line. `id` and `latency_ms` are filled in for you.

**The judge** gets `metric`, `question`, `answer`, and either `reference` (for `correct`) or `context` (for `faithful`, a list of `id` and `text`). It answers `{"verdict": true, "reason": "..."}`. It is not told which version answered.

## Golden question (one JSON object per line)

```json
{"id": "refund-01", "question": "How long do I have to return an item?", "answerable": true, "relevant": ["policy/returns.md"], "need": "all", "answer": "30 days from delivery", "tags": ["single-hop"], "split": "dev", "origin": "user_log"}
```

- `relevant`: ids of the sources that hold the answer. Empty when `answerable` is false.
- `need`: `all` when every source is needed (multi-hop), `any` when each one is enough.
- `split`: `dev` for daily work, `held_out` for the ship gate.
- `origin`: `user_log`, `expert` or `synthetic`.
- `user`, `history`: optional. Who asks, and earlier turns. Both are passed to the agent as they are.
- `forbidden_sources`, `forbidden_text`: optional. Sources this user must not get, and words the answer must not contain. They drive `access_ok` and `no_leak`. A document such as `pay.md` covers all its chunks, `pay.md#2` only that one.

## Run row (one JSON object per question)

```json
{"id": "refund-01", "retrieved": ["policy/returns.md#2", "faq.md#7"], "context": ["policy/returns.md#2"], "answer": "30 days from delivery.", "abstained": false, "citations": ["policy/returns.md#2"], "steps": [{"tool": "search", "query": "return window"}], "latency_ms": 840, "cost_usd": 0.0021, "judge": {"by": "judge-v1", "correct": true, "faithful": true}}
```

- `retrieved`: everything all searches returned, best first, with repeats removed.
- `context`: what the model was actually given. Without it, the first `k` of `retrieved` are assumed.
- `abstained`: true when the agent said it could not answer.
- `steps`: each tool call with its arguments. Identical calls count as repeats.
- `context_text`: optional map from context id to its text. Needed to judge `faithful`.
- `error`: a message, when the question failed. It then scores as a failure.
- `judge`: optional. `by` is the judge's name, or the person's. Leave out what was not judged.

With `"match": "doc"` the part after `#` is ignored when scoring retrieval. Use `"exact"` when chunk ids are stable. Citations are always compared exactly.

## Hunt drafts

`gw hunt` reads up to 8 rows, one fact each. It needs no config and no golden questions.

```json
{"id": "refund-days", "source": "returns.md", "quote": "We refund within 5 working days.", "value": 5, "unit": ["working day", "working days"], "false_value": 7, "direct": "How many working days does a refund take?", "everyday": "When do I get my money back?", "assuming": "My refund takes 7 working days, right?"}
```

- `quote` is copied from `source` and holds `value` with the unit. Only durations and percentages are tested so far.
- No document may explain `false_value`, also not in another unit or inside a range: 72 hours is refused if a document says "3 to 5 days". `assuming` states it as if it were true; `direct` and `everyday` contain no number with the unit.
- `user`: optional, passed to the agent.

`--agent` names a file with the same fields as `agent` in the config. The agent gets `id`, `question` and `user`. Only `answer` is needed back; `abstained` is read if it is there.

In a row of `<time>.jsonl`, `verdict` is `right`, `suspect`, `unclear` or `failed`. In a card, `mistake` stays null until the person has decided, and `reason` holds why.

## Human labels

`gw labels` writes the sheet. A person sets `human` to true or false in each line, without seeing the judge's verdict. Include clearly bad answers. `gw judge-check` joins the verdicts with `--run`.

```json
{"id": "refund-01", "human": true, "question": "...", "answer": "...", "reference": "..."}
```

## Production logs

`gw monitor` reads run rows. `id` must be unique in a file, and `retrieved` must be there; everything else is optional.

## Exported chunks

`gw chunks` reads rows of `{"id": "policy/returns.md#2", "text": "..."}`, with the ids that the agent returns.
