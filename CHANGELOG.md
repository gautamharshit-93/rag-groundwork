# Changes

## Not released yet

- New skill `rag-hunt` and command `hunt`: finds an answer that contradicts a document, without test questions or a config.
  It has been tested with small test agents, not yet on agents written by others.

## 1.0.0

- Works in Claude Code, Codex and Antigravity.
- `run` and `judge` call your agent and judge, by command or HTTP.
- `labels`, `report`, `monitor`, `chunks`, `corpus lint` and `status` are new. `goldens` can add approved questions and show only the dev ones.
- Leak tests: `access_ok` and `no_leak`.
- New skills: `rag-build`, `rag-secure`, `rag-monitor`. All skills now start with `rag`.
- The guard covers shell commands and keeps held-out questions from being printed.
- `guard --check` shows whether the guard is on. `rag` runs it, because Codex users must trust the hook first.
- Working example agent, CI template and release zip.
- Audit before release, with a test for each bug found. The most important ones: forbidden documents went unnoticed with
  `match: exact`, a label sheet could hold only one kind of answer, gaps in a baseline could hide a regression, a redirect
  could carry a key to another address, and long shell commands could stall the guard.
- The launcher moved from `bin/gw` to `scripts/groundwork`.

## 0.1.0

- First version, for Claude Code only.
