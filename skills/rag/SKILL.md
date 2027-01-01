---
name: rag
description: >-
  Entry point for work on a RAG agent: finds out where the project stands and picks the next groundwork step. Use when the user wants to build, improve or fix a RAG agent or document chatbot and has not named a step.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Start

Find the next useful step and begin it. Don't make the user learn the skill names.

1. Run `gw guard --check` as a command of its own. If it is stopped with "GUARD: on", all is well: say nothing and don't retry. If it prints "GUARD: off", tell the user first what to do, in one or two sentences, and carry on. Never trust the hook for them.
2. Run `gw status` and `gw learn list`, and look at the agent's code and any design document.
3. A step the user names wins. Otherwise take the first row that fits:

| Situation | Step |
|---|---|
| The agent gives wrong, invented or missing answers | `rag-diagnose` |
| Someone may see what they should not, or a document may hold instructions | `rag-secure` |
| They want to release or merge a change to the agent | `rag-ship` |
| It is live and they want to know how it does | `rag-monitor` |
| An agent runs, there are no golden questions, and they wonder whether it makes mistakes | `rag-hunt` |
| They ask whether a change helped, or how good it is | `rag-eval`, or `rag-goldens` first if there are none |
| The design, code or documents may have moved apart | `rag-drift` |
| A design exists and no fresh reviewer has read it | `rag-review` |
| The design is reviewed and needs code | `rag-build` |
| The idea is agreed and needs a design | `rag-design` |
| There is only an idea | `rag-scope` |

4. Say in one sentence which step you chose and why. Read `skills/<step>/SKILL.md` and follow it.

If an agent already runs but has no golden questions, say so: until it has some, nobody can tell whether a change helps. `rag-hunt` is the quickest way to show why that matters.
