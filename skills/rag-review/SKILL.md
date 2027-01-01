---
name: rag-review
description: >-
  Has independent fresh-context reviewers examine a RAG agent's design or code for retrieval, grounding, agent-loop, security and evaluation problems. Use when the user wants a RAG design, pipeline or change reviewed.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Review

Target: the design, code or diff the user names. Default to `docs/rag/design.md`. Output: `docs/rag/review.md`.

1. **Check the inputs.** Confirm that you can read the target, and list the files it relies on: code, corpus samples, eval config. Stop if the target is missing.
2. **Pick reviewers.** For a full design, use all six. For a change, use only those it touches, and say which you left out.

   | Reviewer | Reads for |
   |---|---|
   | `rag-cold-reader` | can it be understood and built (designs only) |
   | `rag-retrieval-critic` | will the right text be found |
   | `rag-grounding-critic` | will answers stay within their sources |
   | `rag-agent-loop-critic` | routing, loops, limits, recovery |
   | `rag-security-critic` | leaks, access, hostile documents |
   | `rag-eval-critic` | can the evaluation mislead |

3. **Start them in parallel,** each as a new agent, the way `references/reviewers.md` describes for this host. Give each the absolute paths of the target and supporting files, and for designs also `references/design-standard.md`. Give `rag-cold-reader` only the target.
4. **Combine.** Read `references/triage.md`. Merge duplicates, keep who said what, and check each quoted place yourself. Settle by measurement what can be measured, for example with `gw score`.
5. **Write the report:** the cold reader's retelling first, then reviewer status (done or not run), then findings by severity, each with its disposition and exact fix. In chat, give the counts, the worst finding and the path. List every **Ask** item.
6. **Wait for the user,** then apply the approved fixes.
7. **Check again, narrowly.** If you fixed a Blocker or Major, start a new instance of only the reviewers who raised one, on the changed parts. Don't raise settled points again. Stop when no Blocker or Major is open, or when nothing changed since the last round. If a fix keeps causing new findings, stop and bring the underlying decision to the user.

A clean review does not show that the agent works. That takes `rag-goldens` and `rag-eval`.
