# Installing Hippocampus

Written for someone who has not used a terminal before. If you have, the short
version is at the bottom.

The whole thing takes about five minutes, most of it waiting for Python to
install if you do not have it yet.

## The easy way: let Claude do it

If you already use Claude Code, you do not need the steps below. Open Claude
Code (or the Code tab of the Claude desktop app), paste this, and press Enter:

```
Install Hippocampus on this computer for me, start to finish. It is the
hippocampus-memory package on PyPI (source: github.com/micah-andelman/hippocampus).
Run every command yourself and do not ask me to type anything in a terminal. If
it is already installed, upgrade it.

1. Look for Python 3.10 or newer: try "python3 --version", "python --version"
   and, on Windows, "py -3 --version". The python3 that comes with macOS is
   often 3.9, which is too old.
2. If uv is installed ("uv --version"), or there is no Python 3.10 or newer,
   use uv: it needs no password and brings its own Python. If uv is missing,
   ask me once, "Hippocampus needs Python. OK to install it with uv?", and when
   I say yes install it: "curl -LsSf https://astral.sh/uv/install.sh | sh" on
   macOS or Linux, "winget install --id=astral-sh.uv -e" on Windows. Then run
   "uv tool install --upgrade hippocampus-memory".
3. Otherwise (Python 3.10 or newer, no uv): "pipx install hippocampus-memory" or
   "pipx upgrade hippocampus-memory" if pipx is there, else
   "python3 -m pip install --user --upgrade hippocampus-memory". If pip refuses
   with "externally-managed-environment", do step 2 instead.
4. Find the command that now runs it: "hippocampus", or its full path (the
   folder "uv tool dir --bin" prints, or ~/.local/bin), or
   "python3 -m hippocampus". That is HIPPO below.
5. Run "HIPPO setup --yes", then "HIPPO doctor". If doctor reports a problem,
   fix it and run doctor again until it is clean.
6. Start the app in the background with "HIPPO ui --auto-exit" so I see it.
7. Finish with a short summary: where the app is now (setup prints it), that
   /openhippo opens it from Claude Code, that I must quit and reopen the Claude
   desktop app if setup connected it, and, if setup said my memory is empty,
   the request it printed for me to paste into a Claude chat, word for word.
```

Claude asks before each command it runs; say yes. If you have no Python, it
asks once and installs it for you. When it finishes, Hippocampus is on your
desktop (on a Mac: in Applications, with a link on the desktop; on Linux: in
your app menu) and the app is open. Start a new Claude Code session afterwards
so it picks up the search tools and the `/openhippo` command, and quit and
reopen the Claude desktop app if you use it.

If you mostly use Claude's chat app, Hippocampus starts empty: what the chat
app remembers about you is kept by Claude, not on your computer. Setup prints a
short request to paste into a chat (the empty app shows it too, with a Copy
button), and Claude saves what it knows about you as memories.

If you would rather do it yourself, or do not have Claude Code yet, carry on.

## What you need first

**Python 3.10 or newer.** Hippocampus is written in Python and, once
installed, runs on nothing beyond what Python ships with.

**Claude Code, if you want Claude to search.** The app (the brain, the list,
the health report) works without it. The search tools are for Claude Code, so
they need it installed and signed in.

**Memories to look at.** If you have used Claude Code for a while you already
have them. If you have not, `hippocampus demo` shows the app on a made-up
person so you can see what it does.

## Step 1: open a terminal

- **Windows:** press the Windows key, type `PowerShell`, press Enter.
- **macOS:** press Cmd+Space, type `Terminal`, press Enter.
- **Linux:** open your terminal app.

You type a line, press Enter, and read what comes back.

## Step 2: check Python

Type this and press Enter:

```
python --version
```

On macOS and Linux, try `python3 --version` if that says the command is not
found. You want to see `Python 3.10` or a higher number.

If Python is missing or older:

- **Windows:** install it from [python.org/downloads](https://www.python.org/downloads/). On the first screen of the installer, tick **Add python.exe to PATH**. Then close PowerShell and open it again.
- **macOS:** install it from [python.org/downloads](https://www.python.org/downloads/).
- **Linux:** use your package manager, for example `sudo apt install python3 python3-pip`.

## Step 3: install

Hippocampus installs with [pipx](https://pipx.pypa.io), which keeps it in an
environment of its own so it cannot clash with your other Python packages.
First get pipx:

- **Windows:** `python -m pip install --user pipx`, then `python -m pipx ensurepath`.
- **macOS:** `brew install pipx`, then `pipx ensurepath`.
- **Linux:** `sudo apt install pipx` (or your package manager's equivalent), then `pipx ensurepath`.

Close the terminal and open a new one, then:

```
pipx install hippocampus-memory
```

Check it worked:

```
hippocampus --version
```

If that says the command is not found, open a new terminal so the PATH change
from `ensurepath` takes effect.

If Windows says an Application Control policy blocked the file, Smart App
Control has stopped the launcher pipx made. Install with plain pip instead,
`python -m pip install hippocampus-memory`, and everywhere this guide says
`hippocampus`, type `python -m hippocampus`. Plain pip works on any system
where pipx is not wanted; on macOS and Linux it may be `pip3`.

## Step 4: setup

```
hippocampus setup
```

Setup has four steps. Each one says what it will change before it does it, and
you can answer no to any question.

| Step | What it does | What it changes |
|---|---|---|
| 1. Memory folder | Finds where Claude Code keeps your memories | Nothing |
| 2. Search tools | Connects the tools to Claude Code, the Claude desktop app and ChatGPT (desktop app and Codex): whichever you pick | One entry in each app's settings; the old settings file is kept beside it |
| 3. Index | Reads your past sessions so they can be searched | Creates `~/.hippocampus/index.db` |
| 4. Optional | Hippocampus where you open apps (the desktop; Applications on a Mac, with a desktop link; the app menu on Linux), and one line for your `CLAUDE.md` | Only what you say yes to |

Step 3 takes a few seconds for most people and about a minute if you have
thousands of sessions. The first time, it reads everything; after that it only
reads what changed.

The `CLAUDE.md` line is: *Before saying you don't know something about me or my
earlier work, search with memory_search.* Claude decides for itself when to
search; this makes it search more readily. It is off unless you say yes.

**Which apps.** Setup finds which of these you have and asks only when there is
more than one. Pressing Enter connects the Claude ones; ChatGPT is connected
only when you pick it, because what the tools return then goes to OpenAI.

| App | Where setup adds it | Then |
|---|---|---|
| Claude Code | `claude mcp add --scope user` | New sessions have the tools |
| Claude desktop app | its `claude_desktop_config.json` (found for you; on Windows the Store version keeps it under `%LOCALAPPDATA%\Claude-Data`) | Quit the app from the tray and reopen it |
| ChatGPT desktop app and Codex | `~/.codex/config.toml`, which Codex reads and recent ChatGPT desktop apps share | Restart the app |

`hippocampus setup --for desktop` (or `claude`, `chatgpt`, a list such as
`claude,desktop`, or `all`) connects without asking. The claude.ai and
chatgpt.com websites cannot reach tools on your computer. Memories saved from
any of these apps go into the same folder; search covers those memories and
your Claude Code sessions, not chats held on Anthropic's or OpenAI's servers.

Running setup again is safe. It skips what is already done.

## Step 5: look around

```
hippocampus ui
```

Hippocampus opens in a window of its own, on the brain view. On Windows it fills
the screen above the taskbar with no title bar; close it with the × at the top
right. (It uses Chrome, Edge, Chromium or Brave for this; without one of them,
or with `--tab`, it opens as a browser tab.) Click any bright point to read
that memory. The tabs at the top switch between Brain, Timeline, List and
Insights; Health is on the right (and Inbox, if you turn it on).

Then start a **new** Claude Code session (the tools load when a session starts)
and ask it something only an old conversation would know, such as "what did we
decide about …?".

## After that

- **Capture a session.** Before you finish a session, say "capture this session". Claude saves what is worth keeping. To approve each memory yourself first, run `hippocampus inbox on`.
- **Check the health report now and then.** It lists memories that look out of date or are never loaded.
- **Keep a chat out.** Type `/hippoignore` anywhere in a conversation. The whole conversation, before and after the command, is left out of the search index, and Claude saves nothing from it to memory. Setup installs the command; with the plugin it is `/hippocampus:hippoignore`.
- **Keep private work out.** `hippocampus exclude client-work` leaves every session from a project whose path contains `client-work` out of the search index.
- **Several memory folders.** Claude Code keeps one per project unless you tell it otherwise. The picker in the app's top bar switches between them, and `hippocampus where` lists them. The tools Claude calls always use the folder of the project you are working in.

## If something goes wrong

```
hippocampus doctor
```

It checks each part and prints the fix next to anything that is wrong.
[`troubleshooting.md`](troubleshooting.md) explains each line.

## Updating and removing

```
pipx upgrade hippocampus-memory
```

(With plain pip: `pip install --upgrade hippocampus-memory`.)

To remove it:

```
claude mcp remove --scope user hippocampus
pipx uninstall hippocampus-memory
```

(With plain pip: `pip uninstall hippocampus-memory`.)

Then delete the `~/.hippocampus` folder, the `~/.claude/skills/hippoignore`
folder, and the desktop launcher if you made one. Your memories are untouched: they belong to Claude Code, not to Hippocampus.

## The short version

```
pipx install hippocampus-memory    # or pip install, or: git clone … && python run.py setup
hippocampus setup                  # --yes to take the defaults
hippocampus doctor
```
