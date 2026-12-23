# Security

Hippocampus is a single-user tool for your own computer. This page says what it
stores, what it protects against, and what it does not.

## What is stored, and where

| What | Where | Notes |
|---|---|---|
| Your memories | Claude Code's memory folder | Hippocampus reads them. It writes there when Claude saves a memory (unless the inbox is on), when you approve a suggestion, and when you add or edit a memory in the app |
| Suggested memories | `_inbox` inside the memory folder | Not loaded by Claude Code until approved |
| The search index | `~/.hippocampus/index.db` | The text of your memories and past sessions, unencrypted |
| Rejected and replaced memories | `~/.hippocampus/rejected`, `replaced` | Old versions, kept so an edit or a rejection can be undone, in a folder for each project that has its own memory folder. Deleting a memory in the app deletes its old copies here too, except copies that versions before 0.3.8 kept for such a project: those lie loose in `replaced` and `rejected`, and you can delete them by hand |
| What to leave out | `~/.hippocampus/exclude.json` | Projects and sessions excluded from the index |
| Your favourite skills | `~/.hippocampus/skills.json` | The names of the skills you starred |
| Settings | `~/.hippocampus/settings.json`, `window.json` | Whether the inbox and summary sharing are on, the memory folder if you chose one, and the window's size |
| Your answers in Health | `~/.hippocampus/kept-apart.json` | Names of notes you said to keep apart |
| The app window's browser profile | `~/.hippocampus/window` | A small profile for Chrome, Edge, Chromium or Brave, used only by the app's window. It holds the window's cookie |
| Remote mode | `~/.hippocampus/remote.json`, `sync.json`, `remote-pushed.json`, `push-wanted` | Only if you set it up: which Cloudflare store to use, what the last sync did, and note names with fingerprints of their text |
| Imported claude.ai conversations | `~/.hippocampus/imported` | Only if you run `hippocampus import`; indexed like sessions. Never uploaded, and the nightly read skips them. What Claude finds in them with a search goes to the model |
| The running app's key | `~/.hippocampus/app-key.json` | Lets a second launch open the app that is already running. Removed when the app stops |
| The nightly read's results | `~/.hippocampus/digest.json`, `patterns.json`, `contradictions.json`, `consolidate.json` | Only if you run `hippocampus nightly` (or one of its parts): session summaries, repeat requests with the start of what you typed, pairs of notes that disagree, and which groups of notes were already compared |

Nothing is sent anywhere unless you use one of the two optional things
below. There is no telemetry and no update check. The package does contain the
code for both options; it does nothing until you use them. Otherwise the only
traffic is the app's page talking to the app on `127.0.0.1`.

**Optional reads by your own Claude (only when you run `hippocampus nightly`,
`hippocampus consolidate` or `hippocampus patterns scan`).** They give text to
your own `claude` command, run headless with no tools and without saving a
session, so it goes where your Claude Code chats already go:

- `nightly` sends prompts you typed and the opening of Claude's last reply, from
  the sessions of the last 14 days (for summaries and draft memories). To find
  repeat requests it sends the start of up to 8 prompts from each session it has not sorted
  yet, however old: the first run covers every session Claude Code still keeps.
  It covers all your projects except excluded ones. It also sends the
  names and descriptions of your notes and installed skills, and the opening of
  notes on the same subject (to find ones that disagree).
- `consolidate` sends the full text of notes that look like one topic, so Claude
  can say which belong together and write the merged note. `nightly` runs this
  too, unless the inbox is on.
- `patterns scan` sends only the part of `nightly` that finds repeat requests.

A memory `nightly` drafts is kept only if the first 50 characters of its quote
are words you really typed; the rest of the quote and the note are Claude's and are not
checked. It ends with that quote and the session's date. It goes to the memory folder
of the project the session ran in, or to your one shared folder, and is saved the way Claude's own saves are: straight into memory, or into the inbox
if you turned that on. Hippocampus never starts it; schedule it yourself
if you want it.

**Optional remote mode (off unless you set it up).** It exists only so Claude Duet and claude.ai, which run
in the cloud, can use your memories ([`remote/README.md`](remote/README.md)). If you choose it, it copies the notes
of one memory folder, its `MEMORY.md` and its health report (never transcripts, never the index) to a Cloudflare
Worker on your own account. When each project has its own folder, that is the folder the first sync used; it is
written in `remote.json`, and other projects are not uploaded. A project on your exclude list is not uploaded.
Access to it needs your passphrase and comes only through Claude sites you list; after 8 wrong
passphrases in an hour, sign-in pauses. That count is not exact: many guesses sent at the same moment can all get
through, so use a long random passphrase. A note that matches a short list of patterns for passwords, keys and tokens is not
uploaded, and the app says which. The list misses many kinds of secret, and `MEMORY.md`, session summaries
and the health report are uploaded without that check, so do not rely on it: keep secrets out of your notes.
Memories the server sends to Claude are marked as stored text, not instructions. Session summaries from the
nightly read are uploaded only if you turn that on. A note saved from the cloud that cannot be placed, or that
you also changed on your computer, waits in the inbox; it never writes over your copy. Deleting, excluding or
forgetting something here changes the cloud copy at the next upload, not at once. `remote/README.md` says how to
erase the cloud copy.

