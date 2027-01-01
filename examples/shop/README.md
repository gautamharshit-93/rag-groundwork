# Example: a shop assistant

A complete RAG agent in one file. It searches eight documents, declines when they hold no answer, and hides staff documents from customers. It uses no language model, so it is free and always gives the same result.

Run from this folder. In PowerShell, write `..\..\scripts\groundwork.cmd` instead of `sh ../../scripts/groundwork`.

**1. The first version.** In `.groundwork/config.json`, set the agent command to `["python", "agent.py", "--simple"]`.

```
sh ../../scripts/groundwork run simple
sh ../../scripts/groundwork judge .groundwork/runs/simple.jsonl --metric correct
sh ../../scripts/groundwork diagnose .groundwork/runs/simple.jsonl
```

12 of 24 questions are ok. The staff discount code leaked to a customer, three questions without an answer got one, and two answers lost a source on the way.

**2. The improved version.** Remove `"--simple"` again. It splits documents at headings, ranks with BM25, filters by access before the search, and declines on a weak match.

```
sh ../../scripts/groundwork run better
sh ../../scripts/groundwork judge .groundwork/runs/better.jsonl --metric correct
sh ../../scripts/groundwork compare .groundwork/runs/simple.jsonl .groundwork/runs/better.jsonl
sh ../../scripts/groundwork gate .groundwork/runs/better.jsonl --split dev
```

22 of 24 are ok, `correct` is measurably better, and the gate passes.

**3. Is it ready?** Use the questions that nobody tuned on.

```
sh ../../scripts/groundwork run release --split all
sh ../../scripts/groundwork gate .groundwork/runs/release.jsonl
```

The gate fails: `abstain_ok` is 0.667, so the agent answered a question that it should have declined. The daily questions did not show this. It is left in on purpose, because this is what held-out questions are for.

`judge.py` compares words with the reference answer. That suits this example. For free text, call a language model there and check it with `labels` and `judge-check`.
