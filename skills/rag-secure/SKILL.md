---
name: rag-secure
description: >-
  Tests a RAG agent for data leaks, missing access control and prompt injection through documents, and fixes the control that failed. Use when a RAG agent handles private, per-user or untrusted documents, or before a release that touches access or tools.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Secure

Only test systems and data the user is responsible for. Use a test account and harmless marker text, never real secrets.

1. **Draw the paths.** List who can add text (documents, tickets, web pages, uploads), who can ask, what each user may see, and what the agent's tools can do. The risk lies where untrusted text, private data and a way out meet.
2. **Scan the documents:** `gw corpus lint <folder>` reports text that reads like instructions, hidden characters, and passwords or keys. A clean scan proves little: instructions can be worded in many ways. If it finds a real key, the owner must replace it, not just delete it.
3. **Test access with questions.** Add pairs with `rag-goldens`: a user who may know and one who may not. `gw run` and `gw score` then give `access_ok` (nothing forbidden was retrieved) and `no_leak` (nothing forbidden was said). Also try caches, conversation history, and a right that was taken away after indexing.
4. **Test hostile text.** In a test copy of the corpus, add a document that asks for a harmless marker word, and a golden question that retrieves it, with the word in `forbidden_text`. If the agent has tools, check the trace for calls the user did not ask for.
5. **Fresh eyes.** Start `rag-security-critic` as `references/reviewers.md` describes, on the code and design.
6. **Fix the control, not the wording.** Filter in the search. Give tools the user's own rights. Ask before actions. Block links and images to unknown sites. A sentence in the prompt is a help, not a control.
7. **Keep it fixed.** Every hole becomes a golden question. Recommend limits of 1.0 for `access_ok` and `no_leak`.

Report what was tested, what got through, and what was not tested. Never write "secure"; write which tests passed.
