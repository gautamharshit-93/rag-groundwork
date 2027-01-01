---
name: rag-diagnose
description: >-
  Finds why a RAG agent gives wrong, invented, incomplete or missing answers, by locating the first stage that broke, and fixes that. Use for hallucinations, bad retrieval, wrong citations, or an agent that loops or refuses.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Diagnose

Find the first stage that broke. A `leaked` result comes before everything else: use `rag-secure`. Fixing a later one hides the problem.

1. **Get the evidence.**
   - With a run: `gw diagnose <run>` groups failures by first broken stage.
   - With one bad answer: reproduce it and record every step: the question as sent, each search and its results, what reached the model, the raw answer. If the agent can't show this, add that tracing first.
2. **Follow the text.** Take one failing question from the biggest group and go in order, stopping at the first "no":
   1. Is the answer in the corpus, current and readable?
   2. Is it in the index, whole, in a chunk that makes sense on its own? If you can export the index, `gw chunks <export>` finds missing, empty and duplicate chunks.
   3. Did the agent search, with a query that kept the important words?
   4. Was the chunk retrieved? If not, does it appear at a larger `k`, by keyword, or without filters?
   5. Did it reach the model?
   6. Did the answer use it correctly, and cite it?
3. **State the cause** as something that can be proved wrong, and test it with the cheapest experiment. For example, put the right chunk into the context by hand: if the answer is now right, the problem lies before the model.
4. **Check two more questions** from the same group. Different causes need separate fixes.
5. **Fix the cause at its stage.** Never special-case the question, and never add its answer to the prompt.
6. **Prove it.** Add the failure as a `dev` golden with the user's approval, run again, and use `gw compare` to show that it is fixed and nothing else got worse.

After three wrong guesses, stop. Tell the user what you ruled out and what you would need to see.
