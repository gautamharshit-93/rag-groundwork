# RAG agent design standard

A design passes when an engineer who was not in the room can build the agent and tell whether it works, without having to make a design decision. Give a number or a named choice wherever one exists. A section that does not apply says so and why.

1. **Problem and users.** Who asks, real example questions, what they do with the answer, what a wrong answer costs.
2. **Why RAG.** What simpler options were tried or ruled out: plain search, the whole corpus in the prompt, a database query, a fixed pipeline without an agent.
3. **Corpus.** Sources, owners, formats, size, languages, how often it changes, duplicates and contradictions, what is missing.
4. **Access.** Who may see which documents, and where in the pipeline that is enforced. Filtering must happen before text reaches the model.
5. **Ingestion and chunking.** Parsing of tables, scans and code; chunk boundaries and why; metadata; stable source ids; what happens on update and delete.
6. **Retrieval.** Method (keyword, vector, both), embedding model, filters, reranking, `k`, how much reaches the model.
7. **Agent loop.** Tools and their descriptions, when it searches or does not, how it splits multi-step questions, limits on steps, time and cost, what happens when a limit is hit.
8. **Grounding.** How answers cite sources, how conflicts and old documents are handled, when the agent must decline and what it then says.
9. **Untrusted text.** What a hostile document could make the agent do, and what stops it. Text can enter through the corpus, tools and the user.
10. **Evaluation.** Golden questions and their origin, metrics and limits, how the judge is checked, what result would change the design.
11. **Operations.** What is logged for each answer, freshness, re-indexing and rollback, what happens when search or the model is down, privacy of logs.
12. **Alternatives.** At least one other design, with the concrete reason it lost.
13. **Open questions.** Each with an owner.
