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

**[Try it in your browser](https://hippocampus.meandelman.com/)** on made-up demo data (a fictional grad student; your edits stay in your own tab), before installing anything.

- Shows every memory three ways: a brain, a timeline and a plain list, with an Insights page that adds them up. Edit any memory, or write a new one, right in the app.
- Gives Claude a search over your memories and the past sessions Claude Code still keeps (30 days by default), so "we decided this three weeks ago" is findable.
- Lets Claude save what it learns straight into the folder, with MEMORY.md kept in step. Type `/hippoignore` and a chat is left out of the search index, and Claude is asked to save nothing from it.
- Reports memories that look out of date, overlap, or are never loaded.
- Needs Python and nothing else: no other packages to install and no account, and nothing is sent by default. The one library the app draws with, three.js, ships inside it.

![The brain view](docs/brain.jpg)

## What it reads, writes and sends

| | What | When |
|---|---|---|
| **Reads** | Claude Code's memory folder, the chat transcripts it keeps on your computer, and your skills and commands (also those inside the projects you worked in) | To show and search them |
| **Writes** | Memories and `MEMORY.md`, in that same folder | When Claude saves something, or you add, edit, approve or delete in the app |
| **Writes** | A search index, settings and old versions, in `~/.hippocampus` | As you use it |
| **Writes** | Its tools and commands in the settings of the Claude and ChatGPT apps you connect, and a launcher | When you run `hippocampus setup` |
| **Sends** | Nothing by itself. What Claude finds with the search tools becomes part of that chat, like anything else you show it | When Claude searches |
| **Sends, if you choose** | Prompts and notes to your own Claude (`nightly`, `consolidate`, `patterns scan`), or your notes to your own Cloudflare account (remote mode) | Only when you run or set up that option |

## Quick start

**By hand.** You need Python 3.10 or newer. Claude Code is needed for the search tools, not for the app.

```
pipx install hippocampus-memory
hippocampus setup
```

No pipx yet? `python -m pip install --user pipx`, then `python -m pipx ensurepath`
and open a new terminal. Plain `pip install hippocampus-memory` works too.

**The easy way: let Claude install it.** Open Claude Code (or the Code tab of the Claude desktop app) and paste this:

<details>
<summary><b>Show the text to paste</b></summary>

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

</details>

That one paste is the whole install. Claude finds Python (and offers to install
it if you have none), tells you what it will change and waits for your yes. Then
it installs the package, connects the tools to Claude Code
and the Claude desktop app, indexes your past sessions and opens the app. Claude
Code may also ask before single commands. Afterwards Hippocampus is on your
desktop (on a Mac, in Applications with a link on the desktop), `/openhippo`
opens it from Claude Code, and in the Claude desktop app you can just ask
Claude to open Hippocampus.

**Mostly use Claude's chat app, not Claude Code?** What the chat app remembers
about you is kept by Claude, not in a folder on your computer, so Hippocampus
starts empty. Setup ends with a short request to paste into a chat; Claude then
saves what it knows about you into Hippocampus, one memory per topic. The empty
app shows the same request with a Copy button.

Setup takes about a minute. It finds your memory folder, connects the tools to
Claude Code, indexes your past sessions and offers a desktop launcher, and it
says what each step will change before it does it. The tools also work in the
Claude desktop app and in ChatGPT's desktop app and Codex. When you have more
than one of these, setup asks which to connect, and suggests only the Claude ones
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
| `/hippoignore` | this chat is left out of the search index, and Claude is asked to save nothing from it to memory |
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

**Insights.** How your memories have grown, how fresh each section is, a dot for
each memory in the week it was last dated, and the ones the others lean on.
Click any figure to see the memories behind it.

![The insights page](docs/insights.jpg)

**Sessions.** A line or two on what each session of the last 30 days did,
newest first, written by the nightly read (see below). Filter them by project,
and click one to read what was said. A past session that a search finds opens
the same way, at the message that matched. Reading follows the same rules as
search: a chat you left out, or one Claude Code has deleted, cannot be opened.

![The sessions page](docs/sessions.jpg)

**Inbox.** Memories Claude saves go straight into the folder. Two things wait
here for your say instead: saves with no section to go under (a cloud save in
remote mode, or a note from the nightly read), and, if you turn on **Ask me
before saving** in Settings, everything Claude and the nightly read save. Each is shown the way it will read once saved; one that
would replace a memory shows what would change, line by line. Edit, approve or
reject them; a rejected one is moved to a holding folder, never deleted.

![The inbox](docs/inbox.jpg)

**Skills.** Every skill and command Claude Code can use on your computer: yours,
the ones inside your projects, and those from plugins, your Claude account,
connectors and Claude Code itself. Type what you want to do and the best match
comes first; the plugins in your marketplaces that would add one are listed
below, each with its install command to copy. Each skill shows how often you
used it and when last, counted from the chats still on your computer. Claude can
look them up as well: ask "do I have a skill for this?".

The line at the top says how many you have and how many you use. Click a number
to see the ones you have not used yet, each with a line on when it helps, or the
pairs that may do the same job (their names and descriptions are compared, not
what they do). Star a skill to keep it at the top.

![The skills page](docs/skills.jpg)

"Suggested" on the same page holds your **repeat requests**: kinds of task you
keep asking Claude for.
One you have asked for in 3 sessions shows as a repeat; at 5 it is suggested as
a skill. **Draft the skill** writes a `SKILL.md` to start from, with the steps left
for you or Claude to fill in; another button copies a ready request for
`/skill-creator` with your own example prompts. Hippocampus does not save the skill
for you. Mark it made or not useful and it stops being suggested.
Repeats are found by the nightly read (see below); nothing is sorted until you
run it.

**Health.** How much of `MEMORY.md` Claude actually loads, and the memories
that look out of date, disagree with each other, overlap, or are never read.
A memory that only looks old gets a **Still true** button, which records that
you checked it today; every other finding has a button that settles it. In
remote mode it also shows the cloud copy's state.

![The health report](docs/health.jpg)

**Settings.** Behind the gear in the top bar: the approval step, importing your
claude.ai conversations, and (in remote mode) whether session summaries are
shared with the cloud copy.

**Earlier versions.** Every edit or replacement keeps the old version. Open a
memory and press **History** to see what changed and put one back.

Keys: `1` to `5` switch between Brain, Timeline, List, Insights and Sessions, `/` jumps to search, `Esc` closes the panel.
Press Enter in the search box to search past sessions too. On the Skills page, `/` jumps to the skill search.

## Your data

Everything stays on your computer unless you use one of the options below. The program is the same for everyone;
`~/.hippocampus` is yours: the search index, your list of what to leave out
of it, and two holding folders for rejected and replaced memories. The index
can be deleted freely, because it is rebuilt from files Claude Code already
keeps; the list and the holding folders are only there.

- What Claude finds with the search tools becomes part of that chat and goes to the model, like anything else you show it. By itself Hippocampus sends nothing: the only network traffic is the page talking to the app on your own machine.
- **Optional, off unless you run it: `hippocampus nightly`.** The nightly read does four things with your own `claude` command, run headless with no tools and without saving a session, so the text goes where your Claude Code chats already go and counts toward your plan's usage. It sorts finished sessions into repeat requests (from the start of the prompts you typed, up to 8 per session, in every session it has not sorted yet, however old); writes a one or two sentence summary of each session from the last 14 days (from your prompts and the opening of Claude's last reply); notes memories for things you said that a later session would need, each with a quote whose first 50 characters are checked against what you typed, and saved like any other memory (in the folder of the project the session ran in, or into the Inbox if you turned it on); and checks pairs of notes on the same subject for ones that disagree. Results stay in `~/.hippocampus`. Schedule it yourself if you want it nightly; Hippocampus never runs it on its own. `hippocampus patterns scan` still runs the first part alone.
- **Optional: `hippocampus consolidate`.** It sends the full text of notes that look like one topic to your own `claude` command, in the same way, and merges the ones Claude says belong together. The replaced notes go to holding. `nightly` runs it too, unless the inbox is on.
- **Your claude.ai conversations, if you import them.** claude.ai (which Claude Duet shares) can export your data: Settings, Privacy, Export data. `hippocampus import <the zip>` (or the box in Settings) reads only the conversations from it and indexes them on this computer, so search finds what was said there too. The import uploads nothing, and the nightly read skips these chats. Import a newer export any time to add what is new.
- **Optional, off unless you set it up: remote mode for Claude Duet and claude.ai.** Those two run in the cloud, so they can't reach the app on your computer. If you want them to share your memories, [remote mode](remote/README.md) copies the notes of one memory folder, its `MEMORY.md` and its health report (never session transcripts) to a server on your own Cloudflare account. A note that matches a short list of patterns for passwords, keys and tokens is held back and listed in Health. The list misses many kinds of secret and does not cover `MEMORY.md`, session summaries or the health report, so keep secrets out of your notes. Session summaries go up only if you turn that on. Skip it and nothing above changes.
- The index holds the text of the past sessions Claude Code still keeps. Claude Code deletes transcripts after 30 days by default (its `cleanupPeriodDays` setting), and at the next refresh their text leaves the index too. A summary the nightly read wrote stays. Type `/hippoignore` in a chat to keep that chat out, or use `hippocampus exclude` to keep a whole project out.
- Hippocampus deletes a memory file only when you ask it to: open the memory, press Delete, check what will go, then confirm. That removes the file, its line in `MEMORY.md` and its old copies in holding, for good (in remote mode, from the cloud copy at the next upload). Rejected and replaced ones are otherwise moved, not removed. Claude's tools cannot delete.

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
