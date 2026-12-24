# Changelog

## Unreleased

- **Copy buttons answer for themselves.** The button you press says "Copied" for a moment, along with the message at the foot of the window.
- Fixed: "Copy the request", shown when there are no memories yet, put a line of code in that message.

## 0.3.10

- **Insights is redrawn.** It shows how your memories have grown, how fresh each section is, and which ones the others lean on. Every figure opens the memories behind it. The arcs, the table of kinds and the list of longest memories are gone.

## 0.3.9

- **Find a skill.** The Skills page now opens on a search over every skill and command you have: your own, the ones inside your projects, and those from plugins, your Claude account, connectors and Claude Code itself. Say what you want to do ("plot tides", "reply to an email") and the best match comes first, also when the words are apart or in another form. Without a search they are grouped by where they come from, with the ones you used lately on top. Each one shows its full description, how often you used it and when last, and has a button that copies its name or a request. Repeat requests moved to "Suggested" on the same page.
- **Claude can look them up too.** New tool `skill_search`: ask "do I have a skill for this?" in any session. `hippocampus skills <words>` gives the same answer in a terminal.
- **See what you have and what you use.** The Skills page says how many skills you have, how many you have used and which look alike. Skills you have not used yet each show a line on when they help, in their author's words. Star a skill to keep it at the top.
- **Draft a skill in one click.** Each suggested repeat request has "Draft the skill": a `SKILL.md` to start from, with your own past requests in it. The steps are left for you or Claude to fill in, and nothing is saved for you.
- **Read a past session.** Click a session, or one that a search found, and read what was said, opened at the message that matched. Chats you left out and chats Claude Code has deleted cannot be opened. Sessions can also be filtered by project.
- **Health is one list.** Every finding has a button that settles it, including lines in `MEMORY.md` whose file is gone (the old list is kept in holding).
- **Settings have their own button,** the gear in the top bar. They were at the bottom of Health.
- **The top bar stays put** when a memory opens. On a phone it takes two rows instead of four, and a copper dot shows when a number waits out of sight. In a smaller window the search folds to its icon.
- **Search gives one order** in the List and in the side panel, and the hint under the box says when past sessions were searched.
- **Easier to read and write.** Kinds are shown as "About you" and "How to work with you". The List has a title, with its count beside the filters. Memories are edited in the font they are read in. If a memory changed while you were editing it, the page says so first and shows what differs.
- The first instructions for an empty folder come back whenever you open Brain or Timeline.
- Skill uses and the skills that are not files are read from the chats Hippocampus already indexes. Only the name and time of a use are kept. Chats you left out are not counted, and a count goes away when Claude Code deletes the chat. The first refresh after this update reads your chats once more for this; the index is not rebuilt.

## 0.3.8

**Everyone should upgrade, then run `hippocampus setup` again.** Upgrading alone does not change the command that Claude Code and the other apps already have on file. Then close the app, close every Claude Code session and quit the Claude desktop app. This matters: a session that was already open keeps running the old version, and it puts text you left out back into the index.

