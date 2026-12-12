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
Install Hippocampus on this computer for me, start to finish. It is the
hippocampus-memory package on PyPI (source: github.com/micah-andelman/hippocampus).
Run every command yourself and do not ask me to type anything in a terminal.

1. Is it already installed? Try "hippocampus --version" and
   "python3 -m hippocampus --version", and look in "uv tool list" and
   "pipx list". If it is there, upgrade it the way it was installed
   ("uv tool upgrade hippocampus-memory", "pipx upgrade hippocampus-memory", or
   "python3 -m pip install --user --upgrade hippocampus-memory") and go to step 5.
   Do not install a second copy another way.
2. Not installed: look for Python 3.10 or newer ("python3 --version",
   "python --version", and on Windows "py -3 --version"). The python3 that
   comes with macOS is often 3.9, which is too old.
3. If uv is installed ("uv --version", or ~/.local/bin/uv), or there is no
   Python 3.10 or newer, use uv: it needs no password and brings its own
   Python. If uv is missing, ask me once, "Hippocampus needs Python. OK to
   install it with uv?", and when I say yes install it: "brew install uv" if I
   have Homebrew, else "curl -LsSf https://astral.sh/uv/install.sh | sh" on
   macOS or Linux, "winget install --id=astral-sh.uv -e" on Windows. A new uv
   is at ~/.local/bin/uv until a new terminal is opened, so call it by that
   path. Then run "uv tool install hippocampus-memory".
4. Otherwise (Python 3.10 or newer, no uv): "pipx install hippocampus-memory"
   if pipx is there, else "python3 -m pip install --user hippocampus-memory".
   If pip refuses with "externally-managed-environment", do step 3 instead.
5. Find the command that now runs it and call it HIPPO: "hippocampus", or its
   full path (in the folder "uv tool dir --bin" prints, or ~/.local/bin), or
   "python3 -m hippocampus". Check "HIPPO --version" prints the newest version
   on PyPI; if it prints an older one, an old copy is in the way: say so and
   use the new copy's full path.
6. Run "HIPPO setup --yes", then "HIPPO doctor". If doctor reports a problem,
   fix it and run doctor again; after two tries, stop and tell me what is left.
7. Open the app so I see it: on a Mac "open ~/Applications/Hippocampus.app",
   otherwise start "HIPPO ui --auto-exit" in the background.
8. Finish with a short summary, in this order: where the app is now (setup
   prints it); that /openhippo opens it from Claude Code; if setup said my
   memory is empty, the request it printed for me to paste into a Claude chat,
   word for word, in a box I can copy; and last, if setup connected the Claude
   desktop app, that I should now quit it completely (Cmd+Q on a Mac, also
   from the tray on Windows) and reopen it. Say that last because quitting may
   end this session.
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
