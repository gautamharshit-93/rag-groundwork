# Installing rag-groundwork

Start a new session after installing.

## What you need

| | |
|---|---|
| Python 3.9 or newer | Check with `python --version`, or `python3 --version` on macOS and Linux. No packages are needed |
| Git | To download the plugin. On Windows, Claude Code also uses the Git Bash that comes with it |
| One of the hosts below | With its own account |

| | Claude Code | Codex | Antigravity |
|---|---|---|---|
| Reviewers | six named agents, read-only | a general agent reads the reviewer's file | named agents |
| Guard | asks you | stops the change | asks you |
| Before the guard works | nothing | trust the hook in `/hooks` | nothing |

## Claude Code

```
claude plugin marketplace add gautamharshit-93/rag-groundwork
claude plugin install rag-groundwork@rag-groundwork
```

Update: `claude plugin marketplace update rag-groundwork`, then `claude plugin update rag-groundwork@rag-groundwork`.
Remove: `claude plugin uninstall rag-groundwork@rag-groundwork`.

**In VS Code** with the Claude Code extension, open "Manage plugins" from the `/` menu, add `gautamharshit-93/rag-groundwork` as a marketplace, and install the plugin from it.

## Codex

```
codex plugin marketplace add gautamharshit-93/rag-groundwork
codex plugin add rag-groundwork@rag-groundwork
```

**Switch the guard on (once per user).** Codex runs a plugin's hook only after you have approved it yourself:

1. Start `codex` in your project and type `/hooks`.
2. Choose the groundwork hook under `PreToolUse`, read the command, and trust it.
3. Start a new session and use `$rag-groundwork:rag`. It checks the guard and tells you if it is still off.

Do this again after an update that changes the hook. Hooks need Codex 0.170 or newer. Codex hooks cannot ask a question, so the guard refuses a change, and you make it yourself. New golden questions are added with `goldens --accept` after you agree.

Update: `codex plugin marketplace upgrade rag-groundwork`, then add the plugin again.
Remove: `codex plugin remove rag-groundwork@rag-groundwork`.

**In VS Code** with the Codex extension, install with the two commands above in a terminal, trust the hook there, and restart VS Code. The extension is meant to use the same settings; this has not been tested.

## Antigravity

For all projects. This works in PowerShell and in macOS or Linux terminals:

```
git clone https://github.com/gautamharshit-93/rag-groundwork "$HOME/.gemini/config/plugins/rag-groundwork"
```

For one project, clone into `.agents/plugins/rag-groundwork` there. Update with `git pull` in that folder. Remove by deleting it.

Antigravity lets a change through when a hook cannot start, for example without Python. Test the guard once after installing. If your version has no tool to start a fresh agent, `rag-review` gives you the text to paste into new chats.

## Test the guard

Ask the assistant to run `scripts/groundwork guard --check` from the plugin folder. If the guard is on, the command is stopped with "GUARD: on".

## If something does not work

| What you see | What to do |
|---|---|
| `needs Python 3.9 or newer` | Install Python. On Windows, the `python3` from the Store shortcut is not a real one |
| `gw: command not found` | `gw` is only a short name in the text. Use the full path to `scripts/groundwork` |
| `cannot start 'python'` | Write the full path of the right Python, for example the one of your virtual environment, into `agent.command` |
| Every retrieval score is 0 | The ids in the golden questions are not those that your agent returns |
| `GUARD: off` | Codex: trust the hook. Others: run `sh scripts/groundwork --version` in the plugin folder |
| `golden questions changed after this run` | Run the agent again; old answers do not count for new questions |
