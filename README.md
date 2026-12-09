# Hippocampus

See, search and review what Claude Code remembers about you.

![The brain view: every bright point is one memory, grouped into lobes by section](docs/brain.jpg)

Claude Code saves memories as small markdown files, then loads only a one-line index of them into each session. Over time the folder fills up and you lose track of what is in it, what has gone stale, and what Claude never loads at all. Hippocampus is a local app and a set of tools for Claude that fix that:

- **See it.** Four views of the same memories: a brain, a link graph, a timeline and a plain list.
- **Search it.** Claude gets a tool that searches your memories and every past session, so "we decided this three weeks ago" is findable.
- **Approve it.** Claude can suggest memories, and nothing it suggests becomes a memory until you approve it.
- **Keep it healthy.** A report of memories that look out of date, overlap, are missing from the index, or link to nothing.

Everything runs on your computer. It needs Python 3.10 or newer and nothing else: no packages, no account, no network.

## Try it in one minute

This opens the app on a made-up person's memories, so you can look around before pointing it at your own.

```
git clone https://github.com/micah-andelman/hippocampus
cd hippocampus
python run.py demo
```

On macOS and Linux the command is usually `python3`.

## Use it on your own memories

```
python run.py ui
```

It finds your memory folder by itself. If you have several (Claude Code keeps one per project by default), a picker in the top bar switches between them, and `python run.py where` lists them.

### Give Claude the search tools

Pick one.

