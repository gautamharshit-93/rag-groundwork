# Handling findings

Severity:

- **Blocker**: users get wrong, leaked or invented answers, or the thing cannot be built as written.
- **Major**: likely failure, or a decision left to the builder.
- **Minor**: worth knowing. Does not hold anything up.

Give each finding exactly one disposition:

- **Fix**: it is right. State the exact change.
- **Contest**: it is wrong. Cite evidence the reviewer could have read: a file and line, or a measurement. "It was intentional" is not evidence.
- **Ask**: it depends on something only the person knows.
- **Note**: a minor point, recorded and left.

Do not change a severity; contest it instead. Never contest "I could not follow this": if a fresh reader got lost, the text needs work.

A reviewer that failed or returned nothing did not review. Retry once, then list it as **not run**. It never counts as "no findings".
