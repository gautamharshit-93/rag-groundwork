---
name: rag-goldens
description: >-
  Builds or extends the set of test questions with known sources that a RAG agent is measured against. Use when the user wants an eval set, golden dataset, ground truth or test questions for RAG.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Golden questions

Output: `.groundwork/goldens.jsonl`. Format: `references/formats.md`.

1. Run `gw init` if there is no config. Check that the source ids you write are the ids the agent's index returns; otherwise everything scores zero.
2. Collect questions, best source first: real user questions from logs or tickets (remove personal data), then ones written by people who know the subject, then synthetic ones. Mark `origin` honestly.
3. For synthetic questions, start from what a user needs, not from a chunk's wording. A question that repeats the chunk's words tests nothing.
4. Cover these kinds, using them as tags: `single-hop`, `multi-hop`, `exact-term` (names, codes, numbers), `vague`, `conflict`, `stale` and, where they apply, `follow-up` (give the earlier turns in `history`), `table`. Make 10 to 20% unanswerable, including some that sound as if the corpus should cover them.
5. If not everyone may see everything, add `access` questions in pairs: one `user` who may know the answer, and one who may not, with `forbidden_sources` and `forbidden_text`.
6. For each answer, search the whole corpus for other documents that also hold it. Missing ones make a good agent look bad. Use `need: any` when each is enough.
7. Put about a third in `held_out`, spread over the tags. Write or choose those once and then leave them alone. Rewordings of one question belong in the same split.
8. Write new questions to `.groundwork/draft.jsonl`. Show them to the user in small batches with source quotes. After they agree, run `gw goldens --accept .groundwork/draft.jsonl`, which checks and adds them, and then delete the draft. The prompt to confirm is expected.
9. Pass on the warnings.

Start with 30 good questions rather than 300 doubtful ones. Every real failure found later becomes a new `dev` question.
