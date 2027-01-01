A RAG agent can give you a wrong answer that sounds completely right.

It can miss the right document, invent a detail, or show someone text they should never see. And the answer still reads well, so nobody notices.

So I built rag-groundwork, a plugin for AI coding assistants that helps you build RAG agents and then tests whether you can trust them.

How it works:

🔹 12 skills guide the work, from first idea to production monitoring
🔹 6 AI reviewers check it without seeing the conversation that produced it
🔹 A Python engine scores the agent on 20 metrics, then says pass or fail
🔹 A guard steps in if the assistant tries to edit the tests or limits

My favourite part is the held-out questions, which are kept aside so nobody tunes on them. The demo agent passes its everyday tests, then fails the release check, because it answered a question it should have declined.

That is exactly the kind of mistake I want to catch before users do.

I've tested it in Claude Code, and it's built to support Codex and Antigravity too. The approach draws on two open-source projects, Elephant-Goldfish Model and gstack.

How do you check that your RAG agent is telling the truth?

#RAG #GenerativeAI #AIAgents #LLM #Python
