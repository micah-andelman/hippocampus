# Installing Hippocampus

Written for someone who has not used a terminal before. If you have, the short
version is at the bottom.

The whole thing takes about five minutes, most of it waiting for Python to
install if you do not have it yet.

## The easy way: let Claude do it

If you already use Claude Code, you do not need the steps below. Open Claude
Code (or the Code tab of the Claude desktop app), paste this, and press Enter:

```
Install Hippocampus on this computer for me, or bring it up to date if it is
already here. It is the hippocampus-memory package on PyPI (source:
github.com/micah-andelman/hippocampus). Run the commands yourself; never ask
me to type in a terminal.

RULES
- Start every command with "cd ~; ", so it runs in my home folder. The project
  that is open may hold files that would run in place of the real programs,
  and your shell may go back to it between commands.
- No sudo, no administrator window, no changes to permission or security
  settings, and do not delete my files. If a step needs one of these, stop and
  tell me.
- Keep one copy. Never add a second one another way.

1. LOOK. Change nothing yet. Find out:
- which system this is (macOS, Windows or Linux);
- whether Hippocampus is already here, how it was installed and which version:
  "uv tool list", "pipx list" and "python3 -m pip show hippocampus-memory" (on
  Windows, write "python" for "python3" here and below). The newest version is
  at https://pypi.org/pypi/hippocampus-memory/json;
- whether its app is running: does http://127.0.0.1:8377/api/ping answer?
- which of uv (it may be at ~/.local/bin/uv), pipx, Homebrew and winget I have;
- the Python version. It must be 3.10 or newer; the one that comes with macOS
  is often too old.

2. ASK ME ONCE. In a few lines, say what you found, the exact install command
you will run, and that setup will then add: its search tools to Claude Code
and the Claude desktop app (whichever I have), the /openhippo and /hippoignore
commands, a search index of my past sessions in ~/.hippocampus, and an app
icon. Wait for my yes.

3. INSTALL. Use the first line that fits:
- Already here: if the app is running, ask me to close its window and wait
  until the address above stops answering (up to three minutes). Then upgrade
  it the way it was installed: "uv tool upgrade hippocampus-memory", "pipx
  upgrade hippocampus-memory", or "python3 -m pip install --user --upgrade
  hippocampus-memory".
- uv is here: "uv tool install hippocampus-memory".
- Python is new enough: "pipx install hippocampus-memory", or without pipx
  "python3 -m pip install --user hippocampus-memory".
- Otherwise install uv, which needs no password and brings its own Python, then
  use the uv line: "brew install uv" if I have Homebrew, else "winget install
  --id=astral-sh.uv -e" on Windows, or "curl -LsSf
  https://astral.sh/uv/install.sh | sh" on macOS and Linux.

4. CHECK. Find the full path of the new "hippocampus" program: in the folder
"uv tool dir --bin" prints, in ~/.local/bin, or, after pip, in the list from
"python3 -m pip show -f hippocampus-memory". Below, HIPPO means that full path.
"HIPPO --version" must print the newest version.

5. SET UP. Run "HIPPO setup --yes", then "HIPPO doctor". Fix what doctor
reports the way it says and run it again. After two tries, stop and tell me
what is left.

6. OPEN IT. On a Mac, "open ~/Applications/Hippocampus.app". Otherwise start
"HIPPO ui --auto-exit" in the background. With no screen, start "HIPPO ui
--no-open" in the background and give me the address it prints.

IF SOMETHING GOES WRONG
- The version is old: another copy is in front. Tell me where both are.
- pip says "externally-managed-environment": use uv.
- Windows says an Application Control policy blocked a file: install with pip
  if you have not, then let HIPPO mean: python -E -X utf8 "<launch.py>", with
  the full path of hippocampus\launch.py from "python -m pip show -f
  hippocampus-memory".
- Setup cannot find the "claude" command, yet you are Claude Code: run the
  "claude mcp add" line doctor prints, with your own program's full path.
- Doctor says another program is already named hippocampus: leave it alone and
  tell me.
- Anything else, or no internet: show me the exact error. Do not guess and do
  not work around it.

FINISH with a short summary:
1. what you installed or upgraded, and the version;
2. where the app is, and that /openhippo opens it from Claude Code;
3. if setup said my memory is empty, the request it printed for me to paste
   into a Claude chat, word for word, in a box I can copy;
4. last, because it may end this session: that I should close every Claude Code
   session and start a new one, and quit the Claude desktop app completely
   (Cmd+Q on a Mac, from the tray on Windows) and open it again. Until then the
   old version keeps running.
```

