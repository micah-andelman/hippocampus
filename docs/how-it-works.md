# How Hippocampus works

```
memory folder + session transcripts  ->  index (SQLite full-text search)  ->  tools for Claude + the app
Claude  ->  memory_save  ->  memory folder + MEMORY.md        (with the inbox on: _inbox folder -> you approve)
```

Hippocampus reads files Claude Code already writes. It adds a search index, a
save tool that keeps MEMORY.md in step, an optional approval step and a way to
look at it all. It does not change how Claude Code
saves or loads memories.

## What Claude Code keeps

**Memories.** One markdown file per fact, with a name, a one-line description
and a type (`user`, `feedback`, `project` or `reference`). They can link to each
other with `[[wikilinks]]`.

**MEMORY.md.** The index. Each line points at one memory file. Claude Code loads
the first 200 lines or 25 KB of this file at the start of every session, and
reads the memory files themselves only when it decides to. A memory that is not
listed here is never loaded; a `MEMORY.md` that is too long is cut off without
warning. The health report flags both.

**Transcripts.** Every session is saved in full under
`~/.claude/projects/<project>/`.

## Which memory folder

By default Claude Code keeps one memory folder per project, at
`~/.claude/projects/<project>/memory/`, where a project is a git repository
(every folder inside it, and every worktree, shares one). If you set
`autoMemoryDirectory` in Claude Code's settings, every project shares the one
folder you name.

Hippocampus picks the folder in this order:

1. `--memory-dir` on the command line
2. the `HIPPOCAMPUS_MEMORY_DIR` environment variable
3. `autoMemoryDirectory` in Claude Code's settings
4. the folder chosen in Hippocampus's own settings (setup writes one when Claude Code is not installed)
5. for the tools Claude calls: the folder of the project the session runs in
6. for the app and the command line: the most recently changed folder

A project with no memories yet shows none. It never borrows another project's.
`hippocampus where` shows which folder is in use and lists the others.

## The index

`~/.hippocampus/index.db` is one SQLite file with full-text search over every
memory and the messages of the past sessions Claude Code still keeps (30 days by
default; its `cleanupPeriodDays` setting changes that). Tool calls, tool results and
system notes are left out; what you and Claude said is kept, up to limits that
only unusual sessions reach (the first 24,000 characters of a message, 20,000
messages a session, and a transcript line of 4 MB).

- It is rebuilt from your files, so moving it aside loses nothing.
- It follows your files: when a transcript is deleted, the next refresh removes its text from the index file too. A summary or repeat request the nightly read made from it stays.
- It refreshes itself: memories before every search, sessions every ten minutes while Claude is using the tools. `hippocampus index` does it on demand.
- Several Claude sessions can use it at once.
- Search matches words, with stemming (so "soldering" finds "soldered"), best matches first. It does not match meaning, which is why Claude is told to try a few phrasings.

Size and speed, measured with `python tools/bench.py` on a made-up history of
5,000 sessions (300,000 messages, 500 MB of transcripts): the first index took
about a minute and later refreshes about a second. The index is roughly 1.7
times the size of the text it covers. Searches for rare words are instant;
searches for words that appear in most messages take about 0.2 s at 150,000
messages.

## The tools Claude gets

| Tool | What it does |
|---|---|
| `memory_search` | Ranked search over memories and past sessions, with snippets |
| `memory_read` | One memory in full |
| `session_read` | A past session around a search hit |
| `memory_save` | Save a memory and its line in MEMORY.md (or queue it, with the inbox on) |
| `memory_review` | The health report |
| `skill_search` | The skills and commands you have that fit a task, with where they come from and when you last used them |
| `open_app` | Opens the app's window on your computer, when you ask Claude to show Hippocampus |

There are no hooks and nothing runs by itself. Claude calls these when it
judges they will help, or when you ask.

## Saving, and the optional inbox

`memory_save` writes the memory file and adds its line to `MEMORY.md` under the
section Claude names. Saving under an existing name replaces that memory and
keeps the old version in `~/.hippocampus/replaced`. Typing `/hippoignore` in a
chat tells Claude to save nothing from it; that is a request to Claude, not a lock.

