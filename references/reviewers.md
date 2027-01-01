# Starting a reviewer

A review counts only if the reviewer starts without this conversation. Its instructions are in `agents/<name>.md` in the plugin folder.

| Host | How |
|---|---|
| Claude Code | Agent tool with `subagent_type: "rag-groundwork:<name>"` |
| Codex | `spawn_agent` with `fork_turns: "none"` (older versions: `fork_context: false`), then `wait_agent`. Codex has no named reviewers, so the message begins: "Read `<plugin folder>/agents/<name>.md` and follow it." |
| Antigravity | `invoke_subagent` with the reviewer's name. If it is not offered, use a general agent and the same first line as for Codex |

The message holds only:

```
Target: <absolute path>
Also read: <absolute paths, or "nothing else">
Task: review the target as your instructions say. Change nothing.
```

Start several at the same time where the host allows it. If it limits how many run at once, start the rest as others finish. Close finished ones if the host asks for that.

**No way to start an agent here?** Say so, and give the user the message above, with the instruction to read the persona file, to paste into a new chat. List those reviewers as **not run** until the answers come back. Never play the reviewer yourself.