Claude looks first, tells you what it will change and waits for your yes. Claude
Code may also ask before single commands. If you have no Python, the plan
includes installing it. When it finishes, Hippocampus is on your
desktop (on a Mac: in Applications, with a link on the desktop; on Linux: in
your app menu) and the app is open. Afterwards close your Claude Code sessions
and start a new one, so it picks up the search tools and the `/openhippo`
command, and quit and reopen the Claude desktop app if you use it.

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
`python -m pip install hippocampus-memory`, and start it through Python as
[troubleshooting](troubleshooting.md#start-it-through-python) shows. Plain pip works on any system
where pipx is not wanted; on macOS and Linux it may be `pip3`.

## Step 4: setup

```
hippocampus setup
```

Setup has four steps. It asks before it connects Claude Code, before it adds
the app icon and before it changes your `CLAUDE.md`, and you can answer no to
each. It builds the index and adds two commands to Claude Code (`/hippoignore`
and `/openhippo`) without asking.

| Step | What it does | What it changes |
|---|---|---|
| 1. Memory folder | Finds where Claude Code keeps your memories | Nothing if you have Claude Code. Without it, makes `~/Hippocampus/memory` and notes that in `~/.hippocampus/settings.json` |
| 2. Search tools | Connects the tools to Claude Code, the Claude desktop app and ChatGPT (desktop app and Codex): whichever you pick | One entry in each app's settings, and for the desktop app and ChatGPT a copy of the old settings file beside it; `/hippoignore` and `/openhippo` in `~/.claude/skills` |
| 3. Index | Reads your past sessions so they can be searched | Creates `~/.hippocampus/index.db` |
| 4. Optional | Hippocampus where you open apps (the desktop; Applications on a Mac, with a desktop link; the app menu on Linux), and one line for your `CLAUDE.md` | Only what you say yes to |

Step 3 takes a few seconds for most people and about a minute if you have
thousands of sessions. The first time, it reads everything; after that it only
reads what changed.

The `CLAUDE.md` line is: *Before saying you don't know something about me or my
earlier work, search with memory_search.* Claude decides for itself when to
search; this makes it search more readily. It is off unless you say yes.

**Which apps.** Setup finds which of these you have and asks only when there is
more than one. Pressing Enter connects the Claude ones and not ChatGPT, because
what the tools return there goes to OpenAI. If ChatGPT or Codex is the only one
you have, setup connects it without asking.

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
- **Keep a chat out.** Type `/hippoignore` anywhere in a conversation. The whole conversation, before and after the command, is left out of the search index, and Claude is asked to save nothing from it to memory. Setup installs the command; with the plugin it is `/hippocampus:hippoignore`.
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

Then run `hippocampus setup` again, close every Claude Code session and quit the
Claude desktop app. A session that was already open keeps running the old version.

To remove it, close the app, then:

```
claude mcp remove --scope user hippocampus
pipx uninstall hippocampus-memory
```

(With plain pip: `pip uninstall hippocampus-memory`.)

Then remove what setup and the app left, where you have it:

- the `hippocampus` entry under `mcpServers` in the Claude desktop app's `claude_desktop_config.json`, and the `[mcp_servers.hippocampus]` part of `~/.codex/config.toml`;
- copies of those two files that setup kept beside them, with `.bak-hippocampus` in the name. They can hold other tools' keys;
- the `~/.claude/skills/hippoignore` and `~/.claude/skills/openhippo` folders;
- the line about `memory_search` in `~/.claude/CLAUDE.md`, if you said yes to it;
- the launcher: on the desktop, in `~/Applications` on a Mac, or in the app menu on Linux;
- the cloud copy, if you set up remote mode: see "Erase the cloud copy" in [`remote/README.md`](../remote/README.md). Do this before the next step;
- the `~/.hippocampus` folder: the index, old versions of memories, settings and imported conversations.

Your memories stay: they are plain files in Claude Code's folder, or in
`~/Hippocampus/memory` if you do not have Claude Code.

## The short version

```
pipx install hippocampus-memory    # or pip install, or: git clone … && python run.py setup
hippocampus setup                  # --yes to take the defaults
hippocampus doctor
```
