---
name: rag-scope
description: >-
  Works out whether a RAG agent is the right answer and what it must do, before any design or code. Use when the user has an idea for a RAG agent, knowledge assistant or document chatbot.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Scope

Output: `docs/rag/brief.md`. Write no code.

1. Read what the project already has. If sample documents are available, open a varied handful and run `gw corpus lint <folder>`; the corpus usually decides more than the model.
2. Ask, one at a time, only what you could not find out:
   - Who asks, and what are five real questions, in their own words?
   - What do they do today, and what does a wrong answer cost?
   - Where do the documents live, who owns them, how often do they change?
   - May every user see every document?
   - Which questions must it refuse, or say it cannot answer?
   - What would make this a success, as a number and a date?
3. Challenge the idea. For each real question, find the answer in the corpus by hand. If you can't, neither can the agent. Then say honestly whether something simpler would do: better search, the documents placed directly in the prompt, a database query, or one fixed search without an agent.
4. Offer two or three approaches, the simplest included, each with its cost and where it fails. Recommend one. Wait for the user to choose.
5. Write the brief: problem, users, the real questions with the source of each answer, corpus facts, access rules, what is out of scope, the chosen approach, rejected ones with reasons, success measure, open questions.

Next: `rag-design`. The real questions become the first golden questions.
