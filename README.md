<p align="center">
  <img src="docs/brand/banner.jpg" alt="Hippocampus: see, search and review what Claude Code remembers. Every bright point on the brain is one memory." width="100%">
</p>

<p align="center">
  See, search and review what Claude Code remembers about you. Runs on your own computer, with nothing to sign up for.
</p>

<p align="center">
  <a href="https://hippocampus.meandelman.com/"><b>Try the live demo</b></a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="docs/install.md">Install guide</a> ·
  <a href="#the-views">The views</a> ·
  <a href="#docs">Docs</a>
</p>

---

Claude Code saves what it learns about you as small notes, then loads only a
one-line index of them into each session. Over time the folder fills up and you
lose track of what is in it, what has gone stale, and what Claude never loads
at all. Hippocampus is an app and a set of tools for Claude that fix that.

**[Try it in your browser](https://hippocampus.meandelman.com/)** on made-up demo data (a fictional grad student, read-only), before installing anything.

- Shows every memory three ways: a brain, a timeline and a plain list, with an Insights page that adds them up. Edit any memory, or write a new one, right in the app.
- Gives Claude a search over your memories and every past session, so "we decided this three weeks ago" is findable.
- Lets Claude save what it learns straight into the folder, with MEMORY.md kept in step. Type `/hippoignore` and a chat is left out entirely.
- Reports memories that look out of date, overlap, or are never loaded.
- Needs Python and nothing else: no other packages to install, no account, no network. The one library the app draws with, three.js, ships inside it.

## Quick start

**The easy way: let Claude install it.** Open Claude Code (or the Code tab of the Claude desktop app) and paste this:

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

That one paste is the whole install. Claude finds Python (and offers to install
it if you have none), installs the package, connects the tools to Claude Code
and the Claude desktop app, indexes your past sessions and opens the app. It
asks before each command it runs; say yes. Afterwards Hippocampus is on your
desktop (on a Mac, in Applications with a link on the desktop), `/openhippo`
opens it from Claude Code, and in the Claude desktop app you can just ask
Claude to open Hippocampus.

**Mostly use Claude's chat app, not Claude Code?** What the chat app remembers
about you is kept by Claude, not in a folder on your computer, so Hippocampus
starts empty. Setup ends with a short request to paste into a chat; Claude then
saves what it knows about you into Hippocampus, one memory per topic. The empty
app shows the same request with a Copy button.

**By hand.** You need Python 3.10 or newer. Claude Code is needed for the search tools, not for the app.

```
pipx install hippocampus-memory
hippocampus setup
```

No pipx yet? `python -m pip install --user pipx`, then `python -m pipx ensurepath`
and open a new terminal. Plain `pip install hippocampus-memory` works too.

Setup takes about a minute. It finds your memory folder, connects the tools to
Claude Code, indexes your past sessions and offers a desktop launcher, and it
says what each step will change before it does it. The tools also work in the
Claude desktop app and in ChatGPT's desktop app and Codex: setup connects
whichever of these you have, and asks only when there is more than one
(`hippocampus setup --for claude,desktop,chatgpt` picks directly). New to the terminal?
[`docs/install.md`](docs/install.md) walks through every step.

<details>
<summary><b>Look before you install</b></summary>

```
git clone https://github.com/micah-andelman/hippocampus
cd hippocampus
python run.py demo
```

This opens the app on a made-up person's memories and touches nothing of yours.
From a clone, every command is `python run.py <command>` (usually `python3` on
macOS and Linux), and `python run.py setup` sets up that copy.

</details>

<details>
<summary><b>As a Claude Code plugin</b></summary>

```
/plugin install hippocampus --marketplace micah-andelman/hippocampus
```

This adds the tools and the `/hippocampus:capture` and `/hippocampus:hippoignore` commands. It needs
[uv](https://docs.astral.sh/uv/). On Windows with Smart App Control turned on,
uv is blocked, so use the quick start instead.

</details>

## Using it

Talk to Claude as usual. It now has these, and decides when to use them:

| You say | What happens |
|---|---|
| "what did we decide about the housing?" | Claude searches your memories and past sessions |
| "remember that I…" | Claude saves it as a memory straight away |
| "capture this session" | Claude looks back over the session and saves what is worth keeping |
| `/hippoignore` | this chat is left out of the search index, and Claude saves nothing from it to memory |
| "check my memory health" | Claude reads the health report and offers fixes |

The terminal is for setup and looking after it:

| Command | What it does |
|---|---|
| `hippocampus ui` | open the app |
| `hippocampus setup` | connect or reconnect everything; safe to run again (`--for claude`, `desktop`, `chatgpt` or `all`) |
| `hippocampus doctor` | check each part and say how to fix what is broken |
| `hippocampus search <words>` | search from the terminal |
| `hippocampus exclude <project>` | keep a project's sessions out of the search index |
| `hippocampus forget <session id>` | remove one conversation from the index |
| `hippocampus inbox on` / `off` | make saved memories wait for your approval, or not (off by default) |
| `hippocampus demo` | the app on made-up data |

Claude decides for itself when to search. In a test on the demo data, a fresh
session answered 9 of 12 questions whose answers existed only in old
conversations, and none without the tools; every miss was a case where it never
searched. Setup offers to add one line to your `CLAUDE.md` that makes it search
more readily.

## The views

The first time you open the app, a short tour walks you through each view.
The **Tour** button at the top right brings it back.

![The brain view](docs/brain.jpg)

**Brain.** Each section of your `MEMORY.md` gets a lobe. The coloured discs are
your memories; the cloud of points around them is a real brain surface, there
to give them a place. Drag to turn it, scroll to zoom, and point at a section
in the legend to light its lobe. Click a disc to read the memory and follow its
links; a memory on the far side turns to face you. The glowing shape in the
middle is the hippocampus, which every memory is tied to: click it for a
summary of the whole folder.

![A selected memory, its links and the detail panel](docs/detail.jpg)

**Timeline.** One lane per section, placed by the latest date each memory
mentions. A red ring marks a memory that may be out of date. Scroll to widen
the timeline down to single days, and drag or swipe sideways to slide along it.

![The timeline view](docs/timeline.jpg)

**List.** Everything in one sortable table.

![The list view](docs/list.jpg)

**Insights.** What the folder adds up to: the totals, how the memories divide
by section and kind, a dot for each one in the week it was last dated, every
link drawn as an arc, and the most connected and longest memories.

![The insights page](docs/insights.jpg)

**Sessions.** A line or two on what each session of the last 30 days did,
newest first, written by the nightly read (see below). Click one to search
inside it. Search results show the same line under each session they find.

![The sessions page](docs/sessions.jpg)

**Inbox.** Memories Claude saves go straight into the folder. Two things wait
here for your say instead: saves with no section to go under (a cloud save in
remote mode, or a note from the nightly read), and, if you turn on **Ask me
before saving** in Health, everything Claude and the nightly read save. Each is shown the way it will read once saved; one that
would replace a memory shows what would change, line by line. Edit, approve or
reject them; a rejected one is moved to a holding folder, never deleted.

![The inbox](docs/inbox.jpg)

**Skills.** Every skill Claude Code can use on your computer (yours, ones synced
from your Claude account, and those in plugins), searchable, plus the plugins in
your marketplaces you could add, each with its install command to copy. Above
them are your **repeat requests**: kinds of task you keep asking Claude for.
One you have asked for in 3 sessions shows as a repeat; at 5 it is suggested as
a skill, with a button that copies a ready request for `/skill-creator` and your
own example prompts. Mark it made or not useful and it stops being suggested.
Repeats are found by the nightly read (see below); nothing is sorted until you
run it.

**Health.** How much of `MEMORY.md` Claude actually loads, and the memories
that look out of date, disagree with each other, overlap, or are never read.
A memory that only looks old gets a **Still true** button, which records that
you checked it today. The settings live at the bottom: the approval step,
importing your claude.ai conversations, and (in remote mode) the cloud copy's
state and whether session summaries are shared with it.

**Earlier versions.** Every edit or replacement keeps the old version. Open a
memory and press **History** to see what changed and put one back.

![The health report](docs/health.jpg)

Keys: `1` to `5` switch between Brain, Timeline, List, Insights and Sessions, `/` jumps to search, `Esc` closes the panel.
Press Enter in the search box to search past sessions too.

## Your data

Everything stays on your computer. The program is the same for everyone;
`~/.hippocampus` is yours: the search index, your list of what to leave out
of it, and two holding folders for rejected and replaced memories. The index
can be deleted freely, because it is rebuilt from files Claude Code already
keeps; the list and the holding folders are only there.

- Nothing is sent anywhere. The only network traffic is the page talking to the app on your own machine.
- **Optional, off unless you run it: `hippocampus nightly`.** The nightly read does four things with your own `claude` command, run headless with no tools and without saving a session, so the text goes where your Claude Code chats already go and counts toward your plan's usage. It sorts finished sessions into repeat requests (from the prompts you typed, up to 8 per session); writes a one or two sentence summary of each session from the last 14 days (from your prompts and the opening of Claude's last reply); notes memories for things you said that a later session would need, which must quote your own words and are saved like any other memory (into the Inbox if you turned it on); and checks pairs of notes on the same subject for ones that disagree. Results stay in `~/.hippocampus`. Schedule it yourself if you want it nightly; Hippocampus never runs it on its own. `hippocampus patterns scan` still runs the first part alone.
- **Your claude.ai conversations, if you import them.** claude.ai (which Claude Duet shares) can export your data: Settings, Privacy, Export data. `hippocampus import <the zip>` (or the box in Health) reads only the conversations from it and indexes them on this computer, so search finds what was said there too. Nothing is uploaded. Import a newer export any time to add what is new.
- **Optional, off unless you set it up: remote mode for Claude Duet and claude.ai.** Those two run in the cloud, so they can't reach the app on your computer. If you want them to share your memories, [remote mode](remote/README.md) copies your memory notes (never session transcripts) to a server on your own Cloudflare account. A note that looks as if it holds a password, key or token is held back and listed in Health. Session summaries go up only if you turn that on. Skip it and nothing above changes.
- The index holds the text of your past sessions, like the transcripts Claude Code already stores. Type `/hippoignore` in a chat to keep that chat out, or use `hippocampus exclude` to keep a whole project out.
- Hippocampus deletes a memory file only when you ask it to: open the memory, press Delete, check what will go, then confirm. That removes the file, its line in `MEMORY.md` and its old copies in holding, for good. Rejected and replaced ones are otherwise moved, not removed. Claude's tools cannot delete.

[`SECURITY.md`](SECURITY.md) covers what is stored, who can read it, and how
text from old sessions is kept from acting as instructions.

## Docs

| Doc | Covers |
|---|---|
| [install](docs/install.md) | step-by-step setup on Windows, macOS and Linux |
| [how it works](docs/how-it-works.md) | where memories live, the index, the tools Claude gets |
| [troubleshooting](docs/troubleshooting.md) | what `doctor` reports and how to fix it |
| [security](SECURITY.md) | what is stored, what is protected, how to report a problem |
| [contributing](CONTRIBUTING.md) | running the tests and the rules for changes |
| [remote mode](remote/README.md) | optional: share your memories with Claude Duet and claude.ai |
| [changelog](CHANGELOG.md) | what changed in each release |

## Credits

The idea of drawing a knowledge base as a brain made of points comes from
[mindcorpus](https://mindcorpus.org/). Hippocampus is an independent project
with its own code, and is not affiliated with mindcorpus or with Anthropic.

The brain is drawn with [three.js](https://threejs.org/) (MIT), a copy of which
is included in `hippocampus/vendor` with its license.

The brain's shape is fsaverage5, the average cortical surface of 40 people's
MRI scans, made by the [FreeSurfer](https://surfer.nmr.mgh.harvard.edu) project
at the Martinos Center for Biomedical Imaging, included in a modified form under
the FreeSurfer license (`hippocampus/vendor/LICENSE-freesurfer.txt`; what was
changed is in `NOTICE-brain.txt` beside it).

Hippocampus's own code is MIT licensed.