- **`/hippoignore` did not keep chats out.** Chats marked with `/hippoignore` before this version were still being indexed, and `hippocampus nightly` could read them and make memories from them. If Claude Code still has the chat's transcript, it now leaves the index, the session summaries and the repeat requests by itself after you upgrade, also when the clean-up is interrupted or a nightly read is running. If the transcript is already gone, name the chat with `hippocampus forget <session id>`. Memories already made from them stay: look through your notes and delete any you do not want.
- **Security: a problem with pip, pipx and uv installs is fixed.** The fix takes effect when you run `hippocampus setup` again, and `hippocampus doctor` reports a connection that still needs it.
- **Security: other programs are started safely.** Hippocampus looks up `claude`, `npx` and the browser outside the open project, and does not start them in it.
- **Security: the app answers only the window it opened.** Before, another account on the same computer could use the app while it was open. Open it from its icon, with `/openhippo` or with `hippocampus ui`; typing its address into a browser no longer works. If another program is using the port, `hippocampus ui` says so. Opening the app again ends the session before it.
- **Security: another website can no longer show the app inside its own page.**
- **Forgotten text is really gone.** After `forget`, `exclude`, `/hippoignore` or Delete, the words were no longer found but were still inside the index file. They are now cleared from it, and from the nightly read's results. If another program has the index open, this finishes at a later refresh. The same now happens when a memory is edited and when Claude Code deletes an old transcript, and deleting a memory also removes what the nightly read said about it.
- **The nightly read keeps projects apart.** When each project has its own memory folder, a memory now goes to the project its session ran in; before, all of them went to the most recently changed folder. With one shared folder nothing changes.
- **Imported claude.ai chats are no longer sent to Claude** by the nightly read.
- **History and Delete keep projects apart.** Two projects with a note of the same name shared their old versions. For projects with their own memory folder, History starts fresh; the older copies stay in `~/.hippocampus/replaced`.
- **Remote mode uploads less.** Notes you exclude or that are held back no longer appear in the uploaded health report. With a memory folder for each project, only one folder is uploaded, and an excluded project never is. The secret check also looks for "password is ...", links with a password in them and US Social Security numbers. `share-summaries off`, `forget` and `exclude` say what the cloud copy still holds, and `remote/README.md` says how to erase it.
- **`exclude` matches what you meant.** `exclude work/` works with the slash, `exclude .` means this project and not every project, and `include .` undoes it. `exclude` and `forget` say so when nothing matched. A whole drive, or a name that starts or ends in a letter outside a-z, is refused, because it would have matched other projects. `/hippoignore` is now found in chats of more than 20,000 messages.
- On macOS and Linux, the data folder and `~/Hippocampus/memory` can now be opened only by your account, and backups of settings files keep the original's permissions.
- A message full of unclosed tags no longer stalls indexing.
- A window that lost its key (the app was restarted, or opened again elsewhere) now says so in one line that stays, and keeps what you typed. Clicking the icon then opens a working window.
- Health counts unlisted notes, missing files, broken links and near-copies when the nightly read does not run, because then nothing fixes them for you.
- When a memory was changed somewhere else while you edited it, the app shows both versions, so neither text is lost.
- Opening a memory with the keyboard moves the focus into the panel, and closing it goes back to where you were.
- The app fits a phone screen better, and small labels are easier to read.
- `hippocampus import` refuses an export that unpacks to more than 200 MB.
- The paste-into-Claude install prompt is shorter, runs everything from your home folder, and says what it will change and waits for your yes before it starts.
- `uvx hippocampus-memory` works: the package has a command with its own name.
- The plugin has the same version number as the package again.
- The security page and README are corrected: what search covers, what is sent to Claude and when, what the secret check misses, and what is not protected.

The index is rebuilt once, the first time this version runs.

## 0.3.7

- **One note per topic, without asking.** New `hippocampus consolidate`, also run by `hippocampus nightly` when the inbox is off: notes that look like one subject (names that lead with the same word, or near-copies) are sent to your own Claude, which says which are really one topic (one exam, one project, one course: plans, scores and progress logs together; general rules about how to work with you stay separate) and writes the merged note. Hippocampus merges them with the same code as the app's "Merge them": replaced notes go to holding, not deleted, links follow, and History can undo it. Where notes on one topic say different things, the most recent statement is kept (the later date in the text, else the note saved last), and nothing waits for you: if it is wrong, you fix the note. An unchanged group is asked about once. The same step lists notes missing from `MEMORY.md`, removes lines for files that are gone and undoes links to notes that do not exist. A nightly draft that only looks like an existing subject is now saved (with the inbox off) and folded in by this step, instead of waiting for you.
- **Health counts only what needs you:** notes that disagree, a note with no description, and `MEMORY.md` over its load limit. Everything else (near-copies, notes on one subject, unlisted notes, broken links, "Still true?") is in one folded section, "Nothing you need to do". Out-of-date notes on one subject are asked about once, with "Yes, keep them all". `hippocampus review` and `memory_review` start with `Needs the user: N` and tell Claude not to raise the rest.
- **One note per subject.** `memory_save` (on the computer and in remote mode) now holds back a new note when an existing note looks like the same subject: the names lead with the same uncommon word (`chem101-...` beside `chem101-...`), or most of their words are shared. The reply lists the matching notes, so Claude adds the detail to one of them and saves it under that name. If it really is a different subject, Claude saves it again with `new_topic: true`. Saving under an existing name is never held back. The nightly read does the same: a draft on a subject a note already covers is added to that note as a dated line, and a draft that only looks like an existing subject waits in the inbox with the match named. The Health tab lists each note's closest same-subject note, so notes that were already split can be merged.
- **Health: "Merge them" and "Keep both".** Two memories on the same subject can now be merged from the Health tab: pick which note keeps its name, check the combined draft (the second note adds only lines the first does not already say), and save. The other note moves to holding, not deleted, leaves `MEMORY.md`, and links to it point at the kept note. "Keep both" stops the check asking about that pair again.
- **Health: "List it in MEMORY.md".** A memory that is in the folder but not in `MEMORY.md` can now be listed with one button (with a section picker when the index has sections). The old advice, "open it and save it again", never added the line.
- "Keep the words, drop the link" works on a note with no description. It changes the text only and leaves the frontmatter as it is.
- A new memory whose title has no a-z letters or digits is refused in plain words.
- When a change fails for the system's reasons (a locked file, no permission), the app names the file and says what to try, where it used to show Python's raw error. With the app stopped, buttons say it is not running.
- History says it could not be read when the request fails, where it used to say none were kept.

