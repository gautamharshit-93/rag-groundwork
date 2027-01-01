---
name: rag-drift
description: >-
  Checks whether a RAG agent's design, code, index and documents still agree with each other. Use when the design may be out of date, documents changed since indexing, or quality dropped without a code change.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Drift

Report only; change nothing. Output: `docs/rag/drift-<YYYY-MM-DD>.md`.

1. **Documents against index.** `gw corpus check` lists files added, changed or removed since `gw corpus snapshot <folder>`. The snapshot belongs right after indexing; if there is none, say that freshness can't be shown and suggest adding it to the indexing job. For sources that aren't files, compare counts and last-changed times.
2. **Index against code.** Check that indexing and querying use the same embedding model, dimensions, text cleaning and id scheme, and that the index was rebuilt after the last change to any of them.
3. **Design against code.** For each choice in `docs/rag/design.md` (chunking, `k`, filters, access, tools, limits, declining, logging), find where the code does it. Read the code; a matching name proves nothing.
4. **Golden questions against documents.** Check that the sources of the `dev` questions (`gw goldens --show`) still say the same. With an export of the index, `gw chunks <export>` reports sources that are gone, and only counts the `held_out` ones.
5. **Quality.** If a recent run exists, `gw compare .groundwork/baseline.jsonl <run>`.

For each difference give: severity, what the design or index says (with place), what is really there (with place), which kind it is, and one proposed action.

- **Missing**: designed, not built.
- **Deliberate**: a commit, comment or decision explains it. Cite it. The design gets corrected, not the code.
- **Unexplained**: nothing says why.

Access-control differences are always Blockers.