With `hippocampus inbox on`, `memory_save` instead writes a file into `_inbox`
inside the memory folder. It is not a memory yet and Claude Code does not load
it. In the app you can edit the text,
choose the section and approve it, which moves it into the memory folder and
adds its line to `MEMORY.md`, or reject it, which moves it to
`~/.hippocampus/rejected`. A suggestion that replaces an existing memory keeps
the old version in `~/.hippocampus/replaced`.

A few things wait in the inbox whether or not it is on, because none of
them should become a memory without you: a save with no section to go under
(from the cloud in remote mode, or from the nightly read), and a cloud save for
a memory you also changed on your computer. A suggestion that would replace a memory shows
what would change, line by line.

Every replaced version stays in `~/.hippocampus/replaced`, in a folder for each
project that has its own memory folder. (Versions before 0.3.8 did not keep
projects apart; for those projects History no longer lists what they kept.) Open a memory in the
app and press **History** to compare them and put one back; the version it
replaces is kept too.

## The nightly read (optional)

Three commands ask a model anything: `hippocampus nightly`, and two parts of it
that you can run alone, `hippocampus patterns scan` (step 1) and
`hippocampus consolidate` (merging notes on one topic). They run your own `claude` command headless, with no tools and no saved session. `nightly`:

1. sorts finished sessions into kinds of task, so a request made in 3 sessions
   shows as a repeat and at 5 is suggested as a skill;
2. writes a line or two on what each recent session did (the Sessions tab, and
   under session hits in search);
3. notes memories from things you said that a later session would need. Each
   must begin its quote with words you typed and is saved like any other memory:
   straight in, ending with the quote and the date, or to the inbox if you turned
   it on (one you reject there is not offered again). It goes to the memory folder of
   the project the session ran in, or to your one shared folder;
4. merges notes that are one topic, unless the inbox is on (`consolidate`);
5. reads pairs of notes on the same subject and lists any that disagree.

Step 1 reads every session it has not sorted yet; steps 2 and 3 read the last 14
days. When each project has its own memory folder, steps 4 and 5 look at the most
recently changed one. Imported claude.ai conversations are not read.

Nothing runs it for you. Schedule it (cron, Task Scheduler, launchd) if you
want it every night.

## Conversations from claude.ai

`hippocampus import <export.zip>` reads the conversations from a claude.ai data
export (Settings, Privacy, Export data) and writes them under
`~/.hippocampus/imported`, where they are indexed like any session. Importing a
newer export adds what is new. The import uploads nothing.

## The health report

| It flags | Why it matters |
|---|---|
| Possibly stale | Nothing dated recently; project notes age fastest |
| Possible overlaps | Two memories on one topic can contradict each other |
| Notes that disagree | Found by the nightly read: two notes that say different things |
| Not listed in MEMORY.md | Claude never loads it |
| MEMORY.md points to missing files | A dead line using up the load limit |
| Broken links | A `[[link]]` to a memory that does not exist |
| MEMORY.md near the load limit | Past it, the end of the file is ignored |

A memory flagged as possibly stale that is in fact fine gets a **Still true**
button: it records today's date as the day you checked, and the flag goes.

## Settings

All optional.

| Environment variable | Meaning |
|---|---|
| `HIPPOCAMPUS_MEMORY_DIR` | Use this memory folder |
| `HIPPOCAMPUS_PROJECTS_DIR` | Where Claude Code's session transcripts are (default `projects` in Claude Code's folder) |
| `HIPPOCAMPUS_DATA_DIR` | Where the index and holding folders go (default `~/.hippocampus`) |
| `HIPPOCAMPUS_DESKTOP_CONFIG` | The Claude desktop app's `claude_desktop_config.json`, for `setup` and `doctor`, if it is somewhere unusual |
| `CLAUDE_CONFIG_DIR` | Where Claude Code's own folder is, if not `~/.claude` |
| `CODEX_HOME` | Where Codex (and the ChatGPT desktop app) keeps its settings, if not `~/.codex` |

The memory folder is plain markdown with wikilinks, so any text editor or
notes app can open it too.

## What it does not do

- It does not understand meaning; it matches words.
- It does not sync between computers.
- It reads Claude Code's memory and transcript files. Those formats are not a published standard and may change. Content it does not recognise is skipped, not guessed at.