## 0.3.6

- **Windows: one taskbar icon.** The app's window now tells the taskbar it is Hippocampus, not the browser, including when the app was already running in the background. A shortcut that setup makes from scratch carries the same id, so a taskbar pin made from that shortcut and the open window are one button. Existing shortcuts are never changed: if yours was made by an older version, a pin made from it still shows a second icon while the app is open.
- **Delete, edit, history and restore act on the right memory.** A memory is now looked up by its file name before its `name:` field, and the app sends the file name, so two notes that share a name can no longer be mixed up.
- **Remote mode: the secret check catches more.** Notes with settings named like `DB_PASSWORD=`, `client_secret:`, `SECRET_KEY=` or `"api_key":`, and `sk_live_` style keys, are held back from upload.
- Approving an Inbox note that replaces an existing one keeps that memory's title in `MEMORY.md`.
- Inbox notes whose file has no `name:` (for example `My Note.md`) can be approved and rejected.
- `hippocampus nightly` no longer stops when the model's reply has a list where a key belongs.
- "Keep the words, drop the link" also works for `[[x|Words]]`, `[[x#part]]` and `[[ x ]]`, and says so when it finds nothing to change.
- The Import and Sync now buttons come back when the run changed nothing.
- A background refresh no longer wipes an unsaved Inbox edit, and an open memory follows changes made on disk.
- `[[file-name]]` links open the memory, and clicking a session filters the list and the brain.

## 0.3.5

- The remote connector serves its own icon, so Claude shows the Hippocampus icon for it and not the icon of the site it is hosted beside. Redeploy the connector to get it.
- The "Open in Obsidian" button is gone from a memory's panel. Hippocampus edits memories itself.

## 0.3.4

- **One prompt for any starting point.** The paste-into-Claude install prompt now looks before it acts (which system, whether Hippocampus is already installed and how, whether its app is running, which Python and installers are there, which Claude apps), then installs or upgrades one copy, checks the version that ends up running, runs setup and doctor, opens the app, and has a list of what to do when something goes wrong. It leaves "quit and reopen Claude" for last, since quitting can end the session doing the install.
- `/hippoignore` and `/openhippo` are now installed for anyone who has Claude Code's folder, including people who only use the Code tab of the Claude desktop app and have no `claude` command.
- **Windows: the app window opens in place.** It used to open as a smaller window and then jump to fill the screen. It now opens at the size and place it was last fitted to (and at the size of the screen the very first time).

## 0.3.3

- **One paste installs everything.** The paste-into-Claude prompt is rewritten as numbered steps Claude can follow without help: it finds Python, and if there is none (the one that ships with macOS is too old) it asks once and installs it with uv, which needs no password; it copes with a pip that refuses to install, finds the command wherever it landed, runs setup and doctor until clean, opens the app and tells you what to do next.
- **On a Mac, a real app.** Setup now makes `Hippocampus.app` in your own Applications folder, with the icon, so Spotlight and Launchpad find it, and puts a link to it on the desktop. Before, it left a `.command` file that opened a Terminal window. The old file is removed.
- **`/openhippo`.** Setup installs it for Claude Code: type it and the app opens. In the Claude desktop app (and anything else that uses the tools), ask Claude to open Hippocampus: a new `open_app` tool does it.
- **First memories for chat users.** What Claude's chat app remembers about you is kept by Claude, not in a folder, so someone who mostly chats found Hippocampus empty. When the memory folder is empty, setup now ends with a request to paste into a Claude chat, and the empty app shows it with a Copy button: Claude then saves what it knows about you, one memory per topic.

## 0.3.2

