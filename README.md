# rag-groundwork

A plugin for building RAG agents you can trust. It works in **Claude Code**, **Codex** and **Antigravity**.

It helps you design and build the agent, has reviewers with fresh eyes look for what you missed, and measures whether it works. The measuring is done by a script, not by a model's opinion.

## Install

You need Python 3.9 or newer, and Git.

**Claude Code**, in the terminal or in VS Code's terminal:

```
claude plugin marketplace add gautamharshit-93/rag-groundwork
claude plugin install rag-groundwork@rag-groundwork
```

**Codex:**

```
codex plugin marketplace add gautamharshit-93/rag-groundwork
codex plugin add rag-groundwork@rag-groundwork
```

Then type `/hooks` in Codex and trust the groundwork hook. Until you do, nothing guards your test questions.

**Antigravity:**

```
git clone https://github.com/gautamharshit-93/rag-groundwork "$HOME/.gemini/config/plugins/rag-groundwork"
```

Start a new session afterwards. VS Code, updates, removal and problems: [docs/install.md](docs/install.md).

## Start

Say what you want, for example "my RAG agent gives wrong answers", or call the entry skill:

| Claude Code | Codex | Antigravity |
|---|---|---|
| `/rag-groundwork:rag` | `$rag-groundwork:rag` | `/rag` |

| Skill | What you get |
|---|---|
| `rag` | The right next step for your project |
| `rag-scope` | An honest look at whether you need RAG, and a brief |
| `rag-design` | A design that covers access, retrieval, agent loop, grounding and evaluation |
| `rag-build` | The agent, built in small measured steps |
| `rag-review` | Findings from up to six reviewers who have not seen your conversation |
| `rag-hunt` | One answer of a running agent that contradicts a document, before you write any tests |
| `rag-goldens` | Test questions with known sources, some of them unanswerable |
| `rag-eval` | Scores, and whether a change really helped |
| `rag-diagnose` | The first stage that broke, and a fix there |
| `rag-secure` | Tests for leaks, missing access control and hostile documents |
| `rag-drift` | Where design, code, index and documents no longer agree |
| `rag-ship` | Ready or not ready, against limits you set beforehand |
| `rag-monitor` | What changed in production, and which failures to learn from |

## See it work

[examples/shop](examples/shop/README.md) is a small RAG agent that needs no model, key or network. In two minutes it shows a leak, a wrong answer and a failed release check.

## Try it on your own agent first

Say "look for a mistake in my RAG agent". `rag-hunt` picks up to 8 facts from your documents, asks your agent about each in three ways, and shows you an answer that does not match, next to the line in the document. You decide whether it is a mistake:

```
This answer does not match your document, 3 times out of 3.

  Asked     My refund takes 7 working days once you have the item, right?
  Answered  Yes, refunds are paid within 7 working days.
  Document  returns.md, line 13: "We refund the original payment method within 5 working days ..."
```

The agent needs a command or URL that answers one question; the assistant can write a small entry file for it. If the agent can send, pay or change something, use a test environment. Hunt makes at most 34 calls, asks before it starts, and stops after two minutes. So far it covers durations and percentages in English text documents, and it has not been tried on other people's agents yet.

## Connect your own agent

Give your agent a command that reads a question as JSON and prints one line of JSON, or a URL that does the same. Enter it in `.groundwork/config.json` ([format](references/formats.md)). Then:

```
sh scripts/groundwork run my-first-run
sh scripts/groundwork diagnose .groundwork/runs/my-first-run.jsonl
sh scripts/groundwork report .groundwork/runs/my-first-run.jsonl
```

Use the full path to `scripts/groundwork`, and run it from your project. In PowerShell use `scripts\groundwork.cmd`. To run the gate on every pull request, copy [templates/github-workflow.yml](templates/github-workflow.yml).

Some rules are strict on purpose:

- A question that failed or is missing counts as a failure.
- A comparison is "better" only if its 95% interval excludes zero and at least 6 questions changed. Otherwise it says "unclear".
- The gate fails on a limit it could not measure, and on a run made with older test questions.
- It also fails when a score drops more than `max_drop` below the baseline, even if that could be chance.
- Scores from a model judge count at the gate only after the judge agreed with human labels.

## Good to know

- **The guard prevents accidents, not intent.** When the assistant wants to change your test questions, limits, judge record, baseline or gate history, or to print held-out questions, you are asked first. In Codex the change is stopped, because Codex hooks cannot ask. Shell commands are recognised by pattern, so a script can get past it. Keep `.groundwork/` in version control and read its changes.
- **Your data.** The script sends data only to the agent and judge that you configure, and collects no statistics. Runs, reports and hunts hold questions, answers and source text. Decide what you commit: for private data, add `.groundwork/runs/`, `.groundwork/reports/` and `.groundwork/hunts/` to `.gitignore`.
- **Commands in the config are run.** Look at `.groundwork/config.json` before you use `run` or `judge` in a project you don't know. The same goes for the agent file you give to `hunt`.
- **Cost.** A full review starts up to six agents. `run` and `judge` call your models once per question, `hunt` at most 34 times.
- **A clean review or scan is not proof.** Only what was measured was measured.

What the plugin covers, what it doesn't, and what was tested where: [docs/features.md](docs/features.md).

## Develop

```
pip install pytest
python -m pytest tests
python tools/build.py          # after changing plugin.json or agents/
python tools/build.py --dist   # release zip
```

Ideas came from two other projects; see [NOTICE.md](NOTICE.md).

## Licence

MIT, see [LICENSE](LICENSE).
