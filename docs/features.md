# Features and gaps

rag-groundwork is called groundwork for short here. EGM is the Elephant-Goldfish Model. Both it and gstack are general; groundwork takes the ideas that matter for RAG agents and adds what RAG needs.

## Where each feature comes from

| Feature | EGM | gstack | groundwork |
|---|---|---|---|
| Reviewers that start without the conversation | yes | partly | six, each for one RAG risk |
| Written design standard | yes | yes | `rag-design`, with access, retrieval, grounding and evaluation |
| Every finding gets a decision; a failed reviewer counts as not run | yes | partly | `rag-review` |
| Design compared with code | yes | partly | `rag-drift`, also index and documents |
| Decide the measure before seeing the result | no | yes | `rag-eval` |
| Judge checked against people | no | yes | `labels`, `judge-check`; required by the gate |
| Baseline and release gate | no | yes | `baseline`, `gate`, `rag-ship` |
| Guard on edits | no | yes | on the files that decide pass or fail, and on held-out questions |
| Lessons kept with evidence | no | yes | `learn` |
| Watching after release | no | yes, for web pages | `monitor`, for retrieval, declining, cost and speed |
| Test questions with known sources | no | no | `rag-goldens`, `goldens` |
| First broken stage: search, context, answer, citation | no | no | `diagnose` |
| Citations checked against what the model was given | no | no | `citation_valid` |
| Questions that must be declined | no | no | `abstain_ok`, `false_abstain` |
| Leaks per user | no | no | `access_ok`, `no_leak`, `rag-secure` |
| Document and index checks | no | no | `corpus`, `chunks` |
| A first mistake before any test questions exist | no | no | `hunt`, `rag-hunt` |

Left out on purpose because they are not about RAG: browser control, visual design, general release tooling, office-hours and founder advice.

## Gaps found in version 0.1, now closed

| Gap | Fix |
|---|---|
| Only Claude Code | Manifests, hooks and reviewer instructions for three hosts |
| You had to write the test harness | `run` and `judge`, with timeouts, parallel calls and resume |
| Nothing between design and measuring | `rag-build` |
| No access or leak tests | `forbidden_sources`, `forbidden_text`, `rag-secure` |
| Bad documents went unnoticed | `corpus lint`, `chunks` |
| Nothing after release | `monitor`, `rag-monitor` |
| No page to share, no CI | `report`, CI template |
| Shell commands went past the guard | Commands are checked too |
| The assistant could print held-out questions, and did in a trial | The guard stops it |
| The assistant typed `gw`, which is not a program, in a trial | Every skill spells out the full command |
| More than 20 bugs found in an audit | Fixed, with tests in `tests/test_audit.py` |
| A gate could pass on answers to older questions | Runs record the version of the questions |

## What was tested

| | How | Result |
|---|---|---|
| Script, guard, launchers, release zip, example | 428 automated tests on Windows, Python 3.14; most of them also on 3.12 | pass |
| Damaged and random input | hundreds of rounds of random changes to every file, through 15 commands | no crash; clear messages |
| Large input | logs of 100,000 rows, shell commands of 200 KB | works; the guard needs under a second |
| Installing from GitHub | An `owner/repository` address installs in Claude Code and Codex, and a clone for Antigravity, with the address redirected to a local copy | works; from GitHub itself **only tried in Claude Code**, where it works, including in VS Code |
| Claude Code 2.1.358 | validator; live sessions with a small model | skills and reviewers load; guard blocked an edit and a read; one diagnosis, one review and one ship check ran correctly |
| Codex CLI 0.180 | real install; its own hook runner with a stand-in for the model | all skills listed; guard stopped a protected edit and a protected shell command, and let another edit through |
| Antigravity | files checked against its documentation; hook command run the way it says it runs hooks | **not loaded in the app** |
| Linux and macOS | automated tests on GitHub's machines, Python 3.9 and 3.13 | pass; **not tried there in a live session** |
| Python 3.9 | automated tests on Windows, Linux and macOS | pass; 3.10 and 3.11 were **not run** |

## Known gaps

- `hunt` has only been tried on small test agents. Nobody knows yet how often it finds something in a good agent, or how often a person finds a card unfair. It reads numbers by rule, in English, for durations and percentages only. It misses real mistakes on purpose when it is not sure, and a card can still be unfair, for example when the agent added up steps from several documents. That is why a person decides.
- Nobody has compared the skills with working without them. The live trials were single runs that show the skills work, not that they help.
- The skills have not run with a real Codex or Antigravity model.
- The guard recognises shell commands by pattern. It stops accidents, not someone who wants past it.
- `corpus lint` finds common wordings of hidden instructions, in English. It cannot show that documents are harmless. It does not read PDF or Office files.
- Multi-turn conversations are tested one answer at a time, with earlier turns supplied.
- There are no ready-made connectors for vector stores or frameworks. The agent is called from outside, so any works, but `chunks` needs an export.