**As a plugin** (needs [uv](https://docs.astral.sh/uv/)). In Claude Code:

```
/plugin install hippocampus --marketplace micah-andelman/hippocampus
```

On Windows with Smart App Control turned on, uv is blocked from running, so use the by-hand route instead.

**By hand**, from your clone:

```
claude mcp add --scope user hippocampus -- python /full/path/to/hippocampus/run.py serve
```

**Installed as a command:**

```
pipx install git+https://github.com/micah-andelman/hippocampus
claude mcp add --scope user hippocampus -- hippocampus serve
```

Start a new Claude Code session afterwards. Claude now has these tools:

| Tool | What it does |
|---|---|
| `memory_search` | Ranked keyword search over memories and past sessions |
| `memory_read` | Read one memory in full |
| `session_read` | Read a past session around a search hit |
| `memory_propose` | Queue a suggested memory for your approval |
| `memory_review` | The health report |

To have Claude suggest memories from a session, say "capture this session" (with the plugin, `/hippocampus:capture`). The suggestions wait in the app's Inbox.

### Getting Claude to actually search

Claude decides for itself when to call the tools. In a test on the demo data, a fresh session was asked 12 questions whose answers existed only in old conversations: it answered 9 with the tools and none without. Every miss was a case where it never searched; when it searched, it found the answer. If you want it to search more readily, add a line like this to your `CLAUDE.md`:

```
Before saying you don't know something about me or my earlier work, search with memory_search.
```

## The views

![A selected memory with its links, and the detail panel](docs/detail.jpg)

**Brain.** Each section of your `MEMORY.md` gets a region of the brain, in the order the sections appear: brain stem, frontal lobe, cerebellum, temporal lobe, parietal lobe, occipital lobe. The bright points are your memories. The faint points only draw the outline; they are not data. Click a point to read the memory and follow its links.

**Graph.** Memories that link to each other with `[[wikilinks]]` pull together. Bigger points have more links.

![The graph view](docs/graph.jpg)

**Timeline.** One lane per section, placed by the latest date each memory mentions. A red ring marks a memory that may be out of date.

![The timeline view](docs/timeline.jpg)

**List.** A sortable table, for when you just want to read.

**Inbox.** Suggested memories, each with Approve, Reject and an editable text box. Rejected ones are moved to a holding folder, not deleted. A suggestion that replaces an existing memory keeps the old version in holding too.

![The inbox](docs/inbox.jpg)

Keys: `1` to `4` switch views, `/` jumps to search, `Esc` closes the panel. Press Enter in the search box to search past sessions as well.

## How it works

```
memory folder + session transcripts -> index (SQLite full-text search) -> tools for Claude + the app
Claude -> memory_propose -> _inbox folder -> you approve -> memory folder + MEMORY.md
```

- **Memory folder.** By default `~/.claude/projects/<project>/memory/`, one per project, where a project is a git repository (every folder inside it shares one memory). If you set `autoMemoryDirectory` in Claude Code's settings so every project shares one folder, Hippocampus uses that. The tools Claude calls follow the project the session was started in, and a project with no memories yet shows none; it never borrows another project's.
- **Sections.** If your `MEMORY.md` is organised under `## headings`, those are the groups. If it is a flat list, memories are grouped by their type instead.
- **Index.** Lives in `~/.hippocampus/index.db` and is rebuilt from your files, so it is safe to move aside. `python run.py index` refreshes it. Several Claude sessions can use it at once.
- **Health report.** Flags memories that look out of date, overlap, are missing from `MEMORY.md` or link to nothing, and warns when `MEMORY.md` nears the 200 lines or 25 KB that Claude Code loads, past which the rest is silently ignored.
- **Obsidian.** The memory folder is plain markdown with wikilinks, so it opens as an Obsidian vault. The detail panel has an "Open in Obsidian" button.

Settings, all optional:

| Environment variable | Meaning |
|---|---|
| `HIPPOCAMPUS_MEMORY_DIR` | Use this memory folder |
| `HIPPOCAMPUS_DATA_DIR` | Where the index and holding folders go (default `~/.hippocampus`) |
| `CLAUDE_CONFIG_DIR` | Where Claude Code's own folder is, if not `~/.claude` |

## Privacy

- Nothing is sent anywhere. There is no network code apart from the local page talking to the local server.
- The app listens on `127.0.0.1` only. It refuses requests that another website tries to make to it from your browser, and anything that changes a file also needs a header only the app's own page sends. Other programs running under your account can still reach it, as they can your files.
- The search index holds the text of your past sessions in plain form, like the transcripts Claude Code already keeps. Anyone who can read your home folder can read it. If you paste secrets into sessions, they are in both.
- When Claude calls `memory_search` or `session_read`, the text it reads goes to Claude like anything else in your session. That text is marked as stored content to be read, not obeyed, but treat a memory folder you did not write yourself with the same care as any file you hand to Claude.
- Links (symlinks) inside the memory folder are ignored, so the tools only read and write real files in that folder.
- To keep a project's conversations out of the index, run `hippocampus exclude <part of its path>` (for example `hippocampus exclude client-work`). `hippocampus forget <session id>` removes one conversation, and `hippocampus exclude` with nothing after it lists what is left out. Both take effect at once and stay in force; neither touches the transcript files Claude Code keeps. If the list of exclusions ever becomes unreadable, indexing stops with an error instead of carrying on without it.
- Hippocampus never deletes a memory file.

## Limits

- Search matches words (with stemming, so "soldering" finds "soldered"), not meaning. Claude makes up for this by trying several phrasings.
- It reads Claude Code's memory files and session transcripts. Those formats are not a published standard and may change; unknown content is skipped, not guessed at.
- It is a single-user tool for your own machine.
- Size: on a made-up history of 5,000 sessions (300,000 messages, 500 MB of transcripts) the first index took about a minute and later refreshes about a second. The index file is roughly 1.7 times the size of the text it covers. Searches for rare words are instant; searches for words that appear in most messages slow down as the history grows (about 0.2 s at 150,000 messages). `python tools/bench.py` measures this on your machine.

## Development

```
python -m unittest discover -s tests
```

The tests use temporary folders and never touch real memories. They run on Linux, macOS and Windows.

## Credits

The idea of drawing a knowledge base as a brain made of points comes from [mindcorpus](https://mindcorpus.org/). Hippocampus is an independent project with its own code and is not affiliated with it, or with Anthropic.

## License

MIT. See [LICENSE](LICENSE).
