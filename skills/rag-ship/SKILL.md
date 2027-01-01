---
name: rag-ship
description: >-
  Decides whether a change to a RAG agent is ready to release, by running the held-out gate against agreed limits and the baseline. Use when the user wants to ship, merge or deploy a RAG agent or a change to it.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Ship check

This decides "ready" or "not ready". It does not deploy, merge or push.

1. **Limits first.** Read the gates in `.groundwork/config.json`. If they are still the defaults, agree real ones with the user before any held-out result is seen.
2. **Project tests** pass on this exact version. Never skip or loosen one to get there.
3. **Has anyone loosened the bar?** Look in the diff and `git log` for changes to `.groundwork/`, tests and prompts used for judging. Every loosened check needs a reason from the user.
4. **Open findings.** No Blocker or Major is open in `docs/rag/review.md`. If the change touches access rules, tools or what can enter the corpus, use `rag-secure` on it now.
5. **Fresh index.** `gw corpus check` passes, or the user accepts the differences.
6. **The gate.** Commit first, so that the run belongs to a known version. Then `gw run <name> --split all`, `gw judge` with `--split all` if a judged metric is a limit, and `gw gate <run>`, which reads the `held_out` questions. Asking all questions means that this run can become the next baseline for both splits. Report the output as it is.
   - Exit 1: not ready. Don't open the failed held-out questions. Reproduce the weakness with `dev` questions and use `rag-diagnose`. Don't rerun in the hope of a better result.
   - Exit 2: nothing was measured. Fix the input.
7. **Way back.** Write down how to undo this: previous index, prompt, model and code version, and who can do it. An index overwritten in place has no way back.
8. **Verdict:** ready or not, the gate output, what was not checked, how to undo it, and what to watch in the first days (`rag-monitor`).

To run the gate on every pull request, offer `templates/github-workflow.yml`. After the release, offer `gw baseline <run>` so that the next change is measured against this one.
