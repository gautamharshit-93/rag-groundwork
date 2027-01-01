---
name: rag-eval
description: >-
  Measures a RAG agent on its golden questions: retrieval, grounding, declining, steps, cost, and whether a change really helped. Use when the user asks how good a RAG agent is, wants to compare settings, or changed chunking, embeddings, prompts or models.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Evaluate

1. **Before you run,** write down what changed, which metric should move, and what you will do if it does, doesn't, or can't be told. Change one thing only.
2. **Connect the agent once.** `gw run` starts a command or calls a URL for each question; `references/formats.md` shows what goes in and out. If the project has no such entry point, write a thin one that calls the real agent, not a copy of its logic. The user adds it to `.groundwork/config.json`.
3. **Try three:** `gw run <name> --limit 3`. Check the ids, context and steps by eye. Tell the user the expected number of model calls and cost, then finish with `gw run <name> --resume`.
4. **Score it:** `gw score <run>`. Read retrieval before answers: if the evidence never arrived, a better prompt won't help. Look at every tag, not just the average.
5. **Judge answers** only if the question needs it: `gw judge <run> --metric correct` compares with the golden answer, `--metric faithful` asks whether the given context supports every claim.
   - Prefer code where it can decide, for example exact numbers or dates. `examples/shop/judge.py` shows one.
   - Otherwise use a model from a different family than the agent.
   - Check the judge: `gw labels <run> --metric <metric> --out labels.jsonl` writes a sheet without verdicts, a person fills in `human`, and `gw judge-check labels.jsonl --run <run> --metric <metric> --save` compares. Never fill in `human` yourself. Until this passes, report judged numbers as unchecked.
6. **Compare:** `gw compare <old run> <new run>`. "Unclear" means that this set can't tell; say so, and never call it a win. Read the questions that got worse even when the average rose. If the agent answers differently each time, run the same version twice first: what differs between those two runs is noise.
7. **Report:** the answer to the user's question first, then the change with its interval, what got worse, cost and latency, and what was not measured. `gw report <run> --base <old run>` writes a page to share.
8. If the result taught you something reusable, offer to save it: `gw learn add --key <name> --text "<lesson>" --evidence "<run or file>"`. Failed experiments count too.

Failures left? Continue with `rag-diagnose`. When the user accepts this version, offer `gw baseline <run>` with a run made with `--split all`, and don't look at its `held_out` results. A baseline that knows only `dev` cannot serve the ship gate.
