---
name: rag-design
description: >-
  Writes a buildable design document for a RAG agent: corpus, access, chunking, retrieval, agent loop, grounding, evaluation. Use when the user wants to design or plan a RAG agent or document an existing one.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Design

Output: `docs/rag/design.md`. Write no production code. Small throwaway experiments go outside the source tree.

1. Read `references/design-standard.md`, the brief if there is one, and the code the design touches. For an existing agent, describe what the code does today, with file references, apart from what should change.
2. Settle the choices that matter most first: access rules, chunking, retrieval method, how much the agent decides itself, and when it declines. When more than one answer is reasonable, give up to three options with trade-offs and your recommendation, and let the user choose. Decide small things yourself.
3. Prefer the simplest version. Add reranking, query rewriting, extra agents or a graph only where a measurement or a real question shows the need. Otherwise list them under "later, if" with the number that would trigger them.
4. Write the document section by section in the order of the standard. Pause for the user after access, retrieval, agent loop and evaluation; the rest needs one look at the end.
5. Mark every unproven assumption `UNVERIFIED:` with the cheapest way to test it.
6. Compare the design with the brief. List every contradiction and let the user decide each one.

Next: `rag-review`, with fresh readers.
