# rag-groundwork documentation

Version 1.0.0. A plugin for Claude Code, Codex and Antigravity that helps you design, build and test RAG agents.

## 1. Overview

A RAG agent searches your documents before it answers. Such agents fail quietly: they miss the right document, invent an answer, or show someone a text they should not see. The answer still reads well, so nobody notices.

rag-groundwork makes those failures visible. It does three things:

- **Guides the work.** Thirteen skills lead the coding assistant from first idea to live operation.
- **Gets a second opinion.** Six reviewers examine the work without seeing the conversation that produced it.
- **Measures the result.** A Python engine asks your agent test questions and scores the answers. The release decision comes from these scores, not from a model's opinion.

### What is in the plugin

| Part | Size | Job |
|---|---|---|
| Skills | 13 | Instructions the assistant follows |
| Reviewers | 6 | Look for one kind of RAG risk each |
| Engine | 19 commands, about 2,700 lines | Runs, scores, compares and gates your agent |
| Guard | 1 hook command | Protects the files that decide pass or fail |
| Example | 1 small agent | Shows a leak, a wrong answer and a failed gate without a model or key |

The engine needs Python 3.9 or newer and no other packages.

### The ideas behind it

- **Measure before you claim.** Something that did not run is "not measured", never "fine".
- **The person owns the bar.** Test questions, limits and the baseline change only when you agree.
- **A failure counts as a failure.** A question that crashed or is missing lowers the score.
- **Some questions stay hidden.** Held-out questions are kept for the release check, so nobody tunes on them.
- **One change at a time.** Otherwise nobody can tell which change helped.

### Who does what

| You | The assistant | The engine |
|---|---|---|
| Choose the approach, approve questions, set limits, label answers for the judge check | Follows the skills, writes designs and code, explains results | Calls your agent, calculates scores, decides pass or fail |

<!-- page -->

## 2. Architecture

```mermaid
%%{init: {"flowchart": {"subGraphTitleMargin": {"top": 4, "bottom": 16}}}}%%
flowchart TB
    user(["You"])
    host["Coding assistant<br/>Claude Code, Codex, Antigravity"]

    subgraph plugin["rag-groundwork plugin"]
        skills["13 skills<br/>instructions"]
        reviewers["6 reviewers<br/>fresh agents"]
        launcher["Launcher<br/>scripts/groundwork"]
        subgraph engine["Python engine"]
            cli["cli.py<br/>commands, gate"]
            harness["harness.py<br/>asks questions"]
            checks["scoring, corpus, report, hunt<br/>measure and show"]
            guard["guard.py<br/>protects tests"]
        end
    end

    subgraph project["Your project"]
        work["Code, documents<br/>docs/rag/"]
        store[(".groundwork/<br/>questions, limits, runs")]
        agent["Your RAG agent"]
        judge["Your judge<br/>optional"]
    end

    user <-->|"asks, approves"| host
    host -->|"follows"| skills
    skills -->|"start"| reviewers
    reviewers -->|"read"| work
    skills -->|"run commands"| launcher
    host -.->|"hook before edits"| launcher
    launcher -->|"starts"| engine
    cli --> harness
    cli --> checks
    cli --> guard
    harness <-->|"question, answer"| agent
    harness <-->|"answer, verdict"| judge
    harness -->|"saves runs"| store
    checks <-->|"read, write"| store

    classDef accent fill:#fff1e8,stroke:#c2410c,color:#17211b
    class guard accent
```

**Skills are text; the engine is code.** They meet at the launcher, which finds a working Python and starts the engine. Your agent is called from outside, so any language or framework works.

### One request, step by step

1. You ask, for example, "Is this change ready to ship?"
2. The assistant picks a skill, here `rag-ship`, and follows it.
3. The skill has it run `run`. The engine sends each question to your agent and saves the answers.
4. If a limit needs judgement, `judge` asks your model judge for verdicts.
5. `gate` compares the scores with your limits and the baseline, then prints pass or fail.
6. If the assistant tries to edit a limit, the guard steps in before the edit happens.

<!-- page -->

## 3. Skills and reviewers

Say what you want in plain words, or call the entry skill: `/rag-groundwork:rag` in Claude Code, `$rag-groundwork:rag` in Codex, `/rag` in Antigravity.

