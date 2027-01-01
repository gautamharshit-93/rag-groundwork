---
name: rag-build
description: >-
  Implements a RAG agent from its design in small measured steps, with tracing, access filters, limits and tests from the start. Use when the user wants to write or extend the code of a RAG agent.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Build

Work from `docs/rag/design.md`. If there is none, offer `rag-design`; for a small prototype, agree in a few lines on corpus, access, and when it declines. Use the project's language, framework and style. Check library calls against the installed version, not from memory.

1. **One question, end to end.** Build the thinnest path from question to cited answer, with plain search and one search step. Give it one entry point that `gw run` can start or call, and that returns what `references/formats.md` lists.
2. **Build these in from the first version,** because adding them later is hard:
   - Access filter inside the search, before any text reaches the model. Take the user's identity from the login or session, never from the model or the question.
   - Stable source ids, and deletes and updates that reach the index.
   - A trace for each answer: searches, results, what reached the model, versions.
   - Limits on steps, time and cost, and an honest answer when one is hit.
   - An outage, an empty result and "not in the documents" as three different outcomes.
   - Citations checked in code against what the model was given.
   - Retrieved text marked as data in the prompt. Tools that change something need the user's yes.
3. **Test what is ordinary code** with ordinary tests: parsing, chunking, ids, filters, limits. No model needed.
4. **Measure the simple version** with `rag-goldens` and `rag-eval`, and save it as the baseline once the user accepts it, from a run made with `--split all`.
5. **Improve one stage at a time,** starting where `gw diagnose` shows the most failures. Keep a change only if `gw compare` shows that it helps. Remove it if not, and save the lesson.
6. If the code had to depart from the design, update the design and say why.

`examples/shop/agent.py` is a small complete agent with a simple and an improved version. Next: `rag-secure`, then `rag-ship`.