- **Health says what it means.** The page opens with how many things need you. Each finding is a sentence naming the memory and what was found, the reason it was flagged (for example: project notes are checked after 30 days, and the newest date in this one is 71 days ago), why it matters, and the question with its answers as buttons. A link that leads nowhere can be dropped in one press, keeping the words. Checks that found nothing are listed under **Checked and fine**, so you can see what was looked at. The count on the Health tab now matches the page.
- **The nightly read saves like everything else.** Memories it notes from what you said used to wait in the Inbox even with the Inbox off. They now go straight into memory, under the section most notes of that kind are in, and end with your quote and the session's date so you can see where each came from. With **Ask me before saving** on, or when no section fits, they wait in the Inbox as before.
- **List filters.** Above the list: kind (with a count for each), section, how recently it was dated (today, last 7 or 30 days, older than 30 or 90), what needs a look (may be out of date, no links, not loaded) and a Sort by menu (newest, oldest, name, section, kind, most links, longest). Each choice shows how many memories it would leave. Memories with the same date are ordered by when the file was last saved.
- **Search shows why it matched.** While you type, the list puts the best match first (a word in the title counts most), marks the matched words, and quotes the line of the memory's text where the word was found when the title and description do not show it.
- **Insights keeps itself current.** The app now looks for changes by itself (every 20 seconds while it is in view, and when its window is picked), so a memory Claude saves while the app is open shows up without closing and reopening it. The large figures no longer restart from zero each time you come back to the window: they count up once, then move only from the old value to the new one, and the page keeps its scroll position. "The most recent is" now names the memory saved last, not the first alphabetically among those dated today.

## 0.3.1

- The paste-into-Claude install prompt now upgrades an existing install, runs `hippocampus` directly when pipx installed it (falling back to `python -m hippocampus`), and reminds you to restart the Claude desktop app or ChatGPT after setup connects them.
- **Health asks plainly.** "May be out of date" is now **Still true?**: each memory shows the one line most likely to have gone stale (the newest dated statement, else a plan or status, never a bare "Last updated" stamp), then asks "Is this still true?" with **Yes, still true** and **No, update it** (which opens the memory). Notes that disagree end with the question too: which one is right?
- **Without Claude Code** (the Claude desktop app or ChatGPT only), setup now makes a plain memory folder, `~/Hippocampus/memory`, and remembers it in Hippocampus's own settings, so the tools find it whichever folder the app starts them in. Before, notes went to a hidden folder under `~/.claude/projects` named after wherever the app happened to start the server. `hippocampus --memory-dir <folder> setup` picks another folder and is remembered the same way. Claude Code users see no change.

## 0.3.0