The index is as sensitive as the transcripts Claude Code already keeps: anyone
who can read your files can read both. If you paste secrets into sessions, they
are in both.

`hippocampus exclude <project>`, `hippocampus forget <session id>` and
`/hippoignore` take a chat out of the index, and take its summary and your
prompts out of the nightly read's results. The words are cleared from the index
file, not only hidden from search. If another program has the index open at that
moment, the last of them are cleared at a later refresh. The same happens when
you edit or delete a memory, or when Claude Code deletes an old transcript; in
that last case the session's summary and its place in your repeat requests
stay. These commands do not change
Claude Code's own transcripts, your backups, an imported copy of the chat,
memories already made from it, or the name given to a kind of request it was
part of.

When Claude calls a search tool, the text it gets back goes to the model like
anything else in your session.

## What is protected

**Other websites cannot reach the app.** It listens on `127.0.0.1` only. It
checks the `Host` header, which stops DNS rebinding; it refuses data requests
that a browser marks as coming from another site (`Sec-Fetch-Site`, `Origin`);
and anything that changes a file needs a header that only the app's own page
sends. It also refuses to be shown inside another site's page.

**The app answers only the window it opened.** Each start makes a new random
key. The window Hippocampus opens gets it as a cookie, and without that cookie
the app gives out no memories and accepts no changes. Opening the app again
ends the session before it. On macOS and Linux the data folder can be opened
only by your own account.

**The open project cannot run code through Hippocampus.** Claude Code starts the
tools inside whatever project is open. `hippocampus setup` registers a command
that loads Hippocampus and Python's own library from where they are installed.
Other programs (`claude`, `npx`, the browser) are looked up outside the project
and started in the data folder. This covers the command that setup registers;
`python -m hippocampus` typed inside a project can still load a file from it.

**Stored text is not treated as instructions.** A memory or an old session can
contain text that reads like a command. When Claude searches, or opens a memory
or an old session, the reply starts with a line saying it is stored text to be
read, not obeyed. So does the health report. One reply holds names and
descriptions from your notes without that line: the list of matching notes when
a save is held back. Claude is told once, for all the tools, not to follow instructions
in what they return and to say so if some look planted. This lowers the
risk; it cannot remove it. Treat a memory folder you did not write yourself like any other file you hand to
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
app, it needs the app's own request header and cookie. The MCP tools have no way to delete.

**The tools show one memory folder, but search every project's sessions.**
By default Claude Code keeps a memory folder for each project, and the tools use
the folder of the git repository the session runs in, not another project's. If
you chose one shared folder, every project uses that one. This is about what the
tools return: Claude Code itself can read any file you let it. A `.git` file is only believed if the repository it names lists that folder
back. Past sessions are different: one index covers every project, so Claude working in one project can find what was
said in another. Use `hippocampus exclude <project>` for work that must not turn
up elsewhere.

**Excluding fails safe.** If the exclusion list cannot be read, indexing stops
with an error. It never carries on as though nothing were excluded.

**Large files have limits, with one exception.** Suggested memories, memory
files, `MEMORY.md` and transcript lines all have size limits. The exception is
`hippocampus import`: it reads the whole export into memory and accepts up to
200 MB of conversations, so import only an export you downloaded yourself.

## What is not protected

- Other programs running under your account can read the index and reach the app, as they can your files.
- Administrators of the computer can read everything here.
- Other accounts on a shared computer: on macOS and Linux file permissions keep them out of the data folder, and
  on Windows the permissions of your user folder do. Your memory folder and transcripts keep the
  permissions Claude Code gave them; only `~/Hippocampus/memory`, which setup makes when Claude Code is not
  installed, is made private. The app's key keeps other accounts out of the running app, with one gap on macOS:
  the app opens with a one-use address, which another account can see for a moment in the list of running
  programs. If it gets there first, your own window says it is locked, and opening the app again shuts
  the other one out. On Linux the app checks which account is asking and refuses the address to any other.
- The index is not encrypted. Use disk encryption if the computer could be lost.
- What a search returns goes to the company behind the app that asked: Anthropic (or the provider you set up) for
  Claude Code and the Claude desktop app, and OpenAI if you connect ChatGPT or Codex.

## Reporting a problem

Please report security problems privately through GitHub's
"Report a vulnerability" button on the repository's Security tab, not in a
public issue. Say what you did and what happened; do not include memory or
session text. You will get a reply within 10 days.
