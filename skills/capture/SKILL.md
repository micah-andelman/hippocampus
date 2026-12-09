---
description: Review this session and queue anything worth remembering for the user's approval. Use when the user says "capture this session", "what should you remember from this", or asks to save what was learned before ending.
---

Look back over this session and find what a future session would need and could not work out from the files:

- facts about the user: their role, preferences, constraints, goals
- corrections they gave you, and approaches they confirmed worked
- decisions about ongoing work, with the reason
- pointers to outside resources (a dashboard, a ticket, a document)

Skip anything the code, the git history or an existing memory already records. Search first with `memory_search` so you do not duplicate a memory; when one exists and is now wrong or out of date, propose a replacement under the same name.

For each item, call `memory_propose` with:

- `name`: a short kebab-case slug
- `description`: one line that would let a future session judge whether it is relevant
- `type`: `user`, `feedback`, `project` or `reference`
- `body`: the fact. For `feedback` and `project`, add `**Why:**` and `**How to apply:**` lines. Write dates in full, never "yesterday" or "next week". Link related memories as `[[their-name]]`.
- `reason`: where it came from, such as what the user said

Propose a few good memories, not many weak ones. Then tell the user how many are waiting and that they can approve, edit or reject them in the Hippocampus app (`hippocampus ui`). Nothing you propose is a live memory until they approve it.
