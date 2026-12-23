# Troubleshooting

Start here:

```
hippocampus doctor
```

Each line is `ok`, a `note` (works, but worth knowing) or `FAIL`, with the fix
printed underneath. This page explains each one.

## What doctor checks

| Line | If it is not ok |
|---|---|
| **Python** | You need 3.10 or newer. Install it from python.org. |
| **Search engine** | This Python was built without SQLite full-text search. The python.org builds include it. |
| **Memory folder** | It does not exist yet. Claude Code creates it the first time it saves a memory. Without Claude Code, run `hippocampus setup`, which makes `~/Hippocampus/memory`. |
| **MEMORY.md** | Missing: Claude loads no memories; ask Claude to rebuild it from the files. Too long: shorten the one-line hooks or merge entries. |
| **Claude Code** | The `claude` command was not found. The app still works; the search tools need it. |
| **Search tools** | Not connected, connected the way versions before 0.3.8 did (which could run code from the open project), connected to a copy that has moved, or the server will not start. Run `hippocampus setup`; doctor prints the exact command for each case. |
| **Exclusions** | The list of what to leave out is damaged. Indexing stops until it is repaired, so nothing you excluded gets indexed by mistake. Open the file doctor names and fix or move it. |
| **Index** | Not built, or old. Run `hippocampus index`. |
| **App** | Another program is using port 8377. Start the app with `hippocampus ui --port 8378`. |

## Common questions

**`hippocampus` is not recognised as a command.**
Python's scripts folder is not on your PATH. Reinstall Python with "Add
python.exe to PATH" ticked, or start Hippocampus through Python, as below.

<a id="start-it-through-python"></a>
**Starting Hippocampus through Python.**
Ask pip where it is, from your home folder (`python3` on macOS and Linux):

```
cd ~
python -m pip show hippocampus-memory
```

Take the folder after `Location:` and type this wherever a guide says
`hippocampus`, with that folder in place of `LOCATION`:

```
python -E -X utf8 "LOCATION/hippocampus/launch.py" doctor
```

Do not use `python -m hippocampus` inside a project: Python then looks in that
project's folder first, and runs a file there if the name fits.

**The brain looks flat, with no glow or folds.**
The app draws the brain with WebGL, which every current browser has. If the
graphics driver has it switched off, Hippocampus falls back to a plainer
drawing and everything else works the same. To use the plain drawing on
purpose (on a slow machine, say), run `hippocampus ui --tab`, which opens the app
in your browser. Then add `?plain` to the end of the address in that tab and
press Enter. The address works only in a browser that Hippocampus opened.

**Windows says "An Application Control policy has blocked this file".**
Smart App Control sometimes blocks the small `hippocampus` launcher that pip
creates. Python itself is allowed, so [start it through
Python](#start-it-through-python). Setup already connects Claude Code and the
desktop launcher through Python, so those keep working.

**Claude does not use the tools.**
The tools load when a session starts, so start a new one after setup. Type
`/mcp` in Claude Code: `hippocampus` should be listed as connected. Claude also
decides for itself when to search. To make it search more readily, run
`hippocampus setup` and say yes to the `CLAUDE.md` line, or simply ask: "search
my past sessions for …".

**The app shows no memories, or the wrong ones.**
Run `hippocampus where`. Claude Code keeps one memory folder per project unless
you set a shared one, and the app opens the most recently changed. Use the
picker in the top bar, or `hippocampus --memory-dir <folder> ui`.

**Search does not find something I know I said.**
Search matches words, not meaning: try the distinctive words you would have
used. Headless runs (`claude -p`) are not indexed. A session from the last few
minutes may not be indexed yet; `hippocampus index` picks it up.

**A memory I saved or approved does not show up in Claude.**
Claude Code reads `MEMORY.md` when a session starts. Start a new session.

**The plugin's server will not start on Windows.**
The plugin runs through uv, which Smart App Control blocks. Use
`pip install hippocampus-memory` and `hippocampus setup` instead.

**I moved or renamed the folder I cloned.**
The connection and the launcher still point at the old place. Run
`python run.py setup` from the new one.

**I want to start the index again.**
Move `~/.hippocampus/index.db` aside and run `hippocampus index`. Nothing is
lost; it is rebuilt from your files.

## Reporting a bug

Open an issue with the output of `hippocampus doctor` and what you did. Doctor
prints folder paths and nothing from inside your files; change anything in the
paths you would rather not share. Do not paste memory or session text.