- **A cloud save is never dropped.** In remote mode, a note saved from claude.ai or Claude Duet with no section it could go under used to be skipped at every sync, for ever, while the sync reported success. It now waits in the Inbox for you to place it. So does a cloud save of a note you also changed on your computer since the last sync: neither version is written over, and the Inbox shows the difference. `hippocampus sync` (the old `remote/sync.py` still works) exits with 1 when anything needs a look, and the app's Health page shows the cloud copy's state with a **Sync now** button.
- Remote mode holds back any note that looks as if it contains a password, key or token, and says which in Health. Add its name to `"allow"` in `remote.json` if the check is wrong.
- Remote mode uploads within seconds of a save made through Hippocampus (the tool or the app), instead of at the next scheduled sync, and skips the upload when nothing changed, so syncing often costs nothing.
- **`hippocampus nightly`**: the nightly read. Besides repeat requests it writes a short summary of each recent session, drafts memories for things you said that are worth keeping (always to the Inbox, each quoting your own words; a draft you reject is not suggested again), and finds notes that disagree. Summaries are shared with the cloud copy only if you turn that on.
- **Sessions** tab: what each session of the last 30 days did, searchable.
- **`hippocampus import`**: your claude.ai conversations, from its data export, become searchable on this computer. Nothing is uploaded.
- **Earlier versions**: press History on a memory to see what it said before each change and put a version back.
- An opened memory is easier to read: its section and kind as tags above the title, `**Why:**` and `**How to apply:**` (or any bold label that opens a paragraph) set out as their own blocks, linked memories as rows you can click, and the buttons pinned to the bottom. Numbered lists, indented items, italics and web addresses are shown properly.
- **Still true**: one press records that a memory flagged as possibly out of date was checked today.
- The Inbox shows, line by line, what approving a replacement would change.
- Health has the settings in one place: ask before saving, sharing session summaries, importing conversations.
- Remote mode gains two tools for cloud apps: `memory_review` (the health check, so Claude Duet can ask what is still true) and `recent_work` (session summaries, when shared).
- Search: each memory found lists the notes it links to and from, and words that only start the same now match ("repair" finds "repairs").
- The app's look is tidied throughout: one set of buttons, fields, switches and blocks, pill tabs with counts, a quieter top bar that wraps cleanly, clearer empty states. The brain and the typefaces are unchanged.
- The app window's own browser profile is cleared of caches and downloaded extras each time it opens (it had grown to hundreds of megabytes), and the browser is told not to fetch them again.
- **Skills** tab: every skill Claude Code can use here (your own, account-synced, plugin), searchable, with plugins from your marketplaces you could add and their install commands. Read-only: nothing is installed or switched on from the app. `hippocampus skills [words]` lists them in the terminal.
- Repeat requests: `hippocampus patterns scan` sorts your finished sessions into kinds of task, using your own `claude` command headless (no tools, nothing saved). A kind counts once per session; at 3 sessions it shows as a repeat and at 5 it is suggested as a skill, unless an existing skill already covers it. The Skills tab lists them with example prompts, a button that copies a ready request for `/skill-creator`, and "I made it" / "Not useful". A failed batch is left for the next scan. `hippocampus patterns [list|count|made|dismiss|reopen]` does the same from the terminal. It runs only when you run it.
- Optional remote mode (`remote/`), for Claude Duet and claude.ai: those run in the cloud and cannot reach the app on your computer, so if you choose to, you deploy a small Cloudflare Worker to your own account and add it to Claude as a custom connector. Duet and claude.ai can then read, search and save your memories. It holds your memory notes only, never session transcripts. Saves follow the same rule as on your computer: straight into memory, or into the inbox if you have turned it on. `remote/sync.py` uploads your notes and brings cloud saves down, using your own `wrangler` login. Connecting needs your passphrase, and only the Claude sites you list can connect. It is off unless you set it up: without it, nothing is sent anywhere, as before.
- Delete a memory for good from the app. Open it, press Delete, and the panel lists exactly what will go: the file, its line in `MEMORY.md` (or just its link, in a grouped line), its older copies in holding, and which memories link to it. Nothing happens until you confirm. The confirmation is a one-use token that lasts five minutes and is refused if the file changed in the meantime. The memory also leaves search at once. Past transcripts that mention it are not changed, and Claude's tools cannot delete.
- The app opens one window, every time. After Windows had stopped its browser without a clean close (a restart, say), the browser brought the old window back beside the new one, and only one of them was stretched to fill the screen. The app's own browser profile is now marked as cleanly closed before each launch, never restores pages and does not keep running in the background. Opening the app while its window is already open (even minimized) brings that window to the front instead of opening another.
- Windows line endings: memories and `MEMORY.md` are written with plain `\n` line endings on every system. On Windows each save, approval or edit used to add another `\r`, so a memory's blank lines grew with every change. Files that already have `\r\n` endings are read as plain lines.
- Nothing in holding is written over. Two changes to one memory within the same second used to give both old versions the same holding file name, so the older one was lost. Holding names now carry microseconds and a counter when needed.
- Saving a memory no longer destroys a suggestion of the same name waiting in the inbox: the save goes straight to the memory folder and the suggestion stays queued. A second suggestion under one name moves the first to the holding folder instead of overwriting it.
- A memory file that starts with a byte order mark (as some Windows editors save) keeps its frontmatter when it is read or edited.
- Approving a suggestion with edited text checks the text first. Text with no description line or no body is refused, and the queued suggestion is left as it was.
- A section or title with a line break in it can no longer add extra lines to `MEMORY.md`; line breaks become spaces and a leading `#` is dropped.
- One odd transcript no longer stops session indexing. A record that is not an object, a message that is plain text, a title or folder that is not text, a text block that is empty, or a missing timestamp used to stop indexing at that file on every run, so later sessions were never searchable; such records are now skipped. A file that still fails is skipped until it changes, and search results without a timestamp show as undated instead of failing.
- The tools server keeps running when it is sent a line that is valid JSON but not a request object (an array, a number, a string), or a request whose `params` or `arguments` is not an object. It answers with an "Invalid Request" error instead of stopping, which used to cut Claude off from the tools until the next restart.
- Docs: `SECURITY.md`, the plugin description and the contributor notes said memories are only written after you approve them. Since 0.2, `memory_save` writes them straight in by default and the inbox is opt-in; they now say so. The `session_read` tool now names `memory_search` as where its message numbers come from, and the settings table in How it works lists `HIPPOCAMPUS_PROJECTS_DIR`, `HIPPOCAMPUS_DESKTOP_CONFIG` and `CODEX_HOME`.

