# Hippocampus

See, search and review what Claude Code remembers about you. Runs on your own
computer, with nothing to sign up for.

Claude Code saves what it learns about you as small notes, then loads only a
one-line index of them into each session. Hippocampus is an app and a set of
tools for Claude that let you see those notes, search them and the past
sessions Claude Code still keeps, save new ones as you work, and find the ones that have gone stale.

- Your memories as a brain, a timeline and a list, plus an Insights page that adds them up.
- A search tool for Claude over your memories and the past sessions Claude Code still keeps (30 days by default).
- Claude saves what it learns straight into the folder; `/hippoignore` leaves a chat out of the search index, and an optional inbox holds each memory for your approval.
- A health report of memories that look out of date, overlap, or are never loaded.
- Runs on the Python standard library alone: no other packages, no account, and nothing is sent by default. The app's 3D drawing uses a bundled copy of three.js.

The easy way: open Claude Code (or the Code tab of the Claude desktop app) and paste this.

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

Or by hand:

```
pipx install hippocampus-memory
hippocampus setup
```

`hippocampus demo` opens the app on made-up data, and `hippocampus doctor`
checks an install and says how to fix what is wrong.

Screenshots, the install guide and the rest of the docs are at
<https://github.com/micah-andelman/hippocampus>.