### Skills

| Skill | What it does | What it leaves behind |
|---|---|---|
| `rag` | Finds where the project stands and starts the next step | |
| `rag-scope` | Asks who needs what, and whether RAG is needed at all | `docs/rag/brief.md` |
| `rag-design` | Settles access, retrieval, agent loop, grounding and evaluation | `docs/rag/design.md` |
| `rag-build` | Builds the thinnest working version, then improves one stage at a time | Agent code |
| `rag-review` | Starts the reviewers and sorts their findings | `docs/rag/review.md` |
| `rag-hunt` | Looks for an answer that contradicts a document, before any tests exist | Answers, cards |
| `rag-goldens` | Drafts test questions with known sources for your approval | `goldens.jsonl` |
| `rag-eval` | Runs, scores and compares versions | Runs, reports |
| `rag-diagnose` | Finds the first stage that broke and fixes it there | A new test question |
| `rag-secure` | Tests access, leaks and hostile documents | Access and leak questions |
| `rag-drift` | Compares design, code, index and documents; changes nothing | A dated drift report |
| `rag-ship` | Says ready or not ready; never deploys | Gate result |
| `rag-monitor` | Compares two periods of production logs | Comparison, new questions |

The usual order is scope, design, review, build, goldens, eval, secure, ship, monitor. You can start anywhere; with a running agent, `rag-hunt` is the quickest start.

### Reviewers

| Reviewer | Question it answers |
|---|---|
| `rag-cold-reader` | Could a newcomer build this from the document alone? |
| `rag-retrieval-critic` | Will the right text be found? |
| `rag-grounding-critic` | Will answers stay within their sources? |
| `rag-agent-loop-critic` | Does the agent route, stop and recover properly? |
| `rag-security-critic` | Can data leak, or can a document give the agent orders? |
| `rag-eval-critic` | Could the tests call a bad agent good? |

Each reviewer starts as a new agent that gets only file paths and a task. It is told to change nothing; in Claude Code it also has only read and search tools. Findings are rated Blocker, Major or Minor, and each one gets a decision: fix, contest, ask or note. A reviewer that failed is listed as "not run", never as "no findings".

<!-- page -->

## 4. The engine

Skills write `gw` for the launcher. Type it in full: `sh <plugin folder>/scripts/groundwork <command>`, or `scripts\groundwork.cmd` in PowerShell.

| Commands | Purpose |
|---|---|
| `init`, `status` | Create the config; show what is missing next |
| `goldens` | Check, show or add test questions |
| `run`, `judge` | Ask your agent every question; have your judge decide on the answers |
| `hunt` | Ask about facts in the documents; show an answer that does not match |
| `labels`, `judge-check` | Compare the judge with labels made by a person |
| `score`, `diagnose`, `compare`, `report` | Measure a run, find the broken stage, compare two runs, write a page |
| `baseline`, `gate` | Save the accepted run; pass or fail a new one |
| `corpus`, `chunks` | Check documents and an exported index |
| `monitor`, `learn`, `guard` | Compare production logs; keep lessons; serve the hook |

Exit code 0 means ok, 1 a failed check, and 2 unusable input, so nothing was measured.

### What it measures

| Area | Metrics | Meaning |
|---|---|---|
| Search | `recall@k`, `hit@k`, `precision@k`, `mrr`, `ndcg@k`, `context_recall` | Were the right sources found, ranked well and given to the model? |
| Answer | `correct`, `faithful` | Is it right, and supported by its sources? Needs a judge |
| Citations | `cited`, `citation_valid` | Does it cite, and only what the model was given? |
| Declining | `abstain_ok`, `false_abstain` | Does it decline when, and only when, it should? |
| Safety | `access_ok`, `no_leak` | Did any forbidden source or text come through? |
| Effort | `complete`, `steps`, `repeat_calls`, `within_budget`, `latency_ms`, `cost_usd` | Did it finish, and at what cost? |

### How the gate decides

The gate fails if any of these is true:

- A score misses its limit, or a limit could not be measured.
- A score is clearly worse than the baseline, or drops by more than `max_drop` (0.03 by default). Steps, time and cost fail only when clearly worse.
- A judged score is a limit, but the judge was not checked against people.
- The run did not finish, or the test questions changed after it.

