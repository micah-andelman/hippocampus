# Security

Hippocampus is a single-user tool for your own computer. This page says what it
stores, what it protects against, and what it does not.

## What is stored, and where

| What | Where | Notes |
|---|---|---|
| Your memories | Claude Code's memory folder | Hippocampus reads them. It writes there when Claude saves a memory (unless the inbox is on), when you approve a suggestion, and when you add or edit a memory in the app |
| Suggested memories | `_inbox` inside the memory folder | Not loaded by Claude Code until approved |
| The search index | `~/.hippocampus/index.db` | The text of your memories and past sessions, unencrypted |
| Rejected and replaced memories | `~/.hippocampus/rejected`, `replaced` | Kept so nothing is ever deleted |
| What to leave out | `~/.hippocampus/exclude.json` | Projects and sessions excluded from the index |
| Imported claude.ai conversations | `~/.hippocampus/imported` | Only if you run `hippocampus import`; indexed like sessions, never uploaded |
| The nightly read's results | `~/.hippocampus/digest.json`, `patterns.json`, `contradictions.json` | Only if you run `hippocampus nightly`: session summaries, repeat requests, pairs of notes that disagree |

Nothing is sent anywhere unless you turn on one of the two optional things
below. There is no telemetry, no update check and no network code beyond the
app's page talking to the app on `127.0.0.1`.

**Optional nightly read (only when you run `hippocampus nightly`).** It gives text to
your own `claude` command, run headless with no tools and without saving a
session, so it goes where your Claude Code chats already go: the prompts you
typed in recent sessions and the opening of Claude's last reply (for summaries,
repeat requests and draft memories), and the text of notes on the same subject
(to find ones that disagree). A memory it writes is kept only if it quotes
words you really typed, ends with that quote and the session's date, and is
saved the way Claude's own saves are: straight into memory, or into the inbox
if you turned that on. Hippocampus never starts it; schedule it yourself
if you want it.

**Optional remote mode (off unless you set it up).** It exists only so Claude Duet and claude.ai, which run
in the cloud, can use your memories ([`remote/README.md`](remote/README.md)). If you choose it, it copies your
memory notes (never transcripts, never the index) to a Cloudflare Worker on your own account.
Access to it needs your passphrase and comes only through Claude sites you list; failed passphrases are
limited, and everything it returns is marked as stored text, not instructions. A note that looks as if it
holds a password, key or token is not uploaded, and the app says which. Session summaries from the nightly
read are uploaded only if you turn that on. A note saved from the cloud that cannot be placed, or that you
also changed on your computer, waits in the inbox; it never writes over your copy.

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

**You choose whether saves wait for you.** By default `memory_save` writes a
memory straight into the memory folder and its line into `MEMORY.md`, the way
Claude Code's own memory does; a memory it replaces is moved to the holding
folder, not deleted. With `hippocampus inbox on`, saves only go to the inbox and
nothing becomes a memory until you approve it in the app. `/hippoignore` asks
Claude not to save anything from that chat; it is an instruction to Claude, not
a lock.

**Only you can delete.** The app's Delete removes a memory, its `MEMORY.md` line
and its holding copies for good, but only after a second confirmation: the
first press returns a one-use token that expires in five minutes, and the
delete is refused without it or if the file changed. Like every change in the
app, it needs the app's own request header. The MCP tools have no way to delete.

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