## 0.2.5

- The Claude desktop app: setup can connect the tools there too, keeping every other setting in its config file (with a backup beside it). It finds the file for the downloaded app, both Windows Store layouts, and macOS. Restart the app afterwards.
- ChatGPT: the ChatGPT desktop app shares Codex's settings, so the ChatGPT option covers both.
- Setup asks one question, listing only the apps it found, and only when it found more than one. Pressing Enter connects the Claude ones; ChatGPT is connected only when picked. `--for` takes `claude`, `desktop`, `chatgpt`, a comma-separated list, `both` or `all`, and a mistyped name stops setup before it changes anything.
- `doctor` checks the Claude desktop app's connection as well as ChatGPT's.

## 0.2.4

- Add a memory yourself: **+ New memory** in the top bar (or press N) opens a form for a title, the text, its kind and section, and an optional description (the first line of the text stands in when it is left empty). It goes live at once and gets its line in `MEMORY.md`, the same as one Claude saves. It never replaces an existing memory or a suggestion waiting in the inbox. The hosted demo lets visitors try it, in their own tab.

## 0.2.3

- ChatGPT: setup can connect the tools to Codex (OpenAI's app and CLI) as well as, or instead of, Claude Code. It asks only when both are installed; `hippocampus setup --for claude|chatgpt|both` chooses directly, and `doctor` checks the Codex connection.

## 0.2.2

- Edit memories in the app. Press Edit in a memory's panel, or double-click its text, to change its title, description and text. Ctrl+S saves and Esc cancels. The rest of the file's frontmatter is kept, the old version goes to the holding folder, and a save is refused if the file changed on disk since you opened it. A title shared with other memories on one line of `MEMORY.md` is changed there instead.
- The hosted demo lets visitors try editing. Their changes stay in their own tab, and a reload brings the demo back.
- Install guide: a prompt to paste into Claude Code that installs and sets everything up.

## 0.2.1

The same as 0.2.0, which was tagged but never reached PyPI: its release check still expected the old tool name.

## 0.2.0

- Memories go straight in. The `memory_propose` tool is now `memory_save`: it writes the memory and its line in `MEMORY.md` (the old name still works). The approval inbox is opt-in with `hippocampus inbox on`, and the Inbox tab only shows while it is on or has something waiting.
- `/hippoignore`: type it in a chat to keep that whole chat out of the search index and stop Claude saving memories from it. Setup installs it; the plugin has it as `/hippocampus:hippoignore`.
- The brain view draws its own pointer with a mouse: a glowing dot whose ring snaps around a memory and fires on a click, and a curved two-way arrow while you turn the brain. Touch screens keep their own.

## 0.1.1

The first version published to PyPI. Since 0.1.0 was tagged:

- Fits narrow windows: the top bar, list, legend, timeline and detail panel no longer overflow or overlap on phones and small laptops.
- Clearer empty states in the List and Health views.
- Search results in the app highlight the matched words.
- Serves a favicon, and the local server accepts more requests at once.
- `tools/make_demo_site.py` writes the demo as a static site.

## 0.1.0

First release.

- App with Brain, Timeline and List views, an Insights page, an Inbox for suggested memories and a Health report.
- The brain is a real cortical surface (FreeSurfer fsaverage5) drawn as about 250,000 points on the GPU with a bundled copy of three.js, with a plain fallback where WebGL is missing. The hippocampus sits at its centre, tied to every memory.
- The timeline widens sideways down to single days.
- The app opens in a window of its own with no tabs or address bar, and on Windows no title bar either: it fills the screen above the taskbar and has its own close button. `--tab` opens it in the browser.
- A welcome tour on first open, and a getting-started page when the memory folder is empty.
- MCP server with `memory_search`, `memory_read`, `session_read`, `memory_propose` and `memory_review`.
- Full-text search over memories and past Claude Code sessions, in an index that several sessions can share.
- Finds the memory folder by itself: a shared folder, or the one for the git repository a session runs in.
- `exclude`, `include` and `forget` commands to keep projects or single conversations out of the index.
- `setup` connects the tools, builds the index and makes a launcher; `doctor` checks each part and prints the fix.
- `demo` command with a made-up memory folder.
- Claude Code plugin with a `capture` skill.
