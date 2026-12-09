# Security

Hippocampus is a single-user tool for your own computer. This page says what it
stores, what it protects against, and what it does not.

## What is stored, and where

| What | Where | Notes |
|---|---|---|
| Your memories | Claude Code's memory folder | Hippocampus reads them, and writes only when you approve a suggestion |
| Suggested memories | `_inbox` inside the memory folder | Not loaded by Claude Code until approved |
| The search index | `~/.hippocampus/index.db` | The text of your memories and past sessions, unencrypted |
| Rejected and replaced memories | `~/.hippocampus/rejected`, `replaced` | Kept so nothing is ever deleted |
| What to leave out | `~/.hippocampus/exclude.json` | Projects and sessions excluded from the index |

Nothing is sent anywhere. There is no telemetry, no update check and no network
code beyond the app's page talking to the app on `127.0.0.1`.

The index is as sensitive as the transcripts Claude Code already keeps: anyone
who can read your home folder can read both. If you paste secrets into
sessions, they are in both. `hippocampus exclude <project>` and
`hippocampus forget <session id>` keep things out of the index; they do not
change Claude Code's own transcripts.

When Claude calls a search tool, the text it gets back goes to the model like
anything else in your session.

## What is protected

**Other websites cannot reach the app.** It listens on `127.0.0.1` only. It
checks the `Host` header, which stops DNS rebinding; it refuses data requests
that a browser marks as coming from another site (`Sec-Fetch-Site`, `Origin`);
and anything that changes a file needs a header that only the app's own page
sends.

**Stored text is not treated as instructions.** A memory or an old session can
contain text that reads like a command. Everything the tools return is marked
as stored text to be read, not obeyed, and Claude is told to say so if it sees
instructions that look planted. This lowers the risk; it cannot remove it. Treat
a memory folder you did not write yourself like any other file you hand to
Claude.

**Files stay inside the memory folder.** Memory names are reduced to plain
slugs, so a name cannot point outside the folder. Symlinks in the memory folder
and the inbox are ignored, and `MEMORY.md` is never written through one.

**Nothing becomes a memory without you.** `memory_propose` can only write to the
inbox. Approving is done by you, in the app.

**One project cannot see another's memories.** The tools use the folder of the
git repository the session runs in. A `.git` file is only believed if the
repository it names lists that folder back.

**Excluding fails safe.** If the exclusion list cannot be read, indexing stops
with an error. It never carries on as though nothing were excluded.

**Large or malformed files cannot exhaust the machine.** Suggested memories,
memory files, `MEMORY.md` and transcript lines all have size limits.

## What is not protected

- Other programs running under your account can read the index and reach the app, as they can your files.
- The index is not encrypted. Use disk encryption if the computer could be lost.
- Search is only as private as the model provider you already use with Claude Code.

## Reporting a problem

Please report security problems privately through GitHub's
"Report a vulnerability" button on the repository's Security tab, not in a
public issue. Say what you did and what happened; do not include memory or
session text.
