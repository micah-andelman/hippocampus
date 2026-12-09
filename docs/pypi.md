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

The easy way: open Claude Code and paste this.

```
Install Hippocampus (the hippocampus-memory package on PyPI) for me.
Check that Python 3.10 or newer is installed, and tell me how to get it if not.
Install the package with pipx if I have it, otherwise with
"python -m pip install --user hippocampus-memory". Then run
"python -m hippocampus setup --yes" and "python -m hippocampus doctor",
and fix anything doctor reports. Finish by telling me how to open the app.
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
