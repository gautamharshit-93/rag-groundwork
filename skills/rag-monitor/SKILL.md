---
name: rag-monitor
description: >-
  Watches a RAG agent in production: what to log, how to compare two periods, and how to turn real failures into test questions. Use when a RAG agent is live, was just released, or its answers got worse over time.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Monitor

1. **Log one row per answer** in the run format of `references/formats.md`: retrieved, context, citations, abstained, steps, latency, cost, error, plus versions of prompt, model and index. Leave out question and answer text unless the user has settled who may read it and how long it is kept.
2. **Compare two periods:** export both as JSON lines and run `gw monitor <before> <after>`. Use similar periods, such as the same weekdays. It needs at least 30 rows each. Exit 1 means that something clearly got worse, or that the agent declines noticeably more or less often.
3. **Know the limits.** These signals show that something changed, not whether answers are right. For that, take a random sample of answers each week and have a person check them. Add the ones users complained about, but keep them apart from the random ones.
4. **Find the cause.** Line up the date of the shift with releases, model changes, re-indexing and new documents. `gw corpus check` shows documents that changed since indexing. Then use `rag-diagnose` on some real rows.
5. **Feed it back.** Turn real failures into `dev` questions with `rag-goldens`, with personal data removed.
6. **If users get wrong or leaked answers now,** tell the user first and offer the rollback from the ship check. The search for the cause comes after.

`gw monitor` can run on a schedule; its exit code works as an alarm. Setting that up needs the user's yes.
