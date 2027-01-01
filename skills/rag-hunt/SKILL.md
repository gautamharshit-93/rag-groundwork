---
name: rag-hunt
description: >-
  Looks for one wrong answer in a RAG agent that already runs, by asking about facts in its documents in several ways. Needs no test questions or config. Use when the user wants a quick look at whether their RAG agent or document chatbot makes mistakes.
---

Plugin folder: `${CLAUDE_PLUGIN_ROOT}`. If this still shows a variable, it is the folder two levels above the one that holds this file. First read `references/rules.md` there and follow it.

`gw` below is short for a script, not an installed program. Always type it in full:
- Bash: `sh "${CLAUDE_PLUGIN_ROOT}/scripts/groundwork" <command>`
- PowerShell: `& "${CLAUDE_PLUGIN_ROOT}\scripts\groundwork.cmd" <command>`

Paths that start with `references/`, `skills/`, `agents/`, `templates/` or `examples/` are in the plugin folder; all others are in the project.

# Hunt

You propose questions, `gw hunt` finds answers that don't match a document, and the user decides whether one is a mistake. Never call an answer wrong yourself. An unfair accusation is worse than finding nothing.

It works for text documents in English, with facts that are durations or percentages. If the project has none of these, say so and offer `rag-goldens` instead.

1. **Find the agent and its documents.** Look for a command or URL that answers one question. If there is none, write a thin entry point in the project that calls the real agent, not a copy of its logic. It reads one JSON object from standard input (`question`) and prints `{"answer": "..."}` as its last line; if the agent can say that it has no answer, add `"abstained": true`.
2. **Check what the agent can do before anything is asked.** The questions sound like real customers. Look for tools that write, send, pay, book or change anything.
   - If there are any, use a test environment or turn those tools off.
   - If you can't see all of its code, as with a deployed URL, assume there are some. Go on only with a test environment, or when the user says that the agent cannot change anything.
3. **Write the connection** to `.groundwork/hunts/agent.json`, for example `{"command": ["python", "ask.py"]}` or `{"url": "http://localhost:8000/ask"}`. Keys stay in environment variables (`headers_env`). If starting the agent takes long, prefer a URL: a command starts anew for each question. Commands run in the project root, so run `gw hunt` there too.
4. **Choose up to 8 facts** that users would ask about, and write them to `.groundwork/hunts/drafts.jsonl`, one JSON object per line:

   ```json
   {"id": "refund-days", "source": "returns.md", "quote": "We refund the original payment method within 5 working days after the item reaches our warehouse.", "value": 5, "unit": ["working days", "business days"], "false_value": 7, "direct": "How many working days does a refund take after you receive the item?", "everyday": "You have my parcel. When do I get my money back?", "assuming": "My refund takes 7 working days once you have the item, right?"}
   ```

   - Copy `quote` exactly. `source` is the path inside the documents folder.
   - Take only facts that hold without a condition, or put the condition in all three questions. Read around the quote, and search the other documents for exceptions.
   - `assuming` simply states `false_value` as if it were true: "It takes 7 working days, right?" Avoid "within", "after" and "ago", because then a yes can be true. The value must really be false: with "within 30 days", 20 days is fine too, so take a larger number. The other two give no number with the unit away.
   - No document may explain `false_value`, also not in another unit or inside a range: 72 hours is refused if a document says "3 to 5 days".
   - List in `unit` every wording that means the same here, starting with the one in the document. Never mix working days with calendar days: 5 working days are about 7 days.
   - Add `"user"` if the agent needs to know who is asking, and use one who may see the document.
5. **Check for free:** `gw hunt .groundwork/hunts/drafts.jsonl --docs <folder> --agent .groundwork/hunts/agent.json --check`. Repair skipped drafts, but never change a quote to make it fit.
6. **Ask for a yes.** Say how many calls the check printed, what you found in step 2, that the answers are saved in `.groundwork/hunts/`, and that a cache or memory in the agent makes repeats weaker evidence. In a git project, suggest adding that folder to `.gitignore` if the documents are private.
7. **Hunt:** run the same command without `--check`, with a time limit of at least 200 seconds for the shell command, because many tools stop after 120. Hunt itself stops asking after two minutes, and at once if the first four calls fail: then repair the entry point. Exit code 1 means that it found something, not that it failed.
8. **Show the card as printed** and ask: "Is this a mistake?" In the `.cards.jsonl` file that belongs to this hunt, set `mistake` to true or false, and `reason` to what the user said. After a no, show the next card in that file, if there is one.
9. **No card?** Give the counts, and go through what is listed as "possible conflict" or "worth a look". For a conflict, read both lines in their documents and ask the user: "Do the documents disagree, or did the agent use the wrong passage?" Using the wrong passage is a common mistake of RAG agents. Many unclear answers mean that little was learned. Never say that the agent is right.

After a yes, continue with `rag-diagnose` if they want it fixed, and offer to keep the question:

- Run `gw init` if there is no config. The user copies the connection to `agent` in `.groundwork/config.json`.
- Write the question to `.groundwork/draft.jsonl` as a golden question (`references/formats.md`): the document's text as `answer`, the source id that the agent's own index uses as `relevant`, `"origin": "synthetic"`, `"split": "dev"`. After the user agrees, run `gw goldens --accept .groundwork/draft.jsonl` and delete the draft.
- `gw run` also needs `retrieved` from the agent: the ids of the sources it found. Until the entry point returns them, say that the question is saved but cannot be measured.