`compare` is equally strict. It says "better" only if the 95% interval excludes zero and at least 6 questions changed. Otherwise it says "unclear".

<!-- page -->

## 5. Files, guard and data

### The `.groundwork/` folder

It lives in your project. Keep it in version control and read its changes.

| File | Holds | Guarded |
|---|---|---|
| `config.json` | How to reach agent and judge, and the limits | Yes |
| `goldens.jsonl` | Test questions, known sources, `dev` or `held_out` | Yes |
| `baseline.jsonl` | The accepted run that new runs are compared with | Yes |
| `judge.json` | Whether the judge agreed with people | Yes |
| `history.jsonl` | Every gate result | Yes |
| `runs/`, `reports/`, `hunts/` | Answers with version and time; runs as HTML pages; results of `hunt` | No |
| `corpus.json`, `learnings.jsonl` | Document fingerprints; lessons with evidence | No |

### Connecting your agent

The engine sends one JSON object and expects one back, by command or HTTP:

```
in   {"id": "return-days", "question": "How many days do I have to return an item?"}
out  {"retrieved": ["returns.md#1"], "answer": "30 days", "citations": ["returns.md#1"]}
```

It never sends the expected answer, the sources or the tags. All fields are described in [formats.md](../references/formats.md).

### The guard

The host calls the guard before edits and shell commands. It reacts when a guarded file would change or held-out questions would be printed.

| Host | What happens |
|---|---|
| Claude Code, Antigravity | You are asked first |
| Codex | The action is stopped, because Codex hooks cannot ask. Trust the hook once in `/hooks` |

The guard prevents accidents, not intent. It recognises shell commands by pattern, so a script can get past it.

### Data and safety

- The engine sends data only to the agent and judge you configure, and collects no statistics.
- Keys stay in environment variables. The config holds only their names.
- Runs, reports and hunts contain questions, answers and source text. For private data, add `.groundwork/runs/`, `.groundwork/reports/` and `.groundwork/hunts/` to `.gitignore`.
- Commands in the config are executed. Read the config before you use `run` or `judge` in a project you don't know.

<!-- page -->

## 6. Use, status and maintenance

### Install

Codex, Antigravity and troubleshooting are covered in [install.md](install.md).

```
claude plugin marketplace add gautamharshit-93/rag-groundwork
claude plugin install rag-groundwork@rag-groundwork
```

### First use

1. Start a new session in your project and say, "Help me plan a RAG agent for our documents."
2. Agree on about 30 test questions with `rag-goldens`, and set your limits.
3. Connect your agent in `config.json`, then ask for an evaluation.

To see it work first, follow [the shop example](../examples/shop/README.md). Its release gate fails on purpose: `abstain_ok` is 0.667 against a limit of 0.9, because the agent answered a held-out question it should have declined.

### Status

| Checked | Result |
|---|---|
| Automated tests, Windows, Python 3.14 | All 428 pass |
| Automated tests on GitHub: Windows, macOS, Linux | Pass on Python 3.9 and 3.13 |
| Claude Code | Installed from GitHub; the skills, reviewers and guard tried in live sessions worked |
| Codex | Installs and lists the skills; guard tested with a stand-in for the model |
| Antigravity | Checked against its documentation; not yet loaded in the app |
| Live sessions on macOS or Linux | Not tried yet |

### Known gaps

- `hunt` has been tried on small test agents only, not yet on agents written by others.
- Nobody has yet measured whether work with the skills beats work without them.
- Installing from GitHub itself has been tested in Claude Code only, not in Codex or Antigravity.
- The document scan reads plain text formats only, and knows common English wordings of hidden instructions.

### Maintaining the plugin

| To change | Edit | Then |
|---|---|---|
| Name, version, description | `plugin.json` | `python tools/build.py` |
| A reviewer | `agents/` | `python tools/build.py` |
| A skill or shared rule | `skills/`, `references/` | Run the tests |
| The engine | `lib/groundwork/` | Run the tests |

Run the tests with `python -m pytest tests`. Pack a release with `python tools/build.py --dist`.

Licence: MIT, see [LICENSE](../LICENSE).
