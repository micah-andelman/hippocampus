---
description: Review this session and save anything worth remembering. Use when the user says "capture this session", "what should you remember from this", or asks to save what was learned before ending.
---

Look back over this session and find what a future session would need and could not work out from the files:

- facts about the user: their role, preferences, constraints, goals
- corrections they gave you, and approaches they confirmed worked
- decisions about ongoing work, with the reason
- pointers to outside resources (a dashboard, a ticket, a document)

Skip anything the code, the git history or an existing memory already records. Search first with `memory_search` so you do not duplicate a memory; when one exists and is now wrong or out of date, save the new version under the same name.

For each item, call `memory_save` with:

- `name`: a short kebab-case slug
- `description`: one line that would let a future session judge whether it is relevant
- `type`: `user`, `feedback`, `project` or `reference`
- `body`: the fact. For `feedback` and `project`, add `**Why:**` and `**How to apply:**` lines. Write dates in full, never "yesterday" or "next week". Link related memories as `[[their-name]]`.
- `section`: the `MEMORY.md` heading to file a new memory under (not needed when replacing one)
- `reason`: where it came from, such as what the user said

Save a few good memories, not many weak ones. Then tell the user, in a short list, what you saved. If the user has the approval inbox turned on, the tool says so and they wait there instead; tell the user they can approve them in the Hippocampus app (`hippocampus ui`).

If the user typed /hippoignore in this conversation, save nothing and say so.
