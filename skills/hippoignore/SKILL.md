---
description: Keep this conversation out of Hippocampus. Its search index leaves the chat out, and nothing from it is saved as a memory. The user runs this; never invoke it yourself.
disable-model-invocation: true
---

The user has asked for this conversation to be kept out of Hippocampus. Typing this command is itself the marker: Hippocampus finds it in the transcript and leaves the whole conversation out of its search index, including what was said before the command and anything said after it. If it was indexed already, it is removed the next time the index refreshes.

For the rest of this conversation:

- Do not save anything from it as a memory. Do not call `memory_propose`, and do not write or edit files in the memory folder or `MEMORY.md`, even if the user would usually want something remembered. If they ask you to remember something here, say that this chat is set to be left out and ask whether they want an exception for that one fact.
- If you already saved or proposed a memory earlier in this conversation, tell the user which ones, so they can keep, edit or remove them. Do not delete them yourself.
- You can still search existing memories and past sessions with Hippocampus's tools; this only stops this chat from being kept.

Reply with one short line confirming it, such as: "This chat will be left out of Hippocampus: not searchable later and nothing saved to memory." Then continue with whatever the user asks.
