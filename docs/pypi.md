# Hippocampus

See, search and review what Claude Code remembers about you. Runs on your own
computer, with nothing to sign up for.

Claude Code saves what it learns about you as small notes, then loads only a
one-line index of them into each session. Hippocampus is an app and a set of
tools for Claude that let you see those notes, search them and every past
session, save new ones as you work, and find the ones that have gone stale.

- Your memories as a brain, a timeline and a list, plus an Insights page that adds them up.
- A search tool for Claude over your memories and every past session.
- Claude saves what it learns straight into the folder; `/hippoignore` leaves a chat out, and an optional inbox holds each memory for your approval.
- A health report of memories that look out of date, overlap, or are never loaded.
- Runs on the Python standard library alone: no other packages, no account, no network. The app's 3D drawing uses a bundled copy of three.js.

The easy way: open Claude Code (or the Code tab of the Claude desktop app) and paste this.

```
Install Hippocampus on this computer for me, start to finish, or bring it up
to date if it is already here. It is the hippocampus-memory package on PyPI
(source: github.com/micah-andelman/hippocampus). Run every command yourself
and never ask me to type in a terminal. Ask me only where this says to.

LOOK FIRST. Before changing anything, find out and tell me in a few lines:
- which system this is (macOS, Windows or Linux);
- whether Hippocampus is already installed, how, and which version: try
  "hippocampus --version" and "python3 -m hippocampus --version" (on Windows
  "python -m hippocampus --version"), and look in "uv tool list" and
  "pipx list". Compare with the newest version on PyPI;
- whether its app is running now (does http://127.0.0.1:8377/api/ping answer);
- which Python there is ("python3 --version", "python --version", on Windows
  "py -3 --version"). It must be 3.10 or newer; the python3 that comes with
  macOS is often 3.9, which is too old;
- which of uv, pipx, Homebrew and winget are here (uv may be at ~/.local/bin/uv);
- which Claude apps I have: the "claude" command, and the Claude desktop app.

INSTALL OR UPGRADE. One copy only.
- Already installed: upgrade it the way it was installed ("uv tool upgrade
  hippocampus-memory", "pipx upgrade hippocampus-memory", or "python3 -m pip
  install --user --upgrade hippocampus-memory"). Never add a second copy
  another way. If its app was running, close it first (see IF SOMETHING GOES
  WRONG).
- Not installed, and uv is here or there is no Python 3.10 or newer: use uv,
  which needs no password and brings its own Python. If uv is missing, ask me
  once, "Hippocampus needs Python. OK to install it with uv?". When I say
  yes: "brew install uv" if I have Homebrew, else
  "curl -LsSf https://astral.sh/uv/install.sh | sh" on macOS or Linux, or
  "winget install --id=astral-sh.uv -e" on Windows. A new uv is at
  ~/.local/bin/uv until a new terminal opens, so call it by that path. Then
  "uv tool install hippocampus-memory".
- Not installed, Python 3.10 or newer, no uv: "pipx install
  hippocampus-memory" if pipx is here, else "python3 -m pip install --user
  hippocampus-memory".

CHECK WHAT RUNS. Find the command that runs the new copy and call it HIPPO:
"hippocampus", or its full path (in the folder "uv tool dir --bin" prints, or
~/.local/bin), or "python3 -m hippocampus". "HIPPO --version" must print the
newest version on PyPI.

SET UP. Run "HIPPO setup --yes", then "HIPPO doctor". Read what both print.
Fix what doctor reports and run it again; after two tries, stop and tell me
what is left.

OPEN IT. On a Mac, "open ~/Applications/Hippocampus.app". Otherwise start
"HIPPO ui --auto-exit" in the background. With no screen to open it on, give
me the address instead.

IF SOMETHING GOES WRONG
- "command not found" after installing: use the full path, or
  "python3 -m hippocampus".
- The version printed is old: an earlier copy is in front. Tell me where both
  are, use the new one by its full path, and offer to remove the old one.
- pip says "externally-managed-environment": use the uv way instead.
- Windows says an Application Control policy blocked a file: install with
  "python -m pip install --user hippocampus-memory" and use
  "python -m hippocampus" as HIPPO.
- I say no to uv, or the download is refused: tell me to install Python from
  python.org, wait until I say it is done, then carry on.
- No internet, or PyPI cannot be reached: stop and say so.
- The app was running before an upgrade: it is still the old version. Close
  its window, wait until http://127.0.0.1:8377/api/ping stops answering (up
  to three minutes) or stop that process, then open it again.
- Setup says the "claude" command was not found, yet you are Claude Code:
  find your own claude program and run the "claude mcp add" line doctor
  prints, with its full path.
- Doctor says a tool is connected to a different copy: run "HIPPO setup
  --yes" again with the new HIPPO.
- Doctor says another server is already named hippocampus: leave it alone and
  tell me.
- Anything else: show me the exact error and what you tried. Do not guess.

FINISH with a short summary, in this order:
1. what you installed or upgraded, and the version;
2. where the app is now (setup prints it) and that /openhippo opens it from
   Claude Code;
3. if setup said my memory is empty, the request it printed for me to paste
   into a Claude chat, word for word, in a box I can copy;
4. last, if setup connected the Claude desktop app: that I should now quit it
   completely (Cmd+Q on a Mac; from the tray too on Windows) and reopen it.
   Say this last, because quitting may end this session.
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
